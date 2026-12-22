"""Generación de ficheros en el formato oficial de la AEAT («formato BOE»).

Cada modelo tiene un diseño de registro en ``layouts/<modelo>.json`` (ver
``tools/build_boe_layouts.py`` para su origen). Este módulo:

1. Calcula el modelo con ``fiscal.calculators`` (mismas cifras que en pantalla).
2. Construye el contexto de la declaración (NIF, nombre, periodo, tipo de
   declaración, IBAN, registros de terceros…).
3. Rellena cada campo con las reglas oficiales (Manual de uso de diseños de
   registro de la AEAT):

   * Codificación **ISO-8859-1**; texto en **mayúsculas, sin acentos**
     (se conservan Ñ y Ç), alineado a la izquierda y relleno con blancos.
   * Números alineados a la derecha, **rellenos con ceros**, sin coma decimal;
     los negativos llevan **«N» en la primera posición** del campo.

Ficheros resultantes:

* Autoliquidaciones 303, 130, 111, 115 y 390: fichero «<T…>» que se carga en el
  formulario de la Sede con el botón **Importar**.
* Declaraciones informativas 190, 180, 347 y 349: fichero de registros de 500
  posiciones para «Presentación mediante fichero».
"""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache
from pathlib import Path

from flask import current_app

from ...models import Contact, TaxFiling, TaxProfile
from ..calculators import calculate

LAYOUT_DIR = Path(__file__).resolve().parent / "layouts"

# Modelos con fichero oficial generado por la app
SUPPORTED = {"303", "130", "131", "111", "115", "390", "190", "180", "347", "349"}
# Autoliquidaciones que se importan en el formulario de la Sede: la AEAT espera un fichero de texto plano
# llamado «<modelo>.txt» (notas de los diseños de registro 111, 115 y 130).
SELF_ASSESSMENT = {"303", "130", "131", "111", "115", "390"}
# Modelos sin fichero importable (motivo que se muestra al usuario)
NOT_APPLICABLE = {
    "100": "La Renta se confecciona en Renta WEB. Para tu actividad económica descarga el «Libro registro para "
           "Renta WEB» (formato de la AEAT) e impórtalo en el apartado de actividades en estimación directa "
           "(«Importar Libros Registro»): rellena los ingresos, los gastos y las retenciones.",
    "036": "El modelo 036 se cumplimenta directamente en el formulario web de la Sede; no existe fichero de importación.",
    "200": "El Impuesto sobre Sociedades se confecciona y presenta con Sociedades WEB, que necesita el balance y la cuenta "
           "de pérdidas y ganancias de tu contabilidad (en Contabilidad tienes ambos con el número de casilla). Usa el "
           "borrador de la app para contrastar las cifras: base imponible, tipo, cuota, retenciones y pagos fraccionados.",
    "202": "El modelo 202 se presenta en el formulario de la Sede («Modelo 202. Ejercicio 2026 y siguientes»): elige la "
           "modalidad y copia las casillas del borrador (base, porcentaje, retenciones y pagos anteriores).",
    "123": "El modelo 123 se presenta en el formulario de la Sede: copia la base y las retenciones del borrador.",
    "193": "El modelo 193 se presenta por formulario o fichero en la Sede, con el detalle de cada perceptor (NIF, clave de "
           "la renta, importe y retención), que la app no registra.",
    "184": "El modelo 184 se presenta en el formulario de la Sede: copia las rentas de la entidad y la parte de cada "
           "comunero de la tabla del borrador.",
    "232": "El modelo 232 se presenta por formulario o fichero en la Sede con el detalle de cada operación vinculada; la "
           "app te ayuda a detectar los terceros que superan 250.000 €.",
    "420": "El 420 se confecciona con el programa de ayuda de la Agencia Tributaria Canaria y se presenta en su sede: "
           "copia los importes del borrador en los apartados del mismo nombre.",
    "425": "El 425 se confecciona con el programa de ayuda de la Agencia Tributaria Canaria: copia los totales del año.",
    "IPSI": "La autoliquidación del IPSI se presenta ante tu Ciudad Autónoma (Ceuta: modelo 001 de los Servicios "
            "Tributarios; Melilla: Servicio del IPSI Operaciones interiores) con las bases y cuotas del borrador.",
    "369": "El 369 se rellena en el formulario web de la Sede de la AEAT, país por país, con las bases y cuotas del "
           "borrador.",
    "720": "El 720 se presenta con el formulario web de la Sede de la AEAT: un registro por bien con los datos de la "
           "tabla del borrador (clave, subclave, condición, país, entidad, identificación, origen y valoraciones).",
    "721": "El 721 se presenta con el formulario web de la Sede de la AEAT: un registro por moneda con los datos de la "
           "tabla del borrador (custodio, moneda, unidades, valor unitario, fuente y origen).",
}
INFORMATIVE = {"190", "180", "347", "349"}


