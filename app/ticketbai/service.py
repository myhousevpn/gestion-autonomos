"""Registros TicketBAI (Álava, Bizkaia, Gipuzkoa) y registro encadenado interno de Navarra.

Al emitir una factura de un usuario con territorio foral se crea un fichero inalterable:
* País Vasco: fichero TicketBAI de alta, firmado (si el servidor tiene certificado), encadenado con la firma de la
  factura anterior, con su identificador TBAI y su QR para imprimir en la factura.
* Navarra: NaTicket aún no tiene especificación publicada; se guarda una huella SHA-256 encadenada de cada factura
  para poder demostrar la integridad y migrar en cuanto Hacienda Foral publique el formato.

Al anular una factura se crea el fichero de anulación. El envío a la Hacienda Foral está en ``sender.py``.
"""
from __future__ import annotations

import json
from datetime import datetime
from decimal import Decimal

from ..extensions import db
from ..models import Invoice, TaxProfile, TicketBaiRecord, UserSettings
from . import core

SOFTWARE_NAME = "Gestion Autonomos"
SOFTWARE_VERSION = "1.0"


class TicketBaiError(ValueError):
    pass


def territory_of(profile: TaxProfile | None) -> str:
    """Territorio fiscal: el elegido en el perfil o, si no, el que se deduce de la comunidad y el código postal."""
    if not profile:
        return "comun"
    t = (profile.territorio or "comun").lower()
    if t != "comun":
        return t
    ccaa = profile.comunidad_autonoma
    cp = (profile.codigo_postal or "").strip()[:2]
    if ccaa == "NC":
        return "navarra"
    if ccaa == "PV":
        return {"01": "araba", "48": "bizkaia", "20": "gipuzkoa"}.get(cp, "comun")
    return "comun"


def applies(user_id: int) -> str | None:
    t = territory_of(TaxProfile.query.filter_by(user_id=user_id).first())
    return t if t in core.TBAI_TERRITORIES or t == "navarra" else None


def territory_change_blocker(user_id: int, new_territory: str) -> str | None:
    """Motivo por el que no se puede cambiar de territorio fiscal ahora (None = se puede).

    El sistema de facturación (Verifactu en territorio común, TicketBAI en el País Vasco) se aplica al ejercicio
    completo: si este año ya hay facturas registradas en uno, cambiar de territorio dejaría las siguientes sin
    registro. El cambio se hace con el ejercicio nuevo, antes de emitir la primera factura.
    """
    profile = TaxProfile.query.filter_by(user_id=user_id).first()
    if new_territory == territory_of(profile):
        return None
    return _registered_this_year(user_id)


def _registered_this_year(user_id: int) -> str | None:
    from datetime import datetime

    from ..models import VerifactuRecord, utcnow

    start = datetime(utcnow().year, 1, 1)
    if (VerifactuRecord.query.filter_by(user_id=user_id, environment="produccion")
            .filter(VerifactuRecord.created_at >= start).first()):
        return ("Este año ya has emitido facturas con VERI*FACTU: no puedes cambiar de territorio fiscal hasta el "
                "ejercicio siguiente (antes de emitir la primera factura). Si has trasladado tu domicilio fiscal, "
                "consulta con tu asesor cómo hacer el cambio.")
    if (TicketBaiRecord.query.filter_by(user_id=user_id, environment="produccion")
            .filter(TicketBaiRecord.created_at >= start).first()):
        return ("Este año ya has emitido facturas con TicketBAI: no puedes cambiar de territorio fiscal hasta el "
                "ejercicio siguiente (antes de emitir la primera factura). Si has trasladado tu domicilio fiscal, "
                "consulta con tu asesor cómo hacer el cambio.")
    return None


def production_blocker(user_id: int, license_code: str | None) -> str | None:
    """Por qué este usuario no puede poner TicketBAI en producción (None = puede).

    En producción los ficheros llevan el identificador TBAI y el QR reales: el software tiene que estar inscrito
    en el registro de la Hacienda Foral (licencia) y el envío con el certificado de la instalación requiere la
    autorización del administrador (apoderamiento del obligado tributario).
    """
    from ..verifactu.service import _whom, certificate_authorized

    if not (license_code or "").strip():
        return ("Para el entorno de producción de TicketBAI hace falta la licencia que da la Hacienda Foral al "
                "inscribir el software: indícala o sigue en pruebas.")
    if not certificate_authorized(user_id):
        whom, whose = _whom(user_id)
        return (f"Para el entorno de producción de TicketBAI hace falta que el administrador {whom} a usar el "
                f"certificado de la instalación (requiere {whose} apoderamiento).")
    return None


