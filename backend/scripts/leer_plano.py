"""Lector del plano (B8): arma plano.json de una sede y lo compara con la referencia.

Uso (desde backend/):
    python -m scripts.leer_plano --sede <sede> --solo-recortes
    python -m scripts.leer_plano --sede <sede> --proveedor gemini --modelo <modelo>
    python -m scripts.leer_plano --sede <sede> --desde-referencia
    python -m scripts.leer_plano --sede <sede> --solo-comparar --origen <origen>
    python -m scripts.leer_plano --sede <sede> --reemplazar --origen <origen>
    python -m scripts.leer_plano --sede <sede> --reemplazar-areas --origen <origen>

1. Sin modo: lee los PDF de --carpeta (por defecto DATA_DIR/crudo/plano) con la
   IA (D§2 paso 2) y muestra los tokens y el costo de cada llamada.
   --solo-recortes no llama a la IA: guarda las imágenes que se enviarían en
   DATA_DIR/crudo/lector_plano/<sede>/recortes/ y estima tokens y costo.
   --desde-referencia (respaldo, sin IA): toma la lectura manual
   (tests/fixtures/plano_referencia.json, o --referencia).
2. La lectura pasa por la validación, las reglas y la unión con los medidores de
   D§2.1 y queda como candidato en DATA_DIR/crudo/lector_plano/<sede>/<origen>/
   (plano.json, areas.json y, con la IA, llamadas.json). <origen> es
   "referencia" o el modelo. data/crudo/ no va al repositorio.
3. Compara el candidato, campo por campo y sin tolerancia, con la referencia, y
   muestra en qué cambiaría areas.json.

--reemplazar copia el plano.json del candidato a data/procesado/<sede>/;
--reemplazar-areas copia su areas.json (cambia nombres que ve el gerente).
Nunca muestra la clave de la IA.
"""

import argparse
import json
import logging
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from app.config import Settings, get_settings
from app.services.agents.llm import PRICES, LLMError, get_llm_client
from app.services.agents.plan_images import (
    CallEstimate,
    SheetImages,
    image_tokens,
    sizes_for_reading,
    text_tokens,
)
from app.services.agents.plan_reader import (
    MAX_OUTPUT_TOKENS,
    READER_PROMPT,
    SHEETS_PROMPT,
    TIMEOUT_S,
    Attempt,
    PlanReaderError,
    load_prompt,
    read_plan_sheets,
    reading_message,
    render_files,
    sheets_message,
)
from app.services.agents.plan_readout import ElementsReadout, SheetsReadout
from app.services.areas import AREAS_FILE, AreaName, load_areas
from app.services.ingestion.processed import METERS_FILE
from app.services.plan.linking import MeterRef
from app.services.plan.models import (
    PlanData,
    PlanElement,
    PlanElementRead,
    PlanReadout,
    PlanSheet,
)
from app.services.plan.processed import (
    PLAN_FILE,
    build_plan,
    load_plan,
    plan_areas,
    save_areas,
    save_plan,
)
from app.services.plan.rules import PlanReadoutError, identifiers, normalize
from app.services.site_folder import site_folder

logger = logging.getLogger("leer_plano")

BACKEND_DIR = Path(__file__).resolve().parents[1]
REFERENCE_FILE = BACKEND_DIR / "tests" / "fixtures" / "plano_referencia.json"
REFERENCE_ORIGIN = "referencia"
TILES_DIR = "recortes"
CALLS_FILE = "llamadas.json"
FAILED_FILE = "lectura_fallida.json"
ABSENT = "—"
PRESENT = "está"
# Textos que escribe la IA para el gerente o etiquetas de lámina: no bloquean.
EXPECTED_FIELDS = {"nombre", "area", "titulo", "codigo de lámina"}
# Identificadores: si solo cambian mayúsculas, tildes, espacios o signos, no bloquean.
ID_FIELDS = {"codigo", "padre", "otros_padres"}
# Salida supuesta para estimar el costo antes de leer (no incluye el razonamiento
# de Gemini, que se cobra como salida).
GUESS_OUTPUT_PER_SHEET = 150
GUESS_OUTPUT_DIAGRAM = 15_000


