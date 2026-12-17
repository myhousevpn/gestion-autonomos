"""TicketBAI (País Vasco): fichero XML, firma XAdES-EPES, identificador TBAI con CRC-8 y código QR.

Especificaciones oficiales (ver «Fuentes oficiales», área TicketBAI):
* Estructura del fichero: «TicketBAI: especificaciones técnicas y funcionales» (IDVersionTBAI 1.2).
* Identificador y QR: Anexo V de la Diputación Foral de Álava (mismo algoritmo en los tres territorios).
* Firma: política de firma TicketBAI 1.0 y especificaciones de firma de cada Diputación (XAdES-EPES enveloped).

Este módulo no toca la base de datos: genera, firma y calcula. ``service.py`` guarda los registros.
"""
from __future__ import annotations

import base64
import hashlib
import os
from dataclasses import dataclass
from decimal import Decimal
from urllib.parse import quote
from xml.sax.saxutils import escape

NS_ALTA = "urn:ticketbai:emision"
NS_ANULA = "urn:ticketbai:anulacion"
VERSION = "1.2"


@dataclass(frozen=True)
class Territory:
    code: str
    name: str
    hacienda: str
    qr_base: str
    policy_id: str
    policy_hash: str  # SHA-256 en base64 del documento de política (lo publica cada Diputación)
    endpoints: dict  # entorno → {"alta": url, "anulacion": url}
    via: str  # rest | lroe
    sources: tuple


TERRITORIES = {
    "araba": Territory(
        "araba", "Álava / Araba", "Hacienda Foral de Álava", "https://ticketbai.araba.eus/tbai/qrtbai/",
        "https://ticketbai.araba.eus/tbai/sinadura/", "4Vk3uExj7tGn9DyUCPDsV9HRmK6KZfYdRiW3StOjcQA=",
        {"pruebas": {"alta": "https://pruebas-ticketbai.araba.eus/TicketBAI/v1/facturas/",
                     "anulacion": "https://pruebas-ticketbai.araba.eus/TicketBAI/v1/anulaciones/"},
         "produccion": {"alta": "https://ticketbai.araba.eus/TicketBAI/v1/facturas/",
                        "anulacion": "https://ticketbai.araba.eus/TicketBAI/v1/anulaciones/"}},
        "rest", ("ticketbai-codigo-qr", "ticketbai-firma-araba", "araba-cuestiones-2026")),
    "bizkaia": Territory(
        "bizkaia", "Bizkaia", "Hacienda Foral de Bizkaia", "https://batuz.eus/QRTBAI/",
        "https://www.batuz.eus/fitxategiak/batuz/ticketbai/sinadura_elektronikoaren_zehaztapenak_especificaciones_de_la_firma_electronica_v1_0.pdf",
        "Quzn98x3PMbSHwbUzaj5f5KOpiH0u8bvmwbbbNkO9Es=",
        {"pruebas": {"lroe": "https://pruebas-ticketbai.bizkaia.eus/N3B4000M/aurkezpena"},
         "produccion": {"lroe": "https://sarrerak.bizkaia.eus/N3B4000M/aurkezpena"}},
        "lroe", ("batuz", "bizkaia-modelos", "bizkaia-calendario-2026")),
    "gipuzkoa": Territory(
        "gipuzkoa", "Gipuzkoa", "Hacienda Foral de Gipuzkoa", "https://tbai.egoitza.gipuzkoa.eus/qr/",
        "https://www.gipuzkoa.eus/ticketbai/sinadura", "6NrKAm60o7u62FUQwzZew24ra2ve9PRQYwC21AM6In0=",
        {"pruebas": {"alta": "https://tbai-prep.egoitza.gipuzkoa.eus/WAS/HACI/HTBRecepcionFacturasWEB/rest/recepcionFacturas/alta",
                     "anulacion": "https://tbai-prep.egoitza.gipuzkoa.eus/WAS/HACI/HTBRecepcionFacturasWEB/rest/recepcionFacturas/anulacion"},
         "produccion": {"alta": "https://tbai-z.egoitza.gipuzkoa.eus/sarrerak/alta",
                        "anulacion": "https://tbai-z.egoitza.gipuzkoa.eus/sarrerak/baja"}},
        "rest", ("ticketbai-firma-gipuzkoa", "ticketbai-envio-gipuzkoa", "gipuzkoa-303-2027")),
}
TBAI_TERRITORIES = set(TERRITORIES)


def policy_hash(code: str) -> str:
    """Hash de la política: se puede sobrescribir con TICKETBAI_POLICY_HASH_<TERRITORIO> si la Diputación lo cambia."""
    return os.environ.get(f"TICKETBAI_POLICY_HASH_{code.upper()}") or TERRITORIES[code].policy_hash