def keep_territory(profile: TaxProfile, before: tuple) -> str | None:
    """Tras modificar el perfil (comunidad autónoma, código postal…): si con ello ha cambiado el territorio fiscal
    y este año ya hay facturas registradas, restaura los datos anteriores y devuelve el motivo.

    ``before`` es ``territory_snapshot(profile)`` tomado antes de modificar.
    """
    territory, territorio, ccaa, cp = before
    if territory_of(profile) == territory:
        return None
    reason = _registered_this_year(profile.user_id)
    if reason:
        profile.territorio, profile.comunidad_autonoma, profile.codigo_postal = territorio, ccaa, cp
    return reason


def territory_snapshot(profile: TaxProfile) -> tuple:
    return territory_of(profile), profile.territorio, profile.comunidad_autonoma, profile.codigo_postal


def last_record(user_id: int) -> TicketBaiRecord | None:
    return (TicketBaiRecord.query.filter_by(user_id=user_id)
            .order_by(TicketBaiRecord.chain_seq.desc()).first())


def _software(settings: UserSettings | None, profile: TaxProfile) -> dict:
    return {"licencia": (settings.ticketbai_license if settings else None) or "PENDIENTE-DE-LICENCIA",
            "nif": (settings.ticketbai_developer_nif if settings else None) or profile.nif or "",
            "nombre": SOFTWARE_NAME, "version": SOFTWARE_VERSION}


def _split_number(inv: Invoice) -> tuple[str, str]:
    serie = inv.series.code if getattr(inv, "series", None) else ""
    number = inv.number or ""
    if serie and number.startswith(serie) and len(number) > len(serie):
        number = number[len(serie):].lstrip("-/ ")  # «A2026-0001» → serie «A», número «2026-0001»
    return serie, number


def fdate(d) -> str:
    return d.strftime("%d-%m-%Y")


def invoice_data(inv: Invoice, profile: TaxProfile, prev: TicketBaiRecord | None, settings=None) -> dict:
    serie, numero = _split_number(inv)
    issued = inv.issued_at or datetime.now()
    importe = Decimal(inv.base_total) + Decimal(inv.vat_total) + Decimal(inv.surcharge_total)
    lines = []
    for ln in inv.lines:
        total = Decimal(ln.base) + Decimal(ln.vat_amount) + Decimal(ln.surcharge_amount or 0)
        bruto = Decimal(ln.quantity) * Decimal(ln.unit_price)
        lines.append({"descripcion": ln.description, "cantidad": ln.quantity, "precio": ln.unit_price,
                      "descuento": bruto - Decimal(ln.base), "total": total})
    d = {"nif": (profile.nif or "").strip().upper(), "nombre": profile.nombre_fiscal or "", "serie": serie,
         "numero": numero, "fecha": fdate(inv.issue_date), "hora": issued.strftime("%H:%M:%S"),
         "simplificada": inv.invoice_type in {"F2", "R5"},
         "descripcion": inv.concept or (inv.lines[0].description if inv.lines else "Factura"),
         "lineas": lines, "importe": importe, "retencion": inv.irpf_total, "desglose": inv.vat_breakdown(),
         "operacion": inv.operation_kind or "nacional", "servicio": bool(getattr(inv, "is_service", True)),
         "clave_regimen": "02" if inv.operation_kind == "exportacion" else "17" if inv.operation_kind == "oss" else "01",
         "software": _software(settings, profile)}
    if inv.operation_date and inv.operation_date != inv.issue_date:
        d["fecha_operacion"] = fdate(inv.operation_date)
    if inv.contact_nif and inv.invoice_type not in {"F2", "R5"}:
        d.update(dest_nif=inv.contact_nif, dest_name=inv.contact_name or "", dest_country=inv.contact_country or "ES",
                 dest_address=inv.contact_address)
    if inv.invoice_type.startswith("R"):
        ri = inv.rectified_invoice
        rs, rn = _split_number(ri) if ri else ("", "")
        d["rectificativa"] = {"codigo": inv.invoice_type, "serie": rs, "numero": rn or "-",
                              "fecha": fdate(ri.issue_date) if ri else fdate(inv.issue_date)}
    if prev and prev.record_type == "alta" and prev.signature_value:
        d["prev"] = {"serie": prev.serie, "numero": prev.numero, "fecha": prev.fecha_expedicion,
                     "firma": prev.signature_value}
    return d


