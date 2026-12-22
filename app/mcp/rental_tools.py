"""Herramientas MCP de inmuebles en alquiler (rendimientos del capital inmobiliario).

Reutilizan las mismas validaciones y el mismo cálculo que las pantallas, de modo
que lo que hace el asistente y lo que ve el usuario en la app coincide siempre.
"""
from __future__ import annotations

from datetime import date

from ..documents.storage import UploadError, save_bytes
from ..extensions import db
from ..models import Lease, LeaseRent, Property, RentalExpense, RentalIncome, Tenant, User
from ..rentals import rules, service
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
    """Texto de un campo de formulario. Los decimales van con coma: «123.456» se leería como 123.456 €."""
    if isinstance(v, float):
        return str(v).replace(".", ",")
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


def _property_info(p: Property) -> dict:
    """Todos los datos registrados del inmueble, con los mismos nombres que en guardar_inmueble."""
    return {"id": p.id, "nombre": p.alias, "uso": p.use, "urbano": p.urban, "referencia_catastral": p.catastral_ref,
            "direccion": p.address, "codigo_postal": p.postal_code, "municipio": p.city, "provincia": p.province,
            "titularidad_pct": float(p.ownership_pct or 0), "forma_adquisicion": p.acquisition_kind,
            "fecha_adquisicion": _iso(p.acquisition_date), "fecha_venta": _iso(p.sale_date),
            "precio_adquisicion": float(p.acquisition_price or 0), "gastos_adquisicion": float(p.acquisition_costs or 0),
            "valor_catastral": float(p.cadastral_value or 0),
            "valor_catastral_construccion": float(p.cadastral_building_value or 0),
            "valores_catastrales_revisados": p.cadastral_revised, "amortizacion_pct": float(p.depreciation_pct or 0),
            "amortizacion_anterior": float(p.prior_depreciation or 0), "notas": p.notes}


def _iso(d) -> str | None:
    return d.isoformat() if d else None


def _rent_steps(lz: Lease) -> list[dict]:
    return [{"actualizacion_id": s["id"], "desde": _iso(s["from"]), "hasta": _iso(s["to"]),
             "renta_mensual": float(s["rent"]), "variacion_pct": float(s["change"]) if s["change"] is not None else None,
             "motivo": s["reason"], "notas": s["notes"], "vigente": s["current"]} for s in service.rent_history(lz)]


def _lease_info(lz: Lease) -> dict:
    red = rules.contract_reduction(lz, lz.property)
    return {"id": lz.id, "arrendatario": lz.tenant_name, "nif": lz.tenant_nif, "tipo": lz.kind,
            "fecha_contrato": lz.contract_date.isoformat(), "inicio": lz.start_date.isoformat(),
            "fin": lz.end_date.isoformat() if lz.end_date else None, "inquilino_id": lz.tenant_id,
            "renta_mensual": float(lz.monthly_rent or 0), "renta_actual": float(lz.current_rent),
            "historico_rentas": _rent_steps(lz), "fianza": float(lz.deposit) if lz.deposit is not None else None,
            "garantia_adicional": float(lz.extra_guarantee) if lz.extra_guarantee is not None else None,
            "fianza_devuelta_el": _iso(lz.deposit_returned_on),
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
        out.append({**_property_info(p),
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
              "notas": "notes", "inquilino_id": "tenant_id", "fianza": "deposit",
              "garantia_adicional": "extra_guarantee", "fianza_devuelta_el": "deposit_returned_on"}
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
        "notes": lz.notes, "deposit": lz.deposit, "extra_guarantee": lz.extra_guarantee,
        "deposit_returned_on": lz.deposit_returned_on, **{dst: _on(getattr(lz, dst)) for dst in _LEASE_FLAGS.values()}})
    form = _Form({k: _s(v) for k, v in form.items()})
    for src, dst in _LEASE_MAP.items():
        if src in args:
            form[dst] = _s(args[src])
    for src, dst in _LEASE_FLAGS.items():
        if src in args:
            form[dst] = _on(args[src])
    if args.get("inquilino_id"):
        t = _tenant(user, args["inquilino_id"])
        nif = _s(args.get("nif_arrendatario")).upper().replace(" ", "").replace("-", "")
        if nif and t.nif and nif != t.nif:
            raise ToolError(f"El NIF no coincide con el de la ficha de {t.name} ({t.nif}): corrígelo con guardar_inquilino.")
        if "nif_arrendatario" not in args:
            form["tenant_nif"] = _s(t.nif)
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
    if lz.current_rent <= 0:
        raise ToolError("El contrato no tiene renta mensual.")
    n = generate_monthly_incomes(lz, _year(args))
    db.session.commit()
    return {"ok": True, "mensualidades_creadas": n}


