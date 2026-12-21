"""Remisión de registros Verifactu a la AEAT (opcional).

La remisión requiere un **certificado electrónico** (del autónomo o de un
colaborador social) en formato PEM, configurado con las variables
``VERIFACTU_CERT_PEM`` y ``VERIFACTU_KEY_PEM``.

En PythonAnywhere no hay procesos en segundo plano permanentes, así que el envío
se hace:
  * manualmente desde la pantalla Verifactu ("Enviar pendientes"), o
  * con una *Scheduled task* que ejecute ``flask verifactu-send``.

Sin certificado los registros se generan, encadenan y conservan igualmente (quedan en estado «pendiente»),
pero NO llegan a la AEAT: por eso el entorno de producción —el único en el que la factura lleva la leyenda
«VERI*FACTU»— exige tener el certificado configurado (ver ``service.production_blockers``).
"""
from __future__ import annotations

import re

from flask import current_app

from ..extensions import db
from ..models import TaxProfile, VerifactuRecord, utcnow
from .service import build_envelope

ENDPOINTS = {
    "pruebas": "https://prewww1.aeat.es/wlpl/TIKE-CONT/ws/SistemaFacturacion/VerifactuSOAP",
    "produccion": "https://www1.agenciatributaria.gob.es/wlpl/TIKE-CONT/ws/SistemaFacturacion/VerifactuSOAP",
}
BATCH = 1000


def certificate_configured() -> bool:
    cfg = current_app.config
    return bool(cfg.get("VERIFACTU_CERT_PEM") and cfg.get("VERIFACTU_KEY_PEM"))


def send_pending(user_id: int) -> dict:
    """Send pending records in chain order. Returns a summary dict."""
    if not certificate_configured():
        return {"sent": 0, "error": "No hay certificado configurado (VERIFACTU_CERT_PEM / VERIFACTU_KEY_PEM)."}
    import requests  # local import: only needed when sending

    first = (VerifactuRecord.query.filter_by(user_id=user_id, submission_status="pendiente")
             .order_by(VerifactuRecord.chain_seq).first())
    if not first:
        return {"sent": 0, "error": None}
    # Cada entorno tiene su cadena y su servicio: un envío solo lleva registros de un mismo entorno.
    env = first.environment
    if env == "produccion":
        from .service import certificate_authorized

        if not certificate_authorized(user_id):
            return {"sent": 0, "error": "El administrador no ha autorizado a este titular a remitir a la AEAT con el "
                                        "certificado de la instalación (hace falta su apoderamiento o colaboración "
                                        "social)."}
    pending = (VerifactuRecord.query.filter_by(user_id=user_id, submission_status="pendiente", environment=env)
               .order_by(VerifactuRecord.chain_seq).limit(BATCH).all())
    profile = TaxProfile.query.filter_by(user_id=user_id).first()
    envelope = build_envelope(pending, profile)
    cfg = current_app.config
    try:
        resp = requests.post(
            ENDPOINTS[env], data=envelope.encode("utf-8"), timeout=60,
            headers={"Content-Type": "text/xml; charset=UTF-8", "SOAPAction": ""},
            cert=(cfg["VERIFACTU_CERT_PEM"], cfg["VERIFACTU_KEY_PEM"]),
        )
    except requests.RequestException as exc:  # pragma: no cover - network
        return {"sent": 0, "error": f"Error de conexión con la AEAT: {exc}"}

    text = resp.text
    global_state = re.search(r"<[^>]*EstadoEnvio>([^<]+)<", text)
    csv = re.search(r"<[^>]*CSV>([^<]+)<", text)
    state = (global_state.group(1) if global_state else "").strip()
    mapping = {"Correcto": "aceptado", "ParcialmenteCorrecto": "aceptado_errores", "Incorrecto": "rechazado"}
    new_status = mapping.get(state, "enviado" if resp.ok else "pendiente")
    for rec in pending:
        rec.submission_status = new_status
        rec.submission_response = text[:20000]
        rec.submitted_at = utcnow()
        rec.csv_aeat = csv.group(1) if csv else None
    db.session.commit()
    return {"sent": len(pending), "status": new_status, "http": resp.status_code, "error": None if resp.ok else text[:500]}
