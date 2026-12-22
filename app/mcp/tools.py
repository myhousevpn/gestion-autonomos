"""MCP tools: what an AI assistant (Claude, ChatGPT…) can do with the app.

Each tool is a plain function ``fn(user, args) -> dict`` registered with a JSON
Schema. Tools marked ``write=True`` require a token with write permission.
"""
from __future__ import annotations

import base64
import binascii
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Callable

from flask import current_app, request, url_for

from ..documents.storage import UploadError, save_bytes
from ..extensions import db
from ..security import audit
from ..fiscal.calculators import calculate
from ..fiscal.calendar import deadlines_for_fiscal_year, upcoming
from ..fiscal.catalog import MODELS
from ..invoices.services import payment_state
from ..fiscal.routes import deadline_status, filings_map, periods_for
from ..models import EXPENSE_CATEGORIES, Contact, Invoice, InvoiceLine, TaxProfile, User
from ..stats import dashboard_data, totals_between
from ..utils import parse_date, parse_decimal, period_label


class ToolError(Exception):
    """Error shown to the model (isError=true), not a protocol error."""


@dataclass
class Tool:
    name: str
    title: str
    description: str
    schema: dict
    fn: Callable
    write: bool = False
    destructive: bool = False  # borra o anula datos: el cliente MCP debe pedir confirmación
    account: bool = False      # es de la cuenta y no de un titular: recibe a la persona y no admite el titular común


def _abs_url(endpoint: str, **kw) -> str:
    from flask import g, has_request_context

    holder_id = g.get("mcp_holder_id")  # con varias sociedades, el enlace abre la web en la que corresponde
    if holder_id and not endpoint.startswith("presentacion."):
        kw.setdefault("titular", holder_id)
    if not has_request_context():  # llamada desde la CLI o una tarea programada
        base = current_app.config.get("PUBLIC_BASE_URL")
        if not base:
            return ""
        with current_app.test_request_context(base_url=base):
            return base.rstrip("/") + url_for(endpoint, **kw)
    base = current_app.config.get("PUBLIC_BASE_URL") or request.host_url.rstrip("/")
    return base + url_for(endpoint, **kw)


def _f(v) -> float:
    return float(v or 0)


def _invoice_summary(inv: Invoice) -> dict:
    return {
        "id": inv.id, "tipo": inv.direction, "numero": inv.display_number, "fecha": inv.issue_date.isoformat(),
        "estado": inv.status, "contacto": inv.contact_name, "nif_contacto": inv.contact_nif,
        "categoria": inv.category, "operacion": inv.operation_kind, "cuenta_contable": inv.accounting_account,
        "base": _f(inv.base_total), "iva": _f(inv.vat_total), "impuesto": inv.tax_label,
        "irpf": _f(inv.irpf_total), "total": _f(inv.total),
        "vencimiento": inv.due_date.isoformat() if inv.due_date else None,
        "pagada_el": inv.paid_date.isoformat() if inv.paid_date else None,
        "estado_cobro": payment_state(inv),
        "url": _abs_url("invoices.detail", invoice_id=inv.id),
        "documentos": len(inv.documents),
    }


def _range(args) -> tuple[date, date]:
    today = date.today()
    start = parse_date(args.get("desde"), date(today.year, 1, 1))
    end = parse_date(args.get("hasta"), today)
    if end < start:
        raise ToolError("'desde' debe ser anterior a 'hasta'.")
    return start, end


# ---------------------------------------------------------------------------
# Read tools
# ---------------------------------------------------------------------------
def listar_facturas(user: User, args: dict) -> dict:
    q = Invoice.query.filter(Invoice.user_id == user.id)
    if args.get("tipo") in {"emitida", "recibida"}:
        q = q.filter(Invoice.direction == args["tipo"])
    if args.get("desde"):
        q = q.filter(Invoice.issue_date >= parse_date(args["desde"]))
    if args.get("hasta"):
        q = q.filter(Invoice.issue_date <= parse_date(args["hasta"]))
    if args.get("estado"):
        q = q.filter(Invoice.status == args["estado"])
    cobro = args.get("cobro")
    if cobro in {"pendiente", "vencida"}:
        q = q.filter(Invoice.status.in_(("emitida", "registrada")))
        if cobro == "vencida":
            q = q.filter(Invoice.due_date.isnot(None), Invoice.due_date < date.today())
    elif cobro == "pagada":
        q = q.filter(Invoice.status == "pagada")
    if args.get("contacto_id"):
        q = q.filter(Invoice.contact_id == int(args["contacto_id"]))
    if args.get("texto"):
        like = f"%{args['texto']}%"
        q = q.filter(db.or_(Invoice.number.ilike(like), Invoice.contact_name.ilike(like), Invoice.concept.ilike(like)))
    limit = min(int(args.get("limite") or 50), 200)
    items = q.order_by(Invoice.issue_date.desc()).limit(limit).all()
    return {"total_devueltas": len(items), "facturas": [_invoice_summary(i) for i in items]}