# ---------------------------------------------------------------------------
# Inquilinos e histórico de rentas
# ---------------------------------------------------------------------------
def _lease(user: User, lid) -> Lease:
    lz = Lease.query.filter_by(id=int(lid or 0), user_id=user.id).first()
    if not lz:
        raise ToolError("No existe ese contrato. Usa listar_inmuebles u obtener_inmueble.")
    return lz


def _tenant(user: User, tid) -> Tenant:
    t = service.own_tenant(user.id, tid)
    if t is None:
        raise ToolError("No existe ningún inquilino con ese id. Usa listar_inquilinos.")
    return t


def _entry_info(e: dict, with_property: bool) -> dict:
    lz = e["lease"]
    out = {"contrato_id": lz.id, "estado": e["status"], "inicio": _iso(lz.start_date), "fin": _iso(lz.end_date),
           "tipo": lz.kind, "renta_inicial": float(lz.monthly_rent or 0), "renta_actual": float(e["current"]),
           "historico_rentas": _rent_steps(lz), "cobrado": float(e["received"]), "sin_cobrar": float(e["unpaid"]),
           "fianza": float(lz.deposit) if lz.deposit is not None else None,
           "fianza_devuelta_el": _iso(lz.deposit_returned_on)}
    if with_property:
        out.update(inmueble_id=lz.property_id, inmueble=lz.property.alias)
    else:
        out.update(inquilino_id=lz.tenant_id, inquilino=lz.tenant_name, nif=lz.tenant_nif)
    return out


def _tenant_info(t: Tenant) -> dict:
    return {"id": t.id, "nombre": t.name, "nif": t.nif, "email": t.email, "telefono": t.phone,
            "fecha_nacimiento": _iso(t.birth_date), "direccion": t.address, "iban": t.iban, "notas": t.notes,
            "url": _abs_url("rentals.tenant_detail", tid=t.id) if t.id else None}


def listar_inquilinos(user: User, args: dict) -> dict:
    q = (args.get("texto") or "").strip().casefold()
    out = []
    for t in service.tenants_of(user.id):
        if q and q not in t.name.casefold() and q not in (t.nif or "").casefold():
            continue
        entries = service.tenant_history(t)
        current = [e for e in entries if e["status"] == "vigente"]
        if args.get("solo_actuales") and not current:
            continue
        out.append({**_tenant_info(t), "contratos": len(entries),
                    "vive_o_alquila": [{"inmueble_id": e["lease"].property_id, "inmueble": e["lease"].property.alias,
                                        "contrato_id": e["lease"].id, "renta_actual": float(e["current"])}
                                       for e in current]})
    return {"inquilinos": out}


def obtener_inquilino(user: User, args: dict) -> dict:
    t = _tenant(user, args.get("id"))
    return {**_tenant_info(t), "contratos": [_entry_info(e, True) for e in service.tenant_history(t)]}


_TENANT_MAP = {"nombre": "name", "nif": "nif", "email": "email", "telefono": "phone", "fecha_nacimiento": "birth_date",
               "direccion": "address", "iban": "iban", "notas": "notes"}


def guardar_inquilino(user: User, args: dict) -> dict:
    t = _tenant(user, args["id"]) if args.get("id") else Tenant(user_id=user.id)
    form = _Form({k: _s(getattr(t, k)) for k in _TENANT_MAP.values()})
    form.update({dst: _s(args[src]) for src, dst in _TENANT_MAP.items() if src in args})
    errors = service.fill_tenant(t, form)
    if errors:
        _fail(errors)
    db.session.add(t)
    db.session.commit()
    return {"ok": True, "inquilino": _tenant_info(t)}


