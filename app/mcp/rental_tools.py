"""Herramientas MCP de inmuebles en alquiler (rendimientos del capital inmobiliario).

Reutilizan las mismas validaciones y el mismo cálculo que las pantallas, de modo
que lo que hace el asistente y lo que ve el usuario en la app coincide siempre.
"""
from __future__ import annotations

from datetime import date

from ..documents.storage import UploadError, save_bytes
from ..extensions import db
from ..models import Lease, Property, RentalExpense, RentalIncome, User
from ..rentals import rules
from ..rentals.calculator import as_dict, compute, renta_sheet
from ..rentals.routes import _fill_expense, _fill_income, _fill_lease, _fill_property, generate_monthly_incomes
from .tools import _DATE, Tool, ToolError, _abs_url, _decode_file, _reg


class _Form(dict):
    """dict con la interfaz mínima de request.form (get con type=)."""

    def get(self, key, default=None, type=None):  # noqa: A002 - misma firma que werkzeug
        value = super().get(key, default)
        if type is not None and value not in (None, ""):
            try:
                return type(value)
            except (TypeError, ValueError):
                return default
        return value


def _s(v):
    return "" if v is None else str(v)


def _on(v) -> str:
    return "on" if v else ""


def _year(args) -> int:
    y = args.get("ejercicio") or date.today().year
    if not isinstance(y, int) or not 2000 <= y <= 2100:
        raise ToolError("'ejercicio' no es válido.")
    return y


def _property(user: User, pid) -> Property:
    p = Property.query.filter_by(id=int(pid or 0), user_id=user.id).first()
    if not p:
        raise ToolError("No existe ningún inmueble con ese id. Usa listar_inmuebles.")
    return p


def _fail(errors: list[str]):
    db.session.rollback()
    raise ToolError(" ".join(errors))


def _attach_b64(user: User, args: dict, obj) -> dict | None:
    decoded = _decode_file(args)
    if not decoded:
        return None
    try:
        doc = save_bytes(user.id, decoded[0], decoded[1], kind="justificante")
    except UploadError as exc:
        _fail([str(exc)])
    obj.document_id = doc.id
    return {"id": doc.id, "url": _abs_url("documents.view", doc_id=doc.id)}


def _lease_info(lz: Lease) -> dict:
    red = rules.contract_reduction(lz, lz.property)
    return {"id": lz.id, "arrendatario": lz.tenant_name, "nif": lz.tenant_nif, "tipo": lz.kind,
            "fecha_contrato": lz.contract_date.isoformat(), "inicio": lz.start_date.isoformat(),
            "fin": lz.end_date.isoformat() if lz.end_date else None, "renta_mensual": float(lz.monthly_rent),
            "pariente": lz.related_party, "reduccion_sugerida_pct": float(red.pct), "motivo_reduccion": red.reason,
            "avisos": red.warnings}


# ---------------------------------------------------------------------------
# Lectura
# ---------------------------------------------------------------------------
def listar_inmuebles(user: User, args: dict) -> dict:
    year = _year(args)
    out = []
    for p in Property.query.filter_by(user_id=user.id).order_by(Property.alias):
        r = compute(p, year)
        out.append({"id": p.id, "nombre": p.alias, "uso": p.use, "referencia_catastral": p.catastral_ref,
                    "direccion": p.address, "titularidad_pct": float(p.ownership_pct),
                    "contratos": [_lease_info(lz) for lz in p.leases],
                    "resumen": {"dias_arrendado": r.days_rented, "ingresos": float(r.income),
                                "rendimiento_neto": float(r.net), "reduccion": float(r.reduction),
                                "rendimiento_neto_reducido": float(r.reduced_net),
                                "imputacion_rentas": float(r.imputed_income), "avisos": len(r.warnings)},
                    "url": _abs_url("rentals.detail", pid=p.id, ejercicio=year)})
    return {"ejercicio": year, "inmuebles": out}


