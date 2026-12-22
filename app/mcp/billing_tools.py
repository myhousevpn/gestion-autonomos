"""Herramientas MCP de facturación: contactos, facturas, presupuestos y documentos.

Usan exactamente las mismas funciones de validación y cálculo que las pantallas
(``fill_from_form``, ``issue``, ``set_paid``, servicios de presupuestos…), de modo
que lo que hace el asistente y lo que haría el usuario en la web es idéntico.
Las ediciones son parciales: los campos que no se indican conservan su valor.
"""
from __future__ import annotations

import base64
from datetime import date
from decimal import Decimal

from werkzeug.datastructures import MultiDict

from ..contacts.routes import _fill as fill_contact
from ..documents.storage import delete_document, document_path
from ..extensions import db
from ..invoices import services as inv_services
from ..models import (EXPENSE_CATEGORIES, INCOME_CATEGORIES, OPERATION_KINDS, QUOTE_STATUSES,
                      VERIFACTU_INVOICE_TYPES, Contact, Document, Invoice, InvoiceSeries, Quote, TaxProfile, User,
                      UserSettings)
from ..pdf import invoice_pdf
from ..quotes import services as q_services
from ..security import audit
from ..settings.routes import logo_file
from ..utils import parse_date
from .tools import _DATE, Tool, ToolError, _abs_url, _decode_file, _invoice_summary, _reg

MAX_DOWNLOAD_BYTES = 8 * 1024 * 1024  # lo que se devuelve en Base64 al asistente


def _f(v) -> float:
    return float(v or 0)


def _s(v) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "on" if v else ""
    if isinstance(v, (date,)):
        return v.isoformat()
    if isinstance(v, Decimal):
        return format(v.normalize(), "f")
    if isinstance(v, float):  # con coma decimal: «166.667» se leería como 166.667 €
        return str(v).replace(".", ",")
    return str(v)


def _on(v) -> str:
    return "on" if v else ""


def _b64(data: bytes, filename: str, mime: str) -> dict:
    if len(data) > MAX_DOWNLOAD_BYTES:
        raise ToolError("El fichero es demasiado grande para devolverlo por MCP: descárgalo desde la app.")
    return {"nombre_fichero": filename, "tipo_mime": mime, "tamano_bytes": len(data),
            "contenido_base64": base64.b64encode(data).decode()}


def _own(model, user: User, oid, what: str):
    obj = model.query.filter_by(id=int(oid or 0), user_id=user.id).first()
    if not obj:
        raise ToolError(f"No existe {what} con ese id.")
    return obj


# ---------------------------------------------------------------------------
# Contactos
# ---------------------------------------------------------------------------
_CONTACT_MAP = {"tipo": "kind", "nombre": "name", "nif": "nif", "pais": "country", "direccion": "address",
                "codigo_postal": "postal_code", "ciudad": "city", "provincia": "province", "email": "email",
                "telefono": "phone", "notas": "notes"}


def _contact_dict(c: Contact) -> dict:
    return {"id": c.id, "tipo": c.kind, "nombre": c.name, "nif": c.nif, "pais": c.country,
            "direccion": c.address, "codigo_postal": c.postal_code, "ciudad": c.city, "provincia": c.province,
            "email": c.email, "telefono": c.phone, "operador_intracomunitario": c.is_eu_operator, "notas": c.notes,
            "url": _abs_url("contacts.form", contact_id=c.id)}


def listar_contactos(user: User, args: dict) -> dict:
    q = Contact.query.filter_by(user_id=user.id)
    if args.get("tipo") in {"cliente", "proveedor"}:
        q = q.filter(Contact.kind.in_([args["tipo"], "ambos"]))
    if args.get("texto"):
        like = f"%{args['texto']}%"
        q = q.filter(db.or_(Contact.name.ilike(like), Contact.nif.ilike(like)))
    items = q.order_by(Contact.name).limit(min(int(args.get("limite") or 200), 500)).all()
    return {"total": len(items), "contactos": [_contact_dict(c) for c in items]}


def obtener_contacto(user: User, args: dict) -> dict:
    c = _own(Contact, user, args.get("id"), "ningún contacto")
    data = _contact_dict(c)
    invs = Invoice.query.filter(Invoice.user_id == user.id, Invoice.contact_id == c.id,
                                Invoice.status != "borrador").all()
    data["facturado_total"] = round(sum(_f(i.total) for i in invs if i.direction == "emitida"
                                        and i.status != "anulada"), 2)
    data["gastado_total"] = round(sum(_f(i.total) for i in invs if i.direction == "recibida"), 2)
    data["pendiente_de_cobro"] = round(sum(_f(i.total) for i in invs if i.direction == "emitida"
                                           and i.status == "emitida"), 2)
    data["facturas"] = len(invs)
    data["presupuestos"] = Quote.query.filter_by(user_id=user.id, contact_id=c.id).count()
    return data


def guardar_contacto(user: User, args: dict) -> dict:
    c = _own(Contact, user, args["id"], "ningún contacto") if args.get("id") else Contact(user_id=user.id)
    current = {form: _s(getattr(c, form)) for form in _CONTACT_MAP.values()}
    current["kind"] = c.kind or "cliente"
    current["country"] = c.country or "ES"
    if c.is_eu_operator:
        current["is_eu_operator"] = "on"
    for arg, form in _CONTACT_MAP.items():
        if arg in args:
            current[form] = _s(args[arg])
    if "operador_intracomunitario" in args:
        current["is_eu_operator"] = _on(args["operador_intracomunitario"])
        current["eu_flag_present"] = "1"
    elif c.id:
        current["eu_flag_present"] = "1"  # un contacto existente conserva lo que tenía
    errors = fill_contact(c, MultiDict(current))
    if errors:
        db.session.rollback()
        raise ToolError(" ".join(errors))
    db.session.add(c)
    db.session.commit()
    return {"ok": True, "contacto": _contact_dict(c)}