def obtener_factura(user: User, args: dict) -> dict:
    inv = Invoice.query.filter_by(id=int(args["id"]), user_id=user.id).first()
    if not inv:
        raise ToolError("No existe ninguna factura con ese id.")
    data = _invoice_summary(inv)
    data.update({
        "concepto": inv.concept, "notas": inv.notes, "retencion_pct": _f(inv.irpf_rate),
        "lineas": [{"descripcion": l.description, "cantidad": _f(l.quantity), "precio": _f(l.unit_price),
                    "descuento_pct": _f(l.discount_pct), "iva_pct": _f(l.vat_rate), "base": _f(l.base)}
                   for l in inv.lines],
        "desglose_iva": [{"tipo": _f(g["rate"]), "base": _f(g["base"]), "cuota": _f(g["vat"])} for g in inv.vat_breakdown()],
        "documentos": [{"id": d.id, "nombre": d.original_name, "tipo": d.mime_type,
                        "url": _abs_url("documents.view", doc_id=d.id)} for d in inv.documents],
        "verifactu": [{"tipo": r.record_type, "huella": r.hash, "qr": r.qr_url, "estado_envio": r.submission_status}
                      for r in inv.verifactu_records],
    })
    if inv.direction == "emitida":
        data["pdf_url"] = _abs_url("invoices.pdf", invoice_id=inv.id)
    return data


def resumen_ingresos_gastos(user: User, args: dict) -> dict:
    start, end = _range(args)
    gran = args.get("agrupar") if args.get("agrupar") in {"month", "quarter", "year"} else "month"
    filters = {}
    if args.get("tipo") in {"emitida", "recibida"}:
        filters["direction"] = args["tipo"]
    if args.get("contacto_id"):
        filters["contact_id"] = int(args["contacto_id"])
    if args.get("categoria"):
        filters["category"] = args["categoria"]
    if args.get("operacion"):
        filters["operation_kind"] = args["operacion"]
    d = dashboard_data(user.id, start, end, granularity=gran, **filters)
    t = totals_between(user.id, start, end)
    return {
        "periodo": {"desde": start.isoformat(), "hasta": end.isoformat()},
        "ingresos_base": _f(t["income"]), "gastos_deducibles": _f(t["expenses"]), "beneficio": _f(t["profit"]),
        "iva_repercutido": _f(t["vat_out"]), "iva_soportado_deducible": _f(t["vat_in"]),
        "saldo_iva": _f(t["vat_balance"]), "retenciones_irpf_soportadas": _f(t["irpf_retained"]),
        "serie_temporal": [{"periodo": l, "ingresos": i, "gastos": g}
                           for l, i, g in zip(d["labels"], d["income"], d["expense"])],
        "gastos_por_categoria": d["expense_by_category"],
        "principales_clientes": d["top_clients"], "principales_proveedores": d["top_suppliers"],
        "nota": "Importes en euros, base imponible (sin IVA). Excluye borradores y facturas anuladas.",
    }


def proximos_modelos(user: User, args: dict) -> dict:
    days = min(int(args.get("dias") or 60), 400)
    profile = TaxProfile.query.filter_by(user_id=user.id).first()
    filings = filings_map(user.id)
    today = date.today()
    out = []
    for d in upcoming(profile, today, days):
        status = deadline_status(d, filings, today)
        out.append({
            "modelo": d.model, "nombre": MODELS[d.model].name, "ejercicio": d.fiscal_year,
            "periodo": d.period, "periodo_texto": period_label(d.period),
            "desde": d.start.isoformat(), "hasta": d.end.isoformat(),
            "dias_restantes": (d.end - today).days, "estado": status,
            "domiciliacion_hasta": d.domiciliation_end.isoformat() if d.domiciliation_end else None,
            "url_aeat": MODELS[d.model].url,
            "url_app": _abs_url("fiscal.model_detail", code=d.model, ejercicio=d.fiscal_year, periodo=d.period),
        })
    pending = [x for x in out if x["estado"] != "presentado"]
    return {"hoy": today.isoformat(), "pendientes": len(pending), "obligaciones": out}


