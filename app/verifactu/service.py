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
import re
import secrets
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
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


def production_blockers() -> list[str]:
    """Lo que falta en la instalación para emitir facturas verificables de verdad (entorno de producción)."""
    from .sender import certificate_configured

    cfg = current_app.config
    out = []
    if not certificate_configured():
        out.append("el certificado electrónico para remitir los registros a la AEAT" + (
            " (súbelo en Ajustes → Verifactu → Certificado)" if cfg.get("LOCAL_MODE") else
            " (VERIFACTU_CERT_PEM y VERIFACTU_KEY_PEM)"))
    else:
        from .certificado import leer_instalado

        info = leer_instalado() or {}
        if info.get("error") or info.get("caducado"):
            out.append("un certificado electrónico válido (" + (info.get("error") or
                                                                f"el actual caducó el {info['valido_hasta']}") + ")")
    if not (cfg.get("VERIFACTU_PRODUCER_NIF") or cfg.get("OPERATOR_NIF")):
        out.append("los datos del productor del sistema para la declaración responsable (VERIFACTU_PRODUCER_* u "
                   "OPERATOR_*)")
    return out


def _check_production() -> None:
    lack = production_blockers()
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
        _check_production()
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
    _check_production()
    s.verifactu_environment = "produccion"
    return s


# ---------------------------------------------------------------------------
# Datos del registro: textos, identificadores y claves (listas L7, L8A, L8B, L9 y L10)
# ---------------------------------------------------------------------------
# Caracteres que no admite XML 1.0 (y los de control, que la AEAT rechaza en texto libre).
_NO_XML = re.compile("[\x00-\x1f\x7f\ud800-\udfff\ufffe\uffff]")
# NumSerieFactura: ASCII imprimible (32-126) sin « " ' < > = » (validación 3.1.3.1 de la AEAT).
_NUM_SERIE_OK = re.compile(r"[ !#-&(-;?-~]{1,60}")
# Fecha mínima de expedición que admite la AEAT: entrada en vigor de la Orden HAC/1177/2024.
FECHA_MINIMA = date(2024, 10, 28)

# Códigos de país de la lista CountryType2 del XSD (SuministroInformacion.xsd).
PAISES_XSD = frozenset((  # noqa: SIM905
    "AF AL DE AD AO AI AQ AG SA DZ AR AM AW AU AT AZ BS BH BD BB BE BZ BJ BM BY BO BA BW BV BR BN BG BF BI BT CV KY "
    "KH CM CA CF CC CO KM CG CD CK KP KR CI CR HR CU TD CZ CL CN CY CW DK DM DO EC EG AE ER SK SI ES US EE ET FO PH "
    "FI FJ FR GA GM GE GS GH GI GD GR GL GU GT GG GN GQ GW GY HT HM HN HK HU IN ID IR IQ IE IM IS IL IT JM JP JE JO "
    "KZ KE KG KI KW LA LS LV LB LR LY LI LT LU XG MO MK MG MY MW MV ML MT FK MP MA MH MU MR YT UM MX FM MD MC MN ME "
    "MS MZ MM NA NR CX NP NI NE NG NU NF NO NC NZ IO OM NL BQ PK PW PA PG PY PE PN PF PL PT PR QA GB RW RO RU RE SB "
    "SV WS AS KN SM SX PM VC SH LC ST SN RS SC SL SG SY SO LK SZ ZA SD SS SE CH SR TH TW TZ TJ PS TF TL TG TK TO TT "
    "TN TC TM TR TV UA UG UY UZ VU VA VE VN VG VI WF YE DJ ZM ZW QU XB XU XN").split())

# Estructura del NIF-IVA de cada Estado miembro (nota 1 del documento de validaciones de la AEAT), sin el prefijo.
_NIF_IVA = {
    "DE": r"\d{9}", "AT": r"[0-9A-Z]{9}", "BE": r"\d{10}", "CY": r"[0-9A-Z]{9}", "CZ": r"\d{8,10}", "HR": r"\d{11}",
    "DK": r"\d{8}", "SK": r"\d{10}", "SI": r"\d{8}", "EE": r"\d{9}", "FI": r"\d{8}", "FR": r"[0-9A-Z]{11}",
    "EL": r"\d{9}", "NL": r"[0-9A-Z]{12}", "HU": r"\d{8}", "IT": r"\d{11}", "IE": r"[0-9A-Z]{8,9}", "LV": r"\d{11}",
    "LT": r"\d{9}|\d{12}", "LU": r"\d{8}", "MT": r"\d{8}", "PL": r"\d{10}", "PT": r"\d{9}", "SE": r"\d{12}",
    "BG": r"\d{9,10}", "RO": r"[1-9]\d{1,9}",
}

