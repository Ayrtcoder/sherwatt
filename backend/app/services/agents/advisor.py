"""Redacción, validación y revisión de los textos de una sede (B14)."""

import hashlib
import json
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, TypeVar

from pydantic import Field, ValidationError

from app.models.enums import FindingCertainty
from app.services.agents.advisor_context import Marker, VisibleNames, catalog, summary
from app.services.agents.clarity_reviewer import (
    Draft,
    Drafts,
    Review,
    TextError,
    TextModel,
    ask,
    review_texts,
)
from app.services.agents.llm import LLMClient
from app.services.detectors.base import HallazgoData, require_evidence

Row = TypeVar("Row", Draft, Review)

MARKER = re.compile(r"\{([a-z_][a-z_0-9]*)\}")
FORBIDDEN = re.compile(
    r"\b(?:kvarh?|m?kw(?:h)?|vad|hvac|uma|chillers?|"
    r"factor de potencia|bancos? de condensadores|energía reactiva|demanda coincidente|"
    r"horas? punta|"
    r"diagramas? unifilar(?:es)?|potencia contratada|medidor(?:es)?|puntos? de medición)\b",
    re.I,
)
QUANTITY = re.compile(
    r"\b(?:ceros?|unos?|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|once|doce|trece|"
    r"catorce|quince|dieci\w+|veint\w+|treinta|cuarenta|cincuenta|sesenta|setenta|ochenta|"
    r"noventa|cien(?:to)?|[a-z]+cient[oa]s|quinient[oa]s|mil(?:es)?|millon(?:es)?|"
    r"mitad(?:es)?|dobles?|triples?|cuadruples?|tercios?|docenas?|"
    r"billon(?:es)?|decenas?|centenas?|millares?|cuart[oa]s?\s+partes?|"
    r"(?:un|una|medio|media)\s+(?:mes|ano|hora|minuto|dia|sol|por ciento)s?)\b"
)
CURRENCY = re.compile(r"[$€£¥%]|\bS/|\b(?:usd|eur|pen|d[oó]lar(?:es)?|euros?|soles)\b", re.I)
ACRONYM = re.compile(r"\b[A-ZÁÉÍÓÚÑ]{2,}\b")
MONEY_SLOT = r"\{(?:monto_mensual|ahorro_anual)\}"
PERIOD = r"(?:al (?:mes|año)|por (?:mes|año)|mensual(?:es)?|anual(?:es)?)"
EXTRA_PERIOD = re.compile(rf"{MONEY_SLOT}\s+{PERIOD}|{PERIOD}\s+(?:de\s+)?{MONEY_SLOT}", re.I)


class Candidate(TextModel):
    aprobado: bool
    problemas: dict[str, list[str]]
    huellas: dict[str, str]
    textos: list[Draft]
    ediciones_manuales: dict[str, list[Literal["titulo", "explicacion", "que_hacer"]]] = Field(
        default_factory=dict
    )
    # Clave del hallazgo → motivo de una huella recalculada sin IA (D§7).
    huellas_recalculadas: dict[str, str] = Field(default_factory=dict)


@dataclass
class Source:
    finding: HallazgoData
    markers: dict[str, Marker]
    digest: str

    def message(self, key: str) -> dict[str, Any]:
        return {"clave": key, **summary(self.finding, self.markers)}


def sources_for(
    findings: list[HallazgoData], names: VisibleNames | None = None
) -> dict[str, Source]:
    """Prepara las mismas entradas para generación, reemplazo y carga offline."""
    sources = {}
    counts = Counter(finding.detector for finding in findings)
    for finding in findings:
        require_evidence(finding.evidencia)
        if finding.certeza not in (FindingCertainty.CONFIRMED, FindingCertainty.PROBABLE):
            raise TextError(f"Falta una certeza válida para {finding.detector}.")
        facts = finding.model_dump(mode="json")
        if finding.detector == "cobro_vad" and finding.accion:
            # El costo fijo del reclamo se aplica al mostrar la acción.
            facts["accion"]["costo"] = None
        if finding.accion and not finding.accion.quien:
            raise TextError(f"Falta el responsable de la acción de {finding.detector}.")
        markers = catalog(finding, names or VisibleNames())
        payload = json.dumps([facts, summary(finding, markers)], sort_keys=True, ensure_ascii=False)
        digest = hashlib.sha256(payload.encode()).hexdigest()
        key = finding.detector
        if counts[key] > 1:
            key = f"{key}-{digest}"
        if key in sources:
            raise TextError("Hay dos hallazgos idénticos en la sede.")
        sources[key] = Source(finding, markers, digest)
    return sources


