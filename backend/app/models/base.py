"""Piezas comunes de las tablas: id, creado_en y columnas de listas cerradas."""

from datetime import UTC, datetime
from enum import Enum

from sqlalchemy import DateTime, Dialect, TypeDecorator
from sqlalchemy import Enum as SAEnum
from sqlmodel import Field, SQLModel


def utc_now() -> datetime:
    """Fecha y hora actual en UTC (para creado_en)."""
    return datetime.now(UTC)


def enum_type(enum_class: type[Enum]) -> SAEnum:
    """Guarda un Enum como texto con su valor (por ejemplo "procesando").

    No usa tipos nativos de ningún motor, así funciona igual en SQLite y PostgreSQL.
    """
    return SAEnum(
        enum_class,
        native_enum=False,
        create_constraint=False,
        length=max(len(member.value) for member in enum_class),
        values_callable=lambda members: [member.value for member in members],
    )


class UTCDateTime(TypeDecorator[datetime]):
    """Fecha y hora siempre en UTC, en cualquier motor.

    SQLite no guarda la zona horaria: se convierte a UTC al guardar y se marca
    como UTC al leer, así el resultado es el mismo que en PostgreSQL.
    """

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("creado_en necesita zona horaria (UTC).")
        return value.astimezone(UTC)

    def process_result_value(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)


class TableBase(SQLModel):
    """Columnas que tienen todas las tablas (D§3)."""

    id: int | None = Field(default=None, primary_key=True)
    creado_en: datetime = Field(default_factory=utc_now, sa_type=UTCDateTime, nullable=False)