# Tipos de recargo de equivalencia admitidos para cada tipo de IVA (art. 161 LIVA; validación 15.3 de la AEAT).
RECARGO_POR_TIPO = {Decimal(21): {Decimal("5.2"), Decimal("1.75")}, Decimal(10): {Decimal("1.4")},
                    Decimal(4): {Decimal("0.5")}, Decimal(0): {Decimal(0)}}


def texto(value, limit: int) -> str:
    """Texto libre para el XML: sin caracteres de control, espacios normalizados, recortado a la longitud del XSD
    (antes de escapar: el límite es de caracteres del valor, no del XML) y escapado."""
    s = " ".join(_NO_XML.sub(" ", str(value or "")).split())
    return escape(s[:limit].rstrip())


def norm_nif(value) -> str:
    """NIF o número de identificación en mayúsculas y sin espacios, guiones ni puntos."""
    return re.sub(r"[^0-9A-Z]", "", (value or "").upper())


def pais(value) -> str:
    """Código ISO del país: Grecia es GR (EL es solo el prefijo de su NIF-IVA)."""
    from ..fiscal.indirectos import eu_code

    return eu_code((value or "ES").strip()) or "ES"


def nif_iva(country, ident) -> str | None:
    """NIF-IVA completo (con el prefijo del país: EL en Grecia) si tiene la estructura oficial; si no, ``None``."""
    c = pais(country)
    prefix = "EL" if c == "GR" else c
    pattern = _NIF_IVA.get(prefix)
    s = norm_nif(ident)
    if not pattern or not s:
        return None
    body = s[2:] if s[:2] in {prefix, c} else s
    return prefix + body if re.fullmatch(pattern, body) else None


def territorio_cliente(inv) -> str | None:
    """Dónde está el cliente: EXT (otro país), IVA (península y Baleares), IGIC (Canarias) o IPSI (Ceuta y Melilla).
    En España se deduce del código postal (35 y 38 Canarias; 51 Ceuta; 52 Melilla); sin él, ``None``."""
    if pais(getattr(inv, "contact_country", None)) != "ES":
        return "EXT"
    contact = getattr(inv, "contact", None)
    cp = (getattr(contact, "postal_code", None) or "").strip()
    if not re.fullmatch(r"\d{5}", cp):
        m = re.search(r"\b(\d{5})\b", getattr(inv, "contact_address", None) or "")
        cp = m.group(1) if m else ""
    if not cp:
        return None
    return "IGIC" if cp[:2] in {"35", "38"} else "IPSI" if cp[:2] in {"51", "52"} else "IVA"


def _es_servicio(inv) -> bool:
    from ..fiscal.calculators import default_intracom_key

    return (inv.intracom_key or default_intracom_key(inv)) in {"S", "I"}


def calificacion(inv) -> tuple[str, str]:
    """(CalificacionOperacion L9, OperacionExenta L10): una de las dos va vacía.

    S1 sujeta y no exenta; S2 inversión del sujeto pasivo; N1 no sujeta (arts. 7 y 14 LIVA); N2 no sujeta por reglas
    de localización. Exentas: E1 art. 20 LIVA, E2 art. 21 (exportaciones de bienes), E5 art. 25 (entregas
    intracomunitarias de bienes); en IGIC e IPSI, E1 para las exenciones interiores y E6 para el REPEP (FAQ de la AEAT
    para desarrolladores, pregunta 24). Las exportaciones y prestaciones intracomunitarias de SERVICIOS no son
    exentas sino no sujetas en España (N2: art. 69 LIVA).
    """
    tax = getattr(inv, "tax_kind", None) or "IVA"
    kind = inv.operation_kind
    if kind == "oss":
        return "N2", ""
    if kind == "isp":
        return "S2", ""
    if kind in {"intracomunitaria", "exportacion"}:
        if _es_servicio(inv):
            return "N2", ""
        return "", ("E5" if kind == "intracomunitaria" else "E2")
    if kind == "exenta":
        if tax == "IGIC":
            # E1: exenciones interiores del capítulo I del DL 1/2025; el REPEP va con E6 (FAQ 24 de la AEAT).
            from ..fiscal.indirectos import is_repep

            return "", ("E6" if is_repep(TaxProfile.query.filter_by(user_id=inv.user_id).first()) else "E1")
        return "", "E1"  # IVA: art. 20 LIVA; IPSI: art. 7 Ley 8/1991 (Validaciones 5.2.1-5.2.3)
    if kind == "no_sujeta":
        where = territorio_cliente(inv)
        return ("N2" if where == "EXT" or (where and where != tax) else "N1"), ""
    return "S1", ""