def estado_presentaciones(user: User, args: dict) -> dict:
    year = int(args.get("ejercicio") or date.today().year)
    profile = TaxProfile.query.filter_by(user_id=user.id).first()
    from ..fiscal.calendar import applicable_models

    filings = filings_map(user.id)
    today = date.today()
    rows = []
    for d in deadlines_for_fiscal_year(year, applicable_models(profile)):
        f = filings.get(d.key)
        rows.append({
            "modelo": d.model, "periodo": d.period, "plazo_hasta": d.end.isoformat(),
            "estado": deadline_status(d, filings, today),
            "presentado_el": f.presented_at.date().isoformat() if f and f.presented_at else None,
            "resultado": _f(f.result_amount) if f and f.result_amount is not None else None,
            "tipo_resultado": f.result_type if f else None, "csv": f.csv_code if f else None,
        })
    return {"ejercicio": year, "presentaciones": rows}


def calcular_modelo(user: User, args: dict) -> dict:
    code = str(args.get("modelo", ""))
    if code not in MODELS:
        raise ToolError(f"Modelo no soportado. Opciones: {', '.join(MODELS)}")
    year = int(args.get("ejercicio") or date.today().year)
    period = args.get("periodo") or periods_for(code)[0][0]
    if period not in dict(periods_for(code)):
        raise ToolError(f"Periodo no válido para el modelo {code}: usa {', '.join(p for p, _ in periods_for(code))}")
    res = calculate(code, user.id, year, period, args.get("datos_adicionales") or {})
    data = res.to_dict()
    m = MODELS[code]
    data["aviso"] = ("Borrador orientativo calculado con las facturas registradas. La presentación se hace ante "
                     + m.org_name + ": " + m.url)
    if not res.official_codes:
        data["aviso"] += (" Los códigos de 'boxes' son los nombres de los apartados del formulario oficial, no "
                          "números de casilla.")
    return data


def info_modelo(user: User, args: dict) -> dict:
    code = str(args.get("modelo", ""))
    m = MODELS.get(code)
    if not m:
        raise ToolError(f"Modelo no soportado. Opciones: {', '.join(MODELS)}")
    return {"modelo": m.code, "nombre": m.name, "impuesto": m.tax, "periodicidad": m.periodicity,
            "que_es": m.what, "quien": m.who, "cuando": m.when, "como": m.how, "consejos": m.tips,
            "url_aeat": m.url, "organismo": m.org_name}


# ---------------------------------------------------------------------------
# Write tools
# ---------------------------------------------------------------------------
def _decode_file(args) -> tuple[bytes, str] | None:
    content = args.get("contenido_base64")
    if not content:
        return None
    if "," in content[:100] and content.startswith("data:"):
        content = content.split(",", 1)[1]
    try:
        data = base64.b64decode(content, validate=True)
    except (binascii.Error, ValueError):
        raise ToolError("contenido_base64 no es Base64 válido.")
    return data, (args.get("nombre_fichero") or "factura.pdf")


def subir_documento(user: User, args: dict) -> dict:
    decoded = _decode_file(args)
    if not decoded:
        raise ToolError("Falta 'contenido_base64'.")
    invoice_id = args.get("factura_id")
    if invoice_id and not Invoice.query.filter_by(id=int(invoice_id), user_id=user.id).first():
        raise ToolError("La factura indicada no existe.")
    try:
        doc = save_bytes(user.id, decoded[0], decoded[1], invoice_id=int(invoice_id) if invoice_id else None)
    except UploadError as exc:
        raise ToolError(str(exc))
    db.session.commit()
    return {"documento_id": doc.id, "nombre": doc.original_name, "url": _abs_url("documents.view", doc_id=doc.id),
            "vinculado_a_factura": invoice_id}


