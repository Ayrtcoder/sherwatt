"""Prueba real del lector de recibos (B7): lee los PDF de una sede con la IA.

Uso (desde backend/):
    python -m scripts.leer_recibos --sede <sede> --proveedor gemini --modelo <modelo>
    python -m scripts.leer_recibos --sede <sede> --solo-comparar   # sin IA
    python -m scripts.leer_recibos --sede <sede> --reemplazar      # sin IA

1. Lee cada PDF de --carpeta (por defecto DATA_DIR/crudo/recibos) y muestra los
   tokens y el costo de cada llamada.
2. Guarda un candidato en DATA_DIR/crudo/lector_recibos/<sede>/ (recibos.json y
   llamadas.json). data/crudo/ no va al repositorio.
3. Compara el candidato, campo por campo y sin tolerancia, con
   tests/fixtures/recibos_referencia.json y con data/procesado/<sede>/recibos.json.

Con --reemplazar, copia el candidato a data/procesado/<sede>/recibos.json.
Nunca muestra la clave de la IA.
"""

import argparse
import json
import logging
import re
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.config import Settings, get_settings
from app.services.agents.bill_reader import (
    Attempt,
    BillReaderError,
    BillReading,
    check_unique_months,
    drop_zero_charges,
    read_bill,
)
from app.services.agents.llm import LLMError, get_llm_client
from app.services.billing.calculations import (
    check_bill_reading,
    total_in_soles,
    validate_bill,
)
from app.services.billing.models import BillData, ChargeData
from app.services.billing.processed import BILLS_FILE, load_bills, save_bills

logger = logging.getLogger("leer_recibos")

CALLS_FILE = "llamadas.json"
CHARGE_FIELDS = (
    "concepto",
    "categoria",
    "lleva_igv",
    "cantidad",
    "unidad",
    "precio_unitario",
    "monto",
)
ABSENT = "—"  # el dato no existe en ese lado (mes o cargo que falta)
PRESENT = "está"


# --- Comparación campo por campo --------------------------------------------------------


def _plain(text: str) -> str:
    """Texto sin mayúsculas, tildes ni signos, para emparejar cargos."""
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    return " ".join(re.findall(r"[a-z0-9]+", ascii_text.lower()))


def _base_key(charge: ChargeData) -> str:
    return f"cargo [{charge.moneda.value}] {_plain(charge.concepto)}"


def _unique(base: str, taken: set[str]) -> str:
    key, number = base, 1
    while key in taken:
        number += 1
        key = f"{base} #{number}"
    taken.add(key)
    return key


def charge_keys(bill: BillData) -> list[str]:
    """Clave de cada cargo según su moneda y concepto (sin mayúsculas ni tildes)."""
    taken: set[str] = set()
    return [_unique(_base_key(c), taken) for c in bill.cargos]


def aligned_keys(bill: BillData, reference: BillData) -> list[str]:
    """Claves de los cargos de `bill` alineadas con los de `reference`.

    Primero se empareja por moneda y concepto; los que quedan, por moneda y
    monto. Así, un cargo con otro nombre pero el mismo monto se compara campo
    por campo (categoría, lleva_igv…) en lugar de salir como "falta" y "sobra".
    """
    ref_keys = charge_keys(reference)
    used: set[int] = set()
    keys: list[str | None] = [None] * len(bill.cargos)
    for i, charge in enumerate(bill.cargos):
        for j, ref in enumerate(reference.cargos):
            if j not in used and _base_key(ref) == _base_key(charge):
                keys[i] = ref_keys[j]
                used.add(j)
                break
    for i, charge in enumerate(bill.cargos):
        if keys[i] is not None:
            continue
        for j, ref in enumerate(reference.cargos):
            if j not in used and ref.moneda == charge.moneda and ref.monto == charge.monto:
                keys[i] = ref_keys[j]
                used.add(j)
                break
    taken = set(ref_keys)
    return [
        k if k is not None else _unique(_base_key(c), taken)
        for k, c in zip(keys, bill.cargos, strict=True)
    ]


