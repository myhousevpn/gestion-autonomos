"""Modelos AEAT, calendario fiscal y ayuda."""
from __future__ import annotations

import re

import calendar as pycal
import csv
import io
import json
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from flask import Blueprint, Response, abort, current_app, flash, redirect, render_template, request, url_for
from flask_login import login_required

from ..documents.storage import UploadError, save_upload
from ..extensions import db
from ..models import TaxFiling, TaxProfile, UserSettings
from ..pdf import filing_pdf
from ..security import audit
from ..tenancy import current_holder
from ..utils import PF_PERIODS, normalize_amount, safe_next, parse_amount, parse_date, period_label, quarter_of, quarter_range
from .calculators import calculate
from .calendar import applicable_models, deadlines_between, deadlines_for_fiscal_year, upcoming
from .catalog import MODELS, get_model
from .ccaa import CCAA, FORAL, NO_IVA, particularities_for

bp = Blueprint("fiscal", __name__)


def _inputs(source) -> dict:
    """Collect ``inp_*`` fields (last value wins: hidden '0' + checkbox '1' pattern).

    Los importes escritos con punto de miles («80.000») se guardan ya como «80000»."""
    out = {k[4:]: source.getlist(k)[-1] for k in source.keys() if k.startswith("inp_")}
    return {k: normalize_amount(v) for k, v in out.items()}


def _profile() -> TaxProfile | None:
    return TaxProfile.query.filter_by(user_id=current_holder.id).first()


def periods_for(code: str) -> list[tuple[str, str]]:
    m = MODELS[code]
    if m.periodicity == "trimestral":
        return [(f"{q}T", period_label(f"{q}T")) for q in range(1, 5)]
    if m.periodicity == "fraccionado":
        return [(p, period_label(p)) for p in PF_PERIODS]
    if m.periodicity == "censal":
        return [("AL", "Alta"), ("MO", "Modificación"), ("BA", "Baja")]
    return [("0A", "Anual")]


def default_period(code: str, today: date | None = None) -> tuple[int, str]:
    """The period you'd most likely be filing *now*."""
    today = today or date.today()
    m = MODELS[code]
    if m.periodicity == "trimestral":
        q = quarter_of(today) - 1
        return (today.year - 1, "4T") if q == 0 else (today.year, f"{q}T")
    if m.periodicity == "censal":
        return today.year, "MO"
    if m.periodicity == "fraccionado":  # 202: el pago de abril, octubre o diciembre más cercano
        return today.year, "1P" if today.month <= 4 else ("2P" if today.month <= 10 else "3P")
    # Las anuales se presentan el año siguiente: Renta hasta junio, Sociedades en julio, 232 en noviembre
    last_month = {"200": 7, "232": 11}.get(code, 6)
    return (today.year - 1 if today.month <= last_month else today.year), "0A"


def filings_map(user_id: int) -> dict[str, TaxFiling]:
    return {f"{f.model}-{f.year}-{f.period}": f for f in TaxFiling.query.filter_by(user_id=user_id).all()}


def deadline_status(d, filings: dict, today: date | None = None) -> str:
    today = today or date.today()
    f = filings.get(d.key)
    if f and f.status == "presentado":
        return "presentado"
    if d.end < today:
        return "vencido"
    if d.start <= today:
        return "en_plazo"
    return "proximo"


# ---------------------------------------------------------------------------
# Models overview & detail
# ---------------------------------------------------------------------------
class ExportError(ValueError):
    pass


EXPORT_FORMATS = {"json", "csv", "boe", "pdf"}


class Exported:
    def __init__(self, content: bytes, filename: str, mimetype: str, warnings=None):
        self.content, self.filename, self.mimetype, self.warnings = content, filename, mimetype, list(warnings or [])