def _sign(xml: str, territory: str) -> tuple[str, str | None, bool]:
    paths = core.certificate_paths()
    if not paths:
        return xml, None, False
    with open(paths[0], "rb") as fc, open(paths[1], "rb") as fk:
        signed, value = core.sign(xml, territory, fc.read(), fk.read())
    return signed, value, True


def register_alta(inv: Invoice) -> TicketBaiRecord | None:
    if inv.direction != "emitida":
        return None
    territory = applies(inv.user_id)
    if not territory:
        return None
    if TicketBaiRecord.query.filter_by(invoice_id=inv.id, record_type="alta").first():
        return None
    profile = TaxProfile.query.filter_by(user_id=inv.user_id).first()
    settings = UserSettings.query.filter_by(user_id=inv.user_id).first()
    prev = last_record(inv.user_id)
    d = invoice_data(inv, profile, prev, settings)
    rec = TicketBaiRecord(user_id=inv.user_id, invoice_id=inv.id, record_type="alta",
                          chain_seq=(prev.chain_seq + 1) if prev else 1, territorio=territory, nif_emisor=d["nif"],
                          serie=d["serie"], numero=d["numero"], fecha_expedicion=d["fecha"], hora_expedicion=d["hora"],
                          importe_total=core.amt(d["importe"]),
                          prev_signature=(prev.signature_value or "")[:100] if prev else None,
                          environment=(settings.ticketbai_environment if settings else "pruebas") or "pruebas")
    if territory == "navarra":
        payload = json.dumps({k: d[k] for k in ("nif", "serie", "numero", "fecha", "hora")} |
                             {"importe": core.amt(d["importe"])}, ensure_ascii=False, sort_keys=True)
        rec.xml = payload
        rec.signature_value = core.internal_hash(prev.signature_value if prev else None, payload)
        rec.submission_status = "no_aplica"
    else:
        xml = core.alta_xml(d)
        signed, value, ok = _sign(xml, territory)
        rec.xml, rec.signed = signed, ok
        if ok:
            rec.signature_value = value
            rec.tbai_id = core.tbai_identifier(d["nif"], d["fecha"], value)
            rec.qr_url = core.qr_url(territory, rec.tbai_id, d["serie"], d["numero"], core.amt(d["importe"]))
        else:
            rec.submission_status = "sin_firma"
    db.session.add(rec)
    db.session.flush()
    return rec


def register_anulacion(inv: Invoice) -> TicketBaiRecord | None:
    territory = applies(inv.user_id)
    alta = TicketBaiRecord.query.filter_by(invoice_id=inv.id, record_type="alta").first()
    if not territory or not alta:
        return None
    profile = TaxProfile.query.filter_by(user_id=inv.user_id).first()
    settings = UserSettings.query.filter_by(user_id=inv.user_id).first()
    prev = last_record(inv.user_id)
    d = {"nif": alta.nif_emisor, "nombre": profile.nombre_fiscal or "", "serie": alta.serie, "numero": alta.numero,
         "fecha": alta.fecha_expedicion, "software": _software(settings, profile)}
    rec = TicketBaiRecord(user_id=inv.user_id, invoice_id=inv.id, record_type="anulacion",
                          chain_seq=(prev.chain_seq + 1) if prev else 1, territorio=territory, nif_emisor=d["nif"],
                          serie=d["serie"], numero=d["numero"], fecha_expedicion=d["fecha"],
                          hora_expedicion=datetime.now().strftime("%H:%M:%S"), importe_total=alta.importe_total,
                          prev_signature=(prev.signature_value or "")[:100] if prev else None,
                          environment=alta.environment)
    if territory == "navarra":
        rec.xml = json.dumps({"anula": alta.numero, "fecha": alta.fecha_expedicion}, ensure_ascii=False)
        rec.signature_value = core.internal_hash(prev.signature_value if prev else None, rec.xml)
        rec.submission_status = "no_aplica"
    else:
        signed, value, ok = _sign(core.anulacion_xml(d), territory)
        rec.xml, rec.signed, rec.signature_value = signed, ok, value
        if not ok:
            rec.submission_status = "sin_firma"
    db.session.add(rec)
    db.session.flush()
    return rec