def eliminar_inquilino(user: User, args: dict) -> dict:
    t = _tenant(user, args.get("id"))
    name = t.name
    service.delete_tenant(t)
    db.session.commit()
    return {"ok": True, "mensaje": f"Inquilino {name} eliminado."}


def actualizar_renta_alquiler(user: User, args: dict) -> dict:
    lz = _lease(user, args.get("contrato_id"))
    row, done, pending = service.update_rent(
        lz, args.get("desde"), amount=args.get("renta_mensual"), pct=args.get("porcentaje"),
        reason=args.get("motivo") or "acuerdo", notes=args.get("notas"),
        recalc=bool(args.get("recalcular_mensualidades")))
    db.session.commit()
    out = {"ok": True, "contrato_id": lz.id, "actualizacion_id": row.id, "desde": _iso(row.effective_date),
           "renta_mensual": float(row.monthly_rent), "historico_rentas": _rent_steps(lz),
           "mensualidades_recalculadas": done}
    if pending:
        out["aviso"] = (f"{pending} mensualidad(es) ya creadas desde esa fecha siguen con la renta anterior. Si se cobró la "
                        "nueva, corrígelas con editar_ingreso_inmueble.")
    return out


def eliminar_actualizacion_renta(user: User, args: dict) -> dict:
    row = LeaseRent.query.filter_by(id=int(args.get("actualizacion_id") or 0), user_id=user.id).first()
    if row is None:
        raise ToolError("No existe esa actualización de renta (ver historial_inmueble).")
    lz = row.lease
    done, pending = service.delete_rent(row, recalc=bool(args.get("recalcular_mensualidades")))
    db.session.commit()
    return {"ok": True, "historico_rentas": _rent_steps(lz), "mensualidades_recalculadas": done,
            "mensualidades_por_revisar": pending}


def historial_inmueble(user: User, args: dict) -> dict:
    p = _property(user, args.get("inmueble_id"))
    h = service.property_history(p)
    return {"inmueble": _property_info(p), "inquilinos": [_entry_info(e, False) for e in h["entries"]],
            "periodos_vacios": [{"desde": _iso(g["from"]), "hasta": _iso(g["to"]), "dias": g["days"]} for g in h["gaps"]],
            "contratos_solapados": [lz.id for lz in h["overlaps"]],
            "url": _abs_url("rentals.detail", pid=p.id, tab="historial")}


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
          "Inmuebles alquilados del usuario con sus datos (referencia y valor catastral, precio de adquisición…), sus contratos, la reducción sugerida de cada contrato y un resumen "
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
          "Registra un contrato de un inmueble (o lo modifica con id). Indica 'inquilino_id' o su nombre y NIF (se crea "
          "la ficha si no existe). La fecha de firma y las circunstancias "
          "determinan la reducción. Opcionalmente genera las mensualidades de un ejercicio.",
          {"type": "object", "properties": {
              "id": {"type": "integer"}, "inmueble_id": {"type": "integer"},
              "inquilino_id": {"type": "integer"},
              "arrendatario": {"type": "string"}, "nif_arrendatario": {"type": "string"},
              "tipo": {"type": "string", "enum": list(rules.LEASE_KINDS)},
              "fecha_contrato": _DATE, "fecha_inicio": _DATE, "fecha_fin": _DATE,
              "renta_mensual": {"type": "number", "description": "Renta mensual INICIAL, sin IVA. Para una subida o "
                                "bajada posterior usa actualizar_renta_alquiler: si la cambias aquí se pierde el histórico"},
              "fianza": {"type": "number", "minimum": 0, "description": "Fianza legal en euros (no es ingreso)"},
              "garantia_adicional": {"type": "number", "minimum": 0,
                                     "description": "Aval o depósito adicional a la fianza, en euros"},
              "fianza_devuelta_el": _DATE, "iva_pct": {"type": "number", "enum": [0, 21]},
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
          "Crea una renta por cada mes del ejercicio con el contrato vigente, con la renta que hubiera en cada fecha "
          "(prorrateada en meses incompletos o en los que cambia el precio); "
          "no duplica las que ya existen.",
          {"type": "object", "properties": {"contrato_id": {"type": "integer"}, "ejercicio": _YEAR},
           "required": ["contrato_id"], "additionalProperties": False}, generar_rentas_alquiler, write=True))