# --- Datos de entrada -------------------------------------------------------------------


@dataclass(frozen=True)
class SiteMeters:
    refs: list[MeterRef]
    generals: set[str]


def load_meters(processed_dir: Path) -> SiteMeters:
    """Medidores de la sede (medidores.json del consumo procesado)."""
    raw = json.loads((processed_dir / METERS_FILE).read_text(encoding="utf-8"))
    return SiteMeters(
        refs=[MeterRef(name=m["nombre"], duplicate_of=m["duplicado_de"]) for m in raw],
        generals={m["nombre"] for m in raw if m["es_general"] and not m["duplicado_de"]},
    )


def load_readout(path: Path) -> PlanReadout:
    return PlanReadout.model_validate_json(path.read_bytes())


# --- Comparación campo por campo --------------------------------------------------------


@dataclass(frozen=True)
class DiffRow:
    elemento: str
    campo: str
    candidato: Any
    referencia: Any
    expected: bool = False  # diferencia aceptada: no bloquea el criterio B8


def _row(
    elemento: str,
    campo: str,
    mine: Any,
    theirs: Any,
    same: Callable[[str, str], bool] | None = None,
) -> DiffRow:
    """Fila de diferencia, marcada como esperada según su campo. En los
    identificadores, `same` dice si dos códigos son el mismo elemento."""
    expected = campo in EXPECTED_FIELDS
    if campo in ID_FIELDS:
        expected = _normalized(mine) == _normalized(theirs)
        if not expected and same is not None:
            if isinstance(mine, list) and isinstance(theirs, list):
                expected = len(mine) == len(theirs) and all(
                    any(same(a, b) for b in theirs) for a in mine
                )
            elif isinstance(mine, str) and isinstance(theirs, str):
                expected = same(mine, theirs)
    return DiffRow(elemento, campo, mine, theirs, expected)


def _ids_by_code(plan: PlanData) -> dict[str, set[str]]:
    """Identificadores (código, nombre en el plano y alias) de cada elemento, por el
    código que calcula Python."""
    return {
        normalize(computed.codigo): {normalize(computed.codigo), *identifiers(read)}
        for read, computed in zip(plan.lectura.elementos, plan.elementos, strict=True)
    }


def _same_element(candidate: PlanData, reference: PlanData) -> Callable[[str, str], bool]:
    """Dos códigos son el mismo elemento si el código de uno es un identificador del
    otro, en los dos sentidos (por ejemplo, un código y un alias intercambiados)."""
    cand_ids, ref_ids = _ids_by_code(candidate), _ids_by_code(reference)

    def same(mine: str, theirs: str) -> bool:
        a, b = normalize(mine), normalize(theirs)
        return a in ref_ids.get(b, set()) and b in cand_ids.get(a, set())

    return same


def _normalized(value: Any) -> Any:
    if isinstance(value, list):
        return sorted(normalize(v) for v in value)
    return normalize(value) if isinstance(value, str) else value


def _figures(element: PlanElementRead) -> list[str]:
    """Cifras como texto ordenado (magnitud, valor, cantidad); `donde` no cuenta."""
    return sorted(
        f"{f.magnitud.value} {f.valor:g}" + (f" ×{f.cantidad}" if f.cantidad else "")
        for f in element.cifras
    )


def _sheet_files(plan: PlanData) -> dict[str, str]:
    """Archivo de cada lámina, por la forma en que la citan los elementos."""
    return {normalize(s.codigo or s.archivo): s.archivo for s in plan.lectura.laminas}


def _element_fields(
    read: PlanElementRead, computed: PlanElement, files: dict[str, str]
) -> dict[str, Any]:
    return {
        "codigo": computed.codigo,
        "nombre": computed.nombre,
        "area": computed.area,
        "tipo": computed.tipo.value,
        "padre": computed.padre,
        "otros_padres": sorted(computed.otros_padres),
        "cifras": _figures(read),
        "potencia_diseno_kw": computed.potencia_diseno_kw,
        "capacidad_kva": computed.capacidad_kva,
        "capacidad_kvar": computed.capacidad_kvar,
        "certeza": computed.certeza.value,
        # La lámina se compara por su archivo: el código puede escribirse distinto.
        "lamina": files.get(normalize(computed.lamina), computed.lamina),
        "medidor": computed.medidor,
    }