def export_model(user_id: int, code: str, year: int, period: str, fmt: str, inputs: dict | None = None) -> Exported:
    """Fichero de un modelo: ``boe`` (formato oficial para importar en la Sede AEAT), ``pdf``, ``csv`` o ``json``."""
    model = get_model(code)
    if not model:
        raise ExportError("Modelo no soportado.")
    if period not in dict(periods_for(code)):
        raise ExportError("Periodo no válido para este modelo.")
    inputs = inputs or {}
    base = f"modelo-{code}-{year}-{period}"
    if fmt == "boe":
        from .boe import BoeError, generate

        filing = TaxFiling.query.filter_by(user_id=user_id, model=code, year=year, period=period).first()
        try:
            out = generate(code, user_id, year, period, inputs, filing)
        except BoeError as exc:
            raise ExportError(str(exc)) from exc
        return Exported(out.content, out.filename, "text/plain; charset=iso-8859-1", out.warnings)
    result = calculate(code, user_id, year, period, inputs)
    if fmt == "json":
        return Exported(json.dumps(result.to_dict(), ensure_ascii=False, indent=2).encode(), f"{base}.json",
                        "application/json")
    if fmt == "csv":
        buf = io.StringIO()
        w = csv.writer(buf, delimiter=";")
        w.writerow(["Casilla", "Descripción", "Valor", "Sección"])
        for b in result.boxes:
            val = str(b.value).replace(".", ",") if isinstance(b.value, Decimal) else b.value
            w.writerow([b.code, b.label, val, b.section])
        for t in result.tables:
            w.writerow([])
            w.writerow([t["title"]])
            w.writerow(t["columns"])
            for r in t["rows"]:
                w.writerow([str(r[k]).replace(".", ",") if isinstance(r[k], Decimal) else r[k] for k in t["keys"]])
        return Exported(("\ufeff" + buf.getvalue()).encode("utf-8"), f"{base}.csv", "text/csv")
    if fmt == "pdf":
        profile = TaxProfile.query.filter_by(user_id=user_id).first()
        data = filing_pdf(result, model, profile, UserSettings.query.filter_by(user_id=user_id).first())
        return Exported(data, f"{base}.pdf", "application/pdf")
    raise ExportError("Formato no soportado (boe, pdf, csv o json).")


def save_filing_draft(user_id: int, code: str, year: int, period: str, inputs: dict | None = None):
    """Congela el cálculo como borrador. Devuelve (filing, error)."""
    if period not in dict(periods_for(code)):
        return None, "Periodo no válido para este modelo."
    result = calculate(code, user_id, year, period, inputs or {})
    f = TaxFiling.query.filter_by(user_id=user_id, model=code, year=year, period=period).first()
    if not f:
        f = TaxFiling(user_id=user_id, model=code, year=year, period=period)
        db.session.add(f)
    if f.status == "presentado":
        return f, "Este modelo ya está marcado como presentado. Desmárcalo si necesitas recalcularlo."
    f.status = "borrador"
    f.data_json = json.dumps(result.to_dict(), ensure_ascii=False)
    f.result_amount = result.result
    f.result_type = result.result_type
    return f, None


@bp.route("/modelos")
@login_required
def models_index():
    profile = _profile()
    applicable = set(applicable_models(profile)) | {"036"}
    year = request.args.get("ejercicio", type=int) or date.today().year
    filings = filings_map(current_holder.id)
    status = {}
    for code in MODELS:
        if MODELS[code].periodicity in {"trimestral", "fraccionado"}:
            status[code] = [(p, filings.get(f"{code}-{year}-{p}")) for p, _ in periods_for(code)]
        elif MODELS[code].periodicity == "anual":
            status[code] = [("0A", filings.get(f"{code}-{year}-0A"))]
        else:
            status[code] = []
    return render_template("fiscal/models_index.html", models=MODELS, applicable=applicable, status=status,
                           year=year, upcoming=upcoming(profile, days=45), filings=filings)