def _value(value: Any) -> Any:
    if hasattr(value, "value"):  # enums
        return value.value
    if hasattr(value, "isoformat"):  # fechas
        return value.isoformat(timespec="minutes")
    return value


def flatten_bill(bill: BillData, keys: list[str] | None = None) -> dict[str, Any]:
    """Todos los campos del recibo en un diccionario plano.

    Cada cargo aparece como "cargo [moneda] concepto" (presencia) y
    "cargo [moneda] concepto · campo" para cada uno de sus campos. `keys` da la
    clave de cada cargo (por defecto, `charge_keys`).
    """
    flat: dict[str, Any] = {
        name: _value(getattr(bill, name)) for name in BillData.model_fields if name != "cargos"
    }
    for key, charge in zip(keys or charge_keys(bill), bill.cargos, strict=True):
        flat[key] = PRESENT
        for name in CHARGE_FIELDS:
            flat[f"{key} · {name}"] = _value(getattr(charge, name))
    return flat


@dataclass(frozen=True)
class DiffRow:
    mes: str
    campo: str
    lector: Any
    otros: tuple[Any, ...]  # un valor por cada fuente comparada

    @property
    def expected(self) -> bool:
        """Diferencia aceptada (no bloquea B7): el texto del concepto (el contrato
        pide el texto original), cantidad, unidad o precio unitario impresos donde
        las fuentes tienen null, y el proveedor."""
        if self.campo == "proveedor" or self.campo.endswith(" · concepto"):
            return True
        if self.campo.endswith((" · cantidad", " · unidad", " · precio_unitario")):
            return all(v is None for v in self.otros)
        return False


def compare_bills(
    candidate: list[BillData],
    sources: list[dict[str, BillData]],
) -> list[DiffRow]:
    """Filas donde el candidato difiere (==, sin tolerancia) de alguna fuente.

    `sources`: por cada fuente, {mes: recibo}. Los cargos del candidato se
    alinean con los de la primera fuente (`aligned_keys`). Si un cargo falta en
    algún lado, solo se muestra su fila de presencia (no cada campo).
    """
    by_month = {bill.mes: bill for bill in candidate}
    months = sorted(set(by_month).union(*(set(s) for s in sources)))
    rows: list[DiffRow] = []
    for month in months:
        bill = by_month.get(month)
        first = sources[0].get(month) if sources else None
        mine = None
        if bill is not None:
            keys = aligned_keys(bill, first) if first is not None else None
            mine = flatten_bill(bill, keys)
        others = [flatten_bill(s[month]) if month in s else None for s in sources]
        sides = [mine, *others]
        if any(side is None for side in sides):
            values = [PRESENT if side else ABSENT for side in sides]
            rows.append(DiffRow(month, "recibo", values[0], tuple(values[1:])))
            continue
        present = [side for side in sides if side is not None]
        keys: list[str] = []
        for side in present:
            keys.extend(k for k in side if k not in keys)
        # Cargos que faltan en algún lado: solo su fila de presencia.
        partial = {
            k
            for k in keys
            if k.startswith("cargo [") and " · " not in k and any(k not in s for s in present)
        }
        for key in keys:
            if " · " in key and key.split(" · ")[0] in partial:
                continue
            values = [side.get(key, ABSENT) for side in present]
            if any(v != values[0] for v in values[1:]):
                rows.append(DiffRow(month, key, values[0], tuple(values[1:])))
    return rows


def without_zero_charges(
    name: str, bills: list[BillData], dropped: list[str]
) -> dict[str, BillData]:
    """{mes: recibo} con la misma regla que el lector (`drop_zero_charges`); anota
    en `dropped` los cargos en 0 quitados, para el informe."""
    result: dict[str, BillData] = {}
    for bill in bills:
        dropped.extend(f"{name} {bill.mes}: {c.concepto}" for c in bill.cargos if c.monto == 0)
        result[bill.mes] = drop_zero_charges(bill)
    return result