def eliminar_contacto(user: User, args: dict) -> dict:
    c = _own(Contact, user, args.get("id"), "ningún contacto")
    if Invoice.query.filter_by(contact_id=c.id).first():
        raise ToolError("No se puede eliminar: tiene facturas asociadas.")
    name = c.name
    db.session.delete(c)
    db.session.commit()
    return {"ok": True, "eliminado": name}


# ---------------------------------------------------------------------------
# Facturas
# ---------------------------------------------------------------------------
_INV_MAP = {"serie_id": "series_id", "tipo_factura": "invoice_type", "numero": "number", "fecha": "issue_date",
            "fecha_operacion": "operation_date", "vencimiento": "due_date", "contacto_id": "contact_id",
            "categoria": "category", "concepto_aeat": "aeat_concept", "operacion": "operation_kind",
            "clave_349": "intracom_key", "retencion_irpf_pct": "irpf_rate", "concepto": "concept",
            "forma_pago": "payment_method", "mencion_legal": "legal_mention", "notas": "notes",
            "cuenta_contable": "accounting_account", "impuesto": "tax_kind", "pais_oss": "oss_country",
            "deducible_pct": "deductible_pct"}
_INV_FLAGS = {"deducible": "deductible", "bien_inversion": "is_investment_good", "pagada": "paid", "tipo_reducido_comprobado": "oss_reduced_ok"}
_LINE_KEYS = (("descripcion", "line_desc", ""), ("cantidad", "line_qty", "1"), ("precio", "line_price", "0"),
              ("descuento_pct", "line_discount", "0"), ("iva_pct", "line_vat", ""), ("recargo_pct", "line_surcharge", "0"))


def _lines_to_form(form: MultiDict, lines) -> None:
    for _, key, _ in _LINE_KEYS:
        form.poplist(key)
    for ln in lines:
        for arg, key, default in _LINE_KEYS:
            form.add(key, _s(ln.get(arg, default)))


def _line_attrs(ln) -> dict:
    return {"descripcion": ln.description, "cantidad": ln.quantity, "precio": ln.unit_price,
            "descuento_pct": ln.discount_pct, "iva_pct": ln.vat_rate, "recargo_pct": ln.surcharge_rate}


def _resolve_contact(user: User, args: dict, kind: str) -> int | None:
    """contacto_id, o un contacto nuevo/existente a partir de ``contacto`` {nombre, nif, …}."""
    if args.get("contacto_id"):
        return _own(Contact, user, args["contacto_id"], "ningún contacto").id
    data = args.get("contacto")
    if not data:
        return None
    nif = (data.get("nif") or "").upper().replace(" ", "").replace("-", "") or None
    c = Contact.query.filter_by(user_id=user.id, nif=nif).first() if nif else None
    if not c and data.get("nombre"):
        c = Contact.query.filter_by(user_id=user.id, name=data["nombre"].strip()).first()
    if c:
        return c.id
    c = Contact(user_id=user.id)
    form = {_CONTACT_MAP[k]: _s(v) for k, v in data.items() if k in _CONTACT_MAP}
    form.setdefault("kind", kind)
    form.setdefault("country", "ES")
    if "operador_intracomunitario" in data:
        form.update({"is_eu_operator": _on(data["operador_intracomunitario"]), "eu_flag_present": "1"})
    errors = fill_contact(c, MultiDict(form))
    if errors:
        raise ToolError("Contacto: " + " ".join(errors))
    db.session.add(c)
    db.session.flush()
    return c.id


def _invoice_form(inv: Invoice, args: dict, user: User) -> MultiDict:
    form = MultiDict()
    if inv.id:  # valores actuales (edición parcial)
        for key in _INV_MAP.values():
            form[key] = _s(getattr(inv, key))
        form["deductible"] = _on(inv.deductible)
        form["is_investment_good"] = _on(inv.is_investment_good)
        form["paid"] = _on(inv.status == "pagada")
        _lines_to_form(form, [_line_attrs(ln) for ln in inv.lines])
    else:  # valores por defecto de una factura nueva (los mismos que la pantalla)
        profile = TaxProfile.query.filter_by(user_id=user.id).first()
        form.update({"issue_date": date.today().isoformat(), "invoice_type": "F1", "operation_kind": "nacional",
                     "category": "servicios" if inv.direction == "emitida" else "otros",
                     "irpf_rate": _s(inv_services.default_irpf_rate(profile)) if inv.direction == "emitida" else "0",
                     "deductible": "on", "deductible_pct": "100",
                     "payment_method": "Transferencia bancaria" if inv.direction == "emitida" else ""})
        if inv.direction == "emitida":
            series = (InvoiceSeries.query.filter_by(user_id=user.id, is_default=True, active=True).first()
                      or InvoiceSeries.query.filter_by(user_id=user.id, active=True, is_rectificative=False).first())
            form["series_id"] = _s(series.id if series else "")
    for arg, key in _INV_MAP.items():
        if arg in args:
            form[key] = _s(args[arg])
    for arg, key in _INV_FLAGS.items():
        if arg in args:
            form[key] = _on(args[arg])
    contact_id = _resolve_contact(user, args, "cliente" if inv.direction == "emitida" else "proveedor")
    if contact_id:
        form["contact_id"] = str(contact_id)
    if "lineas" in args:
        if not args["lineas"]:
            raise ToolError("Añade al menos una línea.")
        _lines_to_form(form, args["lineas"])
    return form


