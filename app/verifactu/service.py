"""Verifactu: registros de facturación encadenados (RD 1007/2023 + Orden HAC/1177/2024).

Implementado:

* Huella SHA-256 (mayúsculas, hex) sobre la cadena oficial ``campo=valor&…``:

  - Alta: IDEmisorFactura, NumSerieFactura, FechaExpedicionFactura, TipoFactura,
    CuotaTotal, ImporteTotal, Huella (anterior), FechaHoraHusoGenRegistro.
  - Anulación: IDEmisorFacturaAnulada, NumSerieFacturaAnulada,
    FechaExpedicionFacturaAnulada, Huella (anterior), FechaHoraHusoGenRegistro.

* Encadenamiento: cada registro incluye la huella del registro anterior del
  mismo obligado tributario (una única cadena por SIF y NIF).
* QR con la URL de cotejo de la AEAT (nif, numserie, fecha, importe).
* XML ``RegistroAlta`` / ``RegistroAnulacion`` conforme a SuministroLR.xsd.
* Inalterabilidad: ver listener en ``models.py`` (no UPDATE/DELETE).

El modo se activa con un único botón en Ajustes (``activate``). Mientras no se
active, las facturas se emiten sin registro Verifactu.
"""
from __future__ import annotations

import hashlib
from datetime import datetime
from decimal import Decimal
from urllib.parse import urlencode
from xml.sax.saxutils import escape

from flask import current_app

from ..extensions import db
from ..models import Invoice, TaxProfile, UserSettings, VerifactuRecord, utcnow

try:
    from zoneinfo import ZoneInfo

    MADRID = ZoneInfo("Europe/Madrid")
except Exception:  # pragma: no cover - zoneinfo always present on 3.9+
    MADRID = None

QR_BASE = {
    "produccion": "https://www2.agenciatributaria.gob.es/wlpl/TIKE-CONT/ValidarQR",
    "pruebas": "https://prewww2.aeat.es/wlpl/TIKE-CONT/ValidarQR",
}
NS_SUM = "https://www2.agenciatributaria.gob.es/static_files/common/internet/dep/aplicaciones/es/aeat/tike/cont/ws/SuministroLR.xsd"
NS_SUM1 = "https://www2.agenciatributaria.gob.es/static_files/common/internet/dep/aplicaciones/es/aeat/tike/cont/ws/SuministroInformacion.xsd"


class VerifactuError(Exception):
    pass


# ---------------------------------------------------------------------------
# Formatting helpers
# ---------------------------------------------------------------------------
def fmt_amount(value) -> str:
    return f"{Decimal(value):.2f}"


def fmt_date(d) -> str:
    return d.strftime("%d-%m-%Y")


def now_with_offset() -> str:
    now = datetime.now(MADRID) if MADRID else datetime.now().astimezone()
    return now.replace(microsecond=0).isoformat()


def hash_alta(nif, num_serie, fecha, tipo, cuota, importe, prev_hash, ts) -> tuple[str, str]:
    raw = (f"IDEmisorFactura={nif.strip()}&NumSerieFactura={num_serie.strip()}&FechaExpedicionFactura={fecha}"
           f"&TipoFactura={tipo}&CuotaTotal={cuota}&ImporteTotal={importe}&Huella={prev_hash}"
           f"&FechaHoraHusoGenRegistro={ts}")
    return hashlib.sha256(raw.encode("utf-8")).hexdigest().upper(), raw


def hash_anulacion(nif, num_serie, fecha, prev_hash, ts) -> tuple[str, str]:
    raw = (f"IDEmisorFacturaAnulada={nif.strip()}&NumSerieFacturaAnulada={num_serie.strip()}"
           f"&FechaExpedicionFacturaAnulada={fecha}&Huella={prev_hash}&FechaHoraHusoGenRegistro={ts}")
    return hashlib.sha256(raw.encode("utf-8")).hexdigest().upper(), raw