@bp.route("/modelos/<code>")
@login_required
def model_detail(code):
    model = get_model(code) or abort(404)
    dy, dp = default_period(code)
    year = request.values.get("ejercicio", type=int) or dy
    period = request.values.get("periodo") or dp
    if period not in dict(periods_for(code)):
        period = periods_for(code)[0][0]
    inputs = _inputs(request.values)
    filing = TaxFiling.query.filter_by(user_id=current_holder.id, model=code, year=year, period=period).first()
    if not inputs and filing and filing.data_json and filing.status != "pendiente":
        try:
            inputs = json.loads(filing.data_json).get("inputs", {})
        except ValueError:
            inputs = {}
    result = calculate(code, current_holder.id, year, period, inputs)
    profile = _profile()
    deadline = next((d for d in deadlines_for_fiscal_year(year, [code]) if d.period == period), None)
    foral = profile is not None and profile.comunidad_autonoma in FORAL
    no_iva = profile is not None and profile.comunidad_autonoma in NO_IVA and code in {"303", "390"}
    from .boe import NOT_APPLICABLE, SUPPORTED, layout_year_note, load_layout

    boe_info = {"supported": code in SUPPORTED, "reason": NOT_APPLICABLE.get(code),
                "design": load_layout(code, year)["design"] if code in SUPPORTED else None,
                "design_note": layout_year_note(code, year) if code in SUPPORTED else None,
                "informative": code in {"190", "180", "347", "349"}}
    from . import presentacion as pres

    def _ext(endpoint, **kw):
        # Con PUBLIC_BASE_URL (detrás de un proxy, la app no siempre sabe que se sirve por https)
        base = current_app.config.get("PUBLIC_BASE_URL")
        return (base + url_for(endpoint, **kw)) if base else url_for(endpoint, _external=True, **kw)

    guide = pres.guide(current_holder.id, code, year, period, _ext, include_iban=False)
    return render_template("fiscal/model_detail.html", model=model, result=result, year=year, period=period,
                           boe=boe_info, guide=guide, guide_steps=pres.human_steps(guide),
                           periods=periods_for(code), filing=filing, deadline=deadline, foral=foral, no_iva=no_iva,
                           today=date.today(),
                           years=list(range(date.today().year + 1, date.today().year - 6, -1)))


def _get_or_create_filing(code, year, period) -> TaxFiling:
    f = TaxFiling.query.filter_by(user_id=current_holder.id, model=code, year=year, period=period).first()
    if not f:
        f = TaxFiling(user_id=current_holder.id, model=code, year=year, period=period)
        db.session.add(f)
    return f


@bp.route("/modelos/<code>/guardar", methods=["POST"])
@login_required
def save_draft(code):
    get_model(code) or abort(404)
    year = request.form.get("ejercicio", type=int)
    period = request.form.get("periodo")
    if not year or period not in dict(periods_for(code)):
        abort(400)
    f, error = save_filing_draft(current_holder.id, code, year, period, _inputs(request.form))
    if error:
        flash(error, "warning")
    else:
        db.session.commit()
        flash("Borrador guardado. Los datos quedan congelados para tu referencia.", "success")
    return redirect(url_for("fiscal.model_detail", code=code, ejercicio=year, periodo=period))


@bp.route("/modelos/<code>/presentado", methods=["POST"])
@login_required
def mark_filed(code):
    get_model(code) or abort(404)
    year = request.form.get("ejercicio", type=int)
    period = request.form.get("periodo")
    if not year or period not in dict(periods_for(code)):
        abort(400)
    inputs = _inputs(request.form)
    result = calculate(code, current_holder.id, year, period, inputs)
    f = _get_or_create_filing(code, year, period)
    f.status = "presentado"
    presented = parse_date(request.form.get("presented_at"), date.today())
    f.presented_at = datetime.combine(presented, datetime.min.time())
    f.csv_code = (request.form.get("csv_code") or "").strip()[:64] or None
    f.receipt_number = (request.form.get("receipt_number") or "").strip()[:64] or None
    amount = parse_amount(request.form.get("amount"))
    f.result_amount = amount if amount is not None else result.result
    rtype = request.form.get("result_type") or result.result_type
    f.result_type = rtype if rtype in {"ingresar", "devolver", "compensar", "cero", "negativa", "informativa"} else result.result_type
    f.notes = (request.form.get("notes") or "").strip() or None
    f.data_json = json.dumps(result.to_dict(), ensure_ascii=False)
    db.session.flush()
    receipt = request.files.get("receipt")
    if receipt and receipt.filename:
        try:
            save_upload(current_holder.id, receipt, filing_id=f.id, kind="justificante")
        except UploadError as exc:
            flash(f"Justificante no guardado: {exc}", "warning")
    audit("filing_presented", f"{code} {year} {period}")
    db.session.commit()
    flash(f"Modelo {code} ({period_label(period)} {year}) marcado como presentado.", "success")
    return redirect(safe_next(request.form.get("next")) or url_for("fiscal.model_detail", code=code, ejercicio=year, periodo=period))