def _invoice_full(inv: Invoice) -> dict:
    data = _invoice_summary(inv)
    data.update({
        "tipo_factura": inv.invoice_type, "serie_id": inv.series_id, "concepto": inv.concept, "notas": inv.notes,
        "retencion_pct": _f(inv.irpf_rate), "vencimiento": inv.due_date.isoformat() if inv.due_date else None,
        "pagada_el": inv.paid_date.isoformat() if inv.paid_date else None,
        "estado_cobro": inv_services.payment_state(inv), "forma_pago": inv.payment_method,
        "impuesto": inv.tax_label, "pais_oss": inv.oss_country, "mencion_legal": inv.legal_mention,
        "lineas": [{"descripcion": ln.description, "cantidad": _f(ln.quantity), "precio": _f(ln.unit_price),
                    "descuento_pct": _f(ln.discount_pct), "iva_pct": _f(ln.vat_rate),
                    "recargo_pct": _f(ln.surcharge_rate), "base": _f(ln.base)} for ln in inv.lines],
    })
    tbai = next((r for r in getattr(inv, "ticketbai_records", []) if r.record_type == "alta"), None)
    if tbai:
        data["ticketbai"] = {"territorio": tbai.territorio, "firmado": tbai.signed, "codigo": tbai.tbai_id,
                             "qr": tbai.qr_url, "estado_envio": tbai.submission_status,
                             "aviso": None if tbai.signed or tbai.territorio == "navarra" else
                             "Sin firma ni QR: el servidor no tiene certificado; en el País Vasco la factura no es "
                             "válida hasta firmarla. Díselo al usuario."}
    if inv.direction == "recibida":
        data.update({"deducible": inv.deductible, "deducible_pct": _f(inv.deductible_pct),
                     "bien_inversion": inv.is_investment_good})
    return data


def crear_factura(user: User, args: dict) -> dict:
    direction = args.get("tipo")
    if direction not in {"emitida", "recibida"}:
        raise ToolError("'tipo' debe ser 'emitida' (venta) o 'recibida' (gasto).")
    inv = Invoice(user_id=user.id, direction=direction, status="borrador" if direction == "emitida" else "registrada")
    if "lineas" not in args:
        raise ToolError("Indica 'lineas' (al menos una con descripción y precio).")
    form = _invoice_form(inv, args, user)
    inv_services.fill_from_form(inv, form, user.id)
    db.session.add(inv)
    db.session.flush()
    doc = None
    decoded = _decode_file(args)
    if decoded:
        from ..documents.storage import save_bytes

        d = save_bytes(user.id, decoded[0], decoded[1], invoice_id=inv.id)
        doc = {"id": d.id, "url": _abs_url("documents.view", doc_id=d.id)}
    msg = "Factura recibida registrada: ya cuenta en el 303, el 130 y los libros." if direction == "recibida" else \
        "Borrador creado. Revísalo y emítelo con emitir_factura (o usa emitir=true)."
    if direction == "emitida" and args.get("emitir"):
        inv_services.issue(inv)
        audit("invoice_issue", inv.number, user_id=user.id)
        msg = f"Factura {inv.number} emitida: es definitiva y ya cuenta en el 303, el 130 y los libros."
    db.session.commit()
    return {"ok": True, "factura": _invoice_full(inv), "documento": doc, "mensaje": msg}


def editar_factura(user: User, args: dict) -> dict:
    inv = _own(Invoice, user, args.get("id"), "ninguna factura")
    if inv.is_locked:
        raise ToolError("La factura ya está emitida y no puede modificarse. Usa rectificar_factura.")
    inv_services.fill_from_form(inv, _invoice_form(inv, args, user), user.id)
    db.session.commit()
    return {"ok": True, "factura": _invoice_full(inv)}


def emitir_factura(user: User, args: dict) -> dict:
    inv = _own(Invoice, user, args.get("id"), "ninguna factura")
    inv_services.issue(inv)
    audit("invoice_issue", inv.number, user_id=user.id)
    db.session.commit()
    return {"ok": True, "factura": _invoice_full(inv),
            "mensaje": f"Factura {inv.number} emitida. Ya es definitiva e inalterable."}


def marcar_factura_pagada(user: User, args: dict) -> dict:
    inv = _own(Invoice, user, args.get("id"), "ninguna factura")
    paid = bool(args.get("pagada", True))
    inv_services.set_paid(inv, paid, parse_date(args.get("fecha")))
    db.session.commit()
    word = ("cobrada" if inv.direction == "emitida" else "pagada") if paid else \
        ("pendiente de cobro" if inv.direction == "emitida" else "pendiente de pago")
    return {"ok": True, "factura": _invoice_full(inv), "mensaje": f"{inv.display_number}: {word}."}


def duplicar_factura(user: User, args: dict) -> dict:
    inv = inv_services.duplicate(_own(Invoice, user, args.get("id"), "ninguna factura"))
    db.session.add(inv)
    db.session.commit()
    return {"ok": True, "factura": _invoice_full(inv),
            "mensaje": "Copia creada. Ajusta lo necesario con editar_factura y emítela."}