def _pair(candidate: PlanData, reference: PlanData) -> dict[int, int]:
    """Posición en la referencia de cada elemento del candidato (por identificador)."""
    ref_ids = [set(identifiers(e)) for e in reference.lectura.elementos]
    pairs: dict[int, int] = {}
    used: set[int] = set()
    for i, element in enumerate(candidate.lectura.elementos):
        mine = set(identifiers(element))
        found = [j for j, ids in enumerate(ref_ids) if ids & mine and j not in used]
        if len(found) == 1:
            pairs[i] = found[0]
            used.add(found[0])
    return pairs


def _compare_sheets(mine: PlanSheet, theirs: PlanSheet) -> list[DiffRow]:
    name = f"lámina {theirs.archivo}"
    rows: list[DiffRow] = []
    if mine.codigo != theirs.codigo:
        rows.append(_row(name, "codigo de lámina", mine.codigo, theirs.codigo))
    if mine.titulo != theirs.titulo:
        rows.append(_row(name, "titulo", mine.titulo, theirs.titulo))
    if mine.es_unifilar_general != theirs.es_unifilar_general:
        rows.append(
            _row(name, "es_unifilar_general", mine.es_unifilar_general, theirs.es_unifilar_general)
        )
    if mine.otra_obra != theirs.otra_obra:
        # Solo importa en las láminas que se leen (unifilar general): las demás no
        # se leen en detalle ni se usan sus datos.
        general = mine.es_unifilar_general or theirs.es_unifilar_general
        rows.append(DiffRow(name, "otra_obra", mine.otra_obra, theirs.otra_obra, not general))
    return rows


def compare_plans(candidate: PlanData, reference: PlanData) -> list[DiffRow]:
    """Filas donde el candidato difiere (==, sin tolerancia) de la referencia."""
    rows: list[DiffRow] = []
    ref_sheets = {s.archivo: s for s in reference.lectura.laminas}
    cand_sheets = {s.archivo: s for s in candidate.lectura.laminas}
    for name in sorted(set(ref_sheets) | set(cand_sheets)):
        mine, theirs = cand_sheets.get(name), ref_sheets.get(name)
        if mine is None or theirs is None:
            rows.append(
                DiffRow(
                    f"lámina {name}",
                    "lámina",
                    PRESENT if mine else ABSENT,
                    PRESENT if theirs else ABSENT,
                )
            )
            continue
        rows.extend(_compare_sheets(mine, theirs))

    pairs = _pair(candidate, reference)
    cand_files, ref_files = _sheet_files(candidate), _sheet_files(reference)
    same = _same_element(candidate, reference)
    for i, (read, computed) in enumerate(
        zip(candidate.lectura.elementos, candidate.elementos, strict=True)
    ):
        if i not in pairs:
            rows.append(DiffRow(computed.codigo, "elemento", PRESENT, ABSENT))
            continue
        j = pairs[i]
        theirs = _element_fields(reference.lectura.elementos[j], reference.elementos[j], ref_files)
        mine = _element_fields(read, computed, cand_files)
        for field, value in mine.items():
            if value != theirs[field]:
                rows.append(_row(reference.elementos[j].codigo, field, value, theirs[field], same))
    paired = set(pairs.values())
    rows.extend(
        DiffRow(e.codigo, "elemento", ABSENT, PRESENT)
        for j, e in enumerate(reference.elementos)
        if j not in paired
    )
    if candidate.medidores_sin_unir != reference.medidores_sin_unir:
        rows.append(
            DiffRow(
                "medidores", "sin unir", candidate.medidores_sin_unir, reference.medidores_sin_unir
            )
        )
    return rows


def compare_areas(candidate: list[AreaName], current: dict[str, AreaName]) -> list[DiffRow]:
    """En qué cambiaría areas.json (por medidor)."""
    mine = {a.medidor: a for a in candidate if a.medidor}
    rows: list[DiffRow] = []
    for meter in sorted(set(mine) | set(current)):
        a, b = mine.get(meter), current.get(meter)
        for field in ("tablero", "area"):
            va = getattr(a, field) if a else ABSENT
            vb = getattr(b, field) if b else ABSENT
            if va != vb:
                rows.append(DiffRow(meter, field, va, vb))
    return rows