def _has_unexplained_acronym(text: str) -> bool:
    seen = set()
    for match in ACRONYM.finditer(text):
        acronym = match.group()
        if acronym in seen:
            continue
        prefix = text[: match.start()]
        if not prefix.endswith("(") or not text[match.end() :].startswith(")"):
            return True
        words = re.findall(r"[^\W\d_]+", prefix.lower())
        initials = "".join(
            w[0] for w in words if w not in {"a", "al", "de", "del", "el", "la", "las", "los", "y"}
        )
        if not initials.endswith(acronym.lower()):
            return True
        seen.add(acronym)
    return False


def insert_markers(template: str, source: Source) -> str:
    """Da a los nombres la inicial adecuada en la frase sin alterar identificadores."""

    def substitute(match: re.Match[str]) -> str:
        marker = source.markers[match[1]]
        value = marker.texto
        if marker.unidad != "nombre visible" or not value:
            return value
        first = value.split()[0]
        if first.isupper() or any(c.isdigit() for c in first):
            return value
        prefix = template[: match.start()].rstrip().rstrip("«“¿¡(").rstrip()
        initial = value[0].upper() if not prefix or prefix[-1] in ".!?" else value[0].lower()
        return initial + value[1:]

    return MARKER.sub(substitute, template)


def render(draft: Draft, source: Source) -> dict[str, str | None]:
    """Valida plantillas antes de sustituir, para conservar el origen de cada cifra."""
    fields = draft.model_dump(exclude={"clave"})
    action = source.finding.accion
    if bool(action) != bool(draft.que_hacer):
        raise TextError("que_hacer debe corresponder a la acción del detector.")
    probable = source.finding.certeza == FindingCertainty.PROBABLE
    prose = " ".join(value for value in fields.values() if value).lower()
    if len(re.findall(r"\bprobablemente\b", prose)) != int(probable):
        raise TextError(
            "Usa probablemente una sola vez si la certeza es probable y omítelo si es confirmada."
        )
    if "monto_mensual" in source.markers and "{monto_mensual}" not in draft.titulo:
        raise TextError("titulo: incluye el marcador {monto_mensual}.")
    if len(re.split(r"[.!?]+\s+", draft.explicacion.strip())) > 2:
        raise TextError("explicacion: usa como máximo dos frases.")
    named_elements: set[str] = set()
    for field, template in fields.items():
        if template is None:
            continue
        literal = MARKER.sub(" ", template)
        for key, marker in source.markers.items():
            if marker.unidad == "nombre visible" and re.search(
                rf"(?<!\w){re.escape(marker.texto)}(?!\w)", literal, re.I
            ):
                raise TextError(f"{field}: usa {{{key}}} para el nombre visible.")
        plain = "".join(
            c for c in unicodedata.normalize("NFD", literal.lower()) if not unicodedata.combining(c)
        )
        if re.search(r"^\s*(se confirma|es probable)\b|\b(la mayor parte|casi la mitad)\b", plain):
            raise TextError(
                f"{field}: elimina la fórmula de certeza o usa el porcentaje del marcador."
            )
        if re.search(r"\b(sobrecost\w*|pag\w* de mas)\b", plain):
            amount = source.markers.get("monto_mensual")
            if not amount or "exceso" not in amount.significado.lower():
                raise TextError(f"{field}: este monto no representa un exceso.")
        if not template.strip() or any(c in literal for c in "{}"):
            raise TextError(f"{field}: texto vacío o marcador mal formado.")
        if re.search(r"[\w+−.,/-]\{|\}\w", template):
            raise TextError(f"{field}: separa el marcador de cualquier signo o palabra.")
        if EXTRA_PERIOD.search(template):
            raise TextError(f"{field}: el marcador ya incluye el periodo del monto.")

        # Solo el par ya nombrado admite la referencia «los dos».
        def pair_reference(match: re.Match[str], phrase: str = template) -> str:
            prior = named_elements | {
                source.markers[m[1]].texto
                for m in MARKER.finditer(phrase[: match.start()])
                if m[1] in source.markers and source.markers[m[1]].unidad == "nombre visible"
            }
            return "el par" if len(prior) == 2 else match[0]

        quantitative = re.sub(
            r"\blos dos\b(?=\s*(?:[.,;:!?]|$)|"
            r"\s+(?:equipos|tableros|elementos|funcionan|trabajan|están|son|se|al|a la vez)\b)",
            pair_reference,
            template,
            flags=re.I,
        )
        quantitative = MARKER.sub(" ", quantitative)
        quantitative = unicodedata.normalize("NFD", quantitative.casefold())
        quantitative = "".join(c for c in quantitative if not unicodedata.combining(c))
        if (
            any(c.isnumeric() for c in literal)
            or QUANTITY.search(quantitative)
            or CURRENCY.search(literal)
        ):
            raise TextError(f"{field}: usa un marcador para la cantidad, el monto o el horario.")
        try:
            text = insert_markers(template, source)
        except KeyError as error:
            raise TextError(f"{field}: marcador desconocido {error}.") from None
        if re.search(r"\b([^\W\d_]+)\s+\1\b", text, re.I):
            raise TextError(f"{field}: hay palabras consecutivas repetidas.")
        if field == "titulo" and re.match(r"^[A-Za-zÁÉÍÓÚÑáéíóúñ]+(?:ar|er|ir)\b", text, re.I):
            raise TextError("titulo: empieza con una afirmación para el gerente.")
        if FORBIDDEN.search(text) and (
            field in {"titulo", "que_hacer"} or re.search(r"\b(?:kvarh?|kwh?)\b", text, re.I)
        ):
            raise TextError(f"{field}: hay un término técnico prohibido.")
        if _has_unexplained_acronym(literal):
            raise TextError(f"{field}: hay una sigla sin explicar.")
        if re.search(r"[$€£¥]|\b(?:USD|EUR|PEN|dólares?|euros?)\b", text, re.I):
            raise TextError(f"{field}: expresa los montos en S/.")
        named_elements.update(
            source.markers[m[1]].texto
            for m in MARKER.finditer(template)
            if source.markers[m[1]].unidad == "nombre visible"
        )
        fields[field] = text
    fields["costo"] = action.costo if action else None
    return fields