def rectificar_factura(user: User, args: dict) -> dict:
    inv = _own(Invoice, user, args.get("id"), "ninguna factura")
    if not inv.is_locked or inv.status == "anulada" or inv.direction != "emitida":
        raise ToolError("Solo se pueden rectificar facturas emitidas.")
    rect = inv_services.create_rectificative(inv, (args.get("motivo") or "").strip() or "Corrección de datos")
    db.session.commit()
    return {"ok": True, "rectificativa": _invoice_full(rect),
            "mensaje": "Borrador de rectificativa creado con importes en negativo. Ajusta las líneas con "
                       "editar_factura (deja solo la diferencia si es parcial) y emítela con emitir_factura."}


def anular_factura(user: User, args: dict) -> dict:
    inv = _own(Invoice, user, args.get("id"), "ninguna factura")
    inv_services.cancel(inv)
    audit("invoice_cancel", inv.number, user_id=user.id)
    db.session.commit()
    return {"ok": True, "factura": _invoice_full(inv)}


def eliminar_factura(user: User, args: dict) -> dict:
    inv = _own(Invoice, user, args.get("id"), "ninguna factura")
    if inv.is_locked or inv.verifactu_records:
        raise ToolError("Las facturas emitidas no se pueden eliminar (obligación legal). Puedes anularla o rectificarla.")
    number = inv.display_number
    for doc in list(inv.documents):
        doc.invoice_id = None
    audit("invoice_delete", number, user_id=user.id)
    q_services.release_invoice(inv)
    db.session.delete(inv)
    db.session.commit()
    return {"ok": True, "eliminada": number, "mensaje": "Sus documentos siguen en la biblioteca."}


def descargar_factura_pdf(user: User, args: dict) -> dict:
    inv = _own(Invoice, user, args.get("id"), "ninguna factura")
    if inv.direction != "emitida":
        docs = [{"id": d.id, "nombre": d.original_name} for d in inv.documents]
        raise ToolError("Las facturas recibidas no se generan en PDF: usa descargar_documento con el fichero "
                        f"adjunto. Documentos: {docs or 'ninguno'}")
    from ..invoices.services import issued_pdf

    data = issued_pdf(inv)  # emitida: la copia archivada al expedirla
    db.session.commit()
    out = _b64(data, f"{inv.display_number}.pdf", "application/pdf")
    out["url"] = _abs_url("invoices.pdf", invoice_id=inv.id)
    return out


# ---------------------------------------------------------------------------
# Presupuestos
# ---------------------------------------------------------------------------
_Q_MAP = {"contacto_id": "contact_id", "fecha": "issue_date", "valido_hasta": "valid_until", "categoria": "category",
          "operacion": "operation_kind", "retencion_irpf_pct": "irpf_rate", "concepto": "concept",
          "condiciones": "conditions", "notas": "notes", "forma_pago": "payment_method",
          "mencion_legal": "legal_mention"}


def _quote_dict(q: Quote, full: bool = True) -> dict:
    data = {"id": q.id, "numero": q.number, "estado": q.effective_status, "fecha": q.issue_date.isoformat(),
            "valido_hasta": q.valid_until.isoformat() if q.valid_until else None, "cliente": q.contact_name,
            "cliente_id": q.contact_id, "concepto": q.concept, "base": _f(q.base_total), "iva": _f(q.vat_total),
            "irpf": _f(q.irpf_total), "total": _f(q.total),
            "factura": {"id": q.invoice.id, "numero": q.invoice.display_number, "estado": q.invoice.status}
            if q.invoice else None,
            "url": _abs_url("quotes.detail", qid=q.id)}
    if full:
        data.update({
            "categoria": q.category, "operacion": q.operation_kind, "retencion_pct": _f(q.irpf_rate),
            "condiciones": q.conditions, "notas": q.notes, "forma_pago": q.payment_method,
            "motivo_rechazo": q.rejection_reason,
            "enviado_el": q.sent_at.date().isoformat() if q.sent_at else None,
            "decidido_el": q.decided_at.date().isoformat() if q.decided_at else None,
            "lineas": [{"descripcion": ln.description, "cantidad": _f(ln.quantity), "precio": _f(ln.unit_price),
                        "descuento_pct": _f(ln.discount_pct), "iva_pct": _f(ln.vat_rate),
                        "recargo_pct": _f(ln.surcharge_rate), "base": _f(ln.base)} for ln in q.lines],
            "pdf_url": _abs_url("quotes.pdf", qid=q.id),
        })
    return data


def listar_presupuestos(user: User, args: dict) -> dict:
    q = Quote.query.filter_by(user_id=user.id)
    status = args.get("estado")
    if status == "caducado":
        q = q.filter(Quote.status.in_(("borrador", "enviado")), Quote.valid_until < date.today())
    elif status in QUOTE_STATUSES:
        q = q.filter(Quote.status == status)
    if args.get("texto"):
        like = f"%{args['texto']}%"
        q = q.filter(db.or_(Quote.number.ilike(like), Quote.contact_name.ilike(like), Quote.concept.ilike(like)))
    if args.get("cliente_id"):
        q = q.filter(Quote.contact_id == int(args["cliente_id"]))
    items = q.order_by(Quote.issue_date.desc(), Quote.id.desc()).limit(min(int(args.get("limite") or 50), 200)).all()
    return {"total": len(items), "presupuestos": [_quote_dict(x, full=False) for x in items]}


