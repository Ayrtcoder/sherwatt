"""Detectores de plata (B9) con los valores de Salaverry."""

import pytest

from app.models.enums import FindingCertainty, Screen, Urgency
from app.services.detectors import REGISTRY, SedeContext, run_all
from app.services.detectors.causa_horario_caro import CausaHorarioCaro
from app.services.detectors.factor_potencia import FactorPotencia
from app.services.detectors.precio_energia import PrecioEnergia
from app.services.detectors.reparto_por_area import RepartoPorArea

TG_TR2 = "TG-TR2 (TF-AA)"
TG_TR1 = "Llave general TG-TR1"
TGE_TR1 = "Llave General TGE-TR1"


def test_registry_has_the_four_money_detectors() -> None:
    assert [d.id for d in REGISTRY][:4] == [
        "reparto_por_area",
        "precio_energia",
        "causa_horario_caro",
        "factor_potencia",
    ]
    assert all(d.pantalla == Screen.MONEY for d in REGISTRY[:4])


def test_every_finding_has_evidence(salaverry: SedeContext) -> None:
    findings = run_all(salaverry)
    assert len(findings) == 13
    for finding in findings:
        assert finding.evidencia
        # serie y barras traen series; plano trae elementos (D§8)
        assert finding.evidencia.get("series") or finding.evidencia.get("elementos")


# --- reparto_por_area (CA6.1) ---------------------------------------------------------


@pytest.fixture(scope="module")
def reparto(salaverry: SedeContext) -> dict:
    [finding] = RepartoPorArea().run(salaverry)
    assert finding.certeza == FindingCertainty.PROBABLE
    return finding.model_dump()


@pytest.mark.parametrize(
    ("area", "soles_mes", "porcentaje"),
    [
        (TG_TR2, 62_740, 43.63),
        (TG_TR1, 39_330, 27.35),
        ("Sin medir", 23_665, 16.46),
        (TGE_TR1, 18_064, 12.56),
    ],
)
def test_split_by_area(reparto: dict, area: str, soles_mes: float, porcentaje: float) -> None:
    item = next(i for i in reparto["datos"]["por_area"] if i["area"] == area)
    assert item["soles_mes"] == pytest.approx(soles_mes, abs=1)
    assert item["porcentaje"] == pytest.approx(porcentaje, abs=0.01)


def test_split_lists_four_areas_and_omits_zero_general(reparto: dict) -> None:
    assert [i["area"] for i in reparto["datos"]["por_area"]] == [
        TG_TR2,
        TG_TR1,
        "Sin medir",
        TGE_TR1,
    ]
    assert reparto["datos"]["omitidos"] == ["Red de emergencia"]


def test_split_amount_is_average_monthly_spend(reparto: dict) -> None:
    """CA1.2: unos S/ 143 800 al mes."""
    assert reparto["soles_mes"] == pytest.approx(143_798.6, abs=0.1)


def test_each_month_adds_up_to_the_bill(reparto: dict) -> None:
    for month in reparto["datos"]["por_mes"]:
        total = sum(month["areas"].values()) + month["sin_medir"]
        assert total == pytest.approx(month["total"], abs=0.01)
        assert month["multa_a"] == TG_TR2


def test_demand_uses_interval_starting_15_minutes_before_bill_time(reparto: dict) -> None:
    april = reparto["datos"]["por_mes"][0]
    assert april["intervalo_demanda"] == "2026-04-14 18:45:00"  # recibo: 19:00


# --- precio_energia (CA4.2, CA4.3) ----------------------------------------------------


@pytest.fixture(scope="module")
def precio(salaverry: SedeContext) -> dict:
    [finding] = PrecioEnergia().run(salaverry)
    assert finding.certeza == FindingCertainty.CONFIRMED
    return finding.model_dump()


def test_prices_per_month(precio: dict) -> None:
    """CA4.2."""
    prices = {m["mes"]: m["precio_usd_mwh"] for m in precio["datos"]["por_mes"]}
    assert prices == {
        "2026-04": 38.59,
        "2026-05": 39.15,
        "2026-06": 39.20,
        "2026-07": 103.85,
        "2026-08": 110.67,
        "2026-09": 127.52,
    }


