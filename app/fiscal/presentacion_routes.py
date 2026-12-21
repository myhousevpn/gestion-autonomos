"""Enlaces temporales para presentar en la AEAT sin iniciar sesión en la app.

* ``/presentar/fichero/<token>``: descarga el fichero oficial (BOE o libros registro). Caduca a los 30 minutos.
* ``/presentar/justificante/<token>``: formulario para subir el justificante (PDF) y el CSV. Caduca a las 3 horas.

Los enlaces los genera la guía de presentación (web o MCP) para el usuario que la pide; van firmados con la clave
secreta de la app y solo sirven para ese modelo, ejercicio y periodo.
"""
from __future__ import annotations

from flask import Blueprint, Response, abort, render_template, request

from ..documents.storage import UploadError
from ..extensions import db, limiter
from ..models import User
from ..security import audit
from ..utils import parse_date, period_label
from . import presentacion as pres
from .catalog import MODELS

bp = Blueprint("presentacion", __name__, url_prefix="/presentar")


def _load(token: str, action: str, max_age: int) -> tuple[dict, User]:
    data = pres.read_token(token, max_age)
    if not data or data["a"] not in ({action} if action != "boe" else {"boe", "libros"}):
        abort(404)
    user = db.session.get(User, data["u"])
    if not user or not user.is_active or data["m"] not in MODELS:
        abort(404)
    if user.is_entity:  # sociedad o comunidad: vale mientras siga activa la cuenta de la persona que la lleva
        owner = db.session.get(User, user.owner_id)
        if not owner or not owner.is_active:
            abort(404)
    if data.get("t") is not None:  # enlace generado para un asistente de IA: vale mientras su token siga activo
        from ..models import ApiToken

        tok = db.session.get(ApiToken, data["t"])
        if not tok or tok.user_id != user.account_id or tok.revoked_at is not None:
            abort(404)
        if action == "justificante" and not tok.can_write:
            abort(404)
    return data, user


@bp.route("/fichero/<token>")
@limiter.limit("30/hour")
def download(token):
    data, user = _load(token, "boe", pres.DOWNLOAD_MAX_AGE)
    code, year, period = data["m"], int(data["y"]), data["p"]
    if data["a"] == "libros":
        from .libros import build_workbook

        out = build_workbook(user.id, year)
        content, name = out.content, out.filename
        mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    else:
        from .calculators import _saved_inputs
        from .routes import ExportError, export_model

        try:
            out = export_model(user.id, code, year, period, "boe", _saved_inputs(user.id, code, year, period))
        except ExportError:
            abort(404)
        content, name, mime = out.content, out.filename, out.mimetype
    audit("boe_export", f"{code} {year} {period} (enlace de presentación)", user_id=user.id)
    db.session.commit()
    from urllib.parse import quote

    return Response(content, mimetype=mime, headers={
        "Content-Disposition": f"attachment; filename=\"{name.encode('ascii', 'ignore').decode()}\"; "
                               f"filename*=UTF-8''{quote(name)}", "Cache-Control": "no-store"})


@bp.route("/justificante/<token>", methods=["GET", "POST"])
@limiter.limit("20/hour", methods=["POST"])
def upload(token):
    data, user = _load(token, "justificante", pres.UPLOAD_MAX_AGE)
    code, year, period = data["m"], int(data["y"]), data["p"]
    ctx = dict(model=MODELS[code], year=year, period=period, period_text=period_label(period), done=False, error=None)
    if request.method == "POST":
        csv = (request.form.get("csv_code") or "").strip()
        receipt = (request.form.get("receipt_number") or "").strip()
        file = request.files.get("receipt")
        payload = (file.read(), file.filename) if file and file.filename else None
        if not csv and not receipt and not payload:
            ctx["error"] = "Escribe el CSV o el número de justificante, o adjunta el PDF."
        else:
            try:
                pres.mark_presented(user.id, code, year, period, csv=csv, receipt=receipt,
                                    when=parse_date(request.form.get("presented_at")), file=payload)
                audit("filing_presented", f"{code} {year} {period} (enlace de presentación)", user_id=user.id)
                db.session.commit()
                ctx["done"] = True
            except UploadError as exc:
                db.session.rollback()
                ctx["error"] = f"No se ha podido guardar el PDF: {exc}"
    return render_template("fiscal/presentacion_upload.html", **ctx)