def obtener_presupuesto(user: User, args: dict) -> dict:
    return _quote_dict(_own(Quote, user, args.get("id"), "ningún presupuesto"))


def guardar_presupuesto(user: User, args: dict) -> dict:
    q = _own(Quote, user, args["id"], "ningún presupuesto") if args.get("id") else q_services.new_quote(user.id)
    form = MultiDict({key: _s(getattr(q, key)) for key in _Q_MAP.values()})
    if q.id:
        _lines_to_form(form, [_line_attrs(ln) for ln in q.lines])
    elif "lineas" not in args:
        raise ToolError("Indica 'lineas' (al menos una con descripción y precio).")
    for arg, key in _Q_MAP.items():
        if arg in args:
            form[key] = _s(args[arg])
    contact_id = _resolve_contact(user, args, "cliente")
    if contact_id:
        form["contact_id"] = str(contact_id)
    if "lineas" in args:
        _lines_to_form(form, args["lineas"])
    q_services.fill(q, form, user.id)
    if q.status == "rechazado":
        q_services.reopen(q)
    db.session.add(q)
    if args.get("enviado"):
        q_services.mark_sent(q)
    db.session.commit()
    return {"ok": True, "presupuesto": _quote_dict(q)}


def marcar_presupuesto_enviado(user: User, args: dict) -> dict:
    q = _own(Quote, user, args.get("id"), "ningún presupuesto")
    q_services.mark_sent(q)
    db.session.commit()
    return {"ok": True, "presupuesto": _quote_dict(q, full=False)}


def aceptar_presupuesto(user: User, args: dict) -> dict:
    q = _own(Quote, user, args.get("id"), "ningún presupuesto")
    inv, warning = q_services.accept(q, create_invoice=args.get("generar_factura", True) is not False,
                                     issue_now=bool(args.get("emitir_factura")), series_id=args.get("serie_id"))
    audit("quote_accept", q.number + (f" → {inv.display_number}" if inv else ""), user_id=user.id)
    db.session.commit()
    if not inv:
        msg = "Presupuesto aceptado. Genera la factura con facturar_presupuesto cuando corresponda."
    elif warning:
        msg = warning
    elif inv.status == "borrador":
        msg = "Presupuesto aceptado y factura creada como borrador: emítela con emitir_factura para que cuente en los modelos."
    else:
        msg = f"Presupuesto aceptado y factura {inv.number} emitida: ya cuenta en el 303, el 130 y los libros."
    return {"ok": True, "presupuesto": _quote_dict(q, full=False),
            "factura": _invoice_full(inv) if inv else None, "mensaje": msg}


def facturar_presupuesto(user: User, args: dict) -> dict:
    q = _own(Quote, user, args.get("id"), "ningún presupuesto")
    if q.status != "aceptado":
        raise ToolError("Primero acepta el presupuesto (aceptar_presupuesto).")
    inv = q_services.to_invoice(q, args.get("serie_id"))
    if args.get("emitir_factura"):
        inv_services.issue(inv)
    db.session.commit()
    return {"ok": True, "presupuesto": _quote_dict(q, full=False), "factura": _invoice_full(inv)}


def rechazar_presupuesto(user: User, args: dict) -> dict:
    q = _own(Quote, user, args.get("id"), "ningún presupuesto")
    q_services.reject(q, args.get("motivo"))
    db.session.commit()
    return {"ok": True, "presupuesto": _quote_dict(q, full=False)}


def reabrir_presupuesto(user: User, args: dict) -> dict:
    q = _own(Quote, user, args.get("id"), "ningún presupuesto")
    q_services.reopen(q)
    db.session.commit()
    return {"ok": True, "presupuesto": _quote_dict(q, full=False)}


def duplicar_presupuesto(user: User, args: dict) -> dict:
    q = q_services.duplicate(_own(Quote, user, args.get("id"), "ningún presupuesto"))
    db.session.commit()
    return {"ok": True, "presupuesto": _quote_dict(q)}


def eliminar_presupuesto(user: User, args: dict) -> dict:
    q = _own(Quote, user, args.get("id"), "ningún presupuesto")
    number = q.number
    q_services.delete(q)
    db.session.commit()
    return {"ok": True, "eliminado": number}


def descargar_presupuesto_pdf(user: User, args: dict) -> dict:
    q = _own(Quote, user, args.get("id"), "ningún presupuesto")
    profile = TaxProfile.query.filter_by(user_id=user.id).first()
    settings = UserSettings.query.filter_by(user_id=user.id).first()
    out = _b64(invoice_pdf(q, profile, settings, logo_file(user.id)), f"Presupuesto-{q.number}.pdf",
               "application/pdf")
    out["url"] = _abs_url("quotes.pdf", qid=q.id)
    return out


# ---------------------------------------------------------------------------
# Documentos
# ---------------------------------------------------------------------------
def _doc_dict(d: Document) -> dict:
    return {"id": d.id, "nombre": d.original_name, "tipo": d.kind, "mime": d.mime_type, "tamano_bytes": d.size_bytes,
            "generado_por_la_app": d.generated, "subido": d.uploaded_at.isoformat(timespec="minutes"),
            "factura": {"id": d.invoice.id, "numero": d.invoice.display_number, "contacto": d.invoice.contact_name}
            if d.invoice else None, "modelo_id": d.filing_id, "url": _abs_url("documents.view", doc_id=d.id)}