def clave_regimen(inv, profile, calif: str, exenta: str) -> str:
    """ClaveRegimen: lista L8A (IVA), L8B (IGIC) o claves admitidas con el IPSI (validación 15.6).

    * 17 ventanilla única; 02 exportación (solo con operación exenta: validación 15.6.1).
    * 08 operación localizada en otro territorio español con otro impuesto (IVA ↔ IGIC ↔ IPSI); siempre con N2
      (validación 15.6.6 y FAQ 22 y 23 de la AEAT).
    * Régimen especial del emisor en sus operaciones interiores sujetas: IVA 18 recargo de equivalencia y 20 régimen
      simplificado; IGIC 17 comerciante minorista, 21 régimen simplificado y 18 pequeño empresario (REPEP).
    * IPSI: 01, 08 o 19 (operaciones interiores exentas). Desde el 1-1-2027 la AEAT rechaza el IPSI sin clave.
    * En todo lo demás, 01 régimen general.
    """
    from ..fiscal.indirectos import is_repep

    tax = getattr(inv, "tax_kind", None) or "IVA"
    kind = inv.operation_kind
    regimen = getattr(profile, "regimen_iva", None) or "general"
    if kind == "oss":
        return "17"
    where = territorio_cliente(inv)
    if calif == "N2" and where in {"IVA", "IGIC", "IPSI"} and where != tax:
        return "08"
    if tax == "IPSI":
        return "19" if kind == "exenta" else "01"
    if exenta == "E2":
        return "02"
    if tax == "IGIC" and kind == "exenta" and is_repep(profile):
        return "18"
    if kind == "nacional":
        if tax == "IVA":
            return {"recargo_equivalencia": "18", "simplificado": "20"}.get(regimen, "01")
        if tax == "IGIC":
            return {"recargo_equivalencia": "17", "simplificado": "21"}.get(regimen, "01")
    return "01"


def destinatario(inv) -> dict | None:
    """Identificación del destinatario en el registro (agrupación IDDestinatario).

    * Cliente español: NIF.
    * Empresario de otro Estado miembro (operación intracomunitaria u operador intracomunitario): IDOtro con IDType
      02 y su NIF-IVA completo, con el prefijo del país.
    * Resto (otros países, particulares de la UE): IDOtro con CodigoPais e IDType 04, documento oficial de
      identificación del país de residencia.
    """
    from ..fiscal.indirectos import is_eu

    ident = norm_nif(inv.contact_nif)
    if not ident:
        return None
    country = pais(inv.contact_country)
    name = inv.contact_name or ""
    if country == "ES":
        return {"nombre": name, "nif": ident}
    contact = getattr(inv, "contact", None)
    if is_eu(country) and (inv.operation_kind == "intracomunitaria" or getattr(contact, "is_eu_operator", False)):
        vat = nif_iva(country, ident)
        if vat:
            return {"nombre": name, "tipo": "02", "id": vat}
    return {"nombre": name, "pais": country, "tipo": "04", "id": ident}


def problemas(inv, today: date | None = None) -> list[str]:
    """Lo que la AEAT rechazaría en el registro de esta factura. Se comprueba antes de emitirla con Verifactu."""
    today = today or hoy_en_espana()
    errors = []
    tax = inv.tax_kind or "IVA"
    if inv.issue_date > today:
        errors.append("Con Verifactu la fecha de expedición no puede ser posterior a hoy: la factura se expide el "
                      "día en que se emite.")
    if inv.issue_date < FECHA_MINIMA:
        errors.append("La AEAT no admite registros de facturas expedidas antes del 28/10/2024.")
    if inv.operation_date and inv.operation_date > inv.issue_date and tax != "IPSI":
        errors.append("La fecha de la operación no puede ser posterior a la de expedición: la AEAT solo lo admite en "
                      "regímenes especiales que la aplicación no usa. Emite la factura el día de la operación o "
                      "después.")
    if inv.operation_date and inv.operation_date.year < today.year - 20:
        errors.append("La fecha de la operación no puede tener más de veinte años.")
    complete = inv.invoice_type in {"F1", "F3", "R1", "R2", "R3", "R4"}
    if inv.invoice_type in {"F2", "R5"} and inv.operation_kind == "isp":
        errors.append("Con inversión del sujeto pasivo hay que expedir factura completa (F1), no simplificada.")
    dest = destinatario(inv)
    if complete and not dest:
        errors.append("Con Verifactu una factura completa tiene que identificar al cliente: añade en su ficha el NIF "
                      "o, si es extranjero, su número de identificación fiscal o de documento de identidad.")
    elif complete and dest:
        if not (inv.contact_name or "").strip():
            errors.append("Falta el nombre o la razón social del cliente.")
        if "nif" in dest and len(dest["nif"]) != 9:
            errors.append(f"El NIF del cliente ({dest['nif']}) tiene que tener 9 caracteres.")
        if "id" in dest and len(dest["id"]) > 20:
            errors.append("El número de identificación del cliente extranjero no puede pasar de 20 caracteres.")
        if dest.get("pais") and dest["pais"] not in PAISES_XSD:
            errors.append(f"El código de país del cliente ({dest['pais']}) no es un código ISO válido.")
    if inv.operation_kind == "intracomunitaria" and not nif_iva(inv.contact_country, inv.contact_nif):
        errors.append("El NIF-IVA del cliente no tiene la estructura oficial de su país (compruébalo en VIES): la "
                      "AEAT rechazaría el registro.")
    return errors