# --- Informe ---------------------------------------------------------------------------


def _fmt(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, list):
        return ", ".join(str(v) for v in value) or "(ninguno)"
    return str(value)


def _log_rows(rows: list[DiffRow], names: tuple[str, str]) -> None:
    logger.info("| Elemento | Campo | %s | %s |", *names)
    logger.info("| --- | --- | --- | --- |")
    for row in rows:
        logger.info(
            "| %s | %s | %s | %s |",
            row.elemento,
            row.campo,
            _fmt(row.candidato),
            _fmt(row.referencia),
        )


def log_plan(plan: PlanData) -> None:
    """Resumen del candidato: elementos con sus valores y lo que no se unió."""
    logger.info("")
    logger.info("| Código | Tipo | Padre | kW | kVA | kVAR | Certeza | Medidor |")
    logger.info("| --- | --- | --- | ---: | ---: | ---: | --- | --- |")
    for e in plan.elementos:
        logger.info(
            "| %s | %s | %s | %s | %s | %s | %s | %s |",
            e.codigo,
            e.tipo.value,
            _fmt(e.padre),
            _fmt(e.potencia_diseno_kw),
            _fmt(e.capacidad_kva),
            _fmt(e.capacidad_kvar),
            e.certeza.value,
            _fmt(e.medidor),
        )
    logger.info("")
    logger.info("Medidores sin unir: %s", _fmt(plan.medidores_sin_unir))
    unlinked = [e.codigo for e in plan.elementos if e.medidor is None]
    logger.info("Elementos sin medidor: %d", len(unlinked))


def report(
    candidate: PlanData, reference: PlanData, areas: list[AreaName], current_areas_dir: Path
) -> bool:
    """Comparación con la referencia y con areas.json. True si no hay diferencias
    que bloquean (criterio B8)."""
    rows = compare_plans(candidate, reference)
    blocking = [r for r in rows if not r.expected]
    expected = [r for r in rows if r.expected]
    logger.info("")
    logger.info("Comparación con la referencia (criterio B8):")
    logger.info("")
    logger.info("Diferencias que bloquean: %d", len(blocking))
    if blocking:
        _log_rows(blocking, ("Candidato", "Referencia"))
    logger.info("")
    logger.info(
        "Diferencias esperadas (textos para el gerente, etiquetas de lámina, códigos que "
        "solo cambian en mayúsculas o signos, otra_obra de láminas que no se leen): %d",
        len(expected),
    )
    if expected:
        _log_rows(expected, ("Candidato", "Referencia"))

    area_rows = compare_areas(areas, load_areas(current_areas_dir))
    logger.info("")
    logger.info(
        "Cambios en %s si se reemplaza (informativo): %d",
        current_areas_dir / AREAS_FILE,
        len(area_rows),
    )
    if area_rows:
        _log_rows(area_rows, ("Candidato", "Actual"))

    ok = not blocking
    logger.info("")
    logger.info(
        "Criterio B8: %s (diferencias que bloquean: %d)",
        "CUMPLE" if ok else "NO CUMPLE",
        len(blocking),
    )
    return ok


# --- Lectura con IA ---------------------------------------------------------------------


def _cost(value: float | None) -> str:
    return "desconocido" if value is None else f"{value:.6f}"


def log_calls(attempts: list[Attempt]) -> None:
    """Una fila por intento: tokens, costo y qué no cuadró."""
    logger.info("")
    logger.info(
        "| Paso | Intento | Tokens entrada | Salida | Razonamiento | ms | Costo USD | No cuadró |"
    )
    logger.info("| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |")
    total = 0.0
    unknown = False
    for a in attempts:
        unknown = unknown or a.usage.cost_usd is None
        total += a.usage.cost_usd or 0.0
        logger.info(
            "| %s | %d | %d | %d | %d | %.0f | %s | %s |",
            a.step,
            a.number,
            a.usage.input_tokens,
            a.usage.output_tokens,
            a.usage.thinking_tokens,
            a.latency_ms,
            _cost(a.usage.cost_usd),
            "; ".join(a.problems) or "ok",
        )
    suffix = " (hay modelos sin precio conocido)" if unknown else ""
    logger.info("Costo total estimado: USD %.6f%s", total, suffix)


