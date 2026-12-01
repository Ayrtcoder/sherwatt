"""Guardar hallazgos y acciones en la base."""

import math
from typing import Any

from sqlmodel import Session

from app.models import Action, Finding
from app.services.detectors.base import HallazgoData, require_evidence


def _json_safe(value: Any) -> Any:
    """NaN e infinitos no son JSON válido: se guardan como null."""
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_json_safe(v) for v in value]
    return value


def save_findings(
    session: Session,
    sede_id: int,
    findings: list[HallazgoData],
    texts: list[dict[str, str | None]] | None = None,
) -> list[Finding]:
    """Guarda cada hallazgo (y su acción, si tiene) y devuelve las filas creadas.

    Vuelve a revisar la evidencia: un HallazgoData modificado con model_copy no
    pasa otra vez por la validación de Pydantic.
    """
    saved: list[Finding] = []
    for index, data in enumerate(findings):
        final = texts[index] if texts is not None else {}
        evidence = require_evidence(data.evidencia)
        finding = Finding(
            sede_id=sede_id,
            detector=data.detector,
            titulo=final.get("titulo"),
            explicacion=final.get("explicacion"),
            pantalla=data.pantalla,
            soles_mes=data.soles_mes,
            certeza=data.certeza,
            nota_certeza=data.nota_certeza,
            evidencia=_json_safe(evidence),
            datos=_json_safe(data.datos),
        )
        session.add(finding)
        session.flush()
        if data.accion is not None:
            session.add(
                Action(
                    sede_id=sede_id,
                    hallazgo_id=finding.id,
                    urgencia=data.accion.urgencia,
                    que_hacer=final.get("que_hacer", data.accion.que_hacer),
                    quien=data.accion.quien,
                    costo=final.get("costo", data.accion.costo),
                    ahorro_soles_anio=data.accion.ahorro_soles_anio,
                )
            )
        saved.append(finding)
    session.commit()
    return saved