def recargo_errores(inv) -> list[str]:
    """Recargo de equivalencia que no corresponde al tipo de IVA de la línea (art. 161 LIVA)."""
    if (inv.tax_kind or "IVA") != "IVA" or inv.operation_kind != "nacional":
        return []
    for line in inv.lines:
        rate, sr = Decimal(line.vat_rate or 0).normalize(), Decimal(line.surcharge_rate or 0).normalize()
        if sr and sr not in RECARGO_POR_TIPO.get(rate, set()):
            msg = (f"El recargo de equivalencia del {sr:f} % no corresponde al IVA del {rate:f} % (21 % → 5,2 %, o "
                   "1,75 % el tabaco; 10 % → 1,4 %; 4 % → 0,5 %; art. 161 LIVA).")
            return [msg]
    return []


def numero_serie_valido(number: str | None) -> bool:
    """Caracteres admitidos por la AEAT y sin espacios al principio o al final (la AEAT los recorta, y el número
    tiene que coincidir con el de la factura y con el de la huella)."""
    return bool(number) and number == number.strip() and bool(_NUM_SERIE_OK.fullmatch(number))


def hoy_en_espana() -> date:
    """La fecha de hoy en la España peninsular (la que comprueba la AEAT), aunque el ordenador esté en otra zona."""
    return datetime.now(MADRID).date() if MADRID else date.today()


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


def _id_instalacion() -> str:
    """Identificador de esta instalación del programa (se crea una vez y no cambia)."""
    cfg = current_app.config.get("VERIFACTU_INSTALLATION_ID")
    if cfg:
        return norm_nif(cfg)[:40] or "1"
    path = Path(current_app.instance_path) / "verifactu_instalacion.txt"
    try:
        value = norm_nif(path.read_text(encoding="utf-8"))
        if value:
            return value[:40]
    except OSError:
        pass
    value = secrets.token_hex(4).upper()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value + "\n", encoding="utf-8")
    return value


def numero_instalacion(settings: UserSettings) -> str:
    """NumeroInstalacion: distingue esta instalación del SIF de otras que use el mismo obligado tributario (otra
    instalación local, la versión en la nube…). Se fija con el primer registro y ya no cambia."""
    if not settings.verifactu_installation:
        settings.verifactu_installation = f"{_id_instalacion()}-{settings.user_id:04d}"
    return settings.verifactu_installation


def _multiples_ot(user_id: int, nif: str) -> str:
    """IndicadorMultiplesOT, calculado por usuario y no para toda la instalación (FAQ 3 de la AEAT para SIF en la
    nube): «S» si el usuario ha tenido más de una facturación (más de un NIF emisor), «N» si solo una."""
    nifs = {n for (n,) in db.session.query(VerifactuRecord.nif_emisor).filter(VerifactuRecord.user_id == user_id)
            .distinct()}
    nifs.add(nif)
    return "S" if len(nifs - {None, ""}) > 1 else "N"


