"""Envío de los ficheros TicketBAI a la Hacienda Foral.

* Álava y Gipuzkoa: servicio REST; se envía el fichero firmado tal cual (alta o anulación) con autenticación TLS
  mutua con el mismo certificado.
* Bizkaia: el fichero va dentro del Libro Registro de Operaciones Económicas (LROE), modelo 240 (entidades) o 140
  (personas físicas), capítulo 1, subcapítulo 1.1, comprimido con gzip y con las cabeceras ``eus-bizkaia-n3-*``.

**Este cliente no se ha probado contra los servidores reales**: para usarlo en producción hay que inscribir el
software en el registro de la Hacienda Foral (licencia TicketBAI), pasar sus pruebas de homologación en el entorno
de pruebas y configurar el certificado del servidor. Hasta entonces la app genera, firma y conserva los ficheros, y
tú los puedes descargar.
"""
from __future__ import annotations

import base64
import gzip
import json
import re

from ..extensions import db
from ..models import TaxProfile, TicketBaiRecord, utcnow
from . import core

BATCH = 50


def _estado(text: str) -> tuple[str, str]:
    m = re.search(r"<Estado>(\d+)</Estado>", text or "")
    desc = re.findall(r"<Descripcion[^>]*>([^<]+)</Descripcion", text or "")
    if m and m.group(1) == "00":
        return "aceptado", "; ".join(desc) or "Recibido"
    return "rechazado", "; ".join(desc) or (text or "")[:500]


def lroe_envelope(records: list[TicketBaiRecord], profile: TaxProfile) -> tuple[bytes, dict]:
    persona_fisica = (profile.situacion or "autonomo") not in {"empresa", "atribucion"}
    year = records[0].fecha_expedicion[-4:]
    nombre = core._e(profile.nombre_fiscal or "")
    if persona_fisica:
        ns = "https://www.batuz.eus/fitxategiak/batuz/LROE/esquemas/LROE_PF_140_1_1_Ingresos_ConfacturaConSG_AltaPeticion_V1_0_2.xsd"
        epigrafe = core._e(profile.epigrafe_iae or "")
        items = "".join(
            f"<Ingreso><TicketBai>{base64.b64encode(r.xml.encode('utf-8')).decode()}</TicketBai>"
            f"<Renta><DetalleRenta><Epigrafe>{epigrafe}</Epigrafe></DetalleRenta></Renta></Ingreso>" for r in records)
        body = (f'<lrpficfcsgap:LROEPF140IngresosConFacturaConSGAltaPeticion xmlns:lrpficfcsgap="{ns}">'
                f"<Cabecera><Modelo>140</Modelo><Capitulo>1</Capitulo><Subcapitulo>1.1</Subcapitulo>"
                f"<Operacion>A00</Operacion><Version>1.0</Version><Ejercicio>{year}</Ejercicio>"
                f"<ObligadoTributario><NIF>{core._e(profile.nif)}</NIF><ApellidosNombreRazonSocial>{nombre}"
                f"</ApellidosNombreRazonSocial></ObligadoTributario></Cabecera><Ingresos>{items}</Ingresos>"
                "</lrpficfcsgap:LROEPF140IngresosConFacturaConSGAltaPeticion>")
        modelo = "140"
    else:
        ns = "https://www.batuz.eus/fitxategiak/batuz/LROE/esquemas/LROE_PJ_240_1_1_FacturasEmitidas_ConSG_AltaPeticion_V1_0_2.xsd"
        items = "".join(f"<FacturaEmitida><TicketBai>{base64.b64encode(r.xml.encode('utf-8')).decode()}</TicketBai>"
                        "</FacturaEmitida>" for r in records)
        body = (f'<lrpjfecsgap:LROEPJ240FacturasEmitidasConSGAltaPeticion xmlns:lrpjfecsgap="{ns}">'
                f"<Cabecera><Modelo>240</Modelo><Capitulo>1</Capitulo><Subcapitulo>1.1</Subcapitulo>"
                f"<Operacion>A00</Operacion><Version>1.0</Version><Ejercicio>{year}</Ejercicio>"
                f"<ObligadoTributario><NIF>{core._e(profile.nif)}</NIF><ApellidosNombreRazonSocial>{nombre}"
                f"</ApellidosNombreRazonSocial></ObligadoTributario></Cabecera><FacturasEmitidas>{items}"
                "</FacturasEmitidas></lrpjfecsgap:LROEPJ240FacturasEmitidasConSGAltaPeticion>")
        modelo = "240"
    data = {"con": "LROE", "apa": "1.1", "inte": {"nif": profile.nif, "nrs": profile.nombre_fiscal},
            "drs": {"mode": modelo, "ejer": year}}
    headers = {"Accept-Encoding": "gzip", "Content-Encoding": "gzip", "Content-Type": "application/octet-stream",
               "eus-bizkaia-n3-version": "1.0", "eus-bizkaia-n3-content-type": "application/xml",
               "eus-bizkaia-n3-data": json.dumps(data, ensure_ascii=True)}
    return gzip.compress(('<?xml version="1.0" encoding="UTF-8"?>' + body).encode("utf-8")), headers


