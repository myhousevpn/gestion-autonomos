"""Fuentes oficiales: la base legal de cada cálculo, a la vista del usuario."""
from __future__ import annotations

from flask import Blueprint, abort, render_template, request
from flask_login import login_required

from . import sources as src

bp = Blueprint("legal", __name__, url_prefix="/fuentes")


@bp.route("/")
@login_required
def index():
    q = request.args.get("q", "").strip()
    area = request.args.get("area", "")
    ambito = request.args.get("ambito", "")
    if area and area not in src.AREAS:
        area = ""
    items = src.search(q, area, ambito)
    ambitos = sorted({s.ambito for s in src.all_sources()})
    grouped = []
    for key, (label, icon) in src.AREAS.items():
        rows = [s for s in items if key in s.areas]
        if rows and (not area or area == key):
            grouped.append((key, label, icon, rows))
    return render_template("legal/index.html", grouped=grouped, q=q, area=area, ambito=ambito, ambitos=ambitos,
                           areas=src.AREAS, total=len(items), all_total=len(src.all_sources()))


@bp.route("/<source_id>")
@login_required
def detail(source_id):
    s = src.by_id().get(source_id)
    if not s:
        abort(404)
    related = [src.by_id()[r] for r in s.relacionadas if r in src.by_id()]
    return render_template("legal/detail.html", s=s, related=related, areas=src.AREAS)
