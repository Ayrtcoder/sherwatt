"""Hechos breves y marcadores que los agentes pueden citar (B14)."""

from dataclasses import asdict, dataclass, field

from app import config
from app.services.areas import AreaName
from app.services.billing import round_soles
from app.services.detectors.base import HallazgoData, months_text
from app.services.plan.models import PlanData


@dataclass
class VisibleNames:
    equipment: dict[str, str] = field(default_factory=dict)
    areas: dict[str, str] = field(default_factory=dict)

    @classmethod
    def from_site(cls, plan: PlanData | None, areas: dict[str, AreaName]) -> "VisibleNames":
        equipment = {}
        for element in plan.elementos if plan else []:
            equipment[element.codigo] = element.nombre
            if element.medidor:
                equipment[element.medidor] = element.nombre
        return cls(equipment, {meter: row.area for meter, row in areas.items()})


@dataclass(frozen=True)
class Marker:
    texto: str
    significado: str
    unidad: str
    periodo: str


# Qué mide soles_mes en cada detector que lo calcula.
MONTHLY = {
    "reparto_por_area": "Costo total promedio de la sede, repartido por áreas mediante estimación",
    "precio_energia": "Exceso por el aumento del precio frente al periodo base",
    "causa_horario_caro": (
        "Costo atribuido al área principal por usar electricidad a la vez en el horario caro"
    ),
    "cobro_vad": "Posible exceso cobrado por usar la red, promedio de los meses afectados",
    "banco_condensadores": "Costo de la multa por electricidad desperdiciada",
    "noches_anomalas": "Ahorro máximo estimado si cada noche se consume como en las mejores noches",
    "sin_medir": "Costo de la electricidad facturada que los sensores no registran",
}
# Descripción de la comparación que sustenta el hallazgo, sin puntos de las series.
EVIDENCE = {
    "reparto_por_area": "Los recibos y los sensores permiten estimar el gasto por área.",
    "precio_energia": (
        "Los recibos muestran un aumento del precio por unidad frente al periodo base."
    ),
    "causa_horario_caro": (
        "Los sensores y recibos identifican el área con mayor "
        "participación en los momentos de mayor uso simultáneo."
    ),
    "factor_potencia": (
        "Los sensores detectan equipos que aprovechan mal la electricidad en horario de tienda."
    ),
    "equipo_apagado": (
        "El sensor muestra días sin consumo en horario de tienda en un equipo que suele funcionar."
    ),
    "noches_anomalas": (
        "Con la tienda cerrada, el consumo supera el de las mejores "
        "noches. El ahorro es un máximo posible."
    ),
    "limite_contrato": (
        "El máximo uso simultáneo registrado en el recibo se acerca al "
        "límite del contrato o lo supera."
    ),
    "cobro_vad": (
        "En los meses afectados la base del cargo por usar la red supera el máximo uso registrado."
    ),
    "banco_condensadores": (
        "El rendimiento medido del equipo que evita la multa está por "
        "debajo de su capacidad según el plano."
    ),
    "equipos_en_paralelo": (
        "Los sensores muestran equipos de frío que funcionan juntos por debajo de su capacidad."
    ),
    "plano_vs_real": (
        "El plano prevé capacidades superiores al máximo medido en los elementos detectados."
    ),
    "sin_medir": "La electricidad facturada supera la registrada por los sensores generales.",
    "calidad_datos": (
        "Se compararon las lecturas de los sensores principales y "
        "secundarios y se revisó la calidad de los registros."
    ),
}
ACTION = {
    "precio_energia": "Revisar con el proveedor el precio del contrato.",
    "equipo_apagado": "Investigar con mantenimiento por qué se apaga el equipo.",
    "noches_anomalas": "Revisar qué queda encendido cuando la tienda cierra.",
    "limite_contrato": "Consultar al proveedor si conviene ampliar el límite del contrato.",
    "cobro_vad": "Pedir al proveedor revisar el cobro de los meses afectados.",
    "banco_condensadores": "Pedir a mantenimiento que revise el equipo que evita la multa.",
    "equipos_en_paralelo": "Probar a dejar un equipo de frío en servicio cuando baja la carga.",
    "plano_vs_real": "Usar la medición real al cambiar equipos o contratar electricidad.",
    "sin_medir": "Instalar sensores donde falta medición.",
}


# Campos autorizados para los marcadores específicos del detector.
FIELDS = {
    "reparto_por_area": ("por_area",),
    "precio_energia": ("meses_afectados",),
    "causa_horario_caro": ("general_principal", "parte_promedio"),
    "factor_potencia": ("medidores",),
    "equipo_apagado": ("medidor", "cantidad_dias"),
    "noches_anomalas": ("cantidad_anomalas",),
    "limite_contrato": ("cerca_del_limite",),
    "cobro_vad": ("meses_afectados",),
    "banco_condensadores": ("nombre_banco", "tablero", "porcentaje_capacidad"),
    "equipos_en_paralelo": ("nombres", "tablero", "porcentaje_juntos"),
    "plano_vs_real": ("sobredimensionados",),
    "sin_medir": ("porcentaje_sin_medir",),
    "calidad_datos": ("filas_repetidas_eliminadas",),
}