def calcular_rendimiento_alquiler(user: User, args: dict) -> dict:
    year = _year(args)
    props = [_property(user, args["inmueble_id"])] if args.get("inmueble_id") else \
        Property.query.filter_by(user_id=user.id).order_by(Property.alias).all()
    if not props:
        raise ToolError("No hay inmuebles registrados.")
    results = []
    for p in props:
        r = compute(p, year)
        data = as_dict(r)
        data["ficha_renta_web"] = [{"apartado": row["section"], "dato": row["label"],
                                    "valor": float(row["value"]) if row["kind"] in {"eur", "pct"} else row["value"],
                                    "detalle": row["hint"]} for row in renta_sheet(r)]
        data["url"] = _abs_url("rentals.detail", pid=p.id, ejercicio=year)
        results.append(data)
    totals = {k: round(sum(d[k] for d in results), 2) for k in
              ("ingresos_integros", "rendimiento_neto", "reduccion_total", "rendimiento_neto_reducido", "retenciones")}
    totals["imputacion_rentas"] = round(sum(d["imputacion_rentas"]["importe"] for d in results), 2)
    return {"ejercicio": year, "inmuebles": results, "totales": totals,
            "nota": "Importes en la parte del usuario (× % de titularidad). Se declaran en la Renta (modelo 100), "
                    "apartado de rendimientos del capital inmobiliario."}


def guia_gastos_alquiler(user: User, args: dict) -> dict:
    data = rules.guide_dict()
    data["reduccion_vivienda"] = {
        "requisitos": list(rules.REDUCTION_REQUIREMENTS),
        "contratos_antes_26_05_2023": "60 %",
        "contratos_26_05_2023_a_30_11_2026": "90 % rebaja >5 % en zona tensionada; 70 % primer alquiler en zona "
                                             "tensionada a joven 18-35 o alquiler social; 60 % rehabilitación; 50 % resto",
        "contratos_desde_01_12_2026": "RDL 29/2026: 100/95/90/85/70 % si rebaja >5 %; 50 % si no sube; 40-15 % si "
                                      "sube; primer alquiler 100 % bajo índice, 95/90/85 % zona/edad, 50 % si iguala o "
                                      "supera el límite; 70 % social; 60 % rehabilitación; 80 % prórroga tácita",
    }
    return data


# ---------------------------------------------------------------------------
# Escritura
# ---------------------------------------------------------------------------
_PROPERTY_MAP = {"nombre": "alias", "uso": "use", "referencia_catastral": "catastral_ref", "direccion": "address",
                 "codigo_postal": "postal_code", "municipio": "city", "provincia": "province",
                 "titularidad_pct": "ownership_pct", "forma_adquisicion": "acquisition_kind",
                 "fecha_adquisicion": "acquisition_date", "fecha_venta": "sale_date",
                 "precio_adquisicion": "acquisition_price", "gastos_adquisicion": "acquisition_costs",
                 "valor_catastral": "cadastral_value", "valor_catastral_construccion": "cadastral_building_value",
                 "amortizacion_pct": "depreciation_pct", "amortizacion_anterior": "prior_depreciation",
                 "notas": "notes"}


def guardar_inmueble(user: User, args: dict) -> dict:
    if args.get("id"):
        p = _property(user, args["id"])
        current = {"alias": p.alias, "use": p.use, "urban": "1" if p.urban else "0", "catastral_ref": p.catastral_ref,
                   "address": p.address, "postal_code": p.postal_code, "city": p.city, "province": p.province,
                   "ownership_pct": p.ownership_pct, "acquisition_kind": p.acquisition_kind,
                   "acquisition_date": p.acquisition_date, "sale_date": p.sale_date,
                   "acquisition_price": p.acquisition_price, "acquisition_costs": p.acquisition_costs,
                   "cadastral_value": p.cadastral_value, "cadastral_building_value": p.cadastral_building_value,
                   "cadastral_revised": _on(p.cadastral_revised), "depreciation_pct": p.depreciation_pct,
                   "prior_depreciation": p.prior_depreciation, "notes": p.notes}
    else:
        p = Property(user_id=user.id)
        current = {"use": "vivienda", "urban": "1", "ownership_pct": "100", "depreciation_pct": "3",
                   "cadastral_revised": "on", "acquisition_kind": "onerosa"}
    form = _Form({k: _s(v) for k, v in current.items()})
    for src, dst in _PROPERTY_MAP.items():
        if src in args:
            form[dst] = _s(args[src])
    if "urbano" in args:
        form["urban"] = "1" if args["urbano"] else "0"
    if "valores_catastrales_revisados" in args:
        form["cadastral_revised"] = _on(args["valores_catastrales_revisados"])
    errors = _fill_property(p, form)
    if errors:
        _fail(errors)
    db.session.add(p)
    db.session.commit()
    return {"ok": True, "inmueble_id": p.id, "url": _abs_url("rentals.detail", pid=p.id)}