def qr_url(nif, num_serie, fecha, importe, environment: str = "produccion") -> str:
    params = urlencode({"nif": nif, "numserie": num_serie, "fecha": fecha, "importe": importe})
    return f"{QR_BASE.get(environment, QR_BASE['produccion'])}?{params}"


# ---------------------------------------------------------------------------
# Chain helpers
# ---------------------------------------------------------------------------
def last_record(user_id: int, environment: str | None = None) -> VerifactuRecord | None:
    """Último registro del usuario; con ``environment``, el último de la cadena de ese entorno.

    Cada entorno (pruebas y producción) tiene su propia cadena de huellas: la AEAT de producción no conoce los
    registros de preproducción, así que el primero de producción no puede encadenarse con ellos. El número de
    secuencia sí es único y correlativo para todos los registros del usuario.
    """
    q = VerifactuRecord.query.filter_by(user_id=user_id)
    if environment:
        q = q.filter_by(environment=environment)
    return q.order_by(VerifactuRecord.chain_seq.desc()).first()


def is_enabled(user_id: int) -> bool:
    """Verifactu es del territorio común (AEAT): en el País Vasco rige TicketBAI y en Navarra su propio sistema."""
    s = UserSettings.query.filter_by(user_id=user_id).first()
    if not (s and s.verifactu_enabled):
        return False
    from ..ticketbai.service import applies

    return applies(user_id) is None


def certificate_authorized(user_id: int) -> bool:
    """¿Ha autorizado el administrador a este titular a remitir con el certificado de la instalación?

    El certificado es uno solo para todos: remitir registros de otro obligado tributario exige que haya otorgado
    su apoderamiento o que exista colaboración social. El administrador lo confirma titular a titular:
    la autorización de una persona no alcanza a sus sociedades ni comunidades de bienes, que son otros obligados
    tributarios y necesitan su propio apoderamiento.
    """
    from ..models import User

    user = db.session.get(User, user_id)
    return bool(user and user.can_use_certificate)


def _whom(user_id: int) -> tuple[str, str]:
    """(«te autorice», «tu»), o («autorice a «Alquileres CB»», «su») si es una sociedad: cada una lleva la suya."""
    from ..models import User
    from ..tenancy import holder_name

    user = db.session.get(User, user_id)
    return (f"autorice a «{holder_name(user)}»", "su") if user and user.is_entity else ("te autorice", "tu")


def production_blockers(user_id: int | None = None) -> list[str]:
    """Lo que falta para que este usuario emita facturas verificables de verdad (entorno de producción)."""
    from .sender import certificate_configured

    cfg = current_app.config
    out = []
    if user_id is not None and not certificate_authorized(user_id):
        whom, whose = _whom(user_id)
        out.append(f"que el administrador {whom} a remitir a la AEAT con el certificado de la instalación "
                   f"(requiere {whose} apoderamiento o colaboración social)")
    if not certificate_configured():
        out.append("el certificado electrónico para remitir los registros a la AEAT (VERIFACTU_CERT_PEM y "
                   "VERIFACTU_KEY_PEM)")
    if not (cfg.get("VERIFACTU_PRODUCER_NIF") or cfg.get("OPERATOR_NIF")):
        out.append("los datos del productor del sistema para la declaración responsable (VERIFACTU_PRODUCER_* u "
                   "OPERATOR_*)")
    return out


def _check_production(user_id: int | None = None) -> None:
    lack = production_blockers(user_id)
    if lack:
        raise VerifactuError("No se puede usar el entorno de producción: una factura con la leyenda VERI*FACTU tiene "
                             "que remitirse a la AEAT y en esta instalación falta " + " y ".join(lack) +
                             ". Pídeselo al administrador o empieza en el entorno de pruebas.")