def registrar_factura_recibida(user: User, args: dict) -> dict:
    name = (args.get("proveedor_nombre") or "").strip()
    number = (args.get("numero") or "").strip()
    if not name or not number:
        raise ToolError("'proveedor_nombre' y 'numero' son obligatorios.")
    base = parse_decimal(args.get("base_imponible"), None)
    if base is None:
        raise ToolError("'base_imponible' es obligatorio (importe sin IVA).")
    from ..fiscal import indirectos

    profile = TaxProfile.query.filter_by(user_id=user.id).first()
    tax = (args.get("impuesto") or indirectos.tax_for_profile(profile)).upper()
    if tax not in {"IVA", "IGIC", "IPSI"}:
        raise ToolError("'impuesto' debe ser IVA, IGIC o IPSI.")
    vat_rate = parse_decimal(args.get("tipo_iva"), indirectos.default_rate(tax, profile) if tax != "IVA"
                             else Decimal("21"))
    if vat_rate not in indirectos.valid_rates(tax):
        raise ToolError(f"Tipo de {tax} no válido: {vat_rate} %.")
    nif = (args.get("proveedor_nif") or "").upper().strip() or None
    contact = None
    if nif:
        contact = Contact.query.filter_by(user_id=user.id, nif=nif).first()
    if not contact:
        contact = Contact.query.filter_by(user_id=user.id, name=name).first()
    if not contact:
        from ..contacts.routes import validate_spanish_nif

        country = (args.get("pais") or "ES").upper()[:2]
        if nif and country == "ES" and not validate_spanish_nif(nif):
            raise ToolError(f"El NIF {nif} no es válido (revisa el carácter de control).")
        contact = Contact(user_id=user.id, kind="proveedor", name=name, nif=nif,
                          country=(args.get("pais") or "ES").upper()[:2])
        db.session.add(contact)
        db.session.flush()
    from ..invoices.services import contact_snapshot

    if Invoice.query.filter_by(user_id=user.id, direction="recibida", number=number[:60], contact_id=contact.id).first():
        raise ToolError(f"La factura {number} de {contact.name} ya está registrada.")

    cat = args.get("categoria") if args.get("categoria") in EXPENSE_CATEGORIES else "otros"
    issue = parse_date(args.get("fecha"), date.today())
    inv = Invoice(user_id=user.id, direction="recibida", status="registrada", number=number[:60],
                  issue_date=issue, year=issue.year, category=cat, concept=(args.get("concepto") or "")[:255],
                  operation_kind=args.get("operacion") if args.get("operacion") in {"nacional", "intracomunitaria", "isp", "exportacion", "exenta", "no_sujeta"} else "nacional",
                  tax_kind=tax,
                  irpf_rate=parse_decimal(args.get("retencion_irpf_pct"), Decimal("0")),
                  deductible_pct=min(parse_decimal(args.get("deducible_pct"), Decimal("100")), Decimal("100")),
                  deductible=parse_decimal(args.get("deducible_pct"), Decimal("100")) > 0)
    contact_snapshot(inv, contact)
    inv.lines.append(InvoiceLine(position=0, description=(args.get("concepto") or "Gasto")[:500], quantity=Decimal("1"),
                                 unit_price=base, vat_rate=vat_rate))
    inv.recompute_totals()
    db.session.add(inv)
    db.session.flush()
    doc_info = None
    decoded = _decode_file(args)
    if decoded:
        try:
            doc = save_bytes(user.id, decoded[0], decoded[1], invoice_id=inv.id)
            doc_info = {"id": doc.id, "url": _abs_url("documents.view", doc_id=doc.id)}
        except UploadError as exc:
            db.session.rollback()
            raise ToolError(f"No se pudo guardar el fichero: {exc}")
    db.session.commit()
    return {"factura": _invoice_summary(inv), "documento": doc_info,
            "mensaje": "Factura recibida registrada. Revisa categoría y % deducible en la app si es necesario."}


def marcar_modelo_presentado(user: User, args: dict) -> dict:
    code = str(args.get("modelo", ""))
    if code not in MODELS:
        raise ToolError("Modelo no soportado.")
    year = int(args.get("ejercicio"))
    period = args.get("periodo")
    if period not in dict(periods_for(code)):
        raise ToolError("Periodo no válido.")
    from ..fiscal.presentacion import mark_presented

    decoded = _decode_file(args)
    try:
        f, d = mark_presented(user.id, code, year, period, csv=args.get("csv"),
                              receipt=args.get("numero_justificante"),
                              when=parse_date(args.get("fecha_presentacion"), date.today()),
                              amount=parse_decimal(args.get("importe"), None), result_type=args.get("tipo_resultado"),
                              notes=args.get("notas"), file=decoded)
    except UploadError as exc:
        db.session.rollback()
        raise ToolError(f"Justificante no guardado: {exc}")
    audit("filing_presented", f"{code} {year} {period}", user_id=user.id)
    db.session.commit()
    doc = {"id": d.id, "url": _abs_url("documents.view", doc_id=d.id)} if d else None
    return {"ok": True, "modelo": code, "ejercicio": year, "periodo": period, "resultado": _f(f.result_amount),
            "justificante": doc}