@pytest.mark.parametrize(
    ("mes", "expected"), [("2026-07", 60_317), ("2026-08", 64_026), ("2026-09", 76_981)]
)
def test_overcost_per_month(precio: dict, mes: str, expected: float) -> None:
    """CA4.3."""
    month = next(m for m in precio["datos"]["por_mes"] if m["mes"] == mes)
    assert month["sobrecosto_soles"] == pytest.approx(expected, rel=0.01)
    assert month["sobrecosto_soles"] == pytest.approx(expected, abs=1)


def test_overcost_average(precio: dict) -> None:
    assert precio["datos"]["meses_afectados"] == ["2026-07", "2026-08", "2026-09"]
    assert precio["soles_mes"] == pytest.approx(67_108, abs=1)


def test_price_finding_brings_its_action(precio: dict) -> None:
    action = precio["accion"]
    assert action["urgencia"] == Urgency.THIS_MONTH
    assert action["que_hacer"] == "Revisa con tu proveedor el precio de la energía de tu contrato"
    assert action["quien"] == "Gerencia / compras"
    assert action["costo"] == "Bajo (negociación)"
    assert action["ahorro_soles_anio"] is None


# --- causa_horario_caro ---------------------------------------------------------------


@pytest.fixture(scope="module")
def causa(salaverry: SedeContext) -> dict:
    [finding] = CausaHorarioCaro().run(salaverry)
    return finding.model_dump()


@pytest.mark.parametrize(
    ("mes", "share"),
    [
        ("2026-04", 46.7),
        ("2026-05", 48.5),
        ("2026-06", 45.1),
        ("2026-07", 52.0),
        ("2026-08", 46.8),
        ("2026-09", 44.3),
    ],
)
def test_air_conditioning_share_of_coincident_demand(causa: dict, mes: str, share: float) -> None:
    month = next(m for m in causa["datos"]["por_mes"] if m["mes"] == mes)
    assert month["partes"][TG_TR2] == pytest.approx(share, abs=0.05)


def test_main_cause_is_air_conditioning(causa: dict) -> None:
    assert causa["datos"]["general_principal"] == TG_TR2
    shares = [m["partes"][TG_TR2] for m in causa["datos"]["por_mes"]]
    assert causa["datos"]["parte_promedio"] == pytest.approx(sum(shares) / 6)
    expected = (
        sum(
            m["cargos_demanda_soles"] * m["partes"][TG_TR2] / 100 for m in causa["datos"]["por_mes"]
        )
        / 6
    )
    assert causa["soles_mes"] == pytest.approx(expected)


# --- factor_potencia ------------------------------------------------------------------


@pytest.fixture(scope="module")
def factor(salaverry: SedeContext) -> dict:
    [finding] = FactorPotencia().run(salaverry)
    return finding.model_dump()


def test_low_power_factor_meters(factor: dict) -> None:
    found = {m["medidor"]: m["factor_potencia"] for m in factor["datos"]["medidores"]}
    expected = {
        "Chiller 1": 0.73,
        "Chiller 2": 0.76,
        "TF-BAHP": 0.84,
        "TF-UMAS 1": 0.44,
        "TF-UMAS 2": 0.51,
        "TF-VM": 0.14,
        TG_TR2: 0.82,
        "Tablero TD-FE": 0.43,
    }
    assert set(found) == set(expected)
    for meter, value in expected.items():
        assert found[meter] == pytest.approx(value, abs=0.01), meter


def test_power_factor_has_no_amount_and_points_to_capacitor_bank(factor: dict) -> None:
    assert factor["soles_mes"] is None
    assert factor["datos"]["monto_en"] == "banco_condensadores"


def test_power_factor_skips_duplicates_and_tiny_meters(factor: dict) -> None:
    found = {m["medidor"] for m in factor["datos"]["medidores"]}
    assert "Red normal" not in found
    assert "Red de emergencia" not in found