@bp.route("/modelos/<code>/desmarcar", methods=["POST"])
@login_required
def unmark_filed(code):
    year = request.form.get("ejercicio", type=int)
    period = request.form.get("periodo")
    f = TaxFiling.query.filter_by(user_id=current_holder.id, model=code, year=year, period=period).first_or_404()
    f.status = "borrador"
    f.presented_at = None
    audit("filing_unmarked", f"{code} {year} {period}")
    db.session.commit()
    flash("El modelo vuelve a estar pendiente.", "info")
    return redirect(url_for("fiscal.model_detail", code=code, ejercicio=year, periodo=period))


@bp.route("/modelos/<code>/exportar.<fmt>")
@login_required
def export(code, fmt):
    get_model(code) or abort(404)
    year = request.args.get("ejercicio", type=int) or default_period(code)[0]
    period = request.args.get("periodo") or default_period(code)[1]
    inputs = _inputs(request.args)
    if fmt not in EXPORT_FORMATS:
        abort(404)
    try:
        out = export_model(current_holder.id, code, year, period, fmt, inputs)
    except ExportError as exc:
        flash(str(exc), "danger")
        return redirect(url_for("fiscal.model_detail", code=code, ejercicio=year, periodo=period))
    for w in out.warnings:
        flash(w, "warning")
    if fmt == "boe":
        audit("boe_export", f"{code} {year} {period}")
        db.session.commit()
    disposition = "inline" if fmt == "pdf" else "attachment"
    return Response(out.content, mimetype=out.mimetype,
                    headers={"Content-Disposition": f"{disposition}; filename={out.filename}"})


@bp.route("/libros-registro.xlsx")
@login_required
def libros_registro():
    """Libros registro unificados de IVA e IRPF (formato electrónico común de la AEAT, XLSX).

    Parámetros: ``ejercicio``; ``hasta`` = 1T..4T para el modelo 130 (libros desde el 1 de enero hasta el fin del
    trimestre, sin fraccionar); ``amortizacion`` = dotación anual (añade un asiento GY8 para Renta WEB)."""
    from urllib.parse import quote

    from .libros import build_workbook

    year = request.args.get("ejercicio", type=int) or date.today().year
    until = None
    hasta = request.args.get("hasta", "")
    if re.fullmatch(r"[1-4]T", hasta):
        until = quarter_range(year, int(hasta[0]))[1]
    amort = parse_amount(request.args.get("amortizacion"), Decimal(0))
    libros = build_workbook(current_holder.id, year, until=until, amortizacion=amort if amort > 0 else None)
    for w in libros.warnings:
        flash(w, "warning")
    audit("libros_export", f"{year} {hasta or 'anual'}")
    db.session.commit()
    ascii_name = re.sub(r"[^A-Za-z0-9 ,._-]", "", libros.filename)
    return Response(libros.content, mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f"attachment; filename=\"{ascii_name}\"; "
                                                    f"filename*=UTF-8''{quote(libros.filename)}"})


