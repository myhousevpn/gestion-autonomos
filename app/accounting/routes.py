"""Pantallas de contabilidad (PGC de pymes): inicio, asientos, plan de cuentas, libros, cuentas anuales y cierre."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from flask import Blueprint, Response, abort, flash, redirect, render_template, request, url_for
from flask_login import login_required

from ..extensions import db
from ..models import JournalEntry, TaxProfile
from ..security import audit
from ..tenancy import current_holder
from ..utils import parse_date, safe_next
from . import engine, exports, pgc, reports

bp = Blueprint("accounting", __name__, url_prefix="/contabilidad")


def _year() -> int:
    try:
        return int(request.values.get("ejercicio") or date.today().year)
    except ValueError:
        return date.today().year


def _profile():
    return TaxProfile.query.filter_by(user_id=current_holder.id).first()


def _company_name() -> str:
    p = _profile()
    return (p.nombre_fiscal if p and p.nombre_fiscal else current_holder.name) + (f" · NIF {p.nif}" if p and p.nif else "")


def _sync(year: int) -> engine.SyncReport:
    rep = engine.sync(current_holder.id, year)
    db.session.commit()
    return rep


def _own_entry(entry_id: int) -> JournalEntry:
    e = db.session.get(JournalEntry, entry_id)
    if not e or e.user_id != current_holder.id:
        abort(404)
    return e


def steps(user_id: int, year: int) -> list[dict]:
    """Los pasos del año, explicados para cualquiera, con su estado."""
    from ..utils import quarter_range

    today = date.today()
    profile = TaxProfile.query.filter_by(user_id=user_id).first()
    company = bool(profile and profile.situacion == "empresa")
    vat_done = [q for q in range(1, 5) if JournalEntry.query.filter_by(user_id=user_id,
                                                                         source=f"iva:{year}:{q}").first()]
    vat_due = [q for q in range(1, 5) if quarter_range(year, q)[1] < today]
    out = [
        {"n": 1, "titulo": "Tus facturas ya están apuntadas", "hecho": True,
         "texto": "Cada factura que emites o registras, y cada cobro o pago que marcas, se convierte sola en un "
                  "asiento. No tienes que hacer nada.", "enlace": url_for("accounting.entries", ejercicio=year,
                                                                         tipo="factura"), "boton": "Ver asientos"},
        {"n": 2, "titulo": "Apunta lo que no tiene factura", "hecho": None,
         "texto": "Nóminas, préstamos, comisiones del banco, el dinero que ponen los socios… Elige una plantilla y "
                  "rellena los importes: la app hace el asiento.", "enlace": url_for("accounting.new_entry",
                                                                                     ejercicio=year),
         "boton": "Usar una plantilla"},
        {"n": 3, "titulo": "Liquida el IVA de cada trimestre", "hecho": bool(vat_due) and set(vat_due) <= set(vat_done),
         "texto": "Pasa el IVA del trimestre a «a pagar» (4750) o «a compensar» (4700). Hazlo cuando presentes el "
                  "303.", "enlace": url_for("accounting.closing", ejercicio=year) + "#iva", "boton": "Liquidar IVA",
         "detalle": f"Hechos: {', '.join(f'{q}T' for q in vat_done) or 'ninguno'}"},
        {"n": 4, "titulo": "Amortiza tus bienes (fin de año)", "hecho": JournalEntry.query.filter_by(
            user_id=user_id, source=f"amort:{year}").first() is not None,
         "texto": "Los ordenadores, muebles o coches se «gastan» poco a poco. La app calcula cuánto toca este año.",
         "enlace": url_for("accounting.closing", ejercicio=year) + "#amortizacion", "boton": "Calcular"},
    ]
    if company:
        out.append({"n": 5, "titulo": "Calcula el Impuesto sobre Sociedades (fin de año)",
                    "hecho": JournalEntry.query.filter_by(user_id=user_id, source=f"is:{year}").first() is not None,
                    "texto": "Apunta el impuesto del año con lo que sale del modelo 200 (gasto 6300 y deuda 4752).",
                    "enlace": url_for("accounting.closing", ejercicio=year) + "#impuesto", "boton": "Calcular"})
    out.append({"n": len(out) + 1, "titulo": "Cierra el ejercicio", "hecho": engine.is_closed(user_id, year),
                "texto": "Cuando todo esté apuntado: la app hace la regularización, el cierre y la apertura del año "
                         "siguiente.", "enlace": url_for("accounting.closing", ejercicio=year) + "#cierre",
                "boton": "Ir al cierre"})
    return out


@bp.route("/")
@login_required
def index():
    year = _year()
    rep = _sync(year)
    st = reports.income_statement(current_holder.id, year, compare=False)
    bs = reports.balance_sheet(current_holder.id, year)
    cash = sum((r["importe"] for r in bs["activo"] if r["clave"] == "EFE"), Decimal(0))
    checks = reports.reconciliation(current_holder.id, year)
    return render_template("accounting/index.html", year=year, years=engine.years_with_data(current_holder.id), st=st,
                           bs=bs, cash=cash, checks=checks, steps=steps(current_holder.id, year), sync=rep,
                           closed=engine.is_closed(current_holder.id, year), groups=pgc.GROUPS, group_help=pgc.GROUP_HELP)


# ---------------------------------------------------------------------------
# Asientos
# ---------------------------------------------------------------------------
@bp.route("/asientos")
@login_required
def entries():
    year = _year()
    _sync(year)
    acc = pgc.normalize(request.args.get("cuenta"))
    rows = reports.journal(current_holder.id, year, parse_date(request.args.get("desde")),
                           parse_date(request.args.get("hasta")), acc, request.args.get("q", "").strip(),
                           request.args.get("tipo", ""))
    page = max(request.args.get("pagina", 1, type=int) or 1, 1)
    per = 50
    return render_template("accounting/entries.html", year=year, years=engine.years_with_data(current_holder.id),
                           rows=rows[(page - 1) * per: page * per], total=len(rows), page=page,
                           pages=max((len(rows) + per - 1) // per, 1), kinds=engine.KIND_LABELS,
                           closed=engine.is_closed(current_holder.id, year))


def _lines_from_form(form) -> list[dict]:
    accs, ds, cs = form.getlist("line_account"), form.getlist("line_debit"), form.getlist("line_credit")
    descs, nds = form.getlist("line_desc"), form.getlist("line_nd")
    out = []
    for i, a in enumerate(accs):
        out.append({"account": a, "debit": (ds[i] if i < len(ds) else "0").replace(",", ".") or "0",
                    "credit": (cs[i] if i < len(cs) else "0").replace(",", ".") or "0",
                    "description": descs[i] if i < len(descs) else "", "nondeductible": str(i) in nds})
    return out


def _accounts_for_picker() -> list[tuple[str, str]]:
    custom = engine.custom_accounts(current_holder.id)
    items = [(c, n) for c, n in pgc.ACCOUNTS.items() if len(c) >= 3]
    items += sorted(custom.items())
    return sorted(items)


@bp.route("/asientos/nuevo", methods=["GET", "POST"])
@login_required
def new_entry():
    year = _year()
    profile = _profile()
    tpls = engine.templates_for(profile)
    if request.method == "POST":
        when = parse_date(request.form.get("date"))
        try:
            if not when:
                raise engine.AccountingError("Pon la fecha.")
            if request.form.get("mode") == "plantilla":
                e = engine.post_template(current_holder.id, request.form.get("template", ""), when,
                                         request.form.to_dict(), request.form.get("concept") or None)
            else:
                e = engine.post(current_holder.id, when, request.form.get("concept", ""),
                                _lines_from_form(request.form), document_ref=request.form.get("document_ref"))
            audit("asiento_creado", engine.audit_json(e))
            db.session.commit()
            flash("Asiento guardado.", "success")
            return redirect(url_for("accounting.entries", ejercicio=e.year) + f"#a{e.id}")
        except engine.AccountingError as exc:
            db.session.rollback()
            flash(str(exc), "danger")
    return render_template("accounting/entry_form.html", year=year, entry=None, templates=tpls,
                           accounts=_accounts_for_picker(), form=request.form if request.method == "POST" else None,
                           active_template=request.values.get("plantilla", ""), today_iso=date.today().isoformat(),
                           today_year=date.today().year)


@bp.route("/asientos/<int:entry_id>/editar", methods=["GET", "POST"])
@login_required
def edit_entry(entry_id):
    e = _own_entry(entry_id)
    if e.kind in engine.AUTO_KINDS:
        flash("Este asiento lo hace la app desde su origen: cambia la factura, el cobro o el modelo y se actualiza "
              "solo.", "info")
        return redirect(url_for("accounting.entries", ejercicio=e.year))
    if request.method == "POST":
        when = parse_date(request.form.get("date"))
        try:
            if not when:
                raise engine.AccountingError("Pon la fecha.")
            engine.post(current_holder.id, when, request.form.get("concept", ""), _lines_from_form(request.form),
                        kind="manual", document_ref=request.form.get("document_ref"), entry=e)
            audit("asiento_modificado", engine.audit_json(e))
            db.session.commit()
            flash("Asiento actualizado.", "success")
            return redirect(url_for("accounting.entries", ejercicio=e.year) + f"#a{e.id}")
        except engine.AccountingError as exc:
            db.session.rollback()
            flash(str(exc), "danger")
            e = _own_entry(entry_id)
    return render_template("accounting/entry_form.html", year=e.year, entry=e, templates=[],
                           accounts=_accounts_for_picker(), form=request.form if request.method == "POST" else None,
                           active_template="", today_iso=date.today().isoformat(), today_year=date.today().year)


@bp.route("/asientos/<int:entry_id>/eliminar", methods=["POST"])
@login_required
def delete_entry(entry_id):
    e = _own_entry(entry_id)
    year = e.year
    try:
        info = engine.audit_json(e)
        engine.delete_entry(e)
        audit("asiento_eliminado", info)
        db.session.commit()
        flash("Asiento eliminado.", "success")
    except engine.AccountingError as exc:
        db.session.rollback()
        flash(str(exc), "danger")
    return redirect(url_for("accounting.entries", ejercicio=year))


@bp.route("/sincronizar", methods=["POST"])
@login_required
def sync_now():
    year = _year()
    rep = _sync(year)
    flash(f"Asientos automáticos al día: {rep.created} nuevos, {rep.updated} actualizados y {rep.deleted} borrados."
          + (f" {len(rep.skipped_closed)} no se tocaron porque el ejercicio está cerrado." if rep.skipped_closed
             else ""), "success")
    return redirect(safe_next(request.form.get("next")) or url_for("accounting.index", ejercicio=year))


# ---------------------------------------------------------------------------
# Plan de cuentas
# ---------------------------------------------------------------------------
@bp.route("/plan", methods=["GET", "POST"])
@login_required
def chart():
    if request.method == "POST":
        try:
            if request.form.get("action") == "delete":
                engine.delete_account(current_holder.id, request.form.get("code"))
                flash("Subcuenta borrada.", "success")
            else:
                engine.save_account(current_holder.id, request.form.get("code"), request.form.get("name"))
                flash("Subcuenta guardada.", "success")
            db.session.commit()
        except engine.AccountingError as exc:
            db.session.rollback()
            flash(str(exc), "danger")
        return redirect(url_for("accounting.chart", q=request.args.get("q", "")))
    q = (request.args.get("q") or "").strip().lower()
    custom = engine.custom_accounts(current_holder.id)
    used = {a for (a,) in db.session.query(db.func.distinct(engine.JournalLine.account)).join(engine.JournalEntry)
            .filter(engine.JournalEntry.user_id == current_holder.id).all()}
    items = [{"code": c, "name": n, "own": False} for c, n in pgc.ACCOUNTS.items()]
    items += [{"code": c, "name": n, "own": True} for c, n in custom.items()]
    items.sort(key=lambda x: x["code"])
    if q:
        items = [i for i in items if q in i["code"] or q in i["name"].lower()]
    return render_template("accounting/chart.html", items=items, used=used, q=q, group_help=pgc.GROUP_HELP,
                           year=_year())


# ---------------------------------------------------------------------------
# Libros y cuentas anuales
# ---------------------------------------------------------------------------
@bp.route("/mayor")
@login_required
def ledger():
    year = _year()
    _sync(year)
    acc = pgc.normalize(request.args.get("cuenta")) or "572"
    try:
        data = reports.ledger(current_holder.id, year, acc)
    except engine.AccountingError as exc:
        flash(str(exc), "danger")
        return redirect(url_for("accounting.index", ejercicio=year))
    return render_template("accounting/ledger.html", year=year, years=engine.years_with_data(current_holder.id),
                           m=data, accounts=_accounts_for_picker())


@bp.route("/sumas-y-saldos")
@login_required
def trial():
    year = _year()
    _sync(year)
    level = request.args.get("nivel", 0, type=int) or 0
    data = reports.trial_balance(current_holder.id, year, before_closing=request.args.get("cierre") != "1",
                                 level=level if level in {0, 1, 2, 3} else 0)
    return render_template("accounting/trial.html", year=year, years=engine.years_with_data(current_holder.id),
                           tb=data, level=level)


@bp.route("/balance")
@login_required
def balance():
    year = _year()
    _sync(year)
    return render_template("accounting/balance.html", year=year, years=engine.years_with_data(current_holder.id),
                           bs=reports.balance_sheet(current_holder.id, year))


@bp.route("/perdidas-y-ganancias")
@login_required
def pyg():
    year = _year()
    _sync(year)
    return render_template("accounting/pyg.html", year=year, years=engine.years_with_data(current_holder.id),
                           st=reports.income_statement(current_holder.id, year))


@bp.route("/cuadre")
@login_required
def reconcile():
    year = _year()
    _sync(year)
    return render_template("accounting/reconcile.html", year=year, years=engine.years_with_data(current_holder.id),
                           checks=reports.reconciliation(current_holder.id, year))


@bp.route("/exportar/<book>.<fmt>")
@login_required
def export(book, fmt):
    if book not in exports.BOOKS or fmt not in exports.FORMATS:
        abort(404)
    year = _year()
    _sync(year)
    try:
        data, name, mime = exports.export(current_holder.id, book, year, fmt, _company_name(),
                                          pgc.normalize(request.args.get("cuenta")))
    except (ValueError, engine.AccountingError) as exc:
        flash(str(exc), "danger")
        return redirect(url_for("accounting.index", ejercicio=year))
    return Response(data, mimetype=mime, headers={"Content-Disposition": f'attachment; filename="{name}"'})


# ---------------------------------------------------------------------------
# IVA, amortizaciones, Impuesto sobre Sociedades y cierre
# ---------------------------------------------------------------------------
@bp.route("/cierre", methods=["GET", "POST"])
@login_required
def closing():
    year = _year()
    uid = current_holder.id
    if request.method == "POST":
        action = request.form.get("action")
        try:
            if action == "iva":
                q = int(request.form.get("trimestre", 0))
                e = engine.post_vat_settlement(uid, year, q)
                flash(f"IVA del {q}.º trimestre liquidado." if e else "No hay IVA que liquidar en ese trimestre.",
                      "success")
            elif action == "amortizacion":
                rates = {k[5:]: v for k, v in request.form.items() if k.startswith("rate_") and v.strip()}
                e = engine.post_depreciation(uid, year, rates)
                flash("Amortización contabilizada." if e else "No hay bienes que amortizar.", "success")
            elif action == "impuesto":
                e = engine.post_corporate_tax(uid, year)
                flash("Impuesto sobre Sociedades contabilizado." if e else "No hay impuesto que apuntar.", "success")
            elif action == "cerrar":
                res = engine.close_year(uid, year)
                audit("ejercicio_cerrado", str(year))
                flash(f"Ejercicio {year} cerrado. Resultado: {res['resultado']:.2f} €. Se ha creado la apertura de "
                      f"{year + 1}.", "success")
            elif action == "reabrir":
                engine.reopen_year(uid, year)
                audit("ejercicio_reabierto", str(year))
                flash(f"Ejercicio {year} reabierto: se han quitado la regularización, el cierre y la apertura.",
                      "warning")
            db.session.commit()
        except (engine.AccountingError, ValueError) as exc:
            db.session.rollback()
            flash(str(exc), "danger")
        return redirect(url_for("accounting.closing", ejercicio=year) + "#" + (action or ""))
    _sync(year)
    profile = _profile()
    vat = [dict(q=q, **engine.vat_settlement_preview(uid, year, q),
                done=JournalEntry.query.filter_by(user_id=uid, source=f"iva:{year}:{q}").first() is not None)
           for q in range(1, 5)]
    return render_template("accounting/closing.html", year=year, years=engine.years_with_data(uid), vat=vat,
                           dep=engine.depreciation_preview(uid, year),
                           is_prev=engine.corporate_tax_preview(uid, year) if profile and profile.situacion ==
                           "empresa" else None, closed=engine.is_closed(uid, year),
                           rates=engine.DEPRECIATION_RATES)