def listar_documentos(user: User, args: dict) -> dict:
    q = Document.query.filter_by(user_id=user.id)
    if args.get("tipo"):
        q = q.filter_by(kind=args["tipo"])
    if args.get("sin_vincular"):
        q = q.filter(Document.invoice_id.is_(None), Document.filing_id.is_(None))
    if args.get("factura_id"):
        q = q.filter(Document.invoice_id == int(args["factura_id"]))
    if args.get("texto"):
        like = f"%{args['texto']}%"
        q = q.outerjoin(Invoice).filter(db.or_(Document.original_name.ilike(like), Invoice.number.ilike(like),
                                               Invoice.contact_name.ilike(like)))
    docs = q.order_by(Document.uploaded_at.desc()).limit(min(int(args.get("limite") or 100), 500)).all()
    return {"total": len(docs), "documentos": [_doc_dict(d) for d in docs]}


def descargar_documento(user: User, args: dict) -> dict:
    d = _own(Document, user, args.get("id"), "ningún documento")
    path = document_path(d)
    if not path.exists():
        raise ToolError("El fichero no está disponible en el servidor.")
    out = _b64(path.read_bytes(), d.original_name, d.mime_type)
    out["documento"] = _doc_dict(d)
    return out


def vincular_documento(user: User, args: dict) -> dict:
    d = _own(Document, user, args.get("id"), "ningún documento")
    fid = args.get("factura_id")
    if fid:
        _own(Invoice, user, fid, "ninguna factura")
    if d.generated and d.invoice and d.invoice.is_locked:
        raise ToolError("El PDF archivado de una factura emitida no puede desvincularse ni moverse a otra factura.")
    d.invoice_id = int(fid) if fid else None
    db.session.commit()
    return {"ok": True, "documento": _doc_dict(d)}


def eliminar_documento(user: User, args: dict) -> dict:
    d = _own(Document, user, args.get("id"), "ningún documento")
    if d.invoice and d.invoice.is_locked and d.generated:
        raise ToolError("El PDF generado de una factura emitida no puede eliminarse.")
    name = d.original_name
    delete_document(d)
    audit("document_delete", name, user_id=user.id)
    db.session.commit()
    return {"ok": True, "eliminado": name}


# ---------------------------------------------------------------------------
# Registro
# ---------------------------------------------------------------------------
_ID = {"id": {"type": "integer"}}
_LINE = {"type": "object", "properties": {
    "descripcion": {"type": "string"}, "cantidad": {"type": "number"}, "precio": {"type": "number",
                                                                              "description": "Precio unitario sin IVA"},
    "descuento_pct": {"type": "number", "minimum": 0, "maximum": 100},
    "iva_pct": {"type": "number", "minimum": 0, "maximum": 27,
                "description": "Tipo del impuesto de la línea. Si lo omites: el general de tu impuesto (21 % IVA, 7 % "
                               "IGIC, 4 % IPSI) o, en ventanilla única, el general del país del cliente. IVA: 0, 2, 4, "
                               "5, 10 o 21; IGIC: 0, 1, 3, 5, 7, 9,5, 15 o 20; IPSI: de 0,5 a 10"},
    "recargo_pct": {"type": "number", "description": "Recargo de equivalencia (5,2 / 1,4 / 0,5…)"}},
    "required": ["descripcion", "precio"], "additionalProperties": False}
_NEW_CONTACT = {"type": "object", "description": "Si no hay contacto_id: se usa el contacto con ese NIF o nombre, o se "
                                                 "crea uno nuevo", "properties": {
    "nombre": {"type": "string"}, "nif": {"type": "string"}, "pais": {"type": "string"},
    "direccion": {"type": "string"}, "codigo_postal": {"type": "string"}, "ciudad": {"type": "string"},
    "provincia": {"type": "string"}, "email": {"type": "string"},
    "operador_intracomunitario": {"type": "boolean", "description": "Empresa o profesional de otro país de la UE con "
                                                                    "NIF-IVA (VIES). Un particular no lo es. Si no se "
                                                                    "indica, se deduce del prefijo del NIF-IVA"}},
    "required": ["nombre"]}
_FILE = {"nombre_fichero": {"type": "string"},
         "contenido_base64": {"type": "string", "description": "PDF o foto de la factura, en Base64"}}
_OPS = {"type": "string", "enum": list(OPERATION_KINDS)}


def _w(name, title, desc, props, fn, required=(), destructive=False):
    schema = {"type": "object", "properties": props, "additionalProperties": False}
    if required:
        schema["required"] = list(required)
    _reg(Tool(name, title, desc, schema, fn, write=True, destructive=destructive))


def _r(name, title, desc, props, fn, required=()):
    schema = {"type": "object", "properties": props, "additionalProperties": False}
    if required:
        schema["required"] = list(required)
    _reg(Tool(name, title, desc, schema, fn))


_CONTACT_PROPS = {"tipo": {"type": "string", "enum": ["cliente", "proveedor", "ambos"]}, "nombre": {"type": "string"},
                  "nif": {"type": "string", "description": "NIF español o NIF-IVA (p. ej. FR12345678901)"},
                  "pais": {"type": "string", "description": "Código ISO de 2 letras (ES por defecto)"},
                  "direccion": {"type": "string"}, "codigo_postal": {"type": "string"}, "ciudad": {"type": "string"},
                  "provincia": {"type": "string"}, "email": {"type": "string"}, "telefono": {"type": "string"},
                  "operador_intracomunitario": {"type": "boolean"}, "notas": {"type": "string"}}