def activate(user_id: int, environment: str = "pruebas") -> UserSettings:
    """The single switch shown in Settings. Irreversible during the fiscal year."""
    profile = TaxProfile.query.filter_by(user_id=user_id).first()
    if not profile or not profile.nif or not profile.nombre_fiscal:
        raise VerifactuError("Completa tu NIF y nombre fiscal en el perfil antes de activar Verifactu.")
    s = UserSettings.query.filter_by(user_id=user_id).first()
    if s.verifactu_enabled:
        return s
    environment = environment if environment in QR_BASE else "pruebas"
    if environment == "produccion":
        _check_production(user_id)
    s.verifactu_enabled = True
    s.verifactu_enabled_at = utcnow()
    s.verifactu_environment = environment
    return s


def go_live(user_id: int) -> UserSettings:
    """Pasa de pruebas a producción. Las facturas siguientes forman una cadena nueva, la que recibe la AEAT."""
    s = UserSettings.query.filter_by(user_id=user_id).first()
    if not (s and s.verifactu_enabled):
        raise VerifactuError("Verifactu no está activado.")
    if s.verifactu_environment == "produccion":
        return s
    _check_production(user_id)
    s.verifactu_environment = "produccion"
    return s


# ---------------------------------------------------------------------------
# Records
# ---------------------------------------------------------------------------
def producer(profile: TaxProfile) -> tuple[str, str]:
    """(nombre, NIF) del productor del sistema: el configurado (VERIFACTU_PRODUCER_*), si no el titular de la
    instalación (OPERATOR_*) y, solo si no hay ninguno, el propio obligado tributario (desarrollo propio)."""
    cfg = current_app.config
    if cfg.get("VERIFACTU_PRODUCER_NIF"):
        return cfg.get("VERIFACTU_PRODUCER_NAME") or cfg["VERIFACTU_PRODUCER_NIF"], cfg["VERIFACTU_PRODUCER_NIF"]
    if cfg.get("OPERATOR_NIF"):
        return cfg.get("OPERATOR_NAME") or cfg["OPERATOR_NIF"], cfg["OPERATOR_NIF"]
    return profile.nombre_fiscal or "", profile.nif or ""


def _software_xml() -> str:
    cfg = current_app.config
    return (
        "<sum1:SistemaInformatico>"
        "<sum1:NombreRazon>{producer_name}</sum1:NombreRazon>"
        "<sum1:NIF>{producer_nif}</sum1:NIF>"
        f"<sum1:NombreSistemaInformatico>{escape(cfg['VERIFACTU_SOFTWARE_NAME'])}</sum1:NombreSistemaInformatico>"
        f"<sum1:IdSistemaInformatico>{escape(cfg['VERIFACTU_SOFTWARE_ID'])}</sum1:IdSistemaInformatico>"
        f"<sum1:Version>{escape(cfg['VERIFACTU_SOFTWARE_VERSION'])}</sum1:Version>"
        "<sum1:NumeroInstalacion>{installation}</sum1:NumeroInstalacion>"
        "<sum1:TipoUsoPosibleSoloVerifactu>S</sum1:TipoUsoPosibleSoloVerifactu>"
        "<sum1:TipoUsoPosibleMultiOT>S</sum1:TipoUsoPosibleMultiOT>"
        "<sum1:IndicadorMultiplesOT>S</sum1:IndicadorMultiplesOT>"
        "</sum1:SistemaInformatico>"
    )


def _encadenamiento_xml(prev: VerifactuRecord | None) -> str:
    if not prev:
        return "<sum1:Encadenamiento><sum1:PrimerRegistro>S</sum1:PrimerRegistro></sum1:Encadenamiento>"
    return (
        "<sum1:Encadenamiento><sum1:RegistroAnterior>"
        f"<sum1:IDEmisorFactura>{escape(prev.nif_emisor)}</sum1:IDEmisorFactura>"
        f"<sum1:NumSerieFactura>{escape(prev.num_serie)}</sum1:NumSerieFactura>"
        f"<sum1:FechaExpedicionFactura>{prev.fecha_expedicion}</sum1:FechaExpedicionFactura>"
        f"<sum1:Huella>{prev.hash}</sum1:Huella>"
        "</sum1:RegistroAnterior></sum1:Encadenamiento>"
    )


