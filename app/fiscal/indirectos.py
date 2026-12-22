"""Impuestos indirectos fuera del IVA peninsular y ventanilla única de la UE.

* **IGIC** (Canarias). Tipos del texto refundido aprobado por el Decreto Legislativo 1/2025, de 13 de octubre (BOC
  n.º 207, de 20-10-2025): general 7 % (art. 32.1), cero (art. 33), 1 % (art. 33 bis), superreducido 3 % (art. 34),
  reducido 5 % (art. 35), incrementados 9,5 % (arts. 39-41) y 15 % (art. 36) y especial 20 % (art. 37). Régimen
  especial del pequeño empresario o profesional (REPEP, arts. 89-91): personas físicas con volumen de operaciones del
  año anterior ≤ 50.000 € (de forma extraordinaria desde el 1-7-2026 y con carácter general desde 2027; antes,
  30.000 €); facturan sin IGIC con la mención «Exención franquicia fiscal» y no presentan
  el 420, sí el resumen anual 425 (Agencia Tributaria Canaria).
* **IPSI** (Ceuta y Melilla). Ley 8/1991: tipos entre el 0,5 % y el 10 % fijados por la ordenanza de cada ciudad;
  las prestaciones de servicios tributan con carácter general al 4 % (Ceuta: art. 33.Dos de su ordenanza, BOCCE
  n.º 5.973 de 13-3-2020; Melilla: anexo I, cuarto, de su ordenanza, BOME n.º 5.625 de 12-2-2019). Las cuotas
  soportadas por servicios, inmuebles y electricidad no se deducen (art. 20.3 Ley 8/1991; art. 18 de la ordenanza
  de Melilla).
* **Ventanilla única (OSS), régimen de la Unión.** Ventas a distancia intracomunitarias de bienes y servicios de
  telecomunicaciones, radiodifusión y electrónicos a particulares de otros Estados miembros: mientras el total del
  año en curso y del anterior no supere 10.000 € (sin IVA) tributan con IVA español; superado el umbral (o si se
  opta), con el IVA del país del cliente, declarado en el modelo 369 (arts. 68.Tres, 70.Uno.4.º y 8.º, 73 y 163
  octiesdecies a 163 vicies Ley 37/1992; Orden HAC/610/2021). Alta previa con el formulario 035.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

D = Decimal

# ------------------------------------------------------------------ IGIC
IGIC_RATES = {D("0"): "Tipo cero", D("1"): "1 % (art. 33 bis)", D("3"): "Superreducido 3 %", D("5"): "Reducido 5 %",
              D("7"): "General 7 %", D("9.5"): "Incrementado 9,5 %", D("15"): "Incrementado 15 %",
              D("20"): "Especial 20 %"}
IGIC_GENERAL = D("7")
REPEP_LIMIT = D("50000")
REPEP_MENTION = "Exención franquicia fiscal"
ATC_URL = "https://www3.gobiernodecanarias.org/tributos/atc/"

# ------------------------------------------------------------------ IPSI
IPSI_RATES = {D(x) for x in ("0", "0.5", "1", "2", "3", "4", "5", "6", "7", "8", "9", "10")}
CITIES = {
    "CE": {"nombre": "Ceuta", "gestor": "Servicios Tributarios de Ceuta (OASTC)", "modelo": "001",
           "tipo_servicios": D("4"), "jan_end": 30,
           "web": "https://oac.tributosceuta.org/3webc/fichaAsunto.do?simular=1&op=26&asunto_ide=1043",
           "fuentes": ("ipsi-ceuta-ordenanza", "ipsi-ceuta-tramite", "ley-ipsi")},
    "ML": {"nombre": "Melilla", "gestor": "Ciudad Autónoma de Melilla (Servicio del IPSI Operaciones interiores)",
           "modelo": "", "tipo_servicios": D("4"), "jan_end": 31,
           "web": "https://bomemelilla.es/bome/descargar/BOME-P-2019-246.pdf",
           "fuentes": ("ipsi-melilla-ordenanza", "ipsi-melilla-tipos", "ley-ipsi")},
}

# ------------------------------------------------------------------ IVA de la UE (ventanilla única)
# Tipos generales vigentes en 2026 según la base de datos TEDB de la Comisión Europea (consultada el 17-12-2026).
# Los tipos reducidos dependen del producto: compruébalos en TEDB antes de aplicarlos.
EU_STANDARD_RATES = {
    "AT": D("20"), "BE": D("21"), "BG": D("20"), "CY": D("19"), "CZ": D("21"), "DE": D("19"), "DK": D("25"),
    "EE": D("24"), "GR": D("24"), "FI": D("25.5"), "FR": D("20"), "HR": D("25"), "HU": D("27"), "IE": D("23"),
    "IT": D("22"), "LT": D("21"), "LU": D("17"), "LV": D("21"), "MT": D("18"), "NL": D("21"), "PL": D("23"),
    "PT": D("23"), "RO": D("21"), "SE": D("25"), "SI": D("22"), "SK": D("23"),
}
EU_NAMES = {
    "AT": "Austria", "BE": "Bélgica", "BG": "Bulgaria", "CY": "Chipre", "CZ": "Chequia", "DE": "Alemania",
    "DK": "Dinamarca", "EE": "Estonia", "GR": "Grecia", "FI": "Finlandia", "FR": "Francia", "HR": "Croacia",
    "HU": "Hungría", "IE": "Irlanda", "IT": "Italia", "LT": "Lituania", "LU": "Luxemburgo", "LV": "Letonia",
    "MT": "Malta", "NL": "Países Bajos", "PL": "Polonia", "PT": "Portugal", "RO": "Rumanía", "SE": "Suecia",
    "SI": "Eslovenia", "SK": "Eslovaquia",
}
TEDB_URL = "https://ec.europa.eu/taxation_customs/tedb/"
OSS_THRESHOLD = D("10000")
OSS_CATEGORIES = {"ventas", "servicios_electronicos"}  # ventas a distancia de bienes y servicios TRE (umbral art. 73)

VERIFACTU_TAX = {"IVA": "01", "IPSI": "02", "IGIC": "03"}


def eu_code(country: str | None) -> str:
    """Código de país de la UE: Grecia se identifica como EL en el IVA y GR en la ISO."""
    c = (country or "").upper()
    return "GR" if c == "EL" else c


def is_eu(country: str | None) -> bool:
    return eu_code(country) in EU_STANDARD_RATES


def country_name(country: str | None) -> str:
    return EU_NAMES.get(eu_code(country), country or "")


def tax_for_ccaa(ccaa: str | None) -> str:
    return "IGIC" if ccaa == "CN" else "IPSI" if ccaa in CITIES else "IVA"


def tax_for_profile(profile) -> str:
    return tax_for_ccaa(getattr(profile, "comunidad_autonoma", None))


def is_repep(profile) -> bool:
    return tax_for_profile(profile) == "IGIC" and (getattr(profile, "igic_regimen", "general") or "general") == "repep"


def default_rate(tax: str, profile=None) -> Decimal:
    if tax == "IGIC":
        return D("0") if is_repep(profile) else IGIC_GENERAL
    if tax == "IPSI":
        city = CITIES.get(getattr(profile, "comunidad_autonoma", None) or "ML", CITIES["ML"])
        return city["tipo_servicios"]
    return D("21")


def valid_rates(tax: str) -> set[Decimal]:
    if tax == "IGIC":
        return set(IGIC_RATES)
    if tax == "IPSI":
        return set(IPSI_RATES)
    return {D(x) for x in ("0", "2", "4", "5", "7.5", "10", "21")}


def rate_options(tax: str) -> list[tuple[str, str]]:
    """Opciones del desplegable de tipo de cada línea (valor, etiqueta)."""
    if tax == "IGIC":
        return [(f"{r.normalize():f}", label) for r, label in sorted(IGIC_RATES.items())]
    if tax == "IPSI":
        return [(f"{r.normalize():f}", f"{r.normalize():f} %".replace(".", ",")) for r in sorted(IPSI_RATES)]
    return []


# ------------------------------------------------------------------ ventanilla única
def _contact_is_consumer(inv) -> bool:
    contact = getattr(inv, "contact", None)
    if contact is not None and contact.is_eu_operator:
        return False
    return True


def counts_for_threshold(inv) -> bool:
    """¿Computa para el umbral de 10.000 € del art. 73 LIVA? Ventas a distancia de bienes y servicios de
    telecomunicaciones, radiodifusión o electrónicos a particulares de otros Estados miembros."""
    if inv.direction != "emitida" or (inv.tax_kind or "IVA") != "IVA":
        return False
    country = eu_code(inv.oss_country or inv.contact_country)
    if country == "ES" or not is_eu(country) or not _contact_is_consumer(inv):
        return False
    return inv.operation_kind == "oss" or (inv.operation_kind == "nacional" and inv.category in OSS_CATEGORIES)


def _eu_consumer_sales(user_id: int, start: date, end: date, exclude_id: int | None = None) -> Decimal:
    from sqlalchemy import func

    from ..models import Invoice

    when = func.coalesce(Invoice.operation_date, Invoice.issue_date)
    q = Invoice.query.filter(Invoice.user_id == user_id, Invoice.direction == "emitida",
                             Invoice.status.in_(["emitida", "pagada"]), when >= start, when <= end)
    if exclude_id:
        q = q.filter(Invoice.id != exclude_id)
    return sum((D(i.base_total) for i in q.all() if counts_for_threshold(i)), D("0"))


def oss_status(user_id: int, year: int | None = None, extra: Decimal = D("0"), exclude_id: int | None = None,
               until: date | None = None) -> dict:
    """Situación del umbral de la ventanilla única para un año: ventas del año anterior y del año en curso."""
    from ..models import TaxProfile

    year = year or date.today().year
    profile = TaxProfile.query.filter_by(user_id=user_id).first()
    prev = _eu_consumer_sales(user_id, date(year - 1, 1, 1), date(year - 1, 12, 31), exclude_id)
    declared_prev = D(getattr(profile, "ventas_ue_particulares_anterior", None) or 0) if profile else D("0")
    prev = max(prev, declared_prev)
    current = _eu_consumer_sales(user_id, date(year, 1, 1), until or date(year, 12, 31), exclude_id) + D(extra or 0)
    exceeded = prev > OSS_THRESHOLD or current > OSS_THRESHOLD
    registered = bool(profile and profile.oss_registrado)
    return {"ejercicio": year, "umbral": OSS_THRESHOLD, "ventas_anio_anterior": prev, "ventas_anio_en_curso": current,
            "superado": exceeded, "registrado_en_oss": registered,
            "iva_del_pais_del_cliente": exceeded or registered,
            "explicacion": (
                "Has superado 10.000 € en ventas a distancia y servicios electrónicos a particulares de otros países "
                "de la UE (este año o el anterior): esas operaciones llevan el IVA del país del cliente y se declaran "
                "en el modelo 369." if exceeded else
                "Estás dado de alta en la ventanilla única: aplicas el IVA del país del cliente en esas operaciones "
                "(la opción vincula al menos dos años, art. 73 LIVA)." if registered else
                "Aún no superas 10.000 €: esas ventas llevan IVA español (modelo 303). Al superarlo, la operación "
                "que lo rebasa y las siguientes llevan el IVA del país del cliente.")}


def oss_problems(inv, profile) -> list[str]:
    """Comprobaciones al emitir: ventanilla única y umbral de 10.000 €."""
    errors: list[str] = []
    tax = inv.tax_kind or "IVA"
    if inv.operation_kind == "oss":
        country = eu_code(inv.oss_country or inv.contact_country)
        if tax != "IVA":
            errors.append("La ventanilla única de la UE solo existe en el IVA: desde Canarias, Ceuta o Melilla las "
                          "ventas a otros países son exportaciones.")
        if country == "ES" or not is_eu(country):
            errors.append("La ventanilla única (OSS) es para clientes particulares de otro país de la UE: revisa el "
                          "país del cliente.")
        if not _contact_is_consumer(inv):
            errors.append("El cliente tiene NIF-IVA de la UE (es una empresa): la operación es intracomunitaria, no "
                          "de ventanilla única.")
        if not (profile and profile.oss_registrado):
            errors.append("Para aplicar el IVA del país del cliente tienes que estar dado de alta en la ventanilla "
                          "única (formulario 035 en la Sede de la AEAT). Cuando lo estés, márcalo en Mi perfil.")
        return errors
    if tax == "IVA" and inv.operation_kind == "nacional" and inv.category in OSS_CATEGORIES:
        country = eu_code(inv.contact_country)
        if country != "ES" and is_eu(country) and _contact_is_consumer(inv):
            st = oss_status(inv.user_id, (inv.operation_date or inv.issue_date).year, extra=D(inv.base_total),
                            exclude_id=inv.id, until=inv.operation_date or inv.issue_date)
            if st["iva_del_pais_del_cliente"]:
                errors.append(st["explicacion"] + " Elige el tipo de operación «Venta a un particular de otro país "
                              f"de la UE (OSS)» y el IVA de {country_name(country)} "
                              f"({EU_STANDARD_RATES[country].normalize():f} % el tipo general)."
                              + ("" if st["registrado_en_oss"] else " Antes, date de alta en la ventanilla única "
                                 "(formulario 035)."))
    return errors


def invoice_mentions(inv, profile) -> list[str]:
    """Menciones obligatorias que la app añade sola."""
    out = []
    if (inv.tax_kind or "IVA") == "IGIC" and is_repep(profile) and getattr(inv, "direction", "emitida") == "emitida":
        out.append(REPEP_MENTION)
    if inv.operation_kind == "oss":
        out.append(f"IVA de {country_name(inv.oss_country or inv.contact_country)}: operación acogida al régimen de "
                   "la Unión (ventanilla única, arts. 163 octiesdecies y ss. Ley 37/1992)")
    return out