# ---------------------------------------------------------------------------
# Calendar
# ---------------------------------------------------------------------------
@bp.route("/calendario")
@login_required
def calendar_view():
    today = date.today()
    year = request.args.get("anio", type=int) or today.year
    month = request.args.get("mes", type=int) or today.month
    month = min(max(month, 1), 12)
    profile = _profile()
    only = request.args.get("modelo")
    start = date(year, month, 1)
    end = date(year, month, pycal.monthrange(year, month)[1])
    all_year = deadlines_between(date(year, 1, 1), date(year, 12, 31), profile)
    if only:
        all_year = [d for d in all_year if d.model == only]
    filings = filings_map(current_holder.id)
    items = [{"d": d, "status": deadline_status(d, filings, today)} for d in all_year]
    month_items = [i for i in items if i["d"].end >= start and i["d"].start <= end]
    # Grid: weeks starting on Monday
    cal = pycal.Calendar(firstweekday=0)
    weeks = cal.monthdatescalendar(year, month)
    by_day: dict[date, list] = {}
    for i in month_items:
        by_day.setdefault(i["d"].end, []).append(i)
    prev_m = (date(year, month, 1) - timedelta(days=1))
    next_m = (end + timedelta(days=1))
    from ..social.services import events_between

    ss_events = [] if only else events_between(current_holder.id, start, end)
    ss_by_day: dict[date, list] = {}
    for ev in ss_events:
        ss_by_day.setdefault(ev["date"], []).append(ev)
    from .calendar import mercantile_events

    rm_events = [] if only else mercantile_events(profile, start, end)
    rm_by_day: dict[date, list] = {}
    for ev in rm_events:
        rm_by_day.setdefault(ev["date"], []).append(ev)
    return render_template("fiscal/calendar.html", weeks=weeks, by_day=by_day, items=items, month_items=month_items,
                           ss_events=ss_events, ss_by_day=ss_by_day, rm_events=rm_events, rm_by_day=rm_by_day,
                           year=year, month=month, today=today, prev_m=prev_m, next_m=next_m,
                           models=MODELS, applicable=applicable_models(profile), only=only,
                           territorio=__import__("app.ticketbai.service", fromlist=["x"]).territory_of(profile))


@bp.route("/calendario.ics")
@login_required
def calendar_ics():
    """Exporta los plazos (año actual y siguiente) para Google Calendar, Outlook o Apple Calendar."""
    profile = _profile()
    today = date.today()
    items = deadlines_between(date(today.year, 1, 1), date(today.year + 1, 12, 31), profile)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//GestionAutonomos//ES", "CALSCALE:GREGORIAN",
             "X-WR-CALNAME:Plazos fiscales"]
    for d in items:
        model = MODELS[d.model]
        desc = f"{model.name}. Plazo: {d.start:%d/%m/%Y} - {d.end:%d/%m/%Y}. Presentación: {model.url}"
        lines += ["BEGIN:VEVENT", f"UID:{d.key}-{current_holder.id}@gestion-autonomos", f"DTSTAMP:{stamp}",
                  f"DTSTART;VALUE=DATE:{d.end:%Y%m%d}", f"DTEND;VALUE=DATE:{(d.end + timedelta(days=1)):%Y%m%d}",
                  f"SUMMARY:Último día modelo {d.model} ({period_label(d.period)} {d.fiscal_year})",
                  "DESCRIPTION:" + desc.replace(",", "\\,").replace(";", "\\;"),
                  "BEGIN:VALARM", "TRIGGER:-P5D", "ACTION:DISPLAY", f"DESCRIPTION:Modelo {d.model} vence en 5 días",
                  "END:VALARM", "END:VEVENT"]
    from ..social.services import events_between

    for ev in events_between(current_holder.id, date(today.year, 1, 1), date(today.year + 1, 12, 31)):
        uid = f"ss-{ev['kind']}-{ev['date']:%Y%m%d}-{current_holder.id}@gestion-autonomos"
        lines += ["BEGIN:VEVENT", f"UID:{uid}", f"DTSTAMP:{stamp}", f"DTSTART;VALUE=DATE:{ev['date']:%Y%m%d}",
                  f"DTEND;VALUE=DATE:{(ev['date'] + timedelta(days=1)):%Y%m%d}",
                  "SUMMARY:" + ev["title"].replace(",", "\\,"),
                  "DESCRIPTION:" + ev["detail"].replace(",", "\\,").replace(";", "\\;"), "END:VEVENT"]
    from .calendar import mercantile_events

    for ev in mercantile_events(profile, date(today.year, 1, 1), date(today.year + 1, 12, 31)):
        uid = f"rm-{ev['date']:%Y%m%d}-{current_holder.id}@gestion-autonomos"
        lines += ["BEGIN:VEVENT", f"UID:{uid}", f"DTSTAMP:{stamp}", f"DTSTART;VALUE=DATE:{ev['date']:%Y%m%d}",
                  f"DTEND;VALUE=DATE:{(ev['date'] + timedelta(days=1)):%Y%m%d}",
                  "SUMMARY:" + ev["title"].replace(",", "\\,"),
                  "DESCRIPTION:" + ev["detail"].replace(",", "\\,").replace(";", "\\;"),
                  "BEGIN:VALARM", "TRIGGER:-P10D", "ACTION:DISPLAY", "DESCRIPTION:" + ev["title"].replace(",", "\\,"),
                  "END:VALARM", "END:VEVENT"]
    lines.append("END:VCALENDAR")
    return Response("\r\n".join(lines) + "\r\n", mimetype="text/calendar",
                    headers={"Content-Disposition": "attachment; filename=plazos-fiscales.ics"})