_r("listar_contactos", "Listar clientes y proveedores", "Lista los contactos, filtrando por tipo o texto (nombre o NIF).",
   {"tipo": {"type": "string", "enum": ["cliente", "proveedor"]}, "texto": {"type": "string"},
    "limite": {"type": "integer", "minimum": 1, "maximum": 500}}, listar_contactos)
_r("obtener_contacto", "Ver un contacto", "Datos de un cliente o proveedor con lo facturado, gastado y pendiente de cobro.",
   _ID, obtener_contacto, ["id"])
_w("guardar_contacto", "Crear o modificar un cliente/proveedor",
   "Sin 'id' crea el contacto; con 'id' modifica solo los campos indicados. Valida el NIF español.",
   {"id": {"type": "integer"}, **_CONTACT_PROPS}, guardar_contacto)
_w("eliminar_contacto", "Eliminar un contacto", "Elimina un contacto sin facturas asociadas.", _ID, eliminar_contacto,
   ["id"], destructive=True)

_INV_PROPS = {
    "serie_id": {"type": "integer", "description": "Emitidas: serie (por defecto, la predeterminada)"},
    "tipo_factura": {"type": "string", "enum": list(VERIFACTU_INVOICE_TYPES),
                     "description": "F1 completa (habitual), F2 simplificada…"},
    "numero": {"type": "string", "description": "Recibidas: número de la factura del proveedor"},
    "fecha": _DATE, "fecha_operacion": _DATE, "vencimiento": _DATE,
    "contacto_id": {"type": "integer"}, "contacto": _NEW_CONTACT,
    "categoria": {"type": "string", "enum": sorted(set(INCOME_CATEGORIES) | set(EXPENSE_CATEGORIES))},
    "concepto_aeat": {"type": "string", "description": "Clave de los libros registro (I01…, G01…); vacío = automática"},
    "cuenta_contable": {"type": "string", "description": "Cuenta del PGC de pymes para la contabilidad (705, 629, 217…); "
                                                         "vacía = según la categoría"},
    "operacion": _OPS, "clave_349": {"type": "string", "enum": ["E", "S", "A", "I", ""]},
    "impuesto": {"type": "string", "enum": ["IVA", "IGIC", "IPSI"],
                 "description": "Por defecto el de tu territorio: IGIC en Canarias, IPSI en Ceuta y Melilla, IVA en el resto"},
    "pais_oss": {"type": "string", "description": "Ventanilla única (operacion=oss): país del cliente particular "
                                                  "(ISO, p. ej. DE). Por defecto, el del cliente"},
    "tipo_reducido_comprobado": {"type": "boolean",
                                 "description": "Ventanilla única: confirma que has comprobado en TEDB el tipo reducido "
                                                "del país (si la línea no lleva el tipo general)"},
    "retencion_irpf_pct": {"type": "number", "minimum": 0, "maximum": 50},
    "concepto": {"type": "string"}, "forma_pago": {"type": "string"}, "mencion_legal": {"type": "string"},
    "notas": {"type": "string"},
    "deducible": {"type": "boolean", "description": "Recibidas"}, "deducible_pct": {"type": "number", "minimum": 0,
                                                                                    "maximum": 100},
    "bien_inversion": {"type": "boolean", "description": "Recibidas: se amortiza"},
    "pagada": {"type": "boolean", "description": "Recibidas: ya pagada"},
    "lineas": {"type": "array", "items": _LINE, "minItems": 1},
}
_w("crear_factura", "Crear una factura (emitida o recibida)",
   "Crea una factura con sus líneas. Emitida: queda en borrador salvo emitir=true (número definitivo, Verifactu "
   "y cuenta en los modelos). Recibida: queda registrada como gasto (opcionalmente con el PDF/foto en Base64).",
   {"tipo": {"type": "string", "enum": ["emitida", "recibida"]}, **_INV_PROPS,
    "emitir": {"type": "boolean", "description": "Emitidas: emitirla ya"}, **_FILE},
   crear_factura, ["tipo", "lineas"])
_w("editar_factura", "Modificar un borrador o una factura recibida",
   "Modifica solo los campos indicados (si pasas 'lineas', sustituyen a todas). Las emitidas no se pueden "
   "modificar: usa rectificar_factura.", {"id": {"type": "integer"}, **_INV_PROPS}, editar_factura, ["id"])
_w("emitir_factura", "Emitir un borrador",
   "Asigna el número definitivo, hace los controles legales y crea el registro Verifactu. Irreversible.",
   _ID, emitir_factura, ["id"])
_w("marcar_factura_pagada", "Marcar una factura como cobrada/pagada o pendiente",
   "pagada=true la marca cobrada (emitida) o pagada (recibida) en 'fecha' (hoy por defecto); pagada=false la "
   "devuelve a pendiente.", {"id": {"type": "integer"}, "pagada": {"type": "boolean"}, "fecha": _DATE},
   marcar_factura_pagada, ["id", "pagada"])
_w("duplicar_factura", "Duplicar una factura", "Crea una copia en borrador (emitidas) o «-copia» (recibidas).",
   _ID, duplicar_factura, ["id"])