# ---------------------------------------------------------------------------
# CRC-8 e identificador
# ---------------------------------------------------------------------------
def crc8(data: str) -> int:
    """CRC-8 (polinomio 0x07, valor inicial 0, sin reflexión ni XOR final) sobre los bytes UTF-8."""
    crc = 0
    for byte in data.encode("utf-8"):
        crc ^= byte
        for _ in range(8):
            crc = ((crc << 1) ^ 0x07) & 0xFF if crc & 0x80 else (crc << 1) & 0xFF
    return crc


def tbai_identifier(nif: str, fecha_ddmmaaaa: str, signature_value: str) -> str:
    """``TBAI-NIF-DDMMAA-13 primeros caracteres de la firma-CRC`` (39 caracteres)."""
    nif = nif.strip().upper()
    if len(nif) != 9:
        raise ValueError("El NIF del emisor debe tener 9 caracteres.")
    d, m, y = fecha_ddmmaaaa.split("-")
    base = f"TBAI-{nif}-{d}{m}{y[-2:]}-{signature_value[:13]}-"
    return f"{base}{crc8(base):03d}"


def qr_url(territory: str, tbai_id: str, serie: str, numero: str, importe: str) -> str:
    base = TERRITORIES[territory].qr_base
    url = (f"{base}?id={quote(tbai_id, safe='')}&s={quote(serie or '', safe='')}&nf={quote(numero, safe='')}"
           f"&i={quote(importe, safe='')}")
    return f"{url}&cr={crc8(url):03d}"


# ---------------------------------------------------------------------------
# XML
# ---------------------------------------------------------------------------
def amt(v) -> str:
    return f"{Decimal(v or 0).quantize(Decimal('0.01')):.2f}"


def _e(v) -> str:
    return escape(str(v or ""))


def _id_destinatario(nif: str, name: str, country: str, cp: str | None = None, address: str | None = None) -> str:
    extra = (f"<CodigoPostal>{_e(cp)}</CodigoPostal>" if cp else "") + \
            (f"<Direccion>{_e(address[:250])}</Direccion>" if address else "")
    if (country or "ES") == "ES":
        return (f"<IDDestinatario><NIF>{_e(nif)}</NIF><ApellidosNombreRazonSocial>{_e(name[:120])}"
                f"</ApellidosNombreRazonSocial>{extra}</IDDestinatario>")
    return (f"<IDDestinatario><IDOtro><CodigoPais>{_e(country)}</CodigoPais><IDType>02</IDType><ID>{_e(nif)}</ID>"
            f"</IDOtro><ApellidosNombreRazonSocial>{_e(name[:120])}</ApellidosNombreRazonSocial>{extra}</IDDestinatario>")


def _sujeta_no_exenta(groups, tipo="S1") -> str:
    det = ""
    for g in groups:
        det += f"<DetalleIVA><BaseImponible>{amt(g['base'])}</BaseImponible>"
        if tipo == "S1":
            det += f"<TipoImpositivo>{amt(g['rate'])}</TipoImpositivo><CuotaImpuesto>{amt(g['vat'])}</CuotaImpuesto>"
            if g.get("surcharge"):
                det += (f"<TipoRecargoEquivalencia>{amt(g['surcharge_rate'])}</TipoRecargoEquivalencia>"
                        f"<CuotaRecargoEquivalencia>{amt(g['surcharge'])}</CuotaRecargoEquivalencia>")
        else:
            det += "<TipoImpositivo>0.00</TipoImpositivo><CuotaImpuesto>0.00</CuotaImpuesto>"
        det += "</DetalleIVA>"
    return (f"<Sujeta><NoExenta><DetalleNoExenta><TipoNoExenta>{tipo}</TipoNoExenta><DesgloseIVA>{det}</DesgloseIVA>"
            "</DetalleNoExenta></NoExenta></Sujeta>")


def _desglose_bloque(kind: str, groups, is_service: bool) -> str:
    total = sum((Decimal(g["base"]) for g in groups), Decimal("0"))
    if kind == "oss":  # ventanilla única: no sujeta por reglas de localización (el IVA del otro país forma parte)
        total += sum((Decimal(g.get("vat", g.get("cuota", 0)) or 0) for g in groups), Decimal("0"))
        return f"<NoSujeta><DetalleNoSujeta><Causa>RL</Causa><Importe>{amt(total)}</Importe></DetalleNoSujeta></NoSujeta>"
    if kind == "nacional":
        return _sujeta_no_exenta(groups, "S1")
    if kind == "isp":
        return _sujeta_no_exenta(groups, "S2")
    if kind == "exenta":
        causa = "E1"
    elif kind == "exportacion":
        if is_service:
            return f"<NoSujeta><DetalleNoSujeta><Causa>RL</Causa><Importe>{amt(total)}</Importe></DetalleNoSujeta></NoSujeta>"
        causa = "E2"
    elif kind == "intracomunitaria":
        if is_service:
            return f"<NoSujeta><DetalleNoSujeta><Causa>RL</Causa><Importe>{amt(total)}</Importe></DetalleNoSujeta></NoSujeta>"
        causa = "E5"
    else:  # no_sujeta
        return f"<NoSujeta><DetalleNoSujeta><Causa>OT</Causa><Importe>{amt(total)}</Importe></DetalleNoSujeta></NoSujeta>"
    return (f"<Sujeta><Exenta><DetalleExenta><CausaExencion>{causa}</CausaExencion><BaseImponible>{amt(total)}"
            "</BaseImponible></DetalleExenta></Exenta></Sujeta>")