class BoeError(ValueError):
    """Datos insuficientes para generar un fichero válido."""


@dataclass
class BoeFile:
    filename: str
    content: bytes
    warnings: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Formatting (reglas oficiales)
# ---------------------------------------------------------------------------
_ALLOWED = re.compile(r"[^A-Z0-9 .,\-_&'´\\:;/()ÑÇ<>]")


def clean_text(text) -> str:
    """Mayúsculas, sin acentos ni caracteres especiales (se mantienen Ñ y Ç)."""
    if text is None:
        return ""
    text = str(text).upper()
    out = []
    for ch in text:
        if ch in "ÑÇ":
            out.append(ch)
            continue
        decomposed = unicodedata.normalize("NFD", ch)
        out.append("".join(c for c in decomposed if unicodedata.category(c) != "Mn"))
    text = "".join(out).replace("\n", " ").replace("\r", " ").replace("\t", " ")
    return _ALLOWED.sub("", text)


def fmt_str(value, size: int, align: str = "l", sanitize: bool = True) -> str:
    if isinstance(value, bool):
        value = ""  # flags rendered as text fields are blank unless explicitly set
    text = clean_text(value) if sanitize else ("" if value is None else str(value))
    text = text[:size]
    return text.rjust(size) if align == "r" else text.ljust(size)


def fmt_num(value, size: int, decimals: int = 0, signed: bool = False, pos: str = "0", neg: str = "N") -> str:
    number = Decimal(str(value or 0)).quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP)
    if number < 0 and not signed:
        # Un campo sin signo no puede llevar un importe negativo: escribirlo en positivo falsearía la declaración
        raise BoeError(f"El importe {value} es negativo y esta casilla del fichero no admite signo. Revisa el "
                       "dato de origen (p. ej. un abono registrado como factura normal).")
    sign = neg if number < 0 else pos
    digits = size - (1 if signed else 0)
    body = str(abs(number)).replace(".", "") if decimals else str(int(abs(number)))
    if decimals and "." not in str(abs(number)):
        body = body + "0" * decimals
    if len(body) > digits:
        raise BoeError(f"El importe {value} no cabe en un campo de {size} posiciones.")
    return (sign if signed else "") + body.rjust(digits, "0")


def fmt_bool(value, yes: str = "X", no: str = " ") -> str:
    return (yes if value else no)[:1] or " "


# ---------------------------------------------------------------------------
# Layout rendering
# ---------------------------------------------------------------------------
@lru_cache(maxsize=None)
def load_layout(model: str, year: int | None = None) -> dict:
    """Diseño de registro aplicable al ejercicio: ``<modelo>_<año>.json`` más reciente que no supere ``year``;
    si no hay ninguno, ``<modelo>.json`` (diseño base)."""
    if year is not None:
        versions = sorted((int(m.group(1)), path) for path in LAYOUT_DIR.glob(f"{model}_*.json")
                          if (m := re.fullmatch(rf"{model}_(\d{{4}})\.json", path.name)))
        applicable = [path for y, path in versions if y <= int(year)]
        if applicable:
            return json.loads(applicable[-1].read_text(encoding="utf-8"))
    return json.loads((LAYOUT_DIR / f"{model}.json").read_text(encoding="utf-8"))