def reference_source(dropped: list[str]) -> dict[str, BillData]:
    """La referencia verificada a mano (tests/fixtures/recibos_referencia.json):
    la única fuente del criterio de B7."""
    from tests.billing.reference import raw_reference, to_bill

    bills = [to_bill(raw) for raw in raw_reference()["recibos"]]
    return without_zero_charges("Referencia", bills, dropped)


def soles_rows(candidate: list[BillData], exchange_rate: float) -> list[DiffRow]:
    """Total en soles (D§5) = total_usd × TIPO_CAMBIO + total_pen, a 2 decimales,
    frente a la referencia (que lo trae redondeado al céntimo)."""
    from tests.billing.reference import raw_reference

    reference = {r["mes"]: r["total_soles_con_tc_referencia"] for r in raw_reference()["recibos"]}
    rows: list[DiffRow] = []
    for bill in candidate:
        mine = round(total_in_soles(bill, exchange_rate), 2)
        theirs = reference.get(bill.mes, ABSENT)
        if theirs != mine:
            rows.append(DiffRow(bill.mes, "total_soles (2 decimales)", mine, (theirs,)))
    return rows


# --- Informe ---------------------------------------------------------------------------


def _fmt(value: Any) -> str:
    return "null" if value is None else str(value)


@dataclass(frozen=True)
class FileResult:
    """Resultado de un PDF: su lectura, o el error si no se pudo leer."""

    source: str
    reading: BillReading | None
    error: str | None
    attempts: list[Attempt]


def read_files(paths: list[Path], client: Any) -> list[FileResult]:
    """Lee cada PDF por separado: un recibo que falla no detiene a los demás."""
    results: list[FileResult] = []
    for path in paths:
        try:
            reading = read_bill(path.read_bytes(), client, source=path.name)
        except BillReaderError as error:
            logger.error("Error: %s", error.message)
            results.append(FileResult(path.name, None, error.message, error.attempts))
            continue
        results.append(FileResult(path.name, reading, None, reading.attempts))
    check_unique_months([r.reading for r in results if r.reading is not None])
    return results


def _cost(value: float | None) -> str:
    return "desconocido" if value is None else f"{value:.6f}"


def log_calls(results: list[FileResult]) -> None:
    """Una fila por intento: tokens, costo y qué no cuadró."""
    logger.info("")
    logger.info(
        "| Archivo | Mes | Intento | Tokens entrada | Salida | Razonamiento | ms | Costo USD "
        "| No cuadró |"
    )
    logger.info("| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |")
    total = 0.0
    unknown = False
    for result in results:
        month = result.reading.bill.mes if result.reading else ABSENT
        for attempt in result.attempts:
            cost = attempt.usage.cost_usd
            unknown = unknown or cost is None
            total += cost or 0.0
            logger.info(
                "| %s | %s | %d | %d | %d | %d | %.0f | %s | %s |",
                result.source,
                month,
                attempt.number,
                attempt.usage.input_tokens,
                attempt.usage.output_tokens,
                attempt.usage.thinking_tokens,
                attempt.latency_ms,
                _cost(cost),
                "; ".join(attempt.problems) or "ok",
            )
    suffix = " (hay modelos sin precio conocido)" if unknown else ""
    logger.info("Costo total estimado: USD %.6f%s", total, suffix)
    failed = [r for r in results if r.error]
    if failed:
        logger.info("")
        logger.info("Recibos que no se pudieron leer (no se guardan): %d", len(failed))
        for result in failed:
            logger.info("- %s: %s", result.source, result.error)