def alta_xml(d: dict) -> str:
    """XML sin firmar del fichero de alta. ``d`` lo prepara ``service.invoice_data``."""
    dest = ""
    if d.get("dest_nif"):
        dest = "<Destinatarios>" + _id_destinatario(d["dest_nif"], d.get("dest_name", ""), d.get("dest_country", "ES"),
                                                    d.get("dest_cp"), d.get("dest_address")) + "</Destinatarios>"
    rect = ""
    if d.get("rectificativa"):
        r = d["rectificativa"]
        rect = (f"<FacturaRectificativa><Codigo>{_e(r['codigo'])}</Codigo><Tipo>I</Tipo></FacturaRectificativa>"
                "<FacturasRectificadasSustituidas><IDFacturaRectificadaSustituida>"
                + (f"<SerieFactura>{_e(r['serie'])}</SerieFactura>" if r.get("serie") else "")
                + f"<NumFactura>{_e(r['numero'])}</NumFactura><FechaExpedicionFactura>{r['fecha']}</FechaExpedicionFactura>"
                "</IDFacturaRectificadaSustituida></FacturasRectificadasSustituidas>")
    lines = "".join(
        f"<IDDetalleFactura><DescripcionDetalle>{_e(ln['descripcion'][:250])}</DescripcionDetalle>"
        f"<Cantidad>{amt(ln['cantidad'])}</Cantidad><ImporteUnitario>{amt(ln['precio'])}</ImporteUnitario>"
        f"<Descuento>{amt(ln['descuento'])}</Descuento><ImporteTotal>{amt(ln['total'])}</ImporteTotal></IDDetalleFactura>"
        for ln in d["lineas"])
    groups = d["desglose"]
    foreign = bool(d.get("dest_nif")) and (d.get("dest_country") or "ES") != "ES"
    bloque = _desglose_bloque(d["operacion"], groups, d.get("servicio", True))
    if foreign:
        tag = "PrestacionServicios" if d.get("servicio", True) else "Entrega"
        desglose = f"<DesgloseTipoOperacion><{tag}>{bloque}</{tag}></DesgloseTipoOperacion>"
    else:
        desglose = f"<DesgloseFactura>{bloque}</DesgloseFactura>"
    retencion = f"<RetencionSoportada>{amt(d['retencion'])}</RetencionSoportada>" if Decimal(d.get("retencion") or 0) else ""
    fecha_op = f"<FechaOperacion>{d['fecha_operacion']}</FechaOperacion>" if d.get("fecha_operacion") else ""
    prev = ""
    if d.get("prev"):
        p = d["prev"]
        prev = ("<EncadenamientoFacturaAnterior>"
                + (f"<SerieFacturaAnterior>{_e(p['serie'])}</SerieFacturaAnterior>" if p.get("serie") else "")
                + f"<NumFacturaAnterior>{_e(p['numero'])}</NumFacturaAnterior>"
                f"<FechaExpedicionFacturaAnterior>{p['fecha']}</FechaExpedicionFacturaAnterior>"
                f"<SignatureValueFirmaFacturaAnterior>{_e(p['firma'][:100])}</SignatureValueFirmaFacturaAnterior>"
                "</EncadenamientoFacturaAnterior>")
    return (
        f'<T:TicketBai xmlns:T="{NS_ALTA}">'
        f"<Cabecera><IDVersionTBAI>{VERSION}</IDVersionTBAI></Cabecera>"
        f"<Sujetos><Emisor><NIF>{_e(d['nif'])}</NIF><ApellidosNombreRazonSocial>{_e(d['nombre'][:120])}"
        f"</ApellidosNombreRazonSocial></Emisor>{dest}<VariosDestinatarios>N</VariosDestinatarios>"
        "<EmitidaPorTercerosODestinatario>N</EmitidaPorTercerosODestinatario></Sujetos>"
        "<Factura><CabeceraFactura>"
        + (f"<SerieFactura>{_e(d['serie'])}</SerieFactura>" if d.get("serie") else "")
        + f"<NumFactura>{_e(d['numero'])}</NumFactura><FechaExpedicionFactura>{d['fecha']}</FechaExpedicionFactura>"
        f"<HoraExpedicionFactura>{d['hora']}</HoraExpedicionFactura>"
        f"<FacturaSimplificada>{'S' if d.get('simplificada') else 'N'}</FacturaSimplificada>{rect}</CabeceraFactura>"
        f"<DatosFactura>{fecha_op}<DescripcionFactura>{_e(d['descripcion'][:250])}</DescripcionFactura>"
        f"<DetallesFactura>{lines}</DetallesFactura><ImporteTotalFactura>{amt(d['importe'])}</ImporteTotalFactura>"
        f"{retencion}<Claves><IDClave><ClaveRegimenIvaOpTrascendencia>{d.get('clave_regimen', '01')}"
        "</ClaveRegimenIvaOpTrascendencia></IDClave></Claves></DatosFactura>"
        f"<TipoDesglose>{desglose}</TipoDesglose></Factura>"
        f"<HuellaTBAI>{prev}{_software(d)}</HuellaTBAI>"
        "</T:TicketBai>"
    )