def integer(value: float) -> str:
    return f"{round_soles(value):,}".replace(",", " ")


def catalog(finding: HallazgoData, names: VisibleNames) -> dict[str, Marker]:
    detector = finding.detector
    data = {k: finding.datos[k] for k in FIELDS.get(detector, ()) if k in finding.datos}
    result = {}
    period = "periodo analizado"

    def name(key: str, value: str | None, meaning: str) -> None:
        if value:
            result[key] = Marker(value, meaning, "nombre visible", "no aplica")

    def percent(key: str, value: float, meaning: str) -> None:
        result[key] = Marker(f"{integer(value)} %", meaning, "%", period)

    if finding.soles_mes is not None:
        result["monto_mensual"] = Marker(
            f"S/ {integer(finding.soles_mes)} al mes",
            MONTHLY.get(detector, "Costo mensual del hallazgo"),
            "S/",
            "promedio mensual",
        )
    if finding.accion:
        result["accion"] = Marker(
            ACTION.get(detector, "Revisar el hallazgo."),
            "Orientación para redactar que_hacer",
            "indicación",
            finding.accion.urgencia.value,
        )
        if finding.accion.ahorro_soles_anio is not None:
            result["ahorro_anual"] = Marker(
                f"S/ {integer(finding.accion.ahorro_soles_anio)} al año",
                "Ahorro potencial estimado",
                "S/",
                "anual",
            )
    peak = max(data.get("cerca_del_limite", []), key=lambda row: row["porcentaje"], default=None)
    if detector in {"causa_horario_caro", "cobro_vad"} or (peak and peak["horario"] == "punta"):
        result["horario_punta"] = Marker(
            f"{config.HORA_PUNTA_INICIO:02}:00 y {config.HORA_PUNTA_FIN:02}:00",
            "Extremos de la franja cara de la tarifa. Escribe «entre {horario_punta}».",
            "hora local",
            "diario",
        )
    if "general_principal" in data:
        name("area", names.areas.get(data["general_principal"]), "Área principal del cargo")
        percent(
            "parte_area",
            data["parte_promedio"],
            "Parte media del uso simultáneo de toda la sede atribuida al área en horario caro",
        )
    if data.get("por_area"):
        top = data["por_area"][0]
        name("area", names.areas.get(top["area"]), "Área con mayor gasto")
        percent(
            "parte_area",
            top["porcentaje"],
            "Parte del gasto total de la sede que corresponde a esta área",
        )
    if "medidor" in data:
        name("equipo", names.equipment.get(data["medidor"]), "Equipo con días sin consumo")
    if "nombre_banco" in data:
        name("equipo", data["nombre_banco"], "Equipo que evita la multa")
    if data.get("tablero"):
        name("tablero", names.equipment.get(data["tablero"]), "Tablero que alimenta el equipo")
    for i, visible in enumerate(data.get("nombres", []), start=1):
        name(f"equipo_{i}", visible, "Equipo que funciona junto al otro")
    for key, meaning in {
        "porcentaje_capacidad": "Rendimiento medido respecto de la capacidad del equipo",
        "porcentaje_sin_medir": "Parte de la electricidad facturada sin medición",
        "porcentaje_juntos": "Parte del horario de tienda con los equipos funcionando juntos",
    }.items():
        if key in data:
            percent(key, data[key], meaning)
    if peak:
        timing = "en horario caro" if peak["horario"] == "punta" else "fuera del horario caro"
        percent(
            "uso_del_limite",
            peak["porcentaje"],
            f"Máximo uso respecto del límite contratado {timing}",
        )
    for key, meaning, unit in (
        ("cantidad_dias", "Días en que el equipo no consumió en horario de tienda", "días"),
        (
            "filas_repetidas_eliminadas",
            "Lecturas duplicadas retiradas antes del análisis",
            "lecturas",
        ),
        ("cantidad_anomalas", "Noches con consumo anómalo", "noches"),
    ):
        if data.get(key) is not None:
            result[key] = Marker(f"{integer(data[key])} {unit}", meaning, unit, period)
    for key, unit, meaning in (
        ("sobredimensionados", "elementos", "Elementos del plano por encima de lo medido"),
        (
            "medidores",
            "sensores",
            "Sensores donde se midió bajo aprovechamiento durante el horario de tienda",
        ),
    ):
        if key in data and (key != "medidores" or detector == "factor_potencia"):
            result[key] = Marker(f"{integer(len(data[key]))} {unit}", meaning, unit, period)
    if data.get("meses_afectados"):
        result["meses_afectados"] = Marker(
            months_text(data["meses_afectados"]),
            "Meses en los que se detectó el cambio o cargo",
            "meses",
            period,
        )
    return result


def summary(finding: HallazgoData, markers: dict[str, Marker]) -> dict:
    return {
        "certeza": finding.certeza.value,
        "nota_certeza": finding.nota_certeza,
        "evidencia": {
            "resumen": EVIDENCE.get(
                finding.detector, finding.evidencia.get("titulo", "Hallazgo con evidencia.")
            ),
            "fuente": finding.evidencia.get("fuente"),
        },
        "marcadores": {key: asdict(marker) for key, marker in markers.items()},
    }