def layout_year_note(model: str, year: int | None) -> str | None:
    """Aviso cuando el fichero de un ejercicio se genera con el diseño de registro de uno anterior.

    La AEAT publica un diseño por ejercicio para algunos modelos (190, 390): si el del año pedido todavía no está
    en la app se usa el último, y hay que comprobar en la sede que no haya cambiado antes de importarlo.
    """
    if year is None:
        return None
    years = sorted(int(m.group(1)) for path in LAYOUT_DIR.glob(f"{model}_*.json")
                   if (m := re.fullmatch(rf"{model}_(\d{{4}})\.json", path.name)))
    applicable = [y for y in years if y <= int(year)]
    if applicable and applicable[-1] < int(year):
        return (f"El fichero del modelo {model} de {year} se genera con el diseño de registro de {applicable[-1]}, "
                "el último incorporado. Antes de importarlo, comprueba en la sede de la AEAT si se ha publicado un "
                f"diseño nuevo para {year}.")
    return None


def _value(src: dict, ctx: dict, boxes, rec: dict | None):
    kind = src.get("k")
    if kind == "fixed":
        return src.get("v", "")
    if kind == "ctx":
        return ctx.get(src["v"], "")
    if kind == "box":
        return boxes(src["v"])
    if kind == "rec":
        return (rec or {}).get(src["v"], "")
    if kind == "tpl":
        return src["v"].format(year=ctx["year"], period=ctx["period"])
    return None  # blank


def render_page(layout: dict, page: str, ctx: dict, boxes, rec: dict | None = None) -> str:
    out = []
    for f in layout["pages"][page]:
        t = f["t"]
        if t == "page":
            when = f.get("when")
            if when and not ctx.get(when):
                continue
            if f.get("repeat"):
                for r in ctx.get(f["repeat"], []):
                    out.append(render_page(layout, f["page"], ctx, boxes, r))
            else:
                out.append(render_page(layout, f["page"], ctx, boxes, rec))
            continue
        src = f.get("src", {"k": "blank"})
        val = _value(src, ctx, boxes, rec)
        if t == "str":
            if src.get("k") == "fixed" and src.get("v") == "\r\n":
                out.append("\r\n")
                continue
            out.append(fmt_str(val, f["s"], f.get("a", "l"), sanitize=src.get("k") not in ("fixed", "tpl")))
        elif t in ("num", "int"):
            if isinstance(val, bool):
                val = int(val)
            try:
                out.append(fmt_num(val if val not in (None, "") else 0, f["s"], f.get("d", 0) if t == "num" else 0,
                                   f.get("sg", False), f.get("pos", "0"), f.get("neg", "N")))
            except (ArithmeticError, ValueError) as exc:
                raise BoeError(f"Campo «{f['n']}» ({page}): valor no numérico {val!r}.") from exc
        elif t == "bool":
            out.append(fmt_bool(val, f.get("y", "X"), f.get("no", " ")))
    return "".join(out)


def render(model: str, ctx: dict, boxes) -> bytes:
    layout = load_layout(model, int(ctx["year"]) if str(ctx.get("year", "")).isdigit() else None)
    text = render_page(layout, layout["root"], ctx, boxes)
    return text.encode("iso-8859-1", errors="replace")


# ---------------------------------------------------------------------------
# Helpers for context
# ---------------------------------------------------------------------------
def province_code(postal_code: str | None, country: str = "ES") -> str:
    if country and country != "ES":
        return "99"
    pc = re.sub(r"\D", "", postal_code or "")
    return pc[:2].zfill(2) if len(pc) >= 4 else ""


def spanish_nif(nif: str | None) -> str:
    return re.sub(r"[^A-Z0-9]", "", (nif or "").upper())[-9:]


def vat_with_prefix(nif: str | None, country: str | None) -> str:
    nif = re.sub(r"[^A-Z0-9]", "", (nif or "").upper())
    prefix = "EL" if country == "GR" else (country or "")
    if prefix and not nif.startswith(prefix):
        nif = prefix + nif
    return nif