CALIFICACION = {"nacional": "S1", "isp": "S2", "intracomunitaria": "N2", "exportacion": "N2",
                "exenta": "S1", "no_sujeta": "N1"}


def _desglose_xml(inv: Invoice) -> str:
    """Desglose por tipo. Impuesto (lista L1): 01 IVA, 02 IPSI, 03 IGIC. La clave de régimen solo se informa en IVA
    e IGIC (listas L8A y L8B); con IPSI se omite. Ventanilla única: clave 17 y operación no sujeta en España por
    reglas de localización (N2). Exenciones del IGIC sin equivalente en la LIVA (REPEP): E6 «Exenta por otros»
    (FAQ para desarrolladores de Verifactu de la AEAT)."""
    from ..fiscal.indirectos import VERIFACTU_TAX
    from ..fiscal.libros import _calificacion

    tax = inv.tax_kind or "IVA"
    impuesto = f"<sum1:Impuesto>{VERIFACTU_TAX.get(tax, '01')}</sum1:Impuesto>"
    parts = []
    for g in inv.vat_breakdown():
        clave = "" if tax == "IPSI" else "<sum1:ClaveRegimen>{}</sum1:ClaveRegimen>"
        clave_regimen = "02" if inv.operation_kind == "exportacion" else "17" if inv.operation_kind == "oss" else "01"
        # Misma calificación que el libro registro de facturas expedidas (fiscal.libros._calificacion): las
        # exportaciones y las entregas intracomunitarias de BIENES son operaciones exentas (E2, art. 21 LIVA; E5,
        # art. 25 LIVA); N2 queda para los servicios no sujetos por reglas de localización.
        exenta = ""
        if inv.operation_kind == "exenta":
            exenta = "E1" if tax == "IVA" else "E6"
        elif tax == "IVA" and inv.operation_kind in {"intracomunitaria", "exportacion"}:
            exenta = _calificacion(inv)[1]
        if exenta:
            parts.append(
                "<sum1:DetalleDesglose>" + impuesto + clave.format(clave_regimen) +
                f"<sum1:OperacionExenta>{exenta}</sum1:OperacionExenta>"
                f"<sum1:BaseImponibleOimporteNoSujeto>{fmt_amount(g['base'])}</sum1:BaseImponibleOimporteNoSujeto>"
                "</sum1:DetalleDesglose>")
            continue
        if inv.operation_kind == "oss":
            calif = "N2"
        elif tax == "IVA" and inv.operation_kind == "no_sujeta":
            calif = _calificacion(inv)[0]  # N2 si el cliente es de fuera de España (localización), N1 en otro caso
        else:
            calif = CALIFICACION.get(inv.operation_kind, "S1")
        body = ("<sum1:DetalleDesglose>" + impuesto + clave.format(clave_regimen) +
                f"<sum1:CalificacionOperacion>{calif}</sum1:CalificacionOperacion>")
        if calif == "S1":
            body += f"<sum1:TipoImpositivo>{fmt_amount(g['rate'])}</sum1:TipoImpositivo>"
        amount = Decimal(g["base"]) + (Decimal(g["vat"]) if inv.operation_kind == "oss" else Decimal("0"))
        body += f"<sum1:BaseImponibleOimporteNoSujeto>{fmt_amount(amount)}</sum1:BaseImponibleOimporteNoSujeto>"
        if calif == "S1":
            body += f"<sum1:CuotaRepercutida>{fmt_amount(g['vat'])}</sum1:CuotaRepercutida>"
            if g["surcharge"]:
                body += (f"<sum1:TipoRecargoEquivalencia>{fmt_amount(g['surcharge_rate'])}</sum1:TipoRecargoEquivalencia>"
                         f"<sum1:CuotaRecargoEquivalencia>{fmt_amount(g['surcharge'])}</sum1:CuotaRecargoEquivalencia>")
        body += "</sum1:DetalleDesglose>"
        parts.append(body)
    return "<sum1:Desglose>" + "".join(parts) + "</sum1:Desglose>"


