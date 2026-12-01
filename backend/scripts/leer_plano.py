"""Lector del plano (B8): arma plano.json de una sede y lo compara con la referencia.

Uso (desde backend/):
    python -m scripts.leer_plano --sede <sede> --desde-referencia
    python -m scripts.leer_plano --sede <sede> --solo-comparar --origen <origen>
    python -m scripts.leer_plano --sede <sede> --reemplazar --origen <origen>
    python -m scripts.leer_plano --sede <sede> --reemplazar-areas --origen <origen>

1. --desde-referencia (respaldo, sin IA): toma la lectura manual
   (tests/fixtures/plano_referencia.json, o --referencia) y la pasa por la misma
   validación, reglas y unión con los medidores que la lectura con IA (D§2.1).
2. Guarda un candidato en DATA_DIR/crudo/lector_plano/<sede>/<origen>/
   (plano.json y areas.json). data/crudo/ no va al repositorio.
3. Compara el candidato, campo por campo y sin tolerancia, con la referencia, y
   muestra en qué cambiaría areas.json.

--reemplazar copia el plano.json del candidato a data/procesado/<sede>/;
--reemplazar-areas copia su areas.json (cambia nombres que ve el gerente).
"""

import argparse
import json
import logging
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.config import Settings, get_settings
from app.services.areas import AREAS_FILE, AreaName, load_areas
from app.services.ingestion.processed import METERS_FILE
from app.services.plan.linking import MeterRef
from app.services.plan.models import PlanData, PlanElement, PlanElementRead, PlanReadout
from app.services.plan.processed import (
    PLAN_FILE,
    build_plan,
    load_plan,
    plan_areas,
    save_areas,
    save_plan,
)
from app.services.plan.rules import PlanReadoutError, identifiers
from app.services.site_folder import site_folder

logger = logging.getLogger("leer_plano")

BACKEND_DIR = Path(__file__).resolve().parents[1]
REFERENCE_FILE = BACKEND_DIR / "tests" / "fixtures" / "plano_referencia.json"
REFERENCE_ORIGIN = "referencia"
ABSENT = "—"
PRESENT = "está"
# Textos que escribe la IA para el gerente: una diferencia no bloquea.
EXPECTED_FIELDS = {"nombre", "area", "titulo"}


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

    @property
    def expected(self) -> bool:
        """Diferencia aceptada: textos para el gerente que escribe la IA."""
        return self.campo in EXPECTED_FIELDS


def _figures(element: PlanElementRead) -> list[str]:
    """Cifras como texto ordenado (magnitud, valor, cantidad); `donde` no cuenta."""
    return sorted(
        f"{f.magnitud.value} {f.valor:g}" + (f" ×{f.cantidad}" if f.cantidad else "")
        for f in element.cifras
    )


def _element_fields(read: PlanElementRead, computed: PlanElement) -> dict[str, Any]:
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
        "lamina": computed.lamina,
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
        for field in ("codigo", "titulo", "es_unifilar_general", "otra_obra"):
            a, b = getattr(mine, field), getattr(theirs, field)
            if a != b:
                rows.append(DiffRow(f"lámina {name}", field, a, b))

    pairs = _pair(candidate, reference)
    for i, (read, computed) in enumerate(
        zip(candidate.lectura.elementos, candidate.elementos, strict=True)
    ):
        if i not in pairs:
            rows.append(DiffRow(computed.codigo, "elemento", PRESENT, ABSENT))
            continue
        j = pairs[i]
        theirs = _element_fields(reference.lectura.elementos[j], reference.elementos[j])
        mine = _element_fields(read, computed)
        for field, value in mine.items():
            if value != theirs[field]:
                rows.append(DiffRow(reference.elementos[j].codigo, field, value, theirs[field]))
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
    logger.info("Diferencias esperadas (nombre, área y título para el gerente): %d", len(expected))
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


# --- Programa --------------------------------------------------------------------------


def _copy(source: Path, target: Path) -> Path:
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(source.read_bytes())
    return target


def main(argv: list[str] | None = None, settings: Settings | None = None) -> int:
    parser = argparse.ArgumentParser(description="Arma y compara el plano de una sede.")
    parser.add_argument("--sede", required=True, help="carpeta en data/procesado/")
    parser.add_argument(
        "--referencia", type=Path, default=REFERENCE_FILE, help="lectura manual (PlanReadout)"
    )
    parser.add_argument(
        "--origen", default=REFERENCE_ORIGIN, help="candidato a usar: 'referencia' o el modelo"
    )
    mode = parser.add_mutually_exclusive_group(required=True)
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
    origin = REFERENCE_ORIGIN if args.desde_referencia else args.origen
    candidate_dir = settings.data_dir / "crudo" / "lector_plano" / args.sede / origin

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
        save_plan(candidate, candidate_dir)
        save_areas(plan_areas(candidate, meters.generals), candidate_dir)
        logger.info("Candidato guardado en %s", candidate_dir)
    else:
        loaded = load_plan(candidate_dir)
        if loaded is None:
            logger.error("No hay candidato en %s; corre primero la lectura.", candidate_dir)
            return 1
        candidate = loaded

    log_plan(candidate)
    report(candidate, reference, plan_areas(candidate, meters.generals), processed_dir)
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    sys.exit(main())