TOOLS: dict[str, Tool] = {}


def _reg(tool: Tool):
    TOOLS[tool.name] = tool


_DATE = {"type": "string", "description": "Fecha en formato AAAA-MM-DD"}

_reg(Tool("listar_facturas", "Listar facturas",
          "Lista facturas emitidas o recibidas con filtros por fechas, estado, cobro (pendientes, vencidas, cobradas), "
          "contacto o texto (cliente, número, concepto).",
          {"type": "object", "properties": {
              "tipo": {"type": "string", "enum": ["emitida", "recibida"]},
              "desde": _DATE, "hasta": _DATE,
              "estado": {"type": "string", "enum": ["borrador", "emitida", "pagada", "anulada", "registrada"]},
              "cobro": {"type": "string", "enum": ["pendiente", "vencida", "pagada"],
                        "description": "pendiente = sin cobrar/pagar; vencida = sin cobrar y con vencimiento pasado"},
              "contacto_id": {"type": "integer"},
              "texto": {"type": "string"}, "limite": {"type": "integer", "minimum": 1, "maximum": 200}},
           "additionalProperties": False}, listar_facturas))
_reg(Tool("obtener_factura", "Ver una factura",
          "Devuelve el detalle completo de una factura: líneas, desglose de IVA, documentos adjuntos y registro Verifactu.",
          {"type": "object", "properties": {"id": {"type": "integer"}}, "required": ["id"],
           "additionalProperties": False}, obtener_factura))
_reg(Tool("resumen_ingresos_gastos", "Resumen de ingresos y gastos",
          "Ingresos, gastos deducibles, beneficio, saldo de IVA, gastos por categoría y principales clientes/proveedores "
          "en un rango de fechas (por defecto, desde el 1 de enero hasta hoy).",
          {"type": "object", "properties": {"desde": _DATE, "hasta": _DATE,
                                            "agrupar": {"type": "string", "enum": ["month", "quarter", "year"]},
                                            "tipo": {"type": "string", "enum": ["emitida", "recibida"],
                                                     "description": "Filtro del cuadro de mando (serie y rankings)"},
                                            "contacto_id": {"type": "integer"}, "categoria": {"type": "string"},
                                            "operacion": {"type": "string"}},
           "additionalProperties": False}, resumen_ingresos_gastos))
_reg(Tool("proximos_modelos", "Próximos modelos a presentar",
          "Avisos de los modelos de Hacienda que vencen en los próximos días, con plazos oficiales, estado "
          "(pendiente/presentado/vencido) y enlaces a la AEAT.",
          {"type": "object", "properties": {"dias": {"type": "integer", "minimum": 1, "maximum": 400}},
           "additionalProperties": False}, proximos_modelos))
_reg(Tool("estado_presentaciones", "Estado de las presentaciones",
          "Estado de todos los modelos de un ejercicio: presentado, pendiente o vencido, con importe y CSV.",
          {"type": "object", "properties": {"ejercicio": {"type": "integer"}}, "additionalProperties": False},
          estado_presentaciones))
_reg(Tool("calcular_modelo", "Calcular un modelo AEAT",
          "Calcula el borrador de un modelo con sus casillas: AEAT (303, 390, 130, 131, 111, 190, 115, 180, 349, 347, "
          "100, 036, sociedades, 369 ventanilla única, 720 y 721 bienes y criptomonedas en el extranjero), IGIC de "
          "Canarias (420 y 425) e IPSI de Ceuta y Melilla (código IPSI).",
          {"type": "object", "properties": {
              "modelo": {"type": "string", "enum": list(MODELS)}, "ejercicio": {"type": "integer"},
              "periodo": {"type": "string", "description": "1T-4T (trimestrales), 0A (anuales), AL/MO/BA (036)"},
              "datos_adicionales": {"type": "object", "description": "Entradas opcionales, p. ej. amortizaciones"}},
           "required": ["modelo"], "additionalProperties": False}, calcular_modelo))