def _alta_xml(inv: Invoice, profile: TaxProfile, prev: VerifactuRecord | None, fields: dict) -> str:
    dest = ""
    if inv.contact_nif and inv.invoice_type not in {"F2", "R5"}:
        if (inv.contact_country or "ES") == "ES":
            dest = ("<sum1:Destinatarios><sum1:IDDestinatario>"
                    f"<sum1:NombreRazon>{escape(inv.contact_name or '')}</sum1:NombreRazon>"
                    f"<sum1:NIF>{escape(inv.contact_nif)}</sum1:NIF>"
                    "</sum1:IDDestinatario></sum1:Destinatarios>")
        else:
            dest = ("<sum1:Destinatarios><sum1:IDDestinatario>"
                    f"<sum1:NombreRazon>{escape(inv.contact_name or '')}</sum1:NombreRazon>"
                    f"<sum1:IDOtro><sum1:CodigoPais>{escape(inv.contact_country)}</sum1:CodigoPais>"
                    f"<sum1:IDType>02</sum1:IDType><sum1:ID>{escape(inv.contact_nif)}</sum1:ID></sum1:IDOtro>"
                    "</sum1:IDDestinatario></sum1:Destinatarios>")
    rect = ""
    if inv.invoice_type.startswith("R"):
        rect = "<sum1:TipoRectificativa>I</sum1:TipoRectificativa>"
        if inv.rectified_invoice:
            ri = inv.rectified_invoice
            rect += ("<sum1:FacturasRectificadas><sum1:IDFacturaRectificada>"
                     f"<sum1:IDEmisorFactura>{escape(profile.nif)}</sum1:IDEmisorFactura>"
                     f"<sum1:NumSerieFactura>{escape(ri.number or '')}</sum1:NumSerieFactura>"
                     f"<sum1:FechaExpedicionFactura>{fmt_date(ri.issue_date)}</sum1:FechaExpedicionFactura>"
                     "</sum1:IDFacturaRectificada></sum1:FacturasRectificadas>")
    descripcion = escape((inv.concept or (inv.lines[0].description if inv.lines else "Factura"))[:500])
    return (
        f'<sum:RegistroFactura><sum1:RegistroAlta xmlns:sum1="{NS_SUM1}">'
        "<sum1:IDVersion>1.0</sum1:IDVersion>"
        "<sum1:IDFactura>"
        f"<sum1:IDEmisorFactura>{escape(fields['nif'])}</sum1:IDEmisorFactura>"
        f"<sum1:NumSerieFactura>{escape(fields['num_serie'])}</sum1:NumSerieFactura>"
        f"<sum1:FechaExpedicionFactura>{fields['fecha']}</sum1:FechaExpedicionFactura>"
        "</sum1:IDFactura>"
        f"<sum1:NombreRazonEmisor>{escape(profile.nombre_fiscal or '')}</sum1:NombreRazonEmisor>"
        f"<sum1:TipoFactura>{fields['tipo']}</sum1:TipoFactura>{rect}"
        f"<sum1:DescripcionOperacion>{descripcion}</sum1:DescripcionOperacion>"
        f"{dest}{_desglose_xml(inv)}"
        f"<sum1:CuotaTotal>{fields['cuota']}</sum1:CuotaTotal>"
        f"<sum1:ImporteTotal>{fields['importe']}</sum1:ImporteTotal>"
        f"{_encadenamiento_xml(prev)}"
        + _software_xml().format(producer_name=escape(producer(profile)[0]), producer_nif=escape(producer(profile)[1]),
                                 installation=str(profile.user_id).zfill(4))
        + f"<sum1:FechaHoraHusoGenRegistro>{fields['ts']}</sum1:FechaHoraHusoGenRegistro>"
        "<sum1:TipoHuella>01</sum1:TipoHuella>"
        f"<sum1:Huella>{fields['hash']}</sum1:Huella>"
        "</sum1:RegistroAlta></sum:RegistroFactura>"
    )