def _by_key(rows: list[Row], keys: set[str]) -> tuple[dict[str, Row], dict[str, list[str]]]:
    counts = Counter(row.clave for row in rows)
    if counts.keys() - keys:
        raise TextError("La respuesta incluye hallazgos ajenos al lote.")
    issues = {
        k: ["La respuesta tiene hallazgos faltantes o repetidos."] for k in keys if counts[k] != 1
    }
    return {row.clave: row for row in rows if row.clave not in issues}, issues


def advise_site(
    findings: list[HallazgoData], client: LLMClient, names: VisibleNames | None = None
) -> Candidate:
    """Redacta y revisa la sede, con hasta dos devoluciones parciales."""
    sources = sources_for(findings, names)
    pending = list(sources)
    drafts: dict[str, Draft] = {}
    problems: dict[str, list[str]] = {}
    for _ in range(3):
        if not pending:
            break
        rows = [
            sources[k].message(k)
            | {
                "problemas": problems.get(k, []),
                "anterior": drafts[k].model_dump() if k in drafts else None,
            }
            for k in pending
        ]
        problems = {}
        try:
            reply = ask(client, "advisor.md", rows, Drafts)
            received, problems = _by_key(reply.hallazgos, set(pending))
            drafts.update(received)
        except TextError as error:
            problems = {k: [str(error)] for k in pending}
            continue
        to_review = []
        for key in received:
            try:
                final = render(drafts[key], sources[key])
            except TextError as error:
                problems[key] = [str(error)]
                continue
            to_review.append(
                sources[key].message(key)
                | {"texto": {k: v for k, v in final.items() if k != "costo"}}
            )
        if to_review:
            keys = {row["clave"] for row in to_review}
            try:
                reviews, missing = _by_key(review_texts(client, to_review), keys)
                problems.update(missing)
                problems.update({k: r.problemas for k, r in reviews.items() if r.problemas})
            except TextError as error:
                problems.update({k: [str(error)] for k in keys})
        pending = list(problems)
    return Candidate(
        aprobado=not problems,
        problemas=problems,
        huellas={k: s.digest for k, s in sources.items()},
        textos=list(drafts.values()),
    )


def read_candidate(
    path: Path, findings: list[HallazgoData], names: VisibleNames | None = None
) -> tuple[Candidate, list[dict[str, str | None]]]:
    """Revalida el archivo completo y devuelve textos en el orden actual de los detectores."""
    try:
        candidate = Candidate.model_validate_json(path.read_bytes())
    except (OSError, ValidationError) as error:
        raise TextError(f"No se pudo leer un candidato válido en {path.name}.") from error
    if not candidate.aprobado or candidate.problemas:
        raise TextError("El candidato de textos no fue aprobado.")
    sources = sources_for(findings, names)
    if candidate.huellas != {k: s.digest for k, s in sources.items()}:
        raise TextError("Los textos están incompletos o desactualizados: revisa las huellas.")
    drafts, issues = _by_key(candidate.textos, set(sources))
    if issues:
        raise TextError("El candidato tiene hallazgos faltantes o repetidos.")
    return candidate, [render(drafts[k], source) for k, source in sources.items()]