def _software_xml(profile: TaxProfile, installation: str, user_id: int, nif_emisor: str) -> str:
    cfg = current_app.config
    name, nif = producer(profile)
    return (
        "<sum1:SistemaInformatico>"
        f"<sum1:NombreRazon>{texto(name, 120)}</sum1:NombreRazon>"
        f"<sum1:NIF>{escape(norm_nif(nif))}</sum1:NIF>"
        f"<sum1:NombreSistemaInformatico>{texto(cfg['VERIFACTU_SOFTWARE_NAME'], 30)}</sum1:NombreSistemaInformatico>"
        f"<sum1:IdSistemaInformatico>{texto(cfg['VERIFACTU_SOFTWARE_ID'], 2)}</sum1:IdSistemaInformatico>"
        f"<sum1:Version>{texto(cfg['VERIFACTU_SOFTWARE_VERSION'], 50)}</sum1:Version>"
        f"<sum1:NumeroInstalacion>{texto(installation, 100)}</sum1:NumeroInstalacion>"
        "<sum1:TipoUsoPosibleSoloVerifactu>S</sum1:TipoUsoPosibleSoloVerifactu>"
        "<sum1:TipoUsoPosibleMultiOT>S</sum1:TipoUsoPosibleMultiOT>"
        f"<sum1:IndicadorMultiplesOT>{_multiples_ot(user_id, nif_emisor)}</sum1:IndicadorMultiplesOT>"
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


def desglose(inv, profile=None) -> list[dict]:
    """Líneas de DetalleDesglose: una por tipo impositivo y tipo de recargo."""
    from ..fiscal.indirectos import VERIFACTU_TAX

    if profile is None and getattr(inv, "user_id", None):
        profile = TaxProfile.query.filter_by(user_id=inv.user_id).first()
    tax = getattr(inv, "tax_kind", None) or "IVA"
    calif, exenta = calificacion(inv)
    clave = clave_regimen(inv, profile, calif, exenta)
    rows = []
    for g in inv.vat_breakdown():
        row = {"impuesto": VERIFACTU_TAX.get(tax, "01"), "clave": clave, "calif": calif, "exenta": exenta,
               "base": Decimal(g["base"])}
        if inv.operation_kind == "oss":
            # Ventanilla única: en España la operación no está sujeta (N2); el IVA del otro Estado miembro forma
            # parte del importe no sujeto y no es cuota repercutida española.
            row["base"] += Decimal(g["vat"])
        elif calif == "S1":
            row.update(tipo=Decimal(g["rate"]), cuota=Decimal(g["vat"]))
            if Decimal(g["surcharge"]) or Decimal(g["surcharge_rate"]):
                row.update(tipo_recargo=Decimal(g["surcharge_rate"]), cuota_recargo=Decimal(g["surcharge"]))
        elif calif == "S2":
            # Validación 15.4: con S2 el tipo y la cuota van informados y a cero.
            row.update(tipo=Decimal(0), cuota=Decimal(0))
        rows.append(row)
    return rows


def _desglose_xml(inv, profile=None) -> str:
    parts = []
    for r in desglose(inv, profile):
        body = (f"<sum1:DetalleDesglose><sum1:Impuesto>{r['impuesto']}</sum1:Impuesto>"
                f"<sum1:ClaveRegimen>{r['clave']}</sum1:ClaveRegimen>")
        if r["exenta"]:
            body += f"<sum1:OperacionExenta>{r['exenta']}</sum1:OperacionExenta>"
        else:
            body += f"<sum1:CalificacionOperacion>{r['calif']}</sum1:CalificacionOperacion>"
        if "tipo" in r:
            body += f"<sum1:TipoImpositivo>{fmt_amount(r['tipo'])}</sum1:TipoImpositivo>"
        body += f"<sum1:BaseImponibleOimporteNoSujeto>{fmt_amount(r['base'])}</sum1:BaseImponibleOimporteNoSujeto>"
        if "cuota" in r:
            body += f"<sum1:CuotaRepercutida>{fmt_amount(r['cuota'])}</sum1:CuotaRepercutida>"
        if "tipo_recargo" in r:
            body += (f"<sum1:TipoRecargoEquivalencia>{fmt_amount(r['tipo_recargo'])}</sum1:TipoRecargoEquivalencia>"
                     f"<sum1:CuotaRecargoEquivalencia>{fmt_amount(r['cuota_recargo'])}</sum1:CuotaRecargoEquivalencia>")
        parts.append(body + "</sum1:DetalleDesglose>")
    return "<sum1:Desglose>" + "".join(parts) + "</sum1:Desglose>"


def _destinatarios_xml(inv) -> str:
    if inv.invoice_type in {"F2", "R5"}:
        return ""  # validación 13: una factura simplificada no lleva destinatarios
    d = destinatario(inv)
    if not d:
        return ""
    ident = (f"<sum1:NIF>{escape(d['nif'])}</sum1:NIF>" if "nif" in d else
             "<sum1:IDOtro>" + (f"<sum1:CodigoPais>{d['pais']}</sum1:CodigoPais>" if d.get("pais") else "")
             + f"<sum1:IDType>{d['tipo']}</sum1:IDType><sum1:ID>{texto(d['id'], 20)}</sum1:ID></sum1:IDOtro>")
    return ("<sum1:Destinatarios><sum1:IDDestinatario>"
            f"<sum1:NombreRazon>{texto(d['nombre'], 120)}</sum1:NombreRazon>{ident}"
            "</sum1:IDDestinatario></sum1:Destinatarios>")


def _rectificativa_xml(inv, profile) -> str:
    if not inv.invoice_type.startswith("R"):
        return ""
    # Rectificativas «por diferencias» (I): la aplicación las crea con las líneas en negativo.
    out = "<sum1:TipoRectificativa>I</sum1:TipoRectificativa>"
    ri = inv.rectified_invoice
    if ri is not None and ri.number:
        alta = next((r for r in ri.verifactu_records if r.record_type == "alta"), None)
        emisor = alta.nif_emisor if alta else norm_nif(profile.nif)
        out += ("<sum1:FacturasRectificadas><sum1:IDFacturaRectificada>"
                f"<sum1:IDEmisorFactura>{escape(emisor)}</sum1:IDEmisorFactura>"
                f"<sum1:NumSerieFactura>{escape(ri.number)}</sum1:NumSerieFactura>"
                f"<sum1:FechaExpedicionFactura>{fmt_date(ri.issue_date)}</sum1:FechaExpedicionFactura>"
                "</sum1:IDFacturaRectificada></sum1:FacturasRectificadas>")
    return out


def _alta_xml(inv: Invoice, profile: TaxProfile, prev: VerifactuRecord | None, fields: dict) -> str:
    descripcion = texto(inv.concept or (inv.lines[0].description if inv.lines else "") or "Factura", 500) or "Factura"
    flags = ""
    if fields.get("subsanacion"):
        flags = "<sum1:Subsanacion>S</sum1:Subsanacion>"
        if fields.get("rechazo_previo"):
            flags += f"<sum1:RechazoPrevio>{fields['rechazo_previo']}</sum1:RechazoPrevio>"
    fecha_op = ""
    if inv.operation_date and inv.operation_date != inv.issue_date:
        fecha_op = f"<sum1:FechaOperacion>{fmt_date(inv.operation_date)}</sum1:FechaOperacion>"
    return (
        f'<sum:RegistroFactura><sum1:RegistroAlta xmlns:sum1="{NS_SUM1}">'
        "<sum1:IDVersion>1.0</sum1:IDVersion>"
        "<sum1:IDFactura>"
        f"<sum1:IDEmisorFactura>{escape(fields['nif'])}</sum1:IDEmisorFactura>"
        f"<sum1:NumSerieFactura>{escape(fields['num_serie'])}</sum1:NumSerieFactura>"
        f"<sum1:FechaExpedicionFactura>{fields['fecha']}</sum1:FechaExpedicionFactura>"
        "</sum1:IDFactura>"
        f"<sum1:NombreRazonEmisor>{texto(profile.nombre_fiscal, 120)}</sum1:NombreRazonEmisor>{flags}"
        f"<sum1:TipoFactura>{fields['tipo']}</sum1:TipoFactura>{_rectificativa_xml(inv, profile)}{fecha_op}"
        f"<sum1:DescripcionOperacion>{descripcion}</sum1:DescripcionOperacion>"
        f"{_destinatarios_xml(inv)}{_desglose_xml(inv, profile)}"
        f"<sum1:CuotaTotal>{fields['cuota']}</sum1:CuotaTotal>"
        f"<sum1:ImporteTotal>{fields['importe']}</sum1:ImporteTotal>"
        f"{_encadenamiento_xml(prev)}{_software_xml(profile, fields['instalacion'], inv.user_id, fields['nif'])}"
        f"<sum1:FechaHoraHusoGenRegistro>{fields['ts']}</sum1:FechaHoraHusoGenRegistro>"
        "<sum1:TipoHuella>01</sum1:TipoHuella>"
        f"<sum1:Huella>{fields['hash']}</sum1:Huella>"
        "</sum1:RegistroAlta></sum:RegistroFactura>"
    )


def _nuevo_alta(inv: Invoice, environment: str, subsanacion: bool = False,
                rechazo_previo: str | None = None) -> VerifactuRecord:
    profile = TaxProfile.query.filter_by(user_id=inv.user_id).first()
    settings = UserSettings.query.filter_by(user_id=inv.user_id).first()
    prev = last_record(inv.user_id, environment)
    seq = getattr(last_record(inv.user_id), "chain_seq", 0) + 1
    rows = desglose(inv, profile)
    # CuotaTotal = Σ (CuotaRepercutida + CuotaRecargoEquivalencia); ImporteTotal = Σ (base + cuotas), sin restar la
    # retención de IRPF (validaciones 16 y 17).
    cuota = sum((r.get("cuota", Decimal(0)) + r.get("cuota_recargo", Decimal(0)) for r in rows), Decimal(0))
    importe = sum((r["base"] for r in rows), Decimal(0)) + cuota
    fields = {
        "nif": norm_nif(profile.nif), "num_serie": inv.number, "fecha": fmt_date(inv.issue_date),
        "tipo": inv.invoice_type, "cuota": fmt_amount(cuota), "importe": fmt_amount(importe),
        "prev": prev.hash if prev else "", "ts": now_with_offset(), "instalacion": numero_instalacion(settings),
        "subsanacion": subsanacion, "rechazo_previo": rechazo_previo,
    }
    fields["hash"], raw = hash_alta(fields["nif"], fields["num_serie"], fields["fecha"], fields["tipo"],
                                    fields["cuota"], fields["importe"], fields["prev"], fields["ts"])
    rec = VerifactuRecord(
        user_id=inv.user_id, invoice_id=inv.id, record_type="alta", chain_seq=seq,
        nif_emisor=fields["nif"], num_serie=fields["num_serie"], fecha_expedicion=fields["fecha"],
        tipo_factura=fields["tipo"], cuota_total=fields["cuota"], importe_total=fields["importe"],
        prev_hash=fields["prev"], fecha_hora_huso=fields["ts"], hash=fields["hash"], hash_input=raw,
        xml_payload=_alta_xml(inv, profile, prev, fields),
        qr_url=qr_url(fields["nif"], fields["num_serie"], fields["fecha"], fields["importe"], environment),
        environment=environment, subsanacion=subsanacion, rechazo_previo=rechazo_previo,
    )
    db.session.add(rec)
    return rec


def register_alta(inv: Invoice) -> VerifactuRecord | None:
    """Create the RegistroAlta for an issued invoice (only if Verifactu is enabled)."""
    if inv.direction != "emitida" or not is_enabled(inv.user_id):
        return None
    if any(r.record_type == "alta" for r in inv.verifactu_records):
        return None  # already registered
    settings = UserSettings.query.filter_by(user_id=inv.user_id).first()
    return _nuevo_alta(inv, settings.verifactu_environment)


def _existe_en_aeat(inv: Invoice, environment: str) -> bool:
    """Si la AEAT tiene ya algún registro de esta factura (alguno aceptado, aunque fuera con errores)."""
    return any(r.environment == environment and r.submission_status in {"aceptado", "aceptado_errores"}
               for r in inv.verifactu_records)


def _nueva_anulacion(inv: Invoice, alta: VerifactuRecord, rechazo_previo: bool = False) -> VerifactuRecord:
    profile = TaxProfile.query.filter_by(user_id=inv.user_id).first()
    settings = UserSettings.query.filter_by(user_id=inv.user_id).first()
    # La anulación va a la cadena del entorno en el que se dio de alta la factura (allí es donde consta).
    prev = last_record(inv.user_id, alta.environment)
    seq = getattr(last_record(inv.user_id), "chain_seq", 0) + 1
    ts = now_with_offset()
    # «Anulación sin registro previo» (anexo 6.2 de las validaciones): el alta se rechazó y la AEAT no la tiene.
    sin_previo = ((alta.submission_status == "rechazado" or rechazo_previo)
                  and not _existe_en_aeat(inv, alta.environment))
    h, raw = hash_anulacion(alta.nif_emisor, alta.num_serie, alta.fecha_expedicion, prev.hash if prev else "", ts)
    flags = ("<sum1:SinRegistroPrevio>S</sum1:SinRegistroPrevio>" if sin_previo else "") + (
        "<sum1:RechazoPrevio>S</sum1:RechazoPrevio>" if rechazo_previo else "")
    xml = (
        f'<sum:RegistroFactura><sum1:RegistroAnulacion xmlns:sum1="{NS_SUM1}">'
        "<sum1:IDVersion>1.0</sum1:IDVersion><sum1:IDFactura>"
        f"<sum1:IDEmisorFacturaAnulada>{escape(alta.nif_emisor)}</sum1:IDEmisorFacturaAnulada>"
        f"<sum1:NumSerieFacturaAnulada>{escape(alta.num_serie)}</sum1:NumSerieFacturaAnulada>"
        f"<sum1:FechaExpedicionFacturaAnulada>{alta.fecha_expedicion}</sum1:FechaExpedicionFacturaAnulada>"
        f"</sum1:IDFactura>{flags}" + _encadenamiento_xml(prev)
        + _software_xml(profile, numero_instalacion(settings), inv.user_id, alta.nif_emisor)
        + f"<sum1:FechaHoraHusoGenRegistro>{ts}</sum1:FechaHoraHusoGenRegistro>"
        f"<sum1:TipoHuella>01</sum1:TipoHuella><sum1:Huella>{h}</sum1:Huella>"
        "</sum1:RegistroAnulacion></sum:RegistroFactura>"
    )
    rec = VerifactuRecord(
        user_id=inv.user_id, invoice_id=inv.id, record_type="anulacion",
        chain_seq=seq, nif_emisor=alta.nif_emisor, num_serie=alta.num_serie,
        fecha_expedicion=alta.fecha_expedicion, prev_hash=prev.hash if prev else "", fecha_hora_huso=ts,
        hash=h, hash_input=raw, xml_payload=xml, environment=alta.environment,
        subsanacion=bool(rechazo_previo), rechazo_previo="S" if rechazo_previo else None,
    )
    db.session.add(rec)
    return rec


def register_anulacion(inv: Invoice) -> VerifactuRecord | None:
    if inv.direction != "emitida" or not is_enabled(inv.user_id):
        return None
    altas = [r for r in inv.verifactu_records if r.record_type == "alta"]
    if not altas:
        return None
    return _nueva_anulacion(inv, max(altas, key=lambda r: r.chain_seq))


def subsanable(rec: VerifactuRecord) -> bool:
    """Un registro rechazado (o aceptado con errores, si es de alta) que aún no se ha subsanado."""
    if rec.superseded_by_id or rec.invoice is None:
        return False
    if rec.submission_status == "rechazado" and rec.error_code == 3000:
        return False  # la AEAT ya tiene otra factura con esa clave: una subsanación no lo arregla (ver la sede)
    if rec.record_type == "alta":
        if rec.submission_status not in {"rechazado", "aceptado_errores"} or rec.invoice.status == "anulada":
            return False
    elif rec.submission_status != "rechazado":
        return False
    latest = max((r for r in rec.invoice.verifactu_records if r.record_type == rec.record_type
                  and r.environment == rec.environment), key=lambda r: r.chain_seq)
    return latest.id == rec.id


def subsanar(rec: VerifactuRecord) -> VerifactuRecord:
    """Genera el registro que corrige ``rec`` con los datos actuales de la factura (anexo 6 de las validaciones).

    * Alta rechazada que la AEAT no tiene: «alta por rechazo» (Subsanacion=S, RechazoPrevio=X).
    * Subsanación rechazada de un alta que la AEAT sí tiene: Subsanacion=S, RechazoPrevio=S.
    * Alta aceptada con errores: «alta de subsanación» (Subsanacion=S).
    * Anulación rechazada: «anulación por rechazo» (RechazoPrevio=S; y SinRegistroPrevio=S si la AEAT no tiene la
      factura).

    El nuevo registro se encadena como cualquier otro y se remite en el siguiente envío. Si el error está en los
    datos de la factura (importe, cliente…), lo que procede no es subsanar sino emitir una factura rectificativa.
    """
    if not subsanable(rec):
        raise VerifactuError("Este registro no necesita subsanación (no está rechazado, ya se subsanó o la factura "
                             "tiene un registro posterior).")
    inv = rec.invoice
    if rec.record_type == "anulacion":
        alta = max((r for r in inv.verifactu_records if r.record_type == "alta" and r.environment == rec.environment),
                   key=lambda r: r.chain_seq)
        new = _nueva_anulacion(inv, alta, rechazo_previo=True)
    elif rec.submission_status == "aceptado_errores":
        new = _nuevo_alta(inv, rec.environment, subsanacion=True)
    else:
        new = _nuevo_alta(inv, rec.environment, subsanacion=True,
                          rechazo_previo="S" if _existe_en_aeat(inv, rec.environment) else "X")
    db.session.flush()
    rec.superseded_by_id = new.id
    return new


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
        # El XML que se remite tiene que llevar la misma huella, fecha y hora y huella anterior que el registro.
        xml = r.xml_payload or ""
        if (f"<sum1:Huella>{r.hash}</sum1:Huella>" not in xml
                or f"<sum1:FechaHoraHusoGenRegistro>{r.fecha_hora_huso}</sum1:FechaHoraHusoGenRegistro>" not in xml
                or (r.prev_hash and f"<sum1:Huella>{r.prev_hash}</sum1:Huella>" not in xml)):
            errors.append(f"Registro {r.chain_seq}: el XML no coincide con los datos del registro.")
        last_hash[r.environment] = r.hash
    return {"total": len(records), "ok": not errors, "errors": errors,
            "last_hash": records[-1].hash if records else None}


def _nombre_emisor(rec: VerifactuRecord, profile: TaxProfile | None) -> str:
    m = re.search(r"<sum1:NombreRazonEmisor>([^<]*)</sum1:NombreRazonEmisor>", rec.xml_payload or "")
    return m.group(1) if m else texto(getattr(profile, "nombre_fiscal", ""), 120)


def build_envelope(records: list[VerifactuRecord], profile: TaxProfile | None, incidencia: bool = False) -> str:
    """SOAP envelope for RegFactuSistemaFacturacion (max. 1.000 registros del mismo obligado tributario).

    La cabecera identifica al obligado con el NIF de los registros (validación 3.1.3: tiene que coincidir con
    IDEmisorFactura). ``incidencia`` marca la remisión voluntaria retrasada por un problema técnico.
    """
    nif = records[0].nif_emisor
    if any(r.nif_emisor != nif for r in records):
        raise VerifactuError("Un envío solo puede llevar registros de un mismo obligado tributario.")
    body = "".join(r.xml_payload for r in records)
    alta = next((r for r in records if r.record_type == "alta"), None)
    nombre = _nombre_emisor(alta, profile) if alta else texto(getattr(profile, "nombre_fiscal", ""), 120)
    remision = ("<sum1:RemisionVoluntaria><sum1:Incidencia>S</sum1:Incidencia></sum1:RemisionVoluntaria>"
                if incidencia else "")
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" '
        f'xmlns:sum="{NS_SUM}" xmlns:sum1="{NS_SUM1}">'
        "<soapenv:Header/><soapenv:Body><sum:RegFactuSistemaFacturacion>"
        "<sum:Cabecera><sum1:ObligadoEmision>"
        f"<sum1:NombreRazon>{nombre}</sum1:NombreRazon>"
        f"<sum1:NIF>{escape(nif)}</sum1:NIF>"
        f"</sum1:ObligadoEmision>{remision}</sum:Cabecera>"
        f"{body}</sum:RegFactuSistemaFacturacion></soapenv:Body></soapenv:Envelope>"
    )
