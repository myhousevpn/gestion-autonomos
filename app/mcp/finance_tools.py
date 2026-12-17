"""Herramientas MCP de «Mis gastos» (finanzas personales) y de la Seguridad Social.

Pensadas para que un asistente (Claude, Grok, ChatGPT…) apunte cualquier gasto que le
dicte o le pase el usuario (ticket, factura, extracto) y decida su clasificación fiscal
con los mismos criterios que la app (guia_deducibilidad).
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from ..documents.storage import UploadError, save_bytes
from ..extensions import db
from ..finance import rules as frules
from ..finance.services import (FinanceError, classify, overview, register_as_business_invoice,
                                register_as_rental_expense)
from ..models import EXPENSE_CATEGORIES, PersonalExpense, SocialSecurityPayment, User, money
from ..rentals import rules as rental_rules
from ..social import rules as srules
from ..social.services import estimate_regularization, generate_year, get_profile, mark_paid, upcoming
from ..utils import parse_date, parse_decimal
from .tools import _DATE, Tool, ToolError, _abs_url, _decode_file, _reg

_STATUSES = list(frules.FISCAL_STATUSES)


def _f(v) -> float:
    return float(v or 0)


def _expense(e: PersonalExpense) -> dict:
    return {"id": e.id, "fecha": e.date.isoformat(), "importe": _f(e.amount), "concepto": e.concept,
            "comercio": e.merchant, "nif_comercio": e.merchant_nif, "categoria": e.category,
            "clasificacion": e.fiscal_status, "etiqueta": frules.FISCAL_STATUSES[e.fiscal_status][0],
            "porcentaje_deducible": _f(e.deductible_pct), "importe_deducible": _f(e.deductible_amount),
            "motivo": e.fiscal_reason, "clasificado_por": e.classified_by, "etiquetas": e.tag_list,
            "factura_id": e.invoice_id, "gasto_inmueble_id": e.rental_expense_id,
            "documento": bool(e.document_id), "url": _abs_url("finance.form", eid=e.id)}


def _who(args) -> str:
    return (args.get("asistente") or "Asistente IA").strip()[:60]


def _create_one(user: User, item: dict, with_file: bool) -> tuple[PersonalExpense, list[str]]:
    notes: list[str] = []
    amount = parse_decimal(item.get("importe"), None)
    if amount is None or amount <= 0:
        raise ToolError("'importe' debe ser mayor que 0.")
    concept = (item.get("concepto") or "").strip()
    if not concept:
        raise ToolError("'concepto' es obligatorio.")
    cat = item.get("categoria") if item.get("categoria") in frules.CATEGORIES else "otros"
    e = PersonalExpense(user_id=user.id, date=parse_date(item.get("fecha"), date.today()), amount=money(amount),
                        concept=concept[:255], merchant=(item.get("comercio") or "").strip()[:200] or None,
                        merchant_nif=(item.get("nif_comercio") or "").strip().upper()[:30] or None, category=cat,
                        payment_method=item.get("forma_pago") if item.get("forma_pago") in frules.PAYMENT_METHODS
                        else "tarjeta",
                        tags=", ".join(t.strip()[:40] for t in item.get("etiquetas", []) if t.strip())[:255] or None,
                        notes=(item.get("notas") or "").strip() or None, fiscal_status="pendiente",
                        deductible_pct=Decimal(0))
    status = item.get("clasificacion")
    if status:
        if status != "pendiente" and not (item.get("motivo") or "").strip():
            raise ToolError("Explica en 'motivo' por qué clasificas así el gasto.")
        try:
            classify(e, status, item.get("porcentaje_deducible"), item.get("motivo"), _who(item))
        except FinanceError as exc:
            raise ToolError(str(exc))
    else:
        st, pct, hint = frules.suggest(cat)
        notes.append(f"Sin clasificación: la sugerencia para la categoría es «{frules.FISCAL_STATUSES[st][0]}». {hint}")
    db.session.add(e)
    db.session.flush()
    if with_file:
        decoded = _decode_file(item)
        if decoded:
            try:
                e.document_id = save_bytes(user.id, decoded[0], decoded[1], kind="justificante").id
            except UploadError as exc:
                db.session.rollback()
                raise ToolError(f"No se pudo guardar el fichero: {exc}")
    return e, notes


def _link(user: User, e: PersonalExpense, item: dict, notes: list[str]) -> None:
    if e.fiscal_status == "actividad":
        if item.get("numero_factura"):
            try:
                register_as_business_invoice(e, user, {
                    "numero": item["numero_factura"], "proveedor_nombre": e.merchant,
                    "proveedor_nif": e.merchant_nif, "tipo_iva": item.get("tipo_iva"), "impuesto": item.get("impuesto"),
                    "base_imponible": item.get("base_imponible"), "categoria": item.get("categoria_actividad"),
                    "retencion_irpf_pct": item.get("retencion_irpf_pct", 0)})
                notes.append("Registrado también como factura recibida de la actividad (303, 130 y libros).")
            except FinanceError as exc:
                notes.append(f"No se pudo registrar como factura: {exc}")
        else:
            notes.append("Para deducirlo en la actividad falta la factura completa: pide al usuario el número de "
                         "factura y el NIF del proveedor (o que la registre en la app).")
    elif e.fiscal_status == "alquiler":
        if item.get("inmueble_id") and item.get("categoria_inmueble"):
            try:
                register_as_rental_expense(e, user.id, int(item["inmueble_id"]), item["categoria_inmueble"])
                notes.append("Anotado en el inmueble: cuenta en su ficha de la Renta.")
            except FinanceError as exc:
                notes.append(f"No se pudo anotar en el inmueble: {exc}")
        else:
            notes.append("Indica 'inmueble_id' y 'categoria_inmueble' para anotarlo en el inmueble alquilado.")


# ---------------------------------------------------------------------------
def guia_deducibilidad(user: User, args: dict) -> dict:
    from ..models import TaxProfile

    data = frules.guide_dict()
    p = TaxProfile.query.filter_by(user_id=user.id).first()
    if p:
        data["perfil_del_usuario"] = {"situacion": p.situacion, "actividad": p.actividad, "bio": p.bio,
                                      "tipo_actividad": p.tipo_actividad, "regimen_iva": p.regimen_iva,
                                      "regimen_irpf": p.regimen_irpf,
                                      "nota": "Un gasto solo puede ser 'actividad' si el usuario es autónomo "
                                              "persona física y el gasto está vinculado a esta actividad."}
    data["categorias_inmueble"] = {k: c.label for k, c in rental_rules.CATEGORIES.items()}
    data["categorias_actividad"] = EXPENSE_CATEGORIES
    return data


def registrar_gasto(user: User, args: dict) -> dict:
    e, notes = _create_one(user, args, with_file=True)
    db.session.commit()
    _link(user, e, args, notes)
    db.session.refresh(e)
    return {"ok": True, "gasto": _expense(e), "notas": notes}


def registrar_gastos(user: User, args: dict) -> dict:
    items = args.get("gastos") or []
    if not items:
        raise ToolError("Envía al menos un gasto en 'gastos'.")
    if len(items) > 100:
        raise ToolError("Máximo 100 gastos por llamada.")
    created, errors = [], []
    for i, item in enumerate(items):
        item = dict(item)
        item.setdefault("asistente", args.get("asistente"))
        try:
            with db.session.begin_nested():
                e, notes = _create_one(user, item, with_file=False)
            created.append((e, item, notes))
        except ToolError as exc:
            errors.append({"posicion": i, "concepto": item.get("concepto"), "error": str(exc)})
    db.session.commit()
    out = []
    for e, item, notes in created:
        _link(user, e, item, notes)
        out.append({"id": e.id, "concepto": e.concept, "clasificacion": e.fiscal_status, "notas": notes})
    return {"ok": not errors, "registrados": len(out), "gastos": out, "errores": errors}


def clasificar_gasto(user: User, args: dict) -> dict:
    e = PersonalExpense.query.filter_by(id=int(args.get("id") or 0), user_id=user.id).first()
    if not e:
        raise ToolError("No existe ese gasto.")
    if args["clasificacion"] != "pendiente" and not (args.get("motivo") or "").strip():
        raise ToolError("Explica en 'motivo' por qué clasificas así el gasto.")
    if e.invoice_id and args["clasificacion"] != "actividad":
        raise ToolError("Este gasto ya está registrado como factura de la actividad: cámbialo en la factura.")
    if args.get("categoria") in frules.CATEGORIES:
        e.category = args["categoria"]
    try:
        classify(e, args["clasificacion"], args.get("porcentaje_deducible"), args.get("motivo"), _who(args))
    except FinanceError as exc:
        raise ToolError(str(exc))
    db.session.commit()
    notes: list[str] = []
    _link(user, e, args, notes)
    db.session.refresh(e)
    return {"ok": True, "gasto": _expense(e), "notas": notes}


def listar_gastos(user: User, args: dict) -> dict:
    q = PersonalExpense.query.filter(PersonalExpense.user_id == user.id)
    if args.get("desde"):
        q = q.filter(PersonalExpense.date >= parse_date(args["desde"]))
    if args.get("hasta"):
        q = q.filter(PersonalExpense.date <= parse_date(args["hasta"]))
    if args.get("clasificacion") in frules.FISCAL_STATUSES:
        q = q.filter(PersonalExpense.fiscal_status == args["clasificacion"])
    if args.get("categoria") in frules.CATEGORIES:
        q = q.filter(PersonalExpense.category == args["categoria"])
    if args.get("texto"):
        like = f"%{args['texto']}%"
        q = q.filter(db.or_(PersonalExpense.concept.ilike(like), PersonalExpense.merchant.ilike(like),
                            PersonalExpense.tags.ilike(like)))
    rows = q.order_by(PersonalExpense.date.desc()).limit(int(args.get("limite") or 50)).all()
    return {"gastos": [_expense(e) for e in rows], "total": len(rows)}


def resumen_finanzas(user: User, args: dict) -> dict:
    today = date.today()
    start = parse_date(args.get("desde"), date(today.year, 1, 1))
    end = parse_date(args.get("hasta"), today)
    if end < start:
        raise ToolError("'desde' debe ser anterior a 'hasta'.")
    data = overview(user.id, start, end)
    return {"desde": start.isoformat(), "hasta": end.isoformat(), "total_gastado": _f(data["total"]),
            "deducible": _f(data["deductible"]), "no_deducible": _f(data["non_deductible"]),
            "sin_clasificar": {"numero": data["pending_count"], "importe": _f(data["pending_amount"])},
            "media_mensual": _f(data["monthly_avg"]), "por_categoria": data["by_category"],
            "por_mes": {"meses": data["months"], **data["series"]},
            "url": _abs_url("finance.index")}


def seguridad_social(user: User, args: dict) -> dict:
    year = int(args.get("ejercicio") or date.today().year)
    p = get_profile(user.id)
    db.session.commit()
    if not p.start_date:
        return {"configurado": False, "mensaje": "El usuario aún no ha indicado su alta en el RETA en la app "
                                                 "(Seguridad Social → Mis datos RETA).",
                "url": _abs_url("social.profile")}
    if not SocialSecurityPayment.query.filter_by(user_id=user.id, year=year).first():
        generate_year(user.id, year)
    pays = SocialSecurityPayment.query.filter_by(user_id=user.id, year=year).order_by(SocialSecurityPayment.month).all()
    reg = estimate_regularization(user.id, year)
    deadline, effect = srules.next_base_change(date.today())
    yr = srules.year_rules(year)
    return {
        "configurado": True, "ejercicio": year, "tipo_autonomo": p.kind,
        "alta": p.start_date.isoformat(), "baja": p.end_date.isoformat() if p.end_date else None,
        "rendimientos_previstos_mes": _f(p.expected_monthly_income), "base_elegida": _f(p.chosen_base),
        "tipo_cotizacion_pct": _f(yr.rate), "tabla_oficial": yr.official,
        "cuotas": [{"id": x.id, "mes": x.month, "tipo": x.kind, "base": _f(x.base), "importe": _f(x.amount),
                    "fecha_cargo": x.due_date.isoformat(), "estado": x.status,
                    "pagada_el": x.paid_date.isoformat() if x.paid_date else None} for x in pays],
        "pagado": round(sum(_f(x.amount) for x in pays if x.status == "pagada" and x.kind != "devolucion"), 2),
        "pendiente": round(sum(_f(x.amount) for x in pays if x.status != "pagada" and x.kind != "devolucion"), 2),
        "proximos_cargos": [{"mes": x.month, "anio": x.year, "importe": _f(x.amount),
                             "fecha": x.due_date.isoformat()} for x in upcoming(user.id)],
        "regularizacion_estimada": None if not reg else {
            "resultado": reg.kind, "importe": abs(_f(reg.difference)),
            "rendimiento_computable_mensual": _f(reg.computable_month), "tramo": reg.tramo.name,
            "base_minima_tramo": _f(reg.tramo.min_base), "base_maxima_tramo": _f(reg.tramo.max_base),
            "base_media_cotizada": _f(reg.avg_base), "notas": reg.notes},
        "proximo_cambio_de_base": {"solicitar_antes_de": deadline.isoformat(), "efectos": effect.isoformat()},
        "tramites": [{"organismo": t.org, "tramite": t.title, "cuando": t.when, "como": t.how,
                      **({"enlace": t.url, "donde": t.where} if t.url else {})} for t in srules.PROCEDURES],
        "url": _abs_url("social.index", ejercicio=year),
    }


def registrar_pago_seguridad_social(user: User, args: dict) -> dict:
    p = get_profile(user.id)
    year, month = int(args["anio"]), int(args["mes"])
    if not 1 <= month <= 12:
        raise ToolError("'mes' va de 1 a 12.")
    kind = args.get("tipo", "cuota")
    pay = None
    if kind == "cuota":
        if p.start_date and not SocialSecurityPayment.query.filter_by(user_id=user.id, year=year).first():
            generate_year(user.id, year)
        pay = SocialSecurityPayment.query.filter_by(user_id=user.id, year=year, month=month, kind="cuota").first()
    if not pay:
        amount = parse_decimal(args.get("importe"), None)
        if amount is None or amount <= 0:
            raise ToolError("Indica 'importe' (no hay cuota prevista para ese mes).")
        pay = SocialSecurityPayment(user_id=user.id, year=year, month=month, kind=kind, amount=money(amount),
                                    due_date=srules.last_business_day(year, month), status="prevista",
                                    description={"cuota": "Cuota de autónomos", "regularizacion": "Regularización",
                                                 "recargo": "Recargo", "devolucion": "Devolución"}[kind])
        db.session.add(pay)
        db.session.flush()
    if pay.status == "pagada":
        raise ToolError("Ese pago ya está registrado como pagado.")
    doc_id = None
    decoded = _decode_file(args)
    if decoded:
        try:
            doc_id = save_bytes(user.id, decoded[0], decoded[1], kind="justificante").id
        except UploadError as exc:
            raise ToolError(f"No se pudo guardar el justificante: {exc}")
    amount = parse_decimal(args.get("importe"), None)
    mark_paid(user, pay, parse_date(args.get("fecha_pago"), date.today()), amount, doc_id)
    return {"ok": True, "pago_id": pay.id, "importe": _f(pay.amount), "estado": pay.status,
            "registrado_como_gasto": bool(pay.invoice_id), "url": _abs_url("social.index", ejercicio=year)}


# ---------------------------------------------------------------------------
_ITEM = {
    "fecha": _DATE,
    "importe": {"type": "number", "exclusiveMinimum": 0, "description": "Importe pagado, IVA incluido"},
    "concepto": {"type": "string"}, "comercio": {"type": "string"}, "nif_comercio": {"type": "string"},
    "categoria": {"type": "string", "enum": list(frules.CATEGORIES)},
    "forma_pago": {"type": "string", "enum": list(frules.PAYMENT_METHODS)},
    "etiquetas": {"type": "array", "items": {"type": "string"}},
    "clasificacion": {"type": "string", "enum": _STATUSES,
                      "description": "Decídela con guia_deducibilidad. 'pendiente' si falta información."},
    "porcentaje_deducible": {"type": "number", "minimum": 0, "maximum": 100},
    "motivo": {"type": "string", "description": "Por qué es o no deducible (una frase, obligatoria si clasificas)"},
    "numero_factura": {"type": "string", "description": "Si es de la actividad y hay factura completa"},
    "base_imponible": {"type": "number"}, "tipo_iva": {"type": "number", "description": "Tipo del impuesto de la factura (IVA 21, 10, 5, 4, 2 o 0; IGIC 7, 3, 0…; "
                                                  "IPSI según la ciudad). Por defecto, el general de tu territorio"},
    "impuesto": {"type": "string", "enum": ["IVA", "IGIC", "IPSI"],
                 "description": "Impuesto de la factura del gasto. Por defecto, el de tu territorio (IGIC en Canarias, "
                                "IPSI en Ceuta y Melilla); IVA si el proveedor es de la península"},
    "retencion_irpf_pct": {"type": "number"},
    "categoria_actividad": {"type": "string", "enum": list(EXPENSE_CATEGORIES)},
    "inmueble_id": {"type": "integer"},
    "categoria_inmueble": {"type": "string", "enum": list(rental_rules.CATEGORIES)},
    "notas": {"type": "string"},
}
_WHO = {"asistente": {"type": "string", "description": "Tu nombre (Claude, Grok…): queda como autor de la clasificación"}}

_reg(Tool("guia_deducibilidad", "Criterios para clasificar un gasto",
          "Reglas de deducibilidad para un autónomo en estimación directa (requisitos, suministros de casa, dietas, "
          "vehículo, seguros, regalos, no deducibles, alquileres y deducciones de la Renta) y la lista de categorías. "
          "Consúltala antes de clasificar gastos.",
          {"type": "object", "properties": {}, "additionalProperties": False}, guia_deducibilidad))
_reg(Tool("registrar_gasto", "Apuntar un gasto (con su clasificación fiscal)",
          "Apunta cualquier gasto del usuario (personal o profesional) en «Mis gastos» con su etiqueta fiscal: "
          "actividad, alquiler, renta, no_deducible o pendiente, el % deducible y el motivo. Admite el ticket o la "
          "factura en Base64. Si es de la actividad y das 'numero_factura', se registra también como factura recibida; "
          "si es de un inmueble alquilado y das 'inmueble_id' y 'categoria_inmueble', se anota en el inmueble.",
          {"type": "object", "properties": {**_ITEM, **_WHO, "nombre_fichero": {"type": "string"},
                                            "contenido_base64": {"type": "string"}},
           "required": ["importe", "concepto"], "additionalProperties": False}, registrar_gasto, write=True))
_reg(Tool("registrar_gastos", "Apuntar varios gastos de una vez",
          "Apunta hasta 100 gastos (por ejemplo, los movimientos de un extracto bancario), cada uno con su "
          "clasificación. Devuelve los creados y los errores por posición.",
          {"type": "object", "properties": {**_WHO, "gastos": {"type": "array", "maxItems": 100, "items": {
              "type": "object", "properties": _ITEM, "required": ["importe", "concepto"], "additionalProperties": False}}},
           "required": ["gastos"], "additionalProperties": False}, registrar_gastos, write=True))
_reg(Tool("clasificar_gasto", "Clasificar o reclasificar un gasto",
          "Cambia la etiqueta fiscal de un gasto ya apuntado (por ejemplo, los 'pendiente'), con su % y motivo.",
          {"type": "object", "properties": {"id": {"type": "integer"}, **{k: _ITEM[k] for k in (
              "clasificacion", "porcentaje_deducible", "motivo", "categoria", "numero_factura", "base_imponible",
              "tipo_iva", "impuesto", "categoria_actividad", "inmueble_id", "categoria_inmueble")}, **_WHO},
           "required": ["id", "clasificacion"], "additionalProperties": False}, clasificar_gasto, write=True))
_reg(Tool("listar_gastos", "Listar gastos",
          "Gastos apuntados con filtros (fechas, clasificación, categoría, texto). Usa clasificacion='pendiente' para "
          "ver los que faltan por clasificar.",
          {"type": "object", "properties": {"desde": _DATE, "hasta": _DATE,
                                            "clasificacion": {"type": "string", "enum": _STATUSES},
                                            "categoria": {"type": "string", "enum": list(frules.CATEGORIES)},
                                            "texto": {"type": "string"},
                                            "limite": {"type": "integer", "minimum": 1, "maximum": 500}},
           "additionalProperties": False}, listar_gastos))
_reg(Tool("resumen_finanzas", "Resumen de mis gastos",
          "Total gastado, deducible, no deducible, sin clasificar, media mensual, gasto por categoría y por mes.",
          {"type": "object", "properties": {"desde": _DATE, "hasta": _DATE}, "additionalProperties": False},
          resumen_finanzas))
_reg(Tool("seguridad_social", "Mi Seguridad Social",
          "Cuotas de autónomo del año (previstas y pagadas), próximos cargos, regularización estimada con el tramo que "
          "corresponde a los rendimientos, próximo plazo para cambiar de base y trámites con la Seguridad Social.",
          {"type": "object", "properties": {"ejercicio": {"type": "integer"}}, "additionalProperties": False},
          seguridad_social))
_reg(Tool("registrar_pago_seguridad_social", "Registrar un pago a la Seguridad Social",
          "Marca como pagada la cuota de un mes (o registra una regularización, un recargo o una devolución) con su "
          "justificante opcional. La cuota pagada se anota como gasto deducible de la actividad.",
          {"type": "object", "properties": {
              "anio": {"type": "integer"}, "mes": {"type": "integer", "minimum": 1, "maximum": 12},
              "tipo": {"type": "string", "enum": ["cuota", "regularizacion", "recargo", "devolucion"]},
              "importe": {"type": "number", "exclusiveMinimum": 0}, "fecha_pago": _DATE,
              "nombre_fichero": {"type": "string"}, "contenido_base64": {"type": "string"}},
           "required": ["anio", "mes"], "additionalProperties": False}, registrar_pago_seguridad_social, write=True))