def iban_clean(iban: str | None) -> str:
    return re.sub(r"\s", "", (iban or "").upper())


def declaration_id(model: str, year: int, user_id: int) -> str:
    """Número identificativo de 13 dígitos que empieza por el código del modelo."""
    seq = (user_id * 100 + (year % 100)) % 10**10
    return f"{model}{seq:010d}"


def person_names(profile: TaxProfile) -> tuple[str, str, str]:
    """(razon, apellidos, nombre) en el formato de la AEAT: APELLIDO1 APELLIDO2 NOMBRE."""
    apellidos = (profile.apellidos or "").strip()
    nombre = (profile.nombre_pila or "").strip()
    if apellidos or nombre:
        return f"{apellidos} {nombre}".strip(), apellidos, nombre
    return profile.nombre_fiscal or "", profile.nombre_fiscal or "", ""


# ---------------------------------------------------------------------------
# Context per model
# ---------------------------------------------------------------------------
def base_context(model: str, profile: TaxProfile, year: int, period: str) -> dict:
    razon, apellidos, nombre = person_names(profile)
    cfg = current_app.config
    return {
        "nif": spanish_nif(profile.nif), "razon": razon, "apellidos": apellidos, "nombre": nombre,
        "year": str(year), "period": period,
        "software_version": cfg.get("AEAT_SOFTWARE_VERSION", "GA10"),
        "developer_nif": cfg.get("AEAT_DEVELOPER_NIF", ""),
        "complementaria": False, "sustitutiva": False, "statement_flag": " ", "previous_number": "",
        "devolucion_mensual": False, "sii": False, "sin_actividad": False, "marca_sepa": 0,
        "iban_did": "", "iban_domiciliacion": "", "bic_extranjero": "",
        "exonerado_390": 0, "volumen_operaciones_flag": 0, "flag_gasolinas": 0, "pagina_4t_exonerados": False,
        "support_type": "T", "contact_phone": re.sub(r"\D", "", profile.telefono or "")[-9:],
        "contact_name": razon, "contact_email": profile.email_facturacion or "",
        "declaration_id": declaration_id(model, year, profile.user_id),
        "bdns_default": "000000" if year > 2024 else "",
        "actividad": profile.actividad or "", "clave_actividad": profile.clave_actividad or "A05",
        "epigrafe_iae": re.sub(r"\D", "", profile.epigrafe_iae or "")[:4], "has_347": profile.obligado_347,
    }


def _payment_code(result_type: str, domiciliar: bool, last_period: bool, model: str) -> str:
    if result_type == "ingresar":
        return "U" if domiciliar else "I"
    if model == "303":
        if result_type == "devolver":
            return "D"
        if result_type == "compensar":
            return "C"
        return "N"
    if model in {"130", "131"}:
        if result_type == "negativa":
            return "N" if last_period else "B"
        return "N"
    return "N"  # 111 / 115: sin retenciones