def log_sheets(sheets: list[PlanSheet]) -> None:
    """Clasificación del paso 1."""
    logger.info("")
    logger.info("| Archivo | Código | Título | Unifilar general | Otra obra | Nota |")
    logger.info("| --- | --- | --- | --- | --- | --- |")
    for s in sheets:
        logger.info(
            "| %s | %s | %s | %s | %s | %s |",
            s.archivo,
            _fmt(s.codigo),
            _fmt(s.titulo),
            "sí" if s.es_unifilar_general else "no",
            "sí" if s.otra_obra else "no",
            _fmt(s.nota),
        )


def _write_json(path: Path, data: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    return path


def save_calls(
    target: Path,
    provider: str,
    model: str,
    attempts: list[Attempt],
    read_sheets: list[str],
    error: str | None,
) -> Path:
    return _write_json(
        target / CALLS_FILE,
        {
            "proveedor": provider,
            "modelo": model,
            "laminas_leidas": read_sheets,
            "error": error,
            "intentos": [
                {
                    "paso": a.step,
                    "intento": a.number,
                    "tokens_entrada": a.usage.input_tokens,
                    "tokens_salida": a.usage.output_tokens,
                    "tokens_razonamiento": a.usage.thinking_tokens,
                    "costo_usd": a.usage.cost_usd,
                    "ms": round(a.latency_ms),
                    "no_cuadro": a.problems,
                }
                for a in attempts
            ],
        },
    )


def read_with_ai(
    args: argparse.Namespace,
    settings: Settings,
    meters: SiteMeters,
    base_dir: Path,
) -> tuple[PlanData, Path] | None:
    """Lee el plano con la IA y guarda el candidato. None si falla."""
    folder = args.carpeta or settings.data_dir / "crudo" / "plano"
    paths = sorted(folder.glob("*.pdf"))
    if not paths:
        logger.error("No hay PDF en %s", folder)
        return None
    try:
        client = get_llm_client(
            settings,
            provider=args.proveedor,
            model=args.modelo,
            timeout_s=TIMEOUT_S,
            max_output_tokens=MAX_OUTPUT_TOKENS,
        )
        logger.info(
            "Proveedor: %s · modelo: %s · %d archivos", client.provider, client.model, len(paths)
        )
        sheets = render_files([(p.name, p.read_bytes()) for p in paths])
    except (LLMError, PlanReaderError) as error:
        logger.error("Error: %s", error.message)
        return None
    target = base_dir / client.model
    try:
        reading = read_plan_sheets(sheets, client)
    except (LLMError, PlanReaderError) as error:
        attempts = error.attempts if isinstance(error, PlanReaderError) else []
        save_calls(target, client.provider, client.model, attempts, [], error.message)
        if isinstance(error, PlanReaderError) and (error.sheets or error.last_output):
            # Lo que sí se leyó, para revisarlo: las láminas del paso 1 y la última
            # respuesta (que no cuadró) del paso donde falló.
            _write_json(
                target / FAILED_FILE,
                {
                    "laminas": [s.model_dump(mode="json") for s in error.sheets or []],
                    "ultima_respuesta": error.last_output.model_dump(mode="json")
                    if error.last_output
                    else None,
                },
            )
            log_sheets(error.sheets or [])
            logger.info("Lo leído (no cuadró) quedó en %s", target / FAILED_FILE)
        log_calls(attempts)
        logger.error("Error: %s", error.message)
        return None
    save_calls(target, reading.provider, reading.model, reading.attempts, reading.read_sheets, None)
    log_sheets(reading.readout.laminas)
    log_calls(reading.attempts)
    try:
        candidate = build_plan(reading.readout, meters.refs)
    except PlanReadoutError as error:  # no debería pasar: el lector ya validó
        logger.error("La lectura no es coherente: %s", error)
        return None
    return candidate, target


# --- Recortes y estimación (sin IA) ----------------------------------------------------


def _schema_tokens(model: type[BaseModel]) -> int:
    return text_tokens(json.dumps(model.model_json_schema(), ensure_ascii=False))


def estimate_calls(
    sheets: list[SheetImages], general: SheetImages, provider: str
) -> tuple[CallEstimate, CallEstimate]:
    """Paso 1 (todas las láminas) y paso 2 (la lámina `general`), sin reintento."""
    first_images = image_tokens(provider, [s.overview_size for s in sheets])
    first_text = text_tokens(load_prompt(SHEETS_PROMPT) + sheets_message(sheets))
    first = CallEstimate(
        images=len(sheets),
        input_tokens=first_images + first_text + _schema_tokens(SheetsReadout),
        output_tokens=GUESS_OUTPUT_PER_SHEET * len(sheets),
    )
    sizes = sizes_for_reading([general])
    info = PlanSheet(
        archivo=general.archivo,
        codigo=None,
        titulo=None,
        es_unifilar_general=True,
        otra_obra=False,
    )
    second_text = text_tokens(load_prompt(READER_PROMPT) + reading_message([general], [info]))
    second = CallEstimate(
        images=len(sizes),
        input_tokens=image_tokens(provider, sizes) + second_text + _schema_tokens(ElementsReadout),
        output_tokens=GUESS_OUTPUT_DIAGRAM,
    )
    return first, second


def _provider_of(model: str) -> str:
    return "claude" if model.startswith("claude") else "gemini"


def save_tiles(sheets: list[SheetImages], target: Path) -> None:
    for sheet in sheets:
        folder = target / Path(sheet.archivo).stem
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "vista_general.png").write_bytes(sheet.overview)
        for tile in sheet.tiles:
            (folder / f"{tile.name}.png").write_bytes(tile.png)
        (folder / "texto_pdf.txt").write_text(
            "\n".join(f"{t.name}: {' | '.join(t.texts)}" for t in sheet.tiles if t.texts) + "\n",
            encoding="utf-8",
        )