def register_alta(inv: Invoice) -> VerifactuRecord | None:
    """Create the RegistroAlta for an issued invoice (only if Verifactu is enabled)."""
    if inv.direction != "emitida" or not is_enabled(inv.user_id):
        return None
    if any(r.record_type == "alta" for r in inv.verifactu_records):
        return None  # already registered
    profile = TaxProfile.query.filter_by(user_id=inv.user_id).first()
    settings = UserSettings.query.filter_by(user_id=inv.user_id).first()
    prev = last_record(inv.user_id, settings.verifactu_environment)
    seq = getattr(last_record(inv.user_id), "chain_seq", 0) + 1
    cuota = Decimal(inv.vat_total) + Decimal(inv.surcharge_total)
    # ImporteTotal = base + cuotas (sin restar la retención de IRPF)
    importe = Decimal(inv.base_total) + cuota
    if inv.operation_kind == "oss":
        # Ventanilla única: en España la operación no está sujeta (N2); el IVA del otro Estado miembro forma parte del
        # importe no sujeto y no es cuota repercutida española.
        cuota = Decimal("0")
    fields = {
        "nif": profile.nif.strip().upper(), "num_serie": inv.number, "fecha": fmt_date(inv.issue_date),
        "tipo": inv.invoice_type, "cuota": fmt_amount(cuota), "importe": fmt_amount(importe),
        "prev": prev.hash if prev else "", "ts": now_with_offset(),
    }
    fields["hash"], raw = hash_alta(fields["nif"], fields["num_serie"], fields["fecha"], fields["tipo"],
                                    fields["cuota"], fields["importe"], fields["prev"], fields["ts"])
    rec = VerifactuRecord(
        user_id=inv.user_id, invoice_id=inv.id, record_type="alta",
        chain_seq=seq,
        nif_emisor=fields["nif"], num_serie=fields["num_serie"], fecha_expedicion=fields["fecha"],
        tipo_factura=fields["tipo"], cuota_total=fields["cuota"], importe_total=fields["importe"],
        prev_hash=fields["prev"], fecha_hora_huso=fields["ts"], hash=fields["hash"], hash_input=raw,
        xml_payload=_alta_xml(inv, profile, prev, fields),
        qr_url=qr_url(fields["nif"], fields["num_serie"], fields["fecha"], fields["importe"],
                      settings.verifactu_environment),
        environment=settings.verifactu_environment,
    )
    db.session.add(rec)
    return rec