def verify_chain(user_id: int) -> dict:
    """Comprueba que cada fichero de alta enlaza con la firma (o huella) del anterior y que el CRC es correcto."""
    rows = TicketBaiRecord.query.filter_by(user_id=user_id).order_by(TicketBaiRecord.chain_seq).all()
    errors = []
    prev = None
    for r in rows:
        if prev and r.chain_seq != prev.chain_seq + 1:
            errors.append(f"Salto en la secuencia antes del registro {r.chain_seq}.")
        expected = (prev.signature_value or "")[:100] if prev else None
        if (r.prev_signature or None) != (expected or None):
            errors.append(f"El registro {r.chain_seq} ({r.numero}) no enlaza con el anterior.")
        if r.territorio == "navarra" and r.signature_value != core.internal_hash(
                prev.signature_value if prev else None, r.xml):
            errors.append(f"La huella interna del registro {r.chain_seq} no coincide: el registro se ha alterado.")
        if r.tbai_id:
            base = r.tbai_id[:-3]
            if f"{core.crc8(base):03d}" != r.tbai_id[-3:]:
                errors.append(f"CRC incorrecto en {r.tbai_id}.")
        prev = r
    return {"ok": not errors, "registros": len(rows), "errores": errors}


def record_dict(r: TicketBaiRecord, with_xml: bool = False) -> dict:
    d = {"id": r.id, "secuencia": r.chain_seq, "tipo": r.record_type, "territorio": r.territorio,
         "factura_id": r.invoice_id, "serie": r.serie, "numero": r.numero, "fecha": r.fecha_expedicion,
         "importe": r.importe_total, "firmado": r.signed, "tbai": r.tbai_id, "qr": r.qr_url,
         "entorno": r.environment, "estado_envio": r.submission_status, "respuesta": r.submission_response,
         "enviado": r.submitted_at.isoformat() if r.submitted_at else None}
    if with_xml:
        d["xml"] = r.xml
    return d


def status(user_id: int) -> dict:
    profile = TaxProfile.query.filter_by(user_id=user_id).first()
    settings = UserSettings.query.filter_by(user_id=user_id).first()
    t = territory_of(profile)
    rows = TicketBaiRecord.query.filter_by(user_id=user_id).all()
    info = {"territorio": t, "aplica_ticketbai": t in core.TBAI_TERRITORIES, "navarra": t == "navarra",
            "certificado_servidor": core.certificate_paths() is not None,
            "licencia": settings.ticketbai_license if settings else None,
            "entorno": settings.ticketbai_environment if settings else "pruebas",
            "registros": len(rows), "sin_firma": len([r for r in rows if r.submission_status == "sin_firma"]),
            "pendientes": len([r for r in rows if r.submission_status == "pendiente"]),
            "rechazados": len([r for r in rows if r.submission_status == "rechazado"]),
            "cadena": verify_chain(user_id)}
    if t in core.TBAI_TERRITORIES:
        terr = core.TERRITORIES[t]
        info.update(hacienda=terr.hacienda, envio="LROE (modelo 140/240)" if terr.via == "lroe" else "Servicio REST",
                    politica_firma=terr.policy_id)
    avisos = []
    if t in core.TBAI_TERRITORIES:
        if not info["certificado_servidor"]:
            avisos.append("El servidor no tiene certificado de firma configurado (TICKETBAI_CERT_PEM y "
                          "TICKETBAI_KEY_PEM): las facturas se registran sin firma ni QR y NO cumplen TicketBAI.")
        if not info["licencia"]:
            avisos.append("Falta la licencia TicketBAI del software (LicenciaTBAI). La da la Hacienda Foral al "
                          "inscribir el software en su registro; sin ella los envíos se rechazan.")
    if t == "navarra":
        avisos.append("Navarra aún no ha publicado la normativa de NaTicket: no hay nada que enviar. La app guarda una "
                      "huella encadenada de cada factura para demostrar que no se ha alterado.")
    info["avisos"] = avisos
    return info
