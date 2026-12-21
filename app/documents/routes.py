"""Documents: library of every uploaded/generated file + secure viewer.

The viewer (``/documentos/<id>/ver``) is used everywhere in the app through a
global modal (see ``static/js/app.js``: any element with ``data-doc`` opens it).
"""
from __future__ import annotations

from flask import (Blueprint, abort, flash, jsonify, redirect, render_template, request, send_file,
                   url_for)
from flask_login import login_required

from ..extensions import db
from ..models import Document, Invoice
from ..security import audit
from ..tenancy import current_holder
from ..utils import safe_next
from .storage import UploadError, delete_document, document_path, save_upload

bp = Blueprint("documents", __name__, url_prefix="/documentos")


def _own(doc_id: int) -> Document:
    return Document.query.filter_by(id=doc_id, user_id=current_holder.id).first_or_404()


@bp.route("/")
@login_required
def index():
    q = Document.query.filter_by(user_id=current_holder.id)
    kind = request.args.get("tipo")
    if kind:
        q = q.filter_by(kind=kind)
    if request.args.get("huerfanos"):
        q = q.filter(Document.invoice_id.is_(None), Document.filing_id.is_(None))
    term = request.args.get("q", "").strip()
    if term:
        q = q.outerjoin(Invoice).filter(db.or_(Document.original_name.ilike(f"%{term}%"),
                                               Invoice.number.ilike(f"%{term}%"),
                                               Invoice.contact_name.ilike(f"%{term}%")))
    docs = q.order_by(Document.uploaded_at.desc()).limit(500).all()
    invoices = (Invoice.query.filter(Invoice.user_id == current_holder.id, Invoice.status != "anulada")
                .order_by(Invoice.issue_date.desc(), Invoice.id.desc()).limit(300).all())
    return render_template("documents/index.html", docs=docs, term=term, invoices=invoices)


@bp.route("/subir", methods=["POST"])
@login_required
def upload():
    invoice_id = request.form.get("invoice_id", type=int)
    if invoice_id:
        Invoice.query.filter_by(id=invoice_id, user_id=current_holder.id).first_or_404()
    files = request.files.getlist("files")
    saved = 0
    for f in files:
        try:
            save_upload(current_holder.id, f, invoice_id=invoice_id)
            saved += 1
        except UploadError as exc:
            flash(f"{f.filename}: {exc}", "danger")
    if saved:
        audit("document_upload", f"{saved} fichero(s)")
        db.session.commit()
        flash(f"{saved} documento(s) subido(s).", "success")
    return redirect(safe_next(request.form.get("next")) or url_for("documents.index"))


@bp.route("/<int:doc_id>/ver")
@login_required
def view(doc_id):
    doc = _own(doc_id)
    path = document_path(doc)
    if not path.exists():
        abort(404)
    resp = send_file(path, mimetype=doc.mime_type, as_attachment=False, download_name=doc.original_name,
                     max_age=0)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp


@bp.route("/<int:doc_id>/descargar")
@login_required
def download(doc_id):
    doc = _own(doc_id)
    return send_file(document_path(doc), mimetype=doc.mime_type, as_attachment=True, download_name=doc.original_name)


@bp.route("/<int:doc_id>/info")
@login_required
def info(doc_id):
    doc = _own(doc_id)
    inv = doc.invoice
    return jsonify({
        "id": doc.id, "name": doc.original_name, "mime": doc.mime_type, "is_pdf": doc.is_pdf,
        "view_url": url_for("documents.view", doc_id=doc.id),
        "download_url": url_for("documents.download", doc_id=doc.id),
        "invoice": {"id": inv.id, "number": inv.display_number, "contact": inv.contact_name,
                    "url": url_for("invoices.detail", invoice_id=inv.id)} if inv else None,
    })


@bp.route("/<int:doc_id>/vincular", methods=["POST"])
@login_required
def link(doc_id):
    doc = _own(doc_id)
    invoice_id = request.form.get("invoice_id", type=int)
    if invoice_id:
        Invoice.query.filter_by(id=invoice_id, user_id=current_holder.id).first_or_404()
    if doc.generated and doc.invoice and doc.invoice.is_locked:
        flash("El PDF archivado de una factura emitida no puede desvincularse ni moverse a otra factura.", "warning")
        return redirect(safe_next(request.form.get("next")) or url_for("documents.index"))
    doc.invoice_id = invoice_id or None
    db.session.commit()
    flash("Documento vinculado.", "success")
    return redirect(safe_next(request.form.get("next")) or url_for("documents.index"))


@bp.route("/<int:doc_id>/eliminar", methods=["POST"])
@login_required
def delete(doc_id):
    doc = _own(doc_id)
    if doc.invoice and doc.invoice.is_locked and doc.generated:
        flash("El PDF generado de una factura emitida no puede eliminarse.", "warning")
        return redirect(safe_next(request.form.get("next")) or url_for("documents.index"))
    delete_document(doc)
    audit("document_delete", doc.original_name)
    db.session.commit()
    flash("Documento eliminado.", "success")
    return redirect(safe_next(request.form.get("next")) or url_for("documents.index"))
