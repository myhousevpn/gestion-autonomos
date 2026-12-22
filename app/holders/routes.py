"""Mis sociedades: titulares de la cuenta (la persona, sus sociedades y sus comunidades de bienes) y sus miembros."""
from __future__ import annotations

from datetime import date

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from .. import tenancy
from ..extensions import db
from ..fiscal import sociedades as soc
from ..fiscal.ccaa import CCAA
from ..models import EntityMember, User
from ..security import audit
from ..tenancy import HolderError
from ..utils import parse_date

bp = Blueprint("holders", __name__, url_prefix="/sociedades")


def _account() -> User:
    return current_user._get_current_object()


def _entity(hid: int) -> User:
    """La sociedad ``hid`` si es de esta cuenta (archivadas incluidas)."""
    h = tenancy.get_holder(_account(), hid, include_archived=True)
    if h is None or not h.is_entity:
        abort(404)
    return h


@bp.route("/")
@login_required
def index():
    rows = []
    for h in tenancy.entities_of(current_user.id, include_archived=True):
        members = tenancy.members_of(h.id)
        rows.append({"h": h, "p": h.profile, "members": members,
                     "warnings": tenancy.member_warnings(members) if h.profile.is_atribucion else []})
    return render_template("holders/index.html", rows=rows, formas=soc.FORMAS_JURIDICAS,
                           formas_atribucion=soc.FORMAS_ATRIBUCION, todas=soc.FORMAS, ccaa=CCAA)


@bp.route("/nueva", methods=["POST"])
@login_required
def create():
    f = request.form
    try:
        entity = tenancy.create_entity(_account(), f.get("name"), f.get("forma"), f.get("nif"),
                                       f.get("comunidad") or None, parse_date(f.get("fecha_constitucion")))
    except HolderError as exc:
        db.session.rollback()
        flash(str(exc), "danger")
        return redirect(url_for("holders.index"))
    audit("holder_created", f"{entity.name} ({entity.profile.forma_juridica})")
    db.session.commit()
    tenancy.set_active_holder(entity)
    flash(f"«{entity.name}» añadida. Ahora trabajas con ella: tiene sus propias facturas, modelos, inmuebles y "
          "contabilidad. Completa su perfil para saber qué debe presentar.", "success")
    return redirect(url_for("holders.detail", hid=entity.id))


@bp.route("/cambiar", methods=["POST"])
@login_required
def switch():
    holder = tenancy.get_holder(_account(), request.form.get("holder_id"))
    if holder is None:
        abort(404)
    tenancy.set_active_holder(holder)
    flash(f"Ahora trabajas con «{tenancy.holder_name(holder)}».", "info")
    return redirect(url_for("main.index"))


@bp.route("/<int:hid>")
@login_required
def detail(hid):
    h = _entity(hid)
    members = tenancy.members_of(h.id)
    today = date.today()
    return render_template("holders/detail.html", h=h, p=h.profile, members=members, today=today,
                           total=tenancy.members_total(members, today), formas=soc.FORMAS_JURIDICAS,
                           formas_atribucion=soc.FORMAS_ATRIBUCION, todas=soc.FORMAS,
                           warnings=tenancy.member_warnings(members))


@bp.route("/<int:hid>/editar", methods=["POST"])
@login_required
def edit(hid):
    h = _entity(hid)
    f = request.form
    try:
        tenancy.update_entity(h, name=f.get("name"), nif=f.get("nif"), forma=f.get("forma"))
        h.profile.fecha_constitucion = parse_date(f.get("fecha_constitucion"))
    except HolderError as exc:
        db.session.rollback()
        flash(str(exc), "danger")
    else:
        audit("holder_edit", h.name, user_id=h.id)
        db.session.commit()
        flash("Datos guardados.", "success")
    return redirect(url_for("holders.detail", hid=hid))


@bp.route("/<int:hid>/archivar", methods=["POST"])
@login_required
def archive(hid):
    h = _entity(hid)
    archived = request.form.get("archivar") == "1"
    tenancy.archive_entity(h, archived)
    audit("holder_archive", "archivada" if archived else "recuperada", user_id=h.id)
    db.session.commit()
    flash(f"{tenancy.holder_name(h)} " + ("archivada: sus datos se conservan y deja de aparecer en el menú." if archived
                                          else "vuelve a estar en el menú."), "success")
    return redirect(url_for("holders.index"))


@bp.route("/<int:hid>/eliminar", methods=["POST"])
@login_required
def delete(hid):
    h = _entity(hid)
    name = tenancy.holder_name(h)
    try:
        folder = tenancy.delete_entity(h)
    except HolderError as exc:
        db.session.rollback()
        flash(str(exc), "warning")
        return redirect(url_for("holders.detail", hid=hid))
    audit("holder_deleted", name)
    db.session.commit()
    tenancy.remove_upload_folder(folder)
    flash(f"{name} eliminada con todos sus datos.", "success")
    return redirect(url_for("holders.index"))


# ---------------------------------------------------------------------------
# Comuneros y socios
# ---------------------------------------------------------------------------
MEMBER_FIELDS = ("name", "nif", "pct", "start_date", "end_date", "province", "email", "phone", "notes")


def _member(h: User, mid: int) -> EntityMember:
    return EntityMember.query.filter_by(id=mid, user_id=h.id).first_or_404()


@bp.route("/<int:hid>/miembros", methods=["POST"])
@bp.route("/<int:hid>/miembros/<int:mid>", methods=["POST"])
@login_required
def member_save(hid, mid=None):
    h = _entity(hid)
    member = _member(h, mid) if mid else None
    data = {k: request.form.get(k) for k in MEMBER_FIELDS}
    data["is_manager"] = request.form.get("is_manager") == "on"
    try:
        member = tenancy.save_member(h, member, data)
    except HolderError as exc:
        db.session.rollback()
        flash(str(exc), "danger")
    else:
        audit("member_save", member.name, user_id=h.id)
        db.session.commit()
        flash("Guardado.", "success")
    return redirect(url_for("holders.detail", hid=hid) + "#miembros")


@bp.route("/<int:hid>/miembros/<int:mid>/eliminar", methods=["POST"])
@login_required
def member_delete(hid, mid):
    h = _entity(hid)
    member = _member(h, mid)
    audit("member_delete", member.name, user_id=h.id)
    db.session.delete(member)
    db.session.commit()
    flash("Eliminado. Si solo ha dejado la entidad, es mejor ponerle fecha de salida: así su parte del año sigue "
          "contando.", "success")
    return redirect(url_for("holders.detail", hid=hid) + "#miembros")
