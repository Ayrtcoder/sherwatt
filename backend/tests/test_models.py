"""Pruebas de las tablas de D§3 (B2)."""

from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from app.db import build_engine, create_tables
from app.models import (
    Action,
    Bill,
    BillCharge,
    ChargeCategory,
    Consumption15Min,
    Currency,
    Equipment,
    EquipmentCertainty,
    EquipmentType,
    Finding,
    FindingCertainty,
    Meter,
    MonthlyEnergy,
    PowerUnit,
    Screen,
    Site,
    SiteStage,
    SiteStatus,
    Urgency,
)

EXPECTED_COLUMNS: dict[str, set[str]] = {
    "sedes": {
        "nombre",
        "estado",
        "etapa",
        "error",
        "potencia_contratada_kw",
        "moneda_base",
        "carpeta",
    },
    "medidores": {
        "sede_id",
        "nombre",
        "tablero",
        "unidad_original",
        "duplicado_de",
        "es_general",
        "padre_id",
        "grupo_completo",
    },
    "energia_mensual": {"sede_id", "medidor_id", "mes", "kwh", "kvarh"},
    "equipos": {
        "sede_id",
        "codigo",
        "nombre",
        "tipo",
        "padre_id",
        "potencia_diseno_kw",
        "capacidad_kva",
        "capacidad_kvar",
        "medidor_id",
        "certeza",
        "fuente",
    },
    "consumo_15min": {"sede_id", "medidor_id", "ts", "kw", "kvar", "muestras"},
    "recibos": {
        "sede_id",
        "mes",
        "proveedor",
        "energia_mwh",
        "precio_energia_usd_mwh",
        "demanda_coincidente_kw",
        "demanda_coincidente_ts",
        "demanda_max_punta_kw",
        "demanda_max_fuera_punta_kw",
        "potencia_contratada_punta_kw",
        "potencia_contratada_fuera_punta_kw",
        "total_usd",
        "total_pen",
        "valido",
    },
    "cargos_recibo": {
        "recibo_id",
        "concepto",
        "categoria",
        "cantidad",
        "unidad",
        "precio_unitario",
        "monto",
        "moneda",
        "lleva_igv",
    },
    "hallazgos": {
        "sede_id",
        "detector",
        "pantalla",
        "titulo",
        "explicacion",
        "soles_mes",
        "certeza",
        "nota_certeza",
        "evidencia",
        "datos",
    },
    "acciones": {
        "sede_id",
        "hallazgo_id",
        "que_hacer",
        "quien",
        "costo",
        "ahorro_soles_anio",
        "urgencia",
    },
}