def log_checks(bills: list[BillData], readings: dict[str, BillReading] | None = None) -> bool:
    """Validación R4 (±1), revisión de los totales (±0,01), intentos y aviso de
    cantidad × precio. Devuelve True si todos pasan R4 y la revisión ±0,01 (el
    aviso no cuenta). El aviso y los intentos solo existen al leer con la IA
    (usan la unidad del precio, que no se guarda): con --solo-comparar, "—"."""
    logger.info("")
    logger.info(
        "| Mes | Válido (R4, ±1) | Dif. USD | Dif. S/ | Revisión ±0,01 | Intentos "
        "| Cantidad × precio |"
    )
    logger.info("| --- | --- | ---: | ---: | --- | ---: | --- |")
    passed = True
    for bill in bills:
        reading = (readings or {}).get(bill.mes)
        if reading is None:
            tries, products = ABSENT, ABSENT
        else:
            tries = str(len(reading.attempts))
            products = (
                "; ".join(
                    f"{p.concepto}: {p.product:.2f} vs monto {p.monto:.2f}"
                    for p in reading.product_issues
                )
                or "ok"
            )
        validation = validate_bill(bill)
        issues = check_bill_reading(bill)
        passed = passed and validation.valid and not issues
        logger.info(
            "| %s | %s | %.4f | %.4f | %s | %s | %s |",
            bill.mes,
            "sí" if validation.valid else "NO (a revisar)",
            validation.diff_usd,
            validation.diff_pen,
            "; ".join(
                f"{i.check}: calculado {i.computed:.4f} vs impreso {i.printed:.2f}" for i in issues
            )
            or "ok",
            tries,
            products,
        )
    return passed


def _log_rows(rows: list[DiffRow], names: list[str]) -> None:
    logger.info("| Mes | Campo | Lector | %s |", " | ".join(names))
    logger.info("| --- | --- | --- |%s", " --- |" * len(names))
    for row in rows:
        others = " | ".join(_fmt(v) for v in row.otros)
        logger.info("| %s | %s | %s | %s |", row.mes, row.campo, _fmt(row.lector), others)


def log_diffs(rows: list[DiffRow], names: list[str]) -> None:
    """Dos listas: diferencias que bloquean B7 y diferencias esperadas."""
    blocking = [r for r in rows if not r.expected]
    expected = [r for r in rows if r.expected]
    logger.info("")
    logger.info("Comparación con %s (criterio B7):", " y ".join(names))
    logger.info("")
    logger.info("Diferencias que bloquean: %d", len(blocking))
    if blocking:
        _log_rows(blocking, names)
    logger.info("")
    logger.info(
        "Diferencias esperadas (concepto; cantidad, unidad o precio donde la fuente tiene "
        "null; proveedor): %d",
        len(expected),
    )
    if expected:
        _log_rows(expected, names)


def _call_entry(result: FileResult, provider: str, model: str) -> dict[str, Any]:
    r = result.reading
    return {
        "archivo": result.source,
        "mes": r.bill.mes if r else None,
        "proveedor": provider,
        "modelo": model,
        "error": result.error,
        "intentos": [
            {
                "intento": a.number,
                "tokens_entrada": a.usage.input_tokens,
                "tokens_salida": a.usage.output_tokens,
                "tokens_razonamiento": a.usage.thinking_tokens,
                "costo_usd": a.usage.cost_usd,
                "ms": round(a.latency_ms),
                "no_cuadro": a.problems,
            }
            for a in result.attempts
        ],
        "valido": r.validation.valid if r else None,
        "revision_lectura": [
            {"suma": i.check, "calculado": i.computed, "impreso": i.printed} for i in r.issues
        ]
        if r
        else [],
        "cantidad_por_precio": [
            {"concepto": p.concepto, "producto": p.product, "monto": p.monto}
            for p in r.product_issues
        ]
        if r
        else [],
    }


def save_calls(results: list[FileResult], target: Path, provider: str, model: str) -> Path:
    path = target / CALLS_FILE
    data = [_call_entry(result, provider, model) for result in results]
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    return path


# --- Programa --------------------------------------------------------------------------