def send_pending(user_id: int) -> dict:
    paths = core.certificate_paths()
    if not paths:
        return {"enviados": 0, "error": "El servidor no tiene certificado configurado (TICKETBAI_CERT_PEM / "
                                        "TICKETBAI_KEY_PEM)."}
    import requests

    pending = (TicketBaiRecord.query.filter_by(user_id=user_id, submission_status="pendiente", signed=True)
               .order_by(TicketBaiRecord.chain_seq).limit(BATCH).all())
    if not pending:
        return {"enviados": 0, "error": None}
    profile = TaxProfile.query.filter_by(user_id=user_id).first()
    territory = core.TERRITORIES[pending[0].territorio]
    env = pending[0].environment if pending[0].environment in ("pruebas", "produccion") else "pruebas"
    if env == "produccion":
        from ..verifactu.service import certificate_authorized

        if not certificate_authorized(user_id):
            return {"enviados": 0, "error": "El administrador no ha autorizado a este titular a enviar a la Hacienda Foral con el "
                                            "certificado de la instalación (hace falta su apoderamiento)."}
    ok = ko = 0
    try:
        if territory.via == "lroe":
            altas = [r for r in pending if r.record_type == "alta"]
            if altas:
                payload, headers = lroe_envelope(altas, profile)
                resp = requests.post(territory.endpoints[env]["lroe"], data=payload, headers=headers, timeout=90,
                                     cert=paths)
                result = resp.headers.get("eus-bizkaia-n3-tipo-respuesta", "")
                status = "aceptado" if result == "Correcto" else "rechazado"
                for r in altas:
                    r.submission_status, r.submitted_at = status, utcnow()
                    r.submission_response = f"{resp.status_code} {result} " + \
                        resp.headers.get("eus-bizkaia-n3-identificativo", "")
                ok, ko = (len(altas), 0) if status == "aceptado" else (0, len(altas))
            for r in pending:
                if r.record_type == "anulacion":
                    r.submission_response = ("En Bizkaia la anulación se comunica con la operación A01/AN0 del LROE: "
                                             "hazla en Bizkaibai.")
        else:
            for r in pending:
                url = territory.endpoints[env]["alta" if r.record_type == "alta" else "anulacion"]
                resp = requests.post(url, data=r.xml.encode("utf-8"), timeout=60, cert=paths,
                                     headers={"Content-Type": "application/xml;charset=UTF-8"})
                status, desc = _estado(resp.text)
                r.submission_status, r.submission_response, r.submitted_at = status, f"{resp.status_code} {desc}", utcnow()
                ok, ko = ok + (status == "aceptado"), ko + (status != "aceptado")
    except requests.RequestException as exc:  # pragma: no cover - red
        db.session.rollback()
        return {"enviados": 0, "error": f"Error de conexión con {territory.hacienda}: {exc}"}
    db.session.flush()
    return {"enviados": ok, "rechazados": ko, "error": None}