def register_anulacion(inv: Invoice) -> VerifactuRecord | None:
    if inv.direction != "emitida" or not is_enabled(inv.user_id):
        return None
    alta = next((r for r in inv.verifactu_records if r.record_type == "alta"), None)
    if not alta:
        return None
    profile = TaxProfile.query.filter_by(user_id=inv.user_id).first()
    # La anulación va a la cadena del entorno en el que se dio de alta la factura (allí es donde consta).
    prev = last_record(inv.user_id, alta.environment)
    seq = getattr(last_record(inv.user_id), "chain_seq", 0) + 1
    ts = now_with_offset()
    h, raw = hash_anulacion(alta.nif_emisor, alta.num_serie, alta.fecha_expedicion, prev.hash if prev else "", ts)
    xml = (
        f'<sum:RegistroFactura><sum1:RegistroAnulacion xmlns:sum1="{NS_SUM1}">'
        "<sum1:IDVersion>1.0</sum1:IDVersion><sum1:IDFactura>"
        f"<sum1:IDEmisorFacturaAnulada>{escape(alta.nif_emisor)}</sum1:IDEmisorFacturaAnulada>"
        f"<sum1:NumSerieFacturaAnulada>{escape(alta.num_serie)}</sum1:NumSerieFacturaAnulada>"
        f"<sum1:FechaExpedicionFacturaAnulada>{alta.fecha_expedicion}</sum1:FechaExpedicionFacturaAnulada>"
        "</sum1:IDFactura>" + _encadenamiento_xml(prev)
        + _software_xml().format(producer_name=escape(producer(profile)[0]), producer_nif=escape(producer(profile)[1]),
                                 installation=str(profile.user_id).zfill(4))
        + f"<sum1:FechaHoraHusoGenRegistro>{ts}</sum1:FechaHoraHusoGenRegistro>"
        f"<sum1:TipoHuella>01</sum1:TipoHuella><sum1:Huella>{h}</sum1:Huella>"
        "</sum1:RegistroAnulacion></sum:RegistroFactura>"
    )
    rec = VerifactuRecord(
        user_id=inv.user_id, invoice_id=inv.id, record_type="anulacion",
        chain_seq=seq, nif_emisor=alta.nif_emisor, num_serie=alta.num_serie,
        fecha_expedicion=alta.fecha_expedicion, prev_hash=prev.hash if prev else "", fecha_hora_huso=ts,
        hash=h, hash_input=raw, xml_payload=xml, environment=alta.environment,
    )
    db.session.add(rec)
    return rec


def verify_chain(user_id: int) -> dict:
    """Recompute every hash and check the links. Returns a report."""
    records = VerifactuRecord.query.filter_by(user_id=user_id).order_by(VerifactuRecord.chain_seq).all()
    errors = []
    last_hash: dict[str, str] = {}  # una cadena por entorno (pruebas / producción)
    for i, r in enumerate(records, start=1):
        if r.chain_seq != i:
            errors.append(f"Salto en la secuencia: se esperaba {i} y aparece {r.chain_seq}.")
        if r.prev_hash != last_hash.get(r.environment, ""):
            errors.append(f"Registro {r.chain_seq}: la huella anterior no coincide (cadena rota).")
        if r.record_type == "alta":
            h, _ = hash_alta(r.nif_emisor, r.num_serie, r.fecha_expedicion, r.tipo_factura, r.cuota_total,
                             r.importe_total, r.prev_hash, r.fecha_hora_huso)
        else:
            h, _ = hash_anulacion(r.nif_emisor, r.num_serie, r.fecha_expedicion, r.prev_hash, r.fecha_hora_huso)
        if h != r.hash:
            errors.append(f"Registro {r.chain_seq}: la huella recalculada no coincide (datos alterados).")
        last_hash[r.environment] = r.hash
    return {"total": len(records), "ok": not errors, "errors": errors,
            "last_hash": records[-1].hash if records else None}


def build_envelope(records: list[VerifactuRecord], profile: TaxProfile) -> str:
    """SOAP envelope for RegFactuSistemaFacturacion (max. 1.000 registros)."""
    body = "".join(r.xml_payload for r in records)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" '
        f'xmlns:sum="{NS_SUM}" xmlns:sum1="{NS_SUM1}">'
        "<soapenv:Header/><soapenv:Body><sum:RegFactuSistemaFacturacion>"
        "<sum:Cabecera><sum1:ObligadoEmision>"
        f"<sum1:NombreRazon>{escape(profile.nombre_fiscal or '')}</sum1:NombreRazon>"
        f"<sum1:NIF>{escape(profile.nif)}</sum1:NIF>"
        "</sum1:ObligadoEmision></sum:Cabecera>"
        f"{body}</sum:RegFactuSistemaFacturacion></soapenv:Body></soapenv:Envelope>"
    )