def only_tiles(args: argparse.Namespace, settings: Settings, base_dir: Path) -> int:
    """--solo-recortes: guarda las imágenes y estima tokens y costo, sin IA."""
    folder = args.carpeta or settings.data_dir / "crudo" / "plano"
    paths = sorted(folder.glob("*.pdf"))
    if not paths:
        logger.error("No hay PDF en %s", folder)
        return 1
    try:
        sheets = render_files([(p.name, p.read_bytes()) for p in paths])
    except PlanReaderError as error:
        logger.error("Error: %s", error.message)
        return 1
    target = base_dir / TILES_DIR
    save_tiles(sheets, target)
    logger.info("Imágenes guardadas en %s (no van al repositorio)", target)
    logger.info("")
    logger.info(
        "| Lámina | Tamaño (px) | Recortes enviados | En blanco | Texto del PDF (letras) "
        "| Imágenes (MB) | Paso 2 tokens Claude | Paso 2 tokens Gemini |"
    )
    logger.info("| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |")
    for sheet in sheets:
        megabytes = (len(sheet.overview) + sum(len(t.png) for t in sheet.tiles)) / 1e6
        claude_second = estimate_calls(sheets, sheet, "claude")[1]
        gemini_second = estimate_calls(sheets, sheet, "gemini")[1]
        logger.info(
            "| %s | %d × %d | %d | %d | %d | %.2f | %d | %d |",
            sheet.archivo,
            sheet.width,
            sheet.height,
            len(sheet.tiles),
            sheet.blank_tiles,
            len(sheet.text),
            megabytes,
            claude_second.input_tokens,
            gemini_second.input_tokens,
        )
    logger.info("")
    logger.info(
        "Costo estimado por modelo si el paso 2 lee esa lámina (USD; salida supuesta: "
        "%d tokens por lámina en el paso 1 y %d en el paso 2; no incluye el razonamiento "
        "de Gemini). Sin reintento / con reintento del paso 2:",
        GUESS_OUTPUT_PER_SHEET,
        GUESS_OUTPUT_DIAGRAM,
    )
    models = list(PRICES)
    logger.info("| Lámina | %s |", " | ".join(models))
    logger.info("| --- |%s", " ---: |" * len(models))
    for sheet in sheets:
        cells = []
        for model in models:
            first, second = estimate_calls(sheets, sheet, _provider_of(model))
            base = (first.cost(model) or 0) + (second.cost(model) or 0)
            # Reintento: se reenvía todo, más la respuesta anterior como entrada.
            retry = CallEstimate(
                second.images,
                second.input_tokens + second.output_tokens,
                second.output_tokens,
            )
            cells.append(f"{base:.2f} / {base + (retry.cost(model) or 0):.2f}")
        logger.info("| %s | %s |", sheet.archivo, " | ".join(cells))
    return 0


