"""Clientes y proveedores."""
from __future__ import annotations

import re

from flask import Blueprint, flash, jsonify, redirect, render_template, request, url_for
from flask_login import login_required

from ..extensions import db
from ..models import Contact, Invoice
from ..tenancy import current_holder
from ..utils import safe_next

bp = Blueprint("contacts", __name__, url_prefix="/contactos")

EU_COUNTRIES = ["AT", "BE", "BG", "CY", "CZ", "DE", "DK", "EE", "EL", "ES", "FI", "FR", "HR", "HU", "IE", "IT",
                "LT", "LU", "LV", "MT", "NL", "PL", "PT", "RO", "SE", "SI", "SK"]

_NIF_LETTERS = "TRWAGMYFPDXBNJZSQVHLCKE"


def _cif_control_ok(nif: str) -> bool:
    """Dígito o letra de control del NIF de una entidad (antiguo CIF), como lo comprueba la AEAT."""
    total = 0
    for i, ch in enumerate(nif[1:8]):
        d = int(ch)
        if i % 2 == 0:  # posiciones impares: se duplica y se suman las cifras
            d *= 2
            total += d // 10 + d % 10
        else:
            total += d
    digit = (10 - total % 10) % 10
    letter = "JABCDEFGHI"[digit]
    if nif[0] in "ABEH":  # sociedades anónimas, limitadas, comunidades de bienes, comunidades de propietarios
        return nif[8] == str(digit)
    if nif[0] in "KPQSNW":  # organismos públicos, entidades extranjeras y establecimientos permanentes
        return nif[8] == letter
    return nif[8] in (str(digit), letter)


def validate_spanish_nif(nif: str) -> bool:
    """Valida DNI, NIE y NIF de entidades (CIF) con su carácter de control."""
    nif = (nif or "").upper().replace("-", "").replace(" ", "")
    if re.fullmatch(r"\d{8}[A-Z]", nif):
        return _NIF_LETTERS[int(nif[:8]) % 23] == nif[8]
    if re.fullmatch(r"[XYZ]\d{7}[A-Z]", nif):
        num = "XYZ".index(nif[0]).__str__() + nif[1:8]
        return _NIF_LETTERS[int(num) % 23] == nif[8]
    if re.fullmatch(r"[KLM]\d{7}[A-Z]", nif):  # NIF especiales de personas físicas
        return _NIF_LETTERS[int(nif[1:8]) % 23] == nif[8]
    if re.fullmatch(r"[ABCDEFGHJNPQRSUVW]\d{7}[0-9A-J]", nif):
        return _cif_control_ok(nif)
    return False


def _fill(c: Contact, form) -> list[str]:
    errors = []
    c.kind = form.get("kind") if form.get("kind") in {"cliente", "proveedor", "ambos"} else "cliente"
    c.name = (form.get("name") or "").strip()[:200]
    c.nif = (form.get("nif") or "").strip().upper().replace(" ", "")[:30] or None
    c.country = (form.get("country") or "ES").upper()[:2]
    # Operador intracomunitario: lo decide la casilla del formulario. Si no llega (alta por el asistente), se deduce
    # del NIF-IVA con el prefijo del país (DE…, FR…, EL… en Grecia). Un particular de otro país de la UE no lo es:
    # sus compras de bienes a distancia y servicios electrónicos van por la ventanilla única (art. 73 LIVA).
    if form.get("is_eu_operator") == "on":
        c.is_eu_operator = True
    elif form.get("eu_flag_present"):
        c.is_eu_operator = False
    else:
        prefix = "EL" if c.country in ("GR", "EL") else c.country
        c.is_eu_operator = bool(c.country != "ES" and (c.country in EU_COUNTRIES or c.country == "GR") and c.nif
                                and c.nif.startswith(prefix) and len(c.nif) > 4)
    for f in ("address", "postal_code", "city", "province", "email", "phone", "catastral_ref", "property_address",
              "property_city", "property_postal_code", "notes"):
        setattr(c, f, (form.get(f) or "").strip() or None)
    if not c.name:
        errors.append("El nombre es obligatorio.")
    if c.nif and c.country == "ES" and not validate_spanish_nif(c.nif):
        errors.append("El NIF no parece válido (revisa la letra de control).")
    return errors


@bp.route("/")
@login_required
def index():
    q = Contact.query.filter_by(user_id=current_holder.id)
    kind = request.args.get("tipo")
    if kind in {"cliente", "proveedor"}:
        q = q.filter(Contact.kind.in_([kind, "ambos"]))
    term = request.args.get("q", "").strip()
    if term:
        q = q.filter(db.or_(Contact.name.ilike(f"%{term}%"), Contact.nif.ilike(f"%{term}%")))
    page = q.order_by(Contact.name).paginate(page=request.args.get("page", 1, type=int), per_page=50,
                                             error_out=False)
    ids = [c.id for c in page.items]
    stats = dict(db.session.query(Invoice.contact_id, db.func.coalesce(db.func.sum(Invoice.total), 0))
                 .filter(Invoice.user_id == current_holder.id, Invoice.status != "borrador",
                         Invoice.contact_id.in_(ids))
                 .group_by(Invoice.contact_id).all()) if ids else {}
    return render_template("contacts/index.html", contacts=page.items, page=page, stats=stats, kind=kind, term=term)


@bp.route("/nuevo", methods=["GET", "POST"])
@bp.route("/<int:contact_id>/editar", methods=["GET", "POST"])
@login_required
def form(contact_id=None):
    c = Contact.query.filter_by(id=contact_id, user_id=current_holder.id).first_or_404() if contact_id else \
        Contact(user_id=current_holder.id, kind=request.args.get("tipo", "cliente"))
    if request.method == "POST":
        errors = _fill(c, request.form)
        if errors:
            for e in errors:
                flash(e, "danger")
        else:
            db.session.add(c)
            db.session.commit()
            flash("Contacto guardado.", "success")
            nxt = safe_next(request.form.get("next"))
            if nxt:
                return redirect(nxt)
            return redirect(url_for("contacts.index"))
    return render_template("contacts/form.html", c=c, eu_countries=EU_COUNTRIES, next=safe_next(request.args.get("next")))


@bp.route("/<int:contact_id>/eliminar", methods=["POST"])
@login_required
def delete(contact_id):
    c = Contact.query.filter_by(id=contact_id, user_id=current_holder.id).first_or_404()
    if Invoice.query.filter_by(contact_id=c.id).first():
        flash("No se puede eliminar: tiene facturas asociadas.", "warning")
    else:
        db.session.delete(c)
        db.session.commit()
        flash("Contacto eliminado.", "success")
    return redirect(url_for("contacts.index"))


@bp.route("/api/rapido", methods=["POST"])
@login_required
def quick_create():
    """Create a contact from the invoice form without leaving it (AJAX)."""
    c = Contact(user_id=current_holder.id)
    errors = _fill(c, request.form)
    if errors:
        return jsonify({"ok": False, "errors": errors}), 400
    db.session.add(c)
    db.session.commit()
    return jsonify({"ok": True, "id": c.id, "name": c.name, "nif": c.nif or "", "country": c.country,
                    "is_eu_operator": bool(c.is_eu_operator)})