_reg(Tool("listar_inquilinos", "Listar inquilinos",
          "Inquilinos actuales y anteriores con sus datos de contacto, y el inmueble y la renta de los que tienen contrato "
          "vigente.", {"type": "object", "properties": {
              "texto": {"type": "string"}, "solo_actuales": {"type": "boolean"}}, "additionalProperties": False},
          listar_inquilinos))
_reg(Tool("obtener_inquilino", "Ver un inquilino y su histórico",
          "Ficha de un inquilino con todos los contratos que ha tenido, los precios que ha pagado, lo cobrado y lo pendiente.",
          {"type": "object", "properties": {"id": {"type": "integer", "description": "Id de listar_inquilinos"}},
           "required": ["id"], "additionalProperties": False}, obtener_inquilino))
_reg(Tool("guardar_inquilino", "Crear o modificar un inquilino",
          "Da de alta la ficha de un inquilino (o la modifica con id): NIF, contacto, fecha de nacimiento… Corregir el "
          "nombre o el NIF lo corrige también en sus contratos.",
          {"type": "object", "properties": {
              "id": {"type": "integer", "description": "Solo para modificar"},
              "nombre": {"type": "string", "description": "Nombre y apellidos o razón social"},
              "nif": {"type": "string"}, "email": {"type": "string"}, "telefono": {"type": "string"},
              "fecha_nacimiento": _DATE, "direccion": {"type": "string"},
              "iban": {"type": "string", "description": "Cuenta desde la que paga (opcional)"},
              "notas": {"type": "string"}}, "additionalProperties": False}, guardar_inquilino, write=True))
_reg(Tool("eliminar_inquilino", "Eliminar un inquilino sin contratos",
          "Borra la ficha de un inquilino creada por error. No se puede si tiene contratos: forman parte del histórico.",
          {"type": "object", "properties": {"id": {"type": "integer", "description": "Id de listar_inquilinos"}},
           "required": ["id"], "additionalProperties": False}, eliminar_inquilino, write=True, destructive=True))
_reg(Tool("actualizar_renta_alquiler", "Subir o bajar la renta de un contrato",
          "Registra la nueva renta de un contrato desde una fecha (IPC, índice de referencia, acuerdo…) y conserva el "
          "histórico de precios. Indica 'renta_mensual' (importe nuevo) o 'porcentaje' (sobre la renta vigente), no ambos.",
          {"type": "object", "properties": {
              "contrato_id": {"type": "integer"},
              "desde": {"type": "string", "description": "Primer día con la nueva renta, AAAA-MM-DD"},
              "renta_mensual": {"type": "number", "exclusiveMinimum": 0, "description": "Nueva renta mensual sin IVA"},
              "porcentaje": {"type": "number", "description": "Variación en %, p. ej. 2.2 o -5"},
              "motivo": {"type": "string", "enum": list(service.RENT_REASONS)},
              "recalcular_mensualidades": {"type": "boolean", "description": "Corrige las mensualidades ya creadas desde "
                                           "esa fecha (solo las que tienen el importe automático)"},
              "notas": {"type": "string"}},
           "required": ["contrato_id", "desde"], "additionalProperties": False}, actualizar_renta_alquiler, write=True))
_reg(Tool("eliminar_actualizacion_renta", "Eliminar una actualización de renta",
          "Borra un cambio de renta registrado por error: vuelve a regir la renta anterior desde esa fecha.",
          {"type": "object", "properties": {
              "actualizacion_id": {"type": "integer"},
              "recalcular_mensualidades": {"type": "boolean", "description": "Corrige también las mensualidades creadas"}},
           "required": ["actualizacion_id"], "additionalProperties": False}, eliminar_actualizacion_renta, write=True,
          destructive=True))
_reg(Tool("historial_inmueble", "Histórico de inquilinos y precios de un inmueble",
          "Todos los inquilinos que ha tenido un inmueble, con las fechas, la evolución de la renta, lo cobrado, la fianza y "
          "los periodos vacíos entre contratos, además de sus datos (valor catastral, precio de adquisición…).",
          {"type": "object", "properties": {"inmueble_id": {"type": "integer"}},
           "required": ["inmueble_id"], "additionalProperties": False}, historial_inmueble))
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