# ---------------------------------------------------------------------------
# Help
# ---------------------------------------------------------------------------
@bp.route("/ayuda")
@login_required
def help_page():
    profile = _profile()
    ccaa = request.args.get("ccaa") or (profile.comunidad_autonoma if profile else "MD")
    if ccaa not in CCAA:
        ccaa = "MD"
    return render_template("fiscal/help.html", models=MODELS, ccaa=ccaa, ccaa_list=CCAA,
                           particularities=particularities_for(ccaa), is_foral=ccaa in FORAL, no_iva=ccaa in NO_IVA)


# ---------------------------------------------------------------------------
# Bienes y criptomonedas en el extranjero (modelos 720 y 721)
# ---------------------------------------------------------------------------
@bp.route("/bienes-extranjero")
@login_required
def foreign_assets():
    from . import extranjero as ext

    year = request.args.get("ejercicio", type=int) or date.today().year - 1
    items = ext.assets(current_holder.id)
    res = {m: calculate(m, current_holder.id, year, "0A") for m in ("720", "721")}
    return render_template("fiscal/foreign_assets.html", items=items, year=year, res=res, ext=ext,
                           years=list(range(date.today().year, date.today().year - 6, -1)))


def _asset_form_data() -> dict:
    keys = ("kind", "subkind", "condition", "description", "country", "entity_name", "entity_id", "entity_address",
            "identifier", "acquired_on", "extinguished_on", "ownership_pct", "notes")
    return {k: request.form.get(k, "") for k in keys}


@bp.route("/bienes-extranjero/nuevo", methods=["GET", "POST"])
@bp.route("/bienes-extranjero/<int:asset_id>", methods=["GET", "POST"])
@login_required
def foreign_asset_form(asset_id=None):
    from ..models import ForeignAsset
    from . import extranjero as ext

    asset = ForeignAsset.query.filter_by(id=asset_id, user_id=current_holder.id).first_or_404() if asset_id else None
    year = request.values.get("ejercicio", type=int) or date.today().year - 1
    if request.method == "POST":
        try:
            a = ext.save_asset(current_holder.id, asset, _asset_form_data())
            if any((request.form.get(k) or "").strip() for k in ("value", "units")):
                ext.set_value(a, year, {k: request.form.get(k) for k in ("value", "average_q4", "units",
                                                                           "unit_price", "price_source",
                                                                           "sale_amount")})
            audit("foreign_asset_saved", f"{a.kind} {a.description}")
            db.session.commit()
            flash("Bien guardado. El cálculo del " + ext.model_for(a.kind) + " ya lo tiene en cuenta.", "success")
            return redirect(url_for("fiscal.foreign_assets", ejercicio=year))
        except ext.AssetError as exc:
            db.session.rollback()
            flash(str(exc), "danger")
    value = asset.value_for(year) if asset else None
    return render_template("fiscal/foreign_asset_form.html", asset=asset, year=year, value=value, ext=ext,
                           form=request.form if request.method == "POST" else None,
                           kind=request.values.get("tipo") or (asset.kind if asset else "C"),
                           years=list(range(date.today().year, date.today().year - 6, -1)))


@bp.route("/bienes-extranjero/<int:asset_id>/eliminar", methods=["POST"])
@login_required
def foreign_asset_delete(asset_id):
    from ..models import ForeignAsset

    a = ForeignAsset.query.filter_by(id=asset_id, user_id=current_holder.id).first_or_404()
    audit("foreign_asset_deleted", f"{a.kind} {a.description}")
    db.session.delete(a)
    db.session.commit()
    flash("Bien eliminado. Si lo vendiste o cancelaste, es mejor indicar la fecha de baja: hay que declararlo ese año.",
          "info")
    return redirect(url_for("fiscal.foreign_assets", ejercicio=request.form.get("ejercicio")))