@pytest.fixture
def engine(tmp_path: Path) -> Iterator[Engine]:
    engine = build_engine(f"sqlite:///{tmp_path / 'prueba.db'}")
    create_tables(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def site(engine: Engine) -> Site:
    with Session(engine) as session:
        site = Site(nombre="Sede de prueba")
        session.add(site)
        session.commit()
        session.refresh(site)
        return site


def _meter(site_id: int, name: str = "Medidor A") -> Meter:
    return Meter(sede_id=site_id, nombre=name, tablero="TG-1", unidad_original=PowerUnit.KW)


def test_all_tables_exist_with_design_columns(engine: Engine) -> None:
    inspector = inspect(engine)
    assert set(inspector.get_table_names()) == set(EXPECTED_COLUMNS)
    for table, columns in EXPECTED_COLUMNS.items():
        actual = {column["name"] for column in inspector.get_columns(table)}
        assert actual == columns | {"id", "creado_en"}, table


def test_consumption_index_is_unique(engine: Engine) -> None:
    indexes = inspect(engine).get_indexes("consumo_15min")
    index = next(i for i in indexes if i["name"] == "ix_consumo_15min_sede_medidor_ts")
    assert index["column_names"] == ["sede_id", "medidor_id", "ts"]
    assert index["unique"]


def test_site_defaults(engine: Engine, site: Site) -> None:
    assert site.id is not None
    assert site.estado == SiteStatus.PROCESSING
    assert site.etapa == SiteStage.CONSUMPTION
    assert site.moneda_base == "PEN"
    assert site.creado_en is not None


def test_created_at_is_read_back_in_utc(engine: Engine, site: Site) -> None:
    with Session(engine) as session:
        saved = session.get(Site, site.id)
    assert saved is not None
    assert saved.creado_en.utcoffset() == timedelta(0)


def test_enums_are_stored_as_spanish_text(engine: Engine, site: Site) -> None:
    with engine.connect() as connection:
        row = connection.execute(text("SELECT estado, etapa FROM sedes")).one()
    assert tuple(row) == ("procesando", "consumo")


def test_duplicate_consumption_interval_is_rejected(engine: Engine, site: Site) -> None:
    ts = datetime(2026, 4, 1, 10, 0)
    with Session(engine) as session:
        meter = _meter(site.id)
        session.add(meter)
        session.commit()
        session.add(
            Consumption15Min(sede_id=site.id, medidor_id=meter.id, ts=ts, kw=1, muestras=15)
        )
        session.commit()
        session.add(
            Consumption15Min(sede_id=site.id, medidor_id=meter.id, ts=ts, kw=2, muestras=15)
        )
        with pytest.raises(IntegrityError):
            session.commit()


def test_duplicate_bill_month_is_rejected(engine: Engine, site: Site) -> None:
    with Session(engine) as session:
        session.add(Bill(sede_id=site.id, mes="2026-04"))
        session.commit()
        session.add(Bill(sede_id=site.id, mes="2026-04"))
        with pytest.raises(IntegrityError):
            session.commit()


def test_duplicate_meter_name_is_rejected(engine: Engine, site: Site) -> None:
    with Session(engine) as session:
        session.add(_meter(site.id))
        session.commit()
        session.add(_meter(site.id))
        with pytest.raises(IntegrityError):
            session.commit()


def test_duplicate_monthly_energy_is_rejected(engine: Engine, site: Site) -> None:
    with Session(engine) as session:
        meter = _meter(site.id)
        session.add(meter)
        session.commit()
        session.add(MonthlyEnergy(sede_id=site.id, medidor_id=meter.id, mes="2026-04", kwh=1.0))
        session.commit()
        session.add(MonthlyEnergy(sede_id=site.id, medidor_id=meter.id, mes="2026-04", kwh=2.0))
        with pytest.raises(IntegrityError):
            session.commit()


def test_meter_hierarchy_round_trip(engine: Engine, site: Site) -> None:
    with Session(engine) as session:
        general = _meter(site.id, "General")
        general.es_general = True
        general.grupo_completo = True
        session.add(general)
        session.commit()
        child = _meter(site.id, "Hijo")
        child.padre_id = general.id
        session.add(child)
        session.add(MonthlyEnergy(sede_id=site.id, medidor_id=general.id, mes="2026-04"))
        session.commit()
        general_id = general.id
        session.refresh(child)
        assert child.padre_id == general_id
        assert child.es_general is False
    with Session(engine) as session:
        energy = session.exec(select(MonthlyEnergy)).one()
    assert energy.kwh is None
    assert energy.kvarh is None


def test_same_meter_name_allowed_in_other_site(engine: Engine, site: Site) -> None:
    with Session(engine) as session:
        other = Site(nombre="Otra sede")
        session.add(other)
        session.commit()
        session.add(_meter(site.id))
        session.add(_meter(other.id))
        session.commit()


def test_foreign_keys_are_enforced(engine: Engine) -> None:
    with Session(engine) as session:
        session.add(_meter(site_id=999))
        with pytest.raises(IntegrityError):
            session.commit()


def test_consumption_ts_keeps_lima_time_without_zone(engine: Engine, site: Site) -> None:
    ts = datetime(2026, 8, 1, 18, 15)
    with Session(engine) as session:
        meter = _meter(site.id)
        session.add(meter)
        session.commit()
        session.add(
            Consumption15Min(sede_id=site.id, medidor_id=meter.id, ts=ts, kw=1, muestras=15)
        )
        session.commit()
    with Session(engine) as session:
        saved = session.exec(select(Consumption15Min)).one()
    assert saved.ts == ts
    assert saved.ts.tzinfo is None


def test_full_chain_round_trip(engine: Engine, site: Site) -> None:
    evidence = {"tipo": "serie", "puntos": [{"x": "10:00", "y": 236}]}
    with Session(engine) as session:
        meter = _meter(site.id)
        session.add(meter)
        session.commit()
        parent = Equipment(
            sede_id=site.id,
            nombre="Transformador 1",
            tipo=EquipmentType.TRANSFORMER,
            capacidad_kva=1250,
            certeza=EquipmentCertainty.CONFIRMED,
            medidor_id=meter.id,
        )
        session.add(parent)
        session.commit()
        session.add(
            Equipment(
                sede_id=site.id,
                nombre="Banco 1",
                tipo=EquipmentType.CAPACITOR_BANK,
                padre_id=parent.id,
                capacidad_kvar=129,
                certeza=EquipmentCertainty.TO_CONFIRM,
            )
        )
        bill = Bill(sede_id=site.id, mes="2026-04", total_usd=100.5, total_pen=20.0, valido=True)
        session.add(bill)
        session.commit()
        session.add(
            BillCharge(
                recibo_id=bill.id,
                concepto="Energía reactiva",
                categoria=ChargeCategory.REACTIVE,
                monto=12.3,
                moneda=Currency.PEN,
                lleva_igv=True,
            )
        )
        finding = Finding(
            sede_id=site.id,
            detector="prueba",
            pantalla=Screen.FAULTS,
            soles_mes=1000,
            certeza=FindingCertainty.PROBABLE,
            evidencia=evidence,
            datos={"mediana": 59.0},
        )
        session.add(finding)
        session.commit()
        session.add(
            Action(
                sede_id=site.id,
                hallazgo_id=finding.id,
                ahorro_soles_anio=12000,
                urgencia=Urgency.NOW,
            )
        )
        session.commit()

    with Session(engine) as session:
        saved_finding = session.exec(select(Finding)).one()
        assert saved_finding.evidencia == evidence
        assert saved_finding.datos == {"mediana": 59.0}
        assert saved_finding.pantalla == Screen.FAULTS
        assert session.exec(select(Action)).one().urgencia == Urgency.NOW
        assert session.exec(select(BillCharge)).one().categoria == ChargeCategory.REACTIVE
        bank = session.exec(select(Equipment).where(Equipment.padre_id.is_not(None))).one()
        assert bank.tipo == EquipmentType.CAPACITOR_BANK


def test_finding_requires_evidence(engine: Engine, site: Site) -> None:
    with Session(engine) as session:
        session.add(
            Finding(
                sede_id=site.id,
                detector="prueba",
                pantalla=Screen.FAULTS,
                certeza=FindingCertainty.CONFIRMED,
                evidencia=None,
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()


def test_action_requires_urgency(engine: Engine, site: Site) -> None:
    with Session(engine) as session:
        finding = Finding(
            sede_id=site.id,
            detector="prueba",
            pantalla=Screen.ACTIONS,
            certeza=FindingCertainty.PROBABLE,
            evidencia={"tipo": "barras"},
        )
        session.add(finding)
        session.commit()
        session.add(Action(sede_id=site.id, hallazgo_id=finding.id, urgencia=None))
        with pytest.raises(IntegrityError):
            session.commit()


def test_action_texts_can_wait_for_advisor(engine: Engine, site: Site) -> None:
    with Session(engine) as session:
        finding = Finding(
            sede_id=site.id,
            detector="prueba",
            pantalla=Screen.ACTIONS,
            certeza=FindingCertainty.PROBABLE,
            evidencia={"tipo": "barras"},
        )
        session.add(finding)
        session.commit()
        action = Action(sede_id=site.id, hallazgo_id=finding.id, urgencia=Urgency.PLAN)
        session.add(action)
        session.commit()
        session.refresh(action)
    assert action.que_hacer is None
    assert action.quien is None
    assert action.costo is None
    assert action.urgencia == Urgency.PLAN