# --- Programa --------------------------------------------------------------------------


def _copy(source: Path, target: Path) -> Path:
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(source.read_bytes())
    return target


def main(argv: list[str] | None = None, settings: Settings | None = None) -> int:
    parser = argparse.ArgumentParser(description="Lee, arma y compara el plano de una sede.")
    parser.add_argument("--sede", required=True, help="carpeta en data/procesado/")
    parser.add_argument("--carpeta", type=Path, help="PDF del plano (por defecto crudo/plano)")
    parser.add_argument(
        "--proveedor", choices=["gemini", "claude"], help="por defecto, LLM_PROVIDER"
    )
    parser.add_argument("--modelo", help="por defecto, LLM_MODEL o el del proveedor")
    parser.add_argument(
        "--referencia", type=Path, default=REFERENCE_FILE, help="lectura manual (PlanReadout)"
    )
    parser.add_argument(
        "--origen", default=REFERENCE_ORIGIN, help="candidato a usar: 'referencia' o el modelo"
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--solo-recortes", action="store_true", help="imágenes y costo, sin IA")
    mode.add_argument("--desde-referencia", action="store_true", help="respaldo, sin IA")
    mode.add_argument("--solo-comparar", action="store_true", help="sin IA")
    mode.add_argument("--reemplazar", action="store_true", help="copia plano.json, sin IA")
    mode.add_argument("--reemplazar-areas", action="store_true", help="copia areas.json, sin IA")
    args = parser.parse_args(argv)

    settings = settings or get_settings()
    try:
        processed_dir = site_folder(settings.data_dir, args.sede)
    except ValueError as error:
        logger.error("Error: %s", error)
        return 1
    base_dir = settings.data_dir / "crudo" / "lector_plano" / args.sede
    if args.solo_recortes:
        return only_tiles(args, settings, base_dir)

    origin = REFERENCE_ORIGIN if args.desde_referencia else args.origen
    candidate_dir = base_dir / origin

    if args.reemplazar or args.reemplazar_areas:
        name = PLAN_FILE if args.reemplazar else AREAS_FILE
        source = candidate_dir / name
        if not source.exists():
            logger.error("No hay candidato en %s; corre primero la lectura.", source)
            return 1
        path = _copy(source, processed_dir / name)
        logger.info("Reemplazado %s", path)
        return 0

    try:
        meters = load_meters(processed_dir)
        reference = build_plan(load_readout(args.referencia), meters.refs)
    except FileNotFoundError as error:
        logger.error("Falta un archivo: %s", error.filename)
        return 1
    except PlanReadoutError as error:
        logger.error("La referencia no es coherente: %s", error)
        return 1

    if args.desde_referencia:
        candidate = reference
    elif args.solo_comparar:
        loaded = load_plan(candidate_dir)
        if loaded is None:
            logger.error("No hay candidato en %s; corre primero la lectura.", candidate_dir)
            return 1
        candidate = loaded
    else:
        result = read_with_ai(args, settings, meters, base_dir)
        if result is None:
            return 1
        candidate, candidate_dir = result

    if not args.solo_comparar:
        save_plan(candidate, candidate_dir)
        save_areas(plan_areas(candidate, meters.generals), candidate_dir)
        logger.info("Candidato guardado en %s", candidate_dir)
    log_plan(candidate)
    report(candidate, reference, plan_areas(candidate, meters.generals), processed_dir)
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    # Las bibliotecas HTTP no muestran nada (ni direcciones ni cabeceras).
    for name in ("httpx", "httpx2", "httpcore", "httpcore2", "google_genai", "anthropic"):
        logging.getLogger(name).setLevel(logging.WARNING)
    sys.exit(main())