_w("rectificar_factura", "Crear una factura rectificativa",
   "Para corregir una factura emitida: crea el borrador rectificativo con los importes en negativo.",
   {"id": {"type": "integer"}, "motivo": {"type": "string"}}, rectificar_factura, ["id"])
_w("anular_factura", "Anular una factura emitida",
   "Solo si se emitió por error y la operación no existió (si existió, rectifica). Crea el registro de anulación.",
   _ID, anular_factura, ["id"], destructive=True)
_w("eliminar_factura", "Eliminar un borrador o una factura recibida",
   "Las emitidas no se pueden eliminar. Los documentos adjuntos se conservan.", _ID, eliminar_factura, ["id"],
   destructive=True)
_r("descargar_factura_pdf", "Descargar el PDF de una factura emitida",
   "Devuelve el PDF en Base64 (con el QR Verifactu si aplica) y su URL.", _ID, descargar_factura_pdf, ["id"])

_Q_PROPS = {"contacto_id": {"type": "integer"}, "contacto": _NEW_CONTACT, "fecha": _DATE,
            "valido_hasta": _DATE, "categoria": {"type": "string", "enum": list(INCOME_CATEGORIES)},
            "operacion": _OPS, "retencion_irpf_pct": {"type": "number", "minimum": 0, "maximum": 50},
            "concepto": {"type": "string"}, "condiciones": {"type": "string",
                                                            "description": "Plazos, hitos de pago, garantía…"},
            "notas": {"type": "string"}, "forma_pago": {"type": "string"}, "mencion_legal": {"type": "string"},
            "lineas": {"type": "array", "items": _LINE, "minItems": 1}}
_r("listar_presupuestos", "Listar presupuestos", "Presupuestos con su estado (borrador, enviado, aceptado, rechazado, "
   "facturado o caducado) y la factura generada, si la hay.",
   {"estado": {"type": "string", "enum": list(QUOTE_STATUSES) + ["caducado"]}, "texto": {"type": "string"},
    "cliente_id": {"type": "integer"}, "limite": {"type": "integer", "minimum": 1, "maximum": 200}},
   listar_presupuestos)
_r("obtener_presupuesto", "Ver un presupuesto", "Detalle con líneas, totales, condiciones y factura vinculada.", _ID,
   obtener_presupuesto, ["id"])
_w("guardar_presupuesto", "Crear o modificar un presupuesto",
   "Sin 'id' crea un presupuesto (numeración P{año}-0001, validez 30 días por defecto); con 'id' modifica solo lo "
   "indicado. Un presupuesto no cuenta en los impuestos. enviado=true lo marca como enviado al cliente.",
   {"id": {"type": "integer"}, **_Q_PROPS, "enviado": {"type": "boolean"}}, guardar_presupuesto)
_w("marcar_presupuesto_enviado", "Marcar un presupuesto como enviado", "", _ID, marcar_presupuesto_enviado, ["id"])
_w("aceptar_presupuesto", "El cliente acepta el presupuesto",
   "Lo marca aceptado y, por defecto, genera la factura en borrador con las mismas líneas. emitir_factura=true la "
   "emite al momento (si falta algún dato legal queda en borrador y se explica por qué).",
   {"id": {"type": "integer"}, "generar_factura": {"type": "boolean"}, "emitir_factura": {"type": "boolean"},
    "serie_id": {"type": "integer"}}, aceptar_presupuesto, ["id"])
_w("facturar_presupuesto", "Generar la factura de un presupuesto aceptado", "",
   {"id": {"type": "integer"}, "serie_id": {"type": "integer"}, "emitir_factura": {"type": "boolean"}},
   facturar_presupuesto, ["id"])
_w("rechazar_presupuesto", "El cliente rechaza el presupuesto", "",
   {"id": {"type": "integer"}, "motivo": {"type": "string"}}, rechazar_presupuesto, ["id"])
_w("reabrir_presupuesto", "Reabrir un presupuesto", "Vuelve a dejar pendiente de respuesta uno rechazado o aceptado "
   "sin factura.", _ID, reabrir_presupuesto, ["id"])
_w("duplicar_presupuesto", "Duplicar un presupuesto", "", _ID, duplicar_presupuesto, ["id"])
_w("eliminar_presupuesto", "Eliminar un presupuesto", "Los facturados no se eliminan.", _ID, eliminar_presupuesto,
   ["id"], destructive=True)
_r("descargar_presupuesto_pdf", "Descargar el PDF de un presupuesto", "PDF en Base64 listo para enviar al cliente.",
   _ID, descargar_presupuesto_pdf, ["id"])

_r("listar_documentos", "Listar documentos", "Biblioteca de PDFs e imágenes (facturas, justificantes, modelos).",
   {"tipo": {"type": "string", "enum": ["factura", "justificante", "otro"]}, "sin_vincular": {"type": "boolean"},
    "factura_id": {"type": "integer"}, "texto": {"type": "string"},
    "limite": {"type": "integer", "minimum": 1, "maximum": 500}}, listar_documentos)
_r("descargar_documento", "Descargar un documento", "Devuelve el fichero en Base64 (máx. 8 MB).", _ID,
   descargar_documento, ["id"])
_w("vincular_documento", "Vincular un documento a una factura", "factura_id vacío lo desvincula.",
   {"id": {"type": "integer"}, "factura_id": {"type": ["integer", "null"]}}, vincular_documento, ["id"])
_w("eliminar_documento", "Eliminar un documento", "", _ID, eliminar_documento, ["id"], destructive=True)