def _software(d: dict) -> str:
    s = d["software"]
    return (f"<Software><LicenciaTBAI>{_e(s['licencia'])}</LicenciaTBAI><EntidadDesarrolladora><NIF>{_e(s['nif'])}"
            f"</NIF></EntidadDesarrolladora><Nombre>{_e(s['nombre'])}</Nombre><Version>{_e(s['version'])}</Version>"
            "</Software>")


def anulacion_xml(d: dict) -> str:
    return (
        f'<T:AnulaTicketBai xmlns:T="{NS_ANULA}">'
        f"<Cabecera><IDVersionTBAI>{VERSION}</IDVersionTBAI></Cabecera>"
        f"<IDFactura><Emisor><NIF>{_e(d['nif'])}</NIF><ApellidosNombreRazonSocial>{_e(d['nombre'][:120])}"
        "</ApellidosNombreRazonSocial></Emisor><CabeceraFactura>"
        + (f"<SerieFactura>{_e(d['serie'])}</SerieFactura>" if d.get("serie") else "")
        + f"<NumFactura>{_e(d['numero'])}</NumFactura><FechaExpedicionFactura>{d['fecha']}</FechaExpedicionFactura>"
        "</CabeceraFactura></IDFactura>"
        f"<HuellaTBAI>{_software(d)}</HuellaTBAI></T:AnulaTicketBai>"
    )


# ---------------------------------------------------------------------------
# Firma
# ---------------------------------------------------------------------------
def certificate_paths() -> tuple[str, str] | None:
    """Certificado del servidor para firmar y enviar (variables de entorno; la app no guarda certificados)."""
    try:
        from flask import current_app

        cfg = current_app.config
    except RuntimeError:  # fuera de la app (scripts)
        cfg = os.environ
    cert = cfg.get("TICKETBAI_CERT_PEM") or cfg.get("VERIFACTU_CERT_PEM")
    key = cfg.get("TICKETBAI_KEY_PEM") or cfg.get("VERIFACTU_KEY_PEM")
    if cert and key and os.path.exists(cert) and os.path.exists(key):
        return cert, key
    return None


def sign(xml: str, territory: str, cert_pem: bytes, key_pem: bytes) -> tuple[str, str]:
    """Firma XAdES-EPES enveloped con la política del territorio. Devuelve (xml firmado, SignatureValue)."""
    from lxml import etree
    from signxml import DigestAlgorithm, SignatureMethod, methods
    from signxml.xades import XAdESSignaturePolicy, XAdESSigner

    t = TERRITORIES[territory]
    policy = XAdESSignaturePolicy(Identifier=t.policy_id, Description="Política de firma TicketBAI",
                                  DigestMethod=DigestAlgorithm.SHA256, DigestValue=policy_hash(territory))
    signer = XAdESSigner(signature_policy=policy, claimed_roles=None, method=methods.enveloped,
                         signature_algorithm=SignatureMethod.RSA_SHA256, digest_algorithm=DigestAlgorithm.SHA256,
                         c14n_algorithm="http://www.w3.org/TR/2001/REC-xml-c14n-20010315")
    root = etree.fromstring(xml.encode("utf-8"))
    signed = signer.sign(root, key=key_pem, cert=cert_pem.decode() if isinstance(cert_pem, bytes) else cert_pem)
    sv = signed.find(".//{http://www.w3.org/2000/09/xmldsig#}SignatureValue")
    value = "".join((sv.text or "").split())
    return etree.tostring(signed, encoding="UTF-8", xml_declaration=True).decode("utf-8"), value


def internal_hash(previous: str | None, payload: str) -> str:
    """Huella interna (Navarra, mientras no exista NaTicket): SHA-256 de la huella anterior + datos de la factura."""
    return base64.b64encode(hashlib.sha256(((previous or "") + payload).encode("utf-8")).digest()).decode()