def generate(model: str, user_id: int, year: int, period: str, inputs: dict | None = None,
             filing: TaxFiling | None = None) -> BoeFile:
    if model in NOT_APPLICABLE:
        raise BoeError(NOT_APPLICABLE[model])
    if model not in SUPPORTED:
        raise BoeError("Modelo no soportado.")
    inputs = inputs or {}
    profile = TaxProfile.query.filter_by(user_id=user_id).first()
    errors = []
    if not profile or not profile.nif:
        errors.append("Falta tu NIF en Ajustes → Perfil fiscal.")
    if not profile or not (profile.nombre_fiscal or profile.apellidos):
        errors.append("Faltan tus apellidos y nombre en Ajustes → Perfil fiscal.")
    if errors:
        raise BoeError(" ".join(errors))

    result = calculate(model, user_id, year, period, inputs)
    ctx = base_context(model, profile, year, period)
    warnings: list[str] = []
    last_period = period in ("4T", "12")
    domiciliar = str(inputs.get("domiciliar", "0")) in {"1", "on", "true"}
    iban = iban_clean(inputs.get("iban") or profile.iban)

    if model == "131" and result.box("09"):
        raise BoeError("Tu 131 aplica la minoración de la casilla 09 (rendimiento neto del año anterior ≤ 12.000 €). "
                       "El diseño de la AEAT exige indicar el tramo con un código que la app no puede generar con "
                       "seguridad: presenta este trimestre en el formulario de la Sede copiando las casillas del borrador.")
    if model == "131":
        ctx["tramo_131"] = "0"
    if model in {"303", "130", "131", "111", "115"}:
        just = re.sub(r"\D", "", str(inputs.get("justificante_anterior") or ""))
        prev = str(inputs.get("complementaria") or "").strip()
        if just or (prev and prev not in {"0", "0,00", "0.00"}):
            if len(just) != 13:
                raise BoeError("Para una declaración complementaria o rectificativa indica el número de justificante "
                               "de la declaración anterior (13 dígitos, figura en su justificante de presentación).")
            ctx["complementaria"] = True
            ctx["previous_number"] = just
            warnings.append("Fichero marcado como " + ("autoliquidación rectificativa" if model == "303" else
                            "declaración complementaria") + f" de la n.º {just}.")
        if domiciliar and not iban:
            raise BoeError("Para domiciliar el pago indica tu IBAN en el perfil fiscal.")
        code = _payment_code(result.result_type, domiciliar, last_period, model)
        ctx["result_code"] = code
        ctx["sin_actividad"] = code == "N" and model == "303"
        if code == "U":
            ctx["iban_did"] = ctx["iban_domiciliacion"] = iban
            ctx["has_did"] = True
        if model == "303":
            if code == "D":
                if not iban:
                    raise BoeError("Para solicitar la devolución indica tu IBAN en el perfil fiscal.")
                ctx["iban_did"] = iban
                ctx["marca_sepa"] = 1 if iban.startswith("ES") else 2
            if last_period:
                ctx["exonerado_390"] = 2  # no exonerado: presenta el 390
                ctx["volumen_operaciones_flag"] = 1 if _has_volume(user_id, year) else 2
            # Nota 8 del diseño 2026: "0" en 1T-4T y 01; "1"/"2" (No) a partir del periodo mensual 02
            ctx["flag_gasolinas"] = "2" if (period.isdigit() and period != "01") else "0"
    elif model == "390":
        ctx["period"] = "0A"
    elif model in INFORMATIVE:
        ctx["period"] = period if model == "349" else "0A"
        ctx.update(_informative_records(model, result, profile, warnings))

    def boxes(code):
        value = result.box(code)
        return value if value not in (None, "") else 0

    content = render(model, ctx, boxes)
    nif = ctx["nif"]
    if model in SELF_ASSESSMENT:
        filename = f"{model}.txt"  # nombre que espera el formulario de la Sede (diseños de registro, nota 2)
    else:
        filename = f"{nif}_{model}_{year}_{ctx['period']}.txt"
    warnings += [w for w in result.warnings if "no tienes que presentar" in w]
    return BoeFile(filename=filename, content=content, warnings=warnings)


def _has_volume(user_id: int, year: int) -> bool:
    from ...models import Invoice

    return Invoice.query.filter(Invoice.user_id == user_id, Invoice.direction == "emitida", Invoice.year == year,
                                Invoice.status.in_(["emitida", "pagada"])).first() is not None