_LEASE_MAP = {"arrendatario": "tenant_name", "nif_arrendatario": "tenant_nif", "tipo": "kind",
              "fecha_contrato": "contract_date", "fecha_inicio": "start_date", "fecha_fin": "end_date",
              "renta_mensual": "monthly_rent", "iva_pct": "vat_rate", "retencion_pct": "withholding_rate",
              "renta_contrato_anterior": "previous_rent", "limite_indice_precios": "price_limit",
              "inicio_prorroga_tacita": "tacit_extension_from", "reduccion_manual_pct": "reduction_override",
              "notas": "notes"}
_LEASE_FLAGS = {"pariente": "related_party", "zona_tensionada": "tense_zone", "inquilino_18_35": "young_tenant",
                "primer_alquiler": "first_rental", "alquiler_social": "social_rental", "rehabilitada": "rehabilitated",
                "gran_tenedor": "large_holder", "renovacion_mismo_inquilino": "renewal_same_tenant"}


def guardar_contrato_alquiler(user: User, args: dict) -> dict:
    if args.get("id"):
        lz = Lease.query.filter_by(id=int(args["id"]), user_id=user.id).first()
        if not lz:
            raise ToolError("No existe ese contrato.")
        p = lz.property
    else:
        p = _property(user, args.get("inmueble_id"))
        lz = Lease(user_id=user.id, property_id=p.id)
    form = _Form({
        "tenant_name": lz.tenant_name, "tenant_nif": lz.tenant_nif, "kind": lz.kind or "vivienda",
        "contract_date": lz.contract_date, "start_date": lz.start_date, "end_date": lz.end_date,
        "monthly_rent": lz.monthly_rent, "vat_rate": lz.vat_rate or 0, "withholding_rate": lz.withholding_rate or 0,
        "previous_rent": lz.previous_rent, "price_limit": lz.price_limit or "sin_limite",
        "tacit_extension_from": lz.tacit_extension_from, "reduction_override": lz.reduction_override,
        "notes": lz.notes, **{dst: _on(getattr(lz, dst)) for dst in _LEASE_FLAGS.values()}})
    form = _Form({k: _s(v) for k, v in form.items()})
    for src, dst in _LEASE_MAP.items():
        if src in args:
            form[dst] = _s(args[src])
    for src, dst in _LEASE_FLAGS.items():
        if src in args:
            form[dst] = _on(args[src])
    errors = _fill_lease(lz, form)
    if errors:
        _fail(errors)
    db.session.add(lz)
    db.session.commit()
    created = 0
    if args.get("generar_rentas_ejercicio"):
        created = generate_monthly_incomes(lz, int(args["generar_rentas_ejercicio"]))
        db.session.commit()
    return {"ok": True, "contrato": _lease_info(lz), "mensualidades_creadas": created}


def generar_rentas_alquiler(user: User, args: dict) -> dict:
    lz = Lease.query.filter_by(id=int(args.get("contrato_id") or 0), user_id=user.id).first()
    if not lz:
        raise ToolError("No existe ese contrato.")
    if not lz.monthly_rent or lz.monthly_rent <= 0:
        raise ToolError("El contrato no tiene renta mensual.")
    n = generate_monthly_incomes(lz, _year(args))
    db.session.commit()
    return {"ok": True, "mensualidades_creadas": n}


def registrar_ingreso_inmueble(user: User, args: dict) -> dict:
    p = _property(user, args.get("inmueble_id"))
    i = RentalIncome(user_id=user.id, property_id=p.id)
    form = _Form({"date": _s(args.get("fecha") or date.today().isoformat()), "concept": args.get("concepto", "renta"),
                  "amount": _s(args.get("importe")), "withholding": _s(args.get("retencion")),
                  "lease_id": _s(args.get("contrato_id")), "collected": _on(args.get("cobrado", True)),
                  "description": args.get("descripcion")})
    errors = _fill_income(i, p, form, {})
    if errors:
        _fail(errors)
    if args.get("contrato_id") and not i.lease_id:
        _fail(["El contrato indicado no es de este inmueble."])
    doc = _attach_b64(user, args, i)
    db.session.add(i)
    db.session.commit()
    return {"ok": True, "ingreso_id": i.id, "documento": doc}