_reg(Tool("info_modelo", "Explicación de un modelo",
          "Explica para qué sirve un modelo de Hacienda, quién lo presenta, cuándo y cómo, con el enlace oficial.",
          {"type": "object", "properties": {"modelo": {"type": "string", "enum": list(MODELS)}}, "required": ["modelo"],
           "additionalProperties": False}, info_modelo))
_reg(Tool("subir_documento", "Subir un documento",
          "Sube un PDF o imagen (en Base64) a la biblioteca de documentos, opcionalmente vinculado a una factura.",
          {"type": "object", "properties": {"nombre_fichero": {"type": "string"},
                                            "contenido_base64": {"type": "string"},
                                            "factura_id": {"type": "integer"}},
           "required": ["contenido_base64"], "additionalProperties": False}, subir_documento, write=True))
_reg(Tool("registrar_factura_recibida", "Registrar una factura recibida (gasto)",
          "Registra una factura de proveedor (gasto) con su importe, IVA, retención y, opcionalmente, el fichero en Base64.",
          {"type": "object", "properties": {
              "proveedor_nombre": {"type": "string"}, "proveedor_nif": {"type": "string"},
              "pais": {"type": "string", "description": "Código ISO de 2 letras (ES por defecto)"},
              "numero": {"type": "string"}, "fecha": _DATE, "concepto": {"type": "string"},
              "base_imponible": {"type": "number"},
              "impuesto": {"type": "string", "enum": ["IVA", "IGIC", "IPSI"],
                           "description": "Por defecto el de tu territorio: IGIC en Canarias, IPSI en Ceuta y Melilla"},
              "tipo_iva": {"type": "number", "description": "Tipo del impuesto: IVA 0, 2, 4, 5, 10 o 21; IGIC 0, 1, 3, "
                                                             "5, 7, 9,5, 15 o 20; IPSI de 0,5 a 10"},
              "retencion_irpf_pct": {"type": "number"},
              "categoria": {"type": "string", "enum": list(EXPENSE_CATEGORIES)},
              "deducible_pct": {"type": "number", "minimum": 0, "maximum": 100},
              "operacion": {"type": "string", "enum": ["nacional", "intracomunitaria", "isp", "exportacion", "exenta", "no_sujeta"]},
              "nombre_fichero": {"type": "string"}, "contenido_base64": {"type": "string"}},
           "required": ["proveedor_nombre", "numero", "base_imponible"], "additionalProperties": False},
          registrar_factura_recibida, write=True))
_reg(Tool("marcar_modelo_presentado", "Marcar un modelo como presentado",
          "Marca un modelo como presentado ante la AEAT (no lo presenta: solo registra que ya lo has hecho), con CSV, "
          "importe y, opcionalmente, el justificante en PDF.",
          {"type": "object", "properties": {
              "modelo": {"type": "string", "enum": list(MODELS)}, "ejercicio": {"type": "integer"},
              "periodo": {"type": "string"}, "fecha_presentacion": _DATE, "csv": {"type": "string"},
              "importe": {"type": "number"}, "numero_justificante": {"type": "string"},
              "tipo_resultado": {"type": "string", "enum": ["ingresar", "devolver", "compensar", "cero", "negativa",
                                                             "informativa"]},
              "notas": {"type": "string"},
              "nombre_fichero": {"type": "string"},
              "contenido_base64": {"type": "string", "description": "Justificante de presentación (PDF) en Base64"}},
           "required": ["modelo", "ejercicio", "periodo"], "additionalProperties": False},
          marcar_modelo_presentado, write=True))


# Herramientas de inmuebles en alquiler (se registran al importarse).
from . import rental_tools  # noqa: E402,F401
from . import finance_tools  # noqa: E402,F401
from . import bio_tools  # noqa: E402,F401
from . import billing_tools  # noqa: E402,F401
from . import office_tools  # noqa: E402,F401
from . import accounting_tools  # noqa: E402,F401
from . import aeat_tools  # noqa: E402,F401
from . import legal_tools  # noqa: E402,F401
from . import labor_tools  # noqa: E402,F401
from . import foral_tools  # noqa: E402,F401
from . import territorial_tools  # noqa: E402,F401
from . import holder_tools  # noqa: E402
from . import glossary  # noqa: E402

glossary.apply(TOOLS)
holder_tools.inject(TOOLS)