def _informative_records(model: str, result, profile: TaxProfile, warnings: list[str]) -> dict:
    rows = result.tables[0]["rows"] if result.tables else []
    records = []
    contacts = {spanish_nif(c.nif): c for c in Contact.query.filter_by(user_id=profile.user_id).all() if c.nif}
    missing_nif = 0
    for r in rows:
        nif = (r.get("nif") or "").upper()
        if not nif:
            missing_nif += 1
            continue
        contact = contacts.get(spanish_nif(nif))
        if model == "349":
            records.append({"nif": vat_with_prefix(nif, r.get("pais")), "name": r.get("nombre"),
                            "clave": r.get("clave"), "base": r.get("base")})
            continue
        prov = province_code(contact.postal_code if contact else (r.get("cp") or ""), contact.country if contact else "ES")
        if not prov:
            warnings.append(f"{r.get('nombre')}: falta el código postal; no se puede deducir la provincia.")
        if model == "347":
            records.append({"nif": spanish_nif(nif), "name": r.get("nombre"), "province_code": prov or "00",
                            "country_code": "", "clave": r.get("clave"), "total": r.get("total"),
                            "t1": r.get("t1"), "t2": r.get("t2"), "t3": r.get("t3"), "t4": r.get("t4"),
                            "isp": False, "community_vat": ""})
        elif model == "190" and r.get("clave") in ("A", "L"):
            records.append({"nif": spanish_nif(nif), "name": r.get("nombre"), "province_code": prov or "00",
                            "clave": r["clave"], "subclave": r.get("subclave") or "01",
                            "signo_dinerarias": "N" if Decimal(r["base"]) < 0 else " ",
                            "base": abs(Decimal(r["base"])), "retencion": abs(Decimal(r["retencion"])),
                            **(r.get("adicionales") or {})})
        elif model == "190":
            rate = (Decimal(r["retencion"]) / Decimal(r["base"]) * 100) if Decimal(r.get("base") or 0) else Decimal(15)
            records.append({"nif": spanish_nif(nif), "name": r.get("nombre"), "province_code": prov or "00",
                            "clave": "G", "subclave": "03" if rate.quantize(Decimal("1")) == 7 else "01",
                            "signo_dinerarias": "N" if Decimal(r["base"]) < 0 else " ",
                            "base": abs(Decimal(r["base"])), "retencion": abs(Decimal(r["retencion"]))})
        elif model == "180":
            if not r.get("catastral"):
                warnings.append(f"{r.get('nombre')}: falta la referencia catastral del inmueble.")
            rate = (Decimal(r["retencion"]) / Decimal(r["base"]) * 100) if Decimal(r.get("base") or 0) else Decimal(19)
            records.append({"nif": spanish_nif(nif), "name": r.get("nombre"), "province_code": prov or "00",
                            "base": abs(Decimal(r["base"])), "signo": "N" if Decimal(r["base"]) < 0 else " ",
                            "pct": rate.quantize(Decimal("0.01")), "retencion": abs(Decimal(r["retencion"])),
                            "situacion": "1" if r.get("catastral") else "4", "catastral": r.get("catastral") or "",
                            "via": (contact.property_address if contact else "") or "",
                            "municipio": (contact.property_city if contact else "") or "",
                            "cp": re.sub(r"\D", "", (contact.property_postal_code if contact else "") or ""),
                            "prov_inmueble": province_code(contact.property_postal_code if contact else "")})
            if contact and not contact.property_address:
                warnings.append(f"{r.get('nombre')}: indica la dirección del local alquilado en la ficha del proveedor.")
    if missing_nif:
        warnings.append(f"{missing_nif} tercero(s) sin NIF se han excluido del fichero: complétalos y vuelve a generarlo.")
    total = sum((Decimal(x.get("total", x.get("base", 0)) or 0) for x in records), Decimal(0))
    total_ret = sum((Decimal(x.get("retencion", 0) or 0) for x in records), Decimal(0))
    refunds = []
    if model == "349" and len(result.tables) > 1:
        for r in result.tables[1]["rows"]:
            if not r.get("nif"):
                continue
            refunds.append({"nif": vat_with_prefix(r["nif"], r.get("pais")), "name": r.get("nombre"),
                            "clave": r.get("clave"), "ejercicio": str(r["ejercicio"]), "periodo": r["periodo"],
                            "base": max(Decimal(r["base"]), Decimal(0)), "base_prev": Decimal(r["base_prev"])})
    return {"records": records, "inmuebles": [], "refunds": refunds, "total_records": len(records),
            "total_amount": total, "total_retenciones": total_ret, "total_refunds": len(refunds),
            "total_refunds_amount": sum((x["base"] for x in refunds), Decimal(0)),
            "total_inmuebles": 0, "total_inmuebles_amount": 0}