def registrar_gasto_inmueble(user: User, args: dict) -> dict:
    p = _property(user, args.get("inmueble_id"))
    e = RentalExpense(user_id=user.id, property_id=p.id)
    form = _Form({"date": _s(args.get("fecha") or date.today().isoformat()), "category": args.get("categoria"),
                  "amount": _s(args.get("importe")), "allocation": args.get("reparto"),
                  "description": args.get("descripcion"), "provider_name": args.get("proveedor"),
                  "provider_nif": args.get("nif_proveedor")})
    errors = _fill_expense(e, form, {})
    if errors:
        _fail(errors)
    doc = _attach_b64(user, args, e)
    db.session.add(e)
    db.session.commit()
    cat = rules.CATEGORIES[e.category]
    return {"ok": True, "gasto_id": e.id, "categoria": cat.label, "deducible": cat.deductible,
            "tratamiento": cat.notes[0] if cat.notes else cat.what, "reparto": e.allocation, "documento": doc}


# ---------------------------------------------------------------------------
_YEAR = {"type": "integer", "description": "Ejercicio (año natural). Por defecto, el actual."}
_FILE = {"nombre_fichero": {"type": "string"},
         "contenido_base64": {"type": "string", "description": "Factura o recibo en PDF/imagen, en Base64"}}

_reg(Tool("listar_inmuebles", "Listar inmuebles en alquiler",
          "Inmuebles alquilados del usuario con sus contratos, la reducción sugerida de cada contrato y un resumen "
          "del rendimiento del ejercicio.",
          {"type": "object", "properties": {"ejercicio": _YEAR}, "additionalProperties": False}, listar_inmuebles))
_reg(Tool("calcular_rendimiento_alquiler", "Calcular el rendimiento del alquiler (Renta)",
          "Calcula, por inmueble y ejercicio, el rendimiento del capital inmobiliario: ingresos íntegros, intereses y "
          "reparaciones con su límite y pendientes de 4 años, resto de gastos deducibles, amortización, reducción por "
          "alquiler de vivienda, mínimo por parentesco, imputación de rentas de días vacíos, retenciones y la ficha "
          "con los datos para Renta WEB. Sin inmueble_id, calcula todos.",
          {"type": "object", "properties": {"inmueble_id": {"type": "integer"}, "ejercicio": _YEAR},
           "additionalProperties": False}, calcular_rendimiento_alquiler))
_reg(Tool("guia_gastos_alquiler", "Qué gastos del alquiler son deducibles",
          "Guía oficial de gastos deducibles, amortizables y no deducibles de un inmueble alquilado (art. 23 LIRPF y "
          "13-14 RIRPF) y de la reducción por alquiler de vivienda. Úsala para clasificar un gasto antes de registrarlo.",
          {"type": "object", "properties": {}, "additionalProperties": False}, guia_gastos_alquiler))
_reg(Tool("guardar_inmueble", "Crear o modificar un inmueble",
          "Da de alta un inmueble alquilado (o lo modifica si se indica id). Los importes son del inmueble completo; "
          "titularidad_pct es la parte del usuario.",
          {"type": "object", "properties": {
              "id": {"type": "integer", "description": "Solo para modificar"},
              "nombre": {"type": "string"}, "uso": {"type": "string", "enum": list(rules.USES)},
              "urbano": {"type": "boolean"},
              "referencia_catastral": {"type": "string", "description": "20 caracteres"},
              "direccion": {"type": "string"}, "codigo_postal": {"type": "string"}, "municipio": {"type": "string"},
              "provincia": {"type": "string"}, "titularidad_pct": {"type": "number", "minimum": 0.01, "maximum": 100},
              "forma_adquisicion": {"type": "string", "enum": ["onerosa", "lucrativa"]},
              "fecha_adquisicion": _DATE, "fecha_venta": _DATE,
              "precio_adquisicion": {"type": "number", "description": "Precio o valor en Sucesiones/Donaciones"},
              "gastos_adquisicion": {"type": "number", "description": "Notaría, registro, ITP/IVA, AJD, agencia"},
              "valor_catastral": {"type": "number"}, "valor_catastral_construccion": {"type": "number"},
              "valores_catastrales_revisados": {"type": "boolean", "description": "Revisados desde 2012 (1,1 %)"},
              "amortizacion_pct": {"type": "number", "minimum": 0, "maximum": 3},
              "amortizacion_anterior": {"type": "number"}, "notas": {"type": "string"}},
           "additionalProperties": False}, guardar_inmueble, write=True))