def report(
    candidate: list[BillData],
    processed_dir: Path,
    settings: Settings,
    readings: dict[str, BillReading] | None = None,
) -> bool:
    """Revisiones, comparación y criterio de B7. Devuelve True si se cumple.

    El criterio y la clasificación esperada/bloquea usan solo la referencia
    verificada a mano. La comparación con data/procesado/<sede>/recibos.json
    (hoy, la salida de una lectura anterior) va aparte y no cuenta.
    """
    checks_ok = log_checks(candidate, readings)
    dropped: list[str] = []
    reference = reference_source(dropped)
    processed = None
    if (processed_dir / BILLS_FILE).exists():
        processed = without_zero_charges("Procesado", load_bills(processed_dir), dropped)
    if dropped:
        logger.info("")
        logger.info("Cargos en 0 quitados también de las fuentes (misma regla que el lector):")
        for item in dropped:
            logger.info("- %s", item)

    rows = compare_bills(candidate, [reference])
    rows += soles_rows(candidate, settings.tipo_cambio)
    log_diffs(rows, ["Referencia"])
    blocking = sum(1 for r in rows if not r.expected)

    if processed is not None:
        info = compare_bills(candidate, [processed])
        logger.info("")
        logger.info(
            "Comparación informativa con %s (no cuenta para el criterio): %d diferencia(s)",
            processed_dir / BILLS_FILE,
            len(info),
        )
        if info:
            _log_rows(info, ["Procesado"])

    ok = checks_ok and blocking == 0
    logger.info("")
    logger.info(
        "Criterio B7: %s (validación ±1 y revisión ±0,01: %s; diferencias que bloquean: %d)",
        "CUMPLE" if ok else "NO CUMPLE",
        "ok" if checks_ok else "fallan",
        blocking,
    )
    return ok


def main(argv: list[str] | None = None, settings: Settings | None = None) -> int:
    parser = argparse.ArgumentParser(description="Lee los recibos de una sede con la IA.")
    parser.add_argument("--sede", required=True, help="carpeta en data/procesado/")
    parser.add_argument("--carpeta", type=Path, help="PDF de los recibos")
    parser.add_argument(
        "--proveedor", choices=["gemini", "claude"], help="por defecto, LLM_PROVIDER"
    )
    parser.add_argument("--modelo", help="por defecto, LLM_MODEL o el del proveedor")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--solo-comparar", action="store_true", help="sin IA")
    mode.add_argument("--reemplazar", action="store_true", help="copia el candidato, sin IA")
    args = parser.parse_args(argv)

    settings = settings or get_settings()
    candidate_dir = settings.data_dir / "crudo" / "lector_recibos" / args.sede
    processed_dir = settings.data_dir / "procesado" / args.sede

    if args.solo_comparar or args.reemplazar:
        try:
            candidate = load_bills(candidate_dir)
        except FileNotFoundError:
            logger.error("No hay candidato en %s; corre primero la lectura.", candidate_dir)
            return 1
        if args.reemplazar:
            path = save_bills(candidate, processed_dir)
            logger.info("Recibos reemplazados en %s", path)
            return 0
        report(candidate, processed_dir, settings)
        return 0

    folder = args.carpeta or settings.data_dir / "crudo" / "recibos"
    paths = sorted(folder.glob("*.pdf"))
    if not paths:
        logger.error("No hay PDF en %s", folder)
        return 1
    try:
        client = get_llm_client(settings, provider=args.proveedor, model=args.modelo)
        logger.info(
            "Proveedor: %s · modelo: %s · %d recibos", client.provider, client.model, len(paths)
        )
        results = read_files(paths, client)
    except (LLMError, BillReaderError) as error:
        logger.error("Error: %s", error.message)
        return 1

    # Solo se guardan los recibos que se leyeron bien.
    readings = sorted((r.reading for r in results if r.reading), key=lambda r: r.bill.mes)
    candidate = [r.bill for r in readings]
    save_bills(candidate, candidate_dir)
    save_calls(results, candidate_dir, client.provider, client.model)
    logger.info("Candidato guardado en %s", candidate_dir)
    log_calls(results)
    # Un recibo que no se pudo leer falta en el candidato: la comparación lo
    # muestra como diferencia que bloquea ("recibo").
    report(candidate, processed_dir, settings, readings={r.bill.mes: r for r in readings})
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    # Las bibliotecas HTTP no muestran nada (ni direcciones ni cabeceras).
    for name in ("httpx", "httpx2", "httpcore", "httpcore2", "google_genai", "anthropic"):
        logging.getLogger(name).setLevel(logging.WARNING)
    sys.exit(main())