_reg(Tool("guardar_contrato_alquiler", "Crear o modificar un contrato de alquiler",
          "Registra un contrato de un inmueble (o lo modifica con id). La fecha de firma y las circunstancias "
          "determinan la reducción. Opcionalmente genera las mensualidades de un ejercicio.",
          {"type": "object", "properties": {
              "id": {"type": "integer"}, "inmueble_id": {"type": "integer"},
              "arrendatario": {"type": "string"}, "nif_arrendatario": {"type": "string"},
              "tipo": {"type": "string", "enum": list(rules.LEASE_KINDS)},
              "fecha_contrato": _DATE, "fecha_inicio": _DATE, "fecha_fin": _DATE,
              "renta_mensual": {"type": "number"}, "iva_pct": {"type": "number", "enum": [0, 21]},
              "retencion_pct": {"type": "number", "enum": [0, 19]},
              "pariente": {"type": "boolean", "description": "Cónyuge o pariente hasta 3.er grado"},
              "zona_tensionada": {"type": "boolean"}, "inquilino_18_35": {"type": "boolean"},
              "primer_alquiler": {"type": "boolean"},
              "renta_contrato_anterior": {"type": "number", "description": "Última renta mensual del contrato anterior"},
              "limite_indice_precios": {"type": "string", "enum": list(rules.PRICE_LIMIT)},
              "renovacion_mismo_inquilino": {"type": "boolean"}, "alquiler_social": {"type": "boolean"},
              "rehabilitada": {"type": "boolean"}, "gran_tenedor": {"type": "boolean"},
              "inicio_prorroga_tacita": _DATE,
              "reduccion_manual_pct": {"type": "number", "minimum": 0, "maximum": 100},
              "generar_rentas_ejercicio": {"type": "integer"}, "notas": {"type": "string"}},
           "additionalProperties": False}, guardar_contrato_alquiler, write=True))
_reg(Tool("generar_rentas_alquiler", "Generar las mensualidades de un contrato",
          "Crea una renta por cada mes del ejercicio con el contrato vigente (prorrateada en meses incompletos); "
          "no duplica las que ya existen.",
          {"type": "object", "properties": {"contrato_id": {"type": "integer"}, "ejercicio": _YEAR},
           "required": ["contrato_id"], "additionalProperties": False}, generar_rentas_alquiler, write=True))
_reg(Tool("registrar_ingreso_inmueble", "Registrar un ingreso de alquiler",
          "Registra un cobro del inquilino (renta, gastos repercutidos u otros), sin IVA, con su retención si la hay.",
          {"type": "object", "properties": {
              "inmueble_id": {"type": "integer"}, "contrato_id": {"type": "integer"}, "fecha": _DATE,
              "concepto": {"type": "string", "enum": list(rules.INCOME_CONCEPTS)},
              "importe": {"type": "number", "exclusiveMinimum": 0}, "retencion": {"type": "number", "minimum": 0},
              "cobrado": {"type": "boolean"}, "descripcion": {"type": "string"}, **_FILE},
           "required": ["inmueble_id", "importe"], "additionalProperties": False},
          registrar_ingreso_inmueble, write=True))
_reg(Tool("registrar_gasto_inmueble", "Registrar un gasto de un inmueble",
          "Registra un gasto del inmueble alquilado en su categoría fiscal (consulta guia_gastos_alquiler si dudas). "
          "Importe del inmueble completo, IVA incluido. 'reparto': anual (IBI, seguro, intereses del año: se deduce la "
          "parte de los días alquilados), fecha (recibo de un periodo concreto) o integro (gasto hecho para el alquiler).",
          {"type": "object", "properties": {
              "inmueble_id": {"type": "integer"}, "fecha": _DATE,
              "categoria": {"type": "string", "enum": list(rules.CATEGORIES)},
              "importe": {"type": "number", "exclusiveMinimum": 0},
              "reparto": {"type": "string", "enum": list(rules.ALLOCATIONS)},
              "descripcion": {"type": "string"}, "proveedor": {"type": "string"}, "nif_proveedor": {"type": "string"},
              **_FILE},
           "required": ["inmueble_id", "categoria", "importe"], "additionalProperties": False},
          registrar_gasto_inmueble, write=True))
