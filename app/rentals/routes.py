"""Inmuebles en alquiler: contratos, ingresos, gastos y ficha para la Renta."""
from __future__ import annotations

import csv
import io
import re
from datetime import date
from decimal import Decimal

from flask import Blueprint, Response, flash, redirect, render_template, request, url_for
from flask_login import login_required

from ..contacts.routes import validate_spanish_nif
from ..documents.storage import UploadError, save_upload
from ..extensions import db
from ..models import Lease, LeaseRent, Property, RentalCarryover, RentalExpense, RentalIncome, Tenant, money
from ..security import audit
from ..tenancy import current_holder
from ..utils import csv_row, parse_amount, parse_date, parse_decimal
from . import rules, service
from .calculator import compute, renta_sheet

bp = Blueprint("rentals", __name__, url_prefix="/inmuebles")

CATASTRAL_RE = re.compile(r"^[0-9A-Z]{20}$")


def _year() -> int:
    y = request.values.get("ejercicio", type=int)
    return y if y and 2000 <= y <= 2100 else date.today().year


def _own_property(pid: int) -> Property:
    return Property.query.filter_by(id=pid, user_id=current_holder.id).first_or_404()


def _own(model, oid: int):
    return model.query.filter_by(id=oid, user_id=current_holder.id).first_or_404()


def _money_field(form, name, errors, label, *, required=False, allow_negative=False):
    raw = form.get(name)
    val = parse_amount(raw)
    if val is None:
        if required or (raw or "").strip():
            errors.append(f"{label}: importe no válido.")
        return Decimal("0")
    if val < 0 and not allow_negative:
        errors.append(f"{label}: no puede ser negativo.")
    return money(val)


def _render_keep(template: str, **ctx) -> str:
    """Vuelve a mostrar un formulario con errores sin guardar nada: los datos tecleados se conservan en
    pantalla y los cambios del objeto se descartan después."""
    with db.session.no_autoflush:
        html = render_template(template, **ctx)
    db.session.rollback()
    return html


def _check_nif(nif: str | None, label: str, errors: list) -> str | None:
    nif = (nif or "").strip().upper().replace(" ", "").replace("-", "") or None
    if nif and re.fullmatch(r"[0-9A-Z]{9}", nif) and not validate_spanish_nif(nif):
        errors.append(f"{label}: el NIF no es válido (revisa la letra de control).")
    return nif


# ---------------------------------------------------------------------------
# Inmuebles
# ---------------------------------------------------------------------------
@bp.route("/")
@login_required
def index():
    year = _year()
    props = Property.query.filter_by(user_id=current_holder.id).order_by(Property.alias).all()
    results = [(p, compute(p, year)) for p in props]
    totals = {
        "income": sum((r.income for _, r in results), Decimal(0)),
        "net": sum((r.net for _, r in results), Decimal(0)),
        "reduction": sum((r.reduction for _, r in results), Decimal(0)),
        "reduced": sum((r.reduced_net for _, r in results), Decimal(0)),
        "imputed": sum((r.imputed_income for _, r in results), Decimal(0)),
        "withholding": sum((r.withholding for _, r in results), Decimal(0)),
    }
    return render_template("rentals/index.html", results=results, totals=totals, year=year, today=date.today(),
                           regimen=service.tax_regime(current_holder.id))


def _fill_property(p: Property, form) -> list[str]:
    errors: list[str] = []
    p.alias = (form.get("alias") or "").strip()[:120]
    if not p.alias:
        errors.append("Pon un nombre al inmueble (p. ej. «Piso calle Mayor»).")
    p.use = form.get("use") if form.get("use") in rules.USES else "vivienda"
    p.urban = form.get("urban", "1") == "1"
    ref = (form.get("catastral_ref") or "").strip().upper().replace(" ", "") or None
    if ref and not CATASTRAL_RE.match(ref):
        errors.append("La referencia catastral debe tener 20 caracteres (letras y números).")
    p.catastral_ref = ref
    for f in ("address", "postal_code", "city", "province", "notes"):
        setattr(p, f, (form.get(f) or "").strip() or None)
    if p.postal_code and not re.fullmatch(r"\d{5}", p.postal_code):
        errors.append("El código postal debe tener 5 cifras.")
    pct = parse_decimal(form.get("ownership_pct"), Decimal("100"))
    if pct is None or pct <= 0 or pct > 100:
        errors.append("El porcentaje de titularidad debe estar entre 0,01 y 100.")
        pct = Decimal("100")
    p.ownership_pct = pct.quantize(Decimal("0.01"))
    p.acquisition_kind = form.get("acquisition_kind") if form.get("acquisition_kind") in {"onerosa", "lucrativa"} \
        else "onerosa"
    p.acquisition_date = parse_date(form.get("acquisition_date"))
    p.sale_date = parse_date(form.get("sale_date"))
    if p.sale_date and p.acquisition_date and p.sale_date <= p.acquisition_date:
        errors.append("La fecha de venta debe ser posterior a la de adquisición.")
    p.acquisition_price = _money_field(form, "acquisition_price", errors, "Precio o valor de adquisición")
    p.acquisition_costs = _money_field(form, "acquisition_costs", errors, "Gastos y tributos de la adquisición")
    p.cadastral_value = _money_field(form, "cadastral_value", errors, "Valor catastral")
    p.cadastral_building_value = _money_field(form, "cadastral_building_value", errors,
                                              "Valor catastral de la construcción")
    if p.cadastral_building_value > p.cadastral_value:
        errors.append("El valor catastral de la construcción no puede superar el total.")
    p.cadastral_revised = form.get("cadastral_revised") == "on"
    dep = parse_decimal(form.get("depreciation_pct"), Decimal("3"))
    if dep is None or dep < 0 or dep > 3:
        errors.append("El porcentaje de amortización del inmueble va de 0 a 3 %.")
        dep = Decimal("3")
    p.depreciation_pct = dep.quantize(Decimal("0.01"))
    p.prior_depreciation = _money_field(form, "prior_depreciation", errors, "Amortización de años anteriores")
    return errors


@bp.route("/nuevo", methods=["GET", "POST"])
@bp.route("/<int:pid>/editar", methods=["GET", "POST"])
@login_required
def property_form(pid=None):
    regimen = service.tax_regime(current_holder.id)
    # Una sociedad amortiza con la tabla del Impuesto sobre Sociedades (edificios de viviendas y oficinas, 2 %)
    p = _own_property(pid) if pid else Property(user_id=current_holder.id, ownership_pct=Decimal("100"),
                                                  depreciation_pct=Decimal("2" if regimen == "empresa" else "3"),
                                                  cadastral_revised=True, urban=True, use="vivienda")
    if request.method == "POST":
        errors = _fill_property(p, request.form)
        if errors:
            for e in errors:
                flash(e, "danger")
            return _render_keep("rentals/property_form.html", p=p, uses=rules.USES, regimen=regimen)
        else:
            db.session.add(p)
            audit("property_save", p.alias)
            db.session.commit()
            flash("Inmueble guardado.", "success")
            return redirect(url_for("rentals.detail", pid=p.id))
    return render_template("rentals/property_form.html", p=p, uses=rules.USES, regimen=regimen)


@bp.route("/<int:pid>/eliminar", methods=["POST"])
@login_required
def property_delete(pid):
    p = _own_property(pid)
    audit("property_delete", p.alias)
    db.session.delete(p)
    db.session.commit()
    flash("Inmueble eliminado con sus contratos, ingresos y gastos (los documentos se conservan).", "success")
    return redirect(url_for("rentals.index"))


@bp.route("/<int:pid>")
@login_required
def detail(pid):
    p = _own_property(pid)
    year = _year()
    r = compute(p, year)
    incomes = sorted((i for i in p.incomes if i.date.year == year), key=lambda i: i.date)
    expenses = sorted((e for e in p.expenses if e.date.year == year), key=lambda e: e.date)
    tab = request.args.get("tab", "resumen")
    return render_template("rentals/detail.html", p=p, r=r, year=year, sheet=renta_sheet(r), incomes=incomes,
                           expenses=expenses, tab=tab, categories=rules.CATEGORIES, concepts=rules.INCOME_CONCEPTS,
                           allocations=rules.ALLOCATIONS, lease_kinds=rules.LEASE_KINDS, today=date.today(),
                           requirements=rules.REDUCTION_REQUIREMENTS, reasons=service.RENT_REASONS,
                           history=service.property_history(p), regimen=service.tax_regime(p.user_id))


@bp.route("/<int:pid>/ficha.csv")
@login_required
def sheet_csv(pid):
    p = _own_property(pid)
    year = _year()
    rows = renta_sheet(compute(p, year))
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["Apartado", "Dato", "Valor", "Detalle"])
    for row in rows:
        v = row["value"]
        w.writerow([row["section"], row["label"], str(v).replace(".", ",") if isinstance(v, Decimal) else v,
                    row["hint"]])
    name = re.sub(r"[^A-Za-z0-9_-]+", "_", p.alias)[:40] or "inmueble"
    audit("property_sheet", f"{p.alias} {year}")
    return Response("﻿" + buf.getvalue(), mimetype="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f"attachment; filename=renta_{year}_{name}.csv"})


@bp.route("/guia-gastos")
@login_required
def guide():
    return render_template("rentals/guide.html", categories=rules.CATEGORIES, rules_general=rules.GENERAL_RULES,
                           requirements=rules.REDUCTION_REQUIREMENTS)


# ---------------------------------------------------------------------------
# Contratos
# ---------------------------------------------------------------------------
def _fill_lease(lz: Lease, form) -> list[str]:
    errors: list[str] = []
    chosen = None
    if form.get("tenant_id"):
        chosen = service.own_tenant(lz.user_id, form.get("tenant_id"))
        if chosen is None:
            errors.append("Ese inquilino no existe.")
    lz.tenant_name = chosen.name if chosen else (form.get("tenant_name") or "").strip()[:200]
    if not lz.tenant_name:
        errors.append("Indica el nombre del inquilino.")
    # Con un inquilino ya registrado mandan los datos de su ficha
    lz.tenant_nif = _check_nif((chosen.nif if chosen else None) or form.get("tenant_nif"), "NIF del inquilino", errors)
    lz.kind = form.get("kind") if form.get("kind") in rules.LEASE_KINDS else "vivienda"
    lz.contract_date = parse_date(form.get("contract_date"))
    lz.start_date = parse_date(form.get("start_date")) or lz.contract_date
    lz.end_date = parse_date(form.get("end_date"))
    if not lz.contract_date:
        errors.append("La fecha de firma del contrato es obligatoria (determina la reducción aplicable).")
    if lz.start_date and lz.end_date and lz.end_date < lz.start_date:
        errors.append("La fecha de fin no puede ser anterior a la de inicio.")
    if lz.id and lz.start_date and any(
            r.effective_date <= lz.start_date or (lz.end_date and r.effective_date > lz.end_date) for r in lz.rents):
        errors.append("Hay actualizaciones de renta fuera de esas fechas: elimínalas antes de cambiar la duración del "
                      "contrato.")
    lz.monthly_rent = _money_field(form, "monthly_rent", errors, "Renta mensual inicial")
    for f, label in (("deposit", "Fianza"), ("extra_guarantee", "Garantía adicional")):
        given = (str(form.get(f) or "")).strip()
        setattr(lz, f, _money_field(form, f, errors, label) if given else None)
    lz.deposit_returned_on = parse_date(form.get("deposit_returned_on"))
    if lz.deposit_returned_on and lz.start_date and lz.deposit_returned_on < lz.start_date:
        errors.append("La fianza no se puede devolver antes de que empiece el contrato.")
    for f, label, allowed in (("vat_rate", "IVA", {0, 21}), ("withholding_rate", "Retención", {0, 19})):
        v = parse_decimal(form.get(f), Decimal(0))
        if v is None or v not in allowed:
            errors.append(f"{label}: valor no permitido.")
            v = Decimal(0)
        setattr(lz, f, v)
    for f in ("related_party", "tense_zone", "young_tenant", "first_rental", "social_rental", "rehabilitated",
              "large_holder", "renewal_same_tenant"):
        setattr(lz, f, form.get(f) == "on")
    lz.price_limit = form.get("price_limit") if form.get("price_limit") in rules.PRICE_LIMIT else "sin_limite"
    prev = parse_amount(form.get("previous_rent"))
    lz.previous_rent = money(prev) if prev and prev > 0 else None
    lz.tacit_extension_from = parse_date(form.get("tacit_extension_from"))
    ov = (form.get("reduction_override") or "").strip()
    if ov:
        v = parse_decimal(ov, None)
        if v is None or v < 0 or v > 100:
            errors.append("La reducción manual debe estar entre 0 y 100.")
        else:
            lz.reduction_override = v
    else:
        lz.reduction_override = None
    lz.notes = (form.get("notes") or "").strip() or None
    if lz.first_rental and lz.previous_rent:
        errors.append("Un primer alquiler no tiene renta del contrato anterior: marca solo una de las dos opciones.")
    if not errors:
        service.assign_tenant(lz, chosen)
    return errors


@bp.route("/<int:pid>/contratos/nuevo", methods=["GET", "POST"])
@bp.route("/contratos/<int:lid>/editar", methods=["GET", "POST"])
@login_required
def lease_form(pid=None, lid=None):
    if lid:
        lz = _own(Lease, lid)
        p = lz.property
    else:
        p = _own_property(pid)
        lz = Lease(user_id=current_holder.id, property_id=p.id, kind="vivienda" if p.use == "vivienda" else "local",
                   price_limit="sin_limite")
        if request.args.get("inquilino"):
            t = service.own_tenant(current_holder.id, request.args.get("inquilino"))
            if t:
                lz.tenant_id, lz.tenant_name, lz.tenant_nif = t.id, t.name, t.nif
        before = max((x for x in p.leases if x.id), key=lambda x: x.start_date, default=None)
        if before and p.use == "vivienda" and before.kind == "vivienda" and before.current_rent > 0:
            lz.previous_rent = before.current_rent  # última renta del contrato anterior: decide la reducción
    tenants = service.tenants_of(current_holder.id)
    if request.method == "POST":
        errors = _fill_lease(lz, request.form)
        if errors:
            for e in errors:
                flash(e, "danger")
            return _render_keep("rentals/lease_form.html", p=p, lz=lz, kinds=rules.LEASE_KINDS,
                                price_limits=rules.PRICE_LIMIT, tenants=tenants, preview=None, change=None,
                                requirements=rules.REDUCTION_REQUIREMENTS)
        else:
            db.session.add(lz)
            audit("lease_save", f"{p.alias}: {lz.tenant_name}")
            db.session.commit()
            flash("Contrato guardado.", "success")
            return redirect(url_for("rentals.detail", pid=p.id, tab="contratos",
                                    ejercicio=request.form.get("ejercicio", type=int) or lz.start_date.year))
    preview = rules.contract_reduction(lz, p) if lz.contract_date else None
    return render_template("rentals/lease_form.html", p=p, lz=lz, kinds=rules.LEASE_KINDS,
                           price_limits=rules.PRICE_LIMIT, tenants=tenants, preview=preview, change=rules.rent_change(lz)
                           if lz.contract_date else None, requirements=rules.REDUCTION_REQUIREMENTS)


@bp.route("/contratos/<int:lid>/eliminar", methods=["POST"])
@login_required
def lease_delete(lid):
    lz = _own(Lease, lid)
    pid = lz.property_id
    db.session.delete(lz)
    db.session.commit()
    flash("Contrato eliminado. Sus ingresos se conservan sin contrato asignado.", "success")
    return redirect(url_for("rentals.detail", pid=pid, tab="contratos"))


def generate_monthly_incomes(lz: Lease, year: int) -> int:
    """Crea una renta por cada mes del año con contrato vigente, con la renta que hubiera cada día (prorrateada en
    los meses incompletos o en los que cambia el precio)."""
    created = 0
    existing = {(i.date.year, i.date.month) for i in lz.property.incomes
                if i.lease_id == lz.id and i.concept == "renta"}
    for month in range(1, 13):
        if (year, month) in existing:
            continue
        amount, start, days = service.month_rent(lz, year, month)
        if amount <= 0:
            continue
        partial = days < service.days_in_month(year, month)
        db.session.add(RentalIncome(
            user_id=lz.user_id, property_id=lz.property_id, lease_id=lz.id, date=start, concept="renta",
            amount=amount, withholding=money(amount * Decimal(lz.withholding_rate) / 100), collected=True,
            description=f"Renta {month:02d}/{year}" + (f" ({days} días)" if partial else "")))
        created += 1
    return created


@bp.route("/contratos/<int:lid>/generar-rentas", methods=["POST"])
@login_required
def lease_generate(lid):
    lz = _own(Lease, lid)
    year = _year()
    if lz.current_rent <= 0:
        flash("Indica la renta mensual del contrato para generar las mensualidades.", "warning")
    else:
        n = generate_monthly_incomes(lz, year)
        db.session.commit()
        flash(f"{n} mensualidad(es) de {year} creada(s). Revisa las que no hayas cobrado." if n else
              f"No hay mensualidades nuevas que crear en {year}.", "success" if n else "info")
    return redirect(url_for("rentals.detail", pid=lz.property_id, tab="ingresos", ejercicio=year))


# ---------------------------------------------------------------------------
# Ingresos y gastos
# ---------------------------------------------------------------------------
def _attach(form_files, obj, errors):
    f = form_files.get("documento")
    if f and f.filename:
        try:
            doc = save_upload(current_holder.id, f, kind="justificante")
            obj.document_id = doc.id
        except UploadError as exc:
            errors.append(f"Documento: {exc}")


def _fill_income(i: RentalIncome, p: Property, form, files) -> list[str]:
    errors: list[str] = []
    i.date = parse_date(form.get("date"))
    if not i.date:
        errors.append("Fecha no válida.")
    i.concept = form.get("concept") if form.get("concept") in rules.INCOME_CONCEPTS else "renta"
    i.amount = _money_field(form, "amount", errors, "Importe", required=True)
    if i.amount <= 0:
        errors.append("El importe debe ser mayor que 0.")
    i.withholding = _money_field(form, "withholding", errors, "Retención")
    if i.withholding > i.amount:
        errors.append("La retención no puede superar el importe.")
    lid = form.get("lease_id", type=int)
    i.lease_id = lid if lid and any(lz.id == lid for lz in p.leases) else None
    i.collected = form.get("collected") == "on"
    i.description = (form.get("description") or "").strip()[:255] or None
    if not errors:
        _attach(files, i, errors)
    return errors


def _fill_expense(e: RentalExpense, form, files) -> list[str]:
    errors: list[str] = []
    e.date = parse_date(form.get("date"))
    if not e.date:
        errors.append("Fecha no válida.")
    if form.get("category") not in rules.CATEGORIES:
        errors.append("Elige una categoría de gasto.")
    else:
        e.category = form.get("category")
    e.amount = _money_field(form, "amount", errors, "Importe", required=True)
    if e.amount <= 0:
        errors.append("El importe debe ser mayor que 0.")
    alloc = form.get("allocation")
    e.allocation = alloc if alloc in rules.ALLOCATIONS else (
        rules.CATEGORIES[e.category].allocation if e.category in rules.CATEGORIES else "anual")
    e.description = (form.get("description") or "").strip()[:255] or None
    e.provider_name = (form.get("provider_name") or "").strip()[:200] or None
    e.provider_nif = _check_nif(form.get("provider_nif"), "NIF del proveedor", errors)
    if not errors:
        _attach(files, e, errors)
    return errors


@bp.route("/<int:pid>/ingresos/nuevo", methods=["GET", "POST"])
@bp.route("/ingresos/<int:iid>/editar", methods=["GET", "POST"])
@login_required
def income_form(pid=None, iid=None):
    if iid:
        i = _own(RentalIncome, iid)
        p = i.property
    else:
        p = _own_property(pid)
        active = [lz for lz in p.leases if not lz.end_date or lz.end_date >= date.today()]
        i = RentalIncome(user_id=current_holder.id, property_id=p.id, date=date.today(), concept="renta",
                         collected=True, lease_id=active[-1].id if active else None)
    if request.method == "POST":
        errors = _fill_income(i, p, request.form, request.files)
        if errors:
            for e in errors:
                flash(e, "danger")
            return _render_keep("rentals/income_form.html", p=p, i=i, concepts=rules.INCOME_CONCEPTS)
        else:
            db.session.add(i)
            db.session.commit()
            flash("Ingreso guardado.", "success")
            return redirect(url_for("rentals.detail", pid=p.id, tab="ingresos", ejercicio=i.date.year))
    return render_template("rentals/income_form.html", p=p, i=i, concepts=rules.INCOME_CONCEPTS)


@bp.route("/ingresos/<int:iid>/eliminar", methods=["POST"])
@login_required
def income_delete(iid):
    i = _own(RentalIncome, iid)
    pid, y = i.property_id, i.date.year
    db.session.delete(i)
    db.session.commit()
    flash("Ingreso eliminado.", "success")
    return redirect(url_for("rentals.detail", pid=pid, tab="ingresos", ejercicio=y))


@bp.route("/<int:pid>/gastos/nuevo", methods=["GET", "POST"])
@bp.route("/gastos/<int:eid>/editar", methods=["GET", "POST"])
@login_required
def expense_form(pid=None, eid=None):
    if eid:
        e = _own(RentalExpense, eid)
        p = e.property
    else:
        p = _own_property(pid)
        cat = request.args.get("categoria")
        e = RentalExpense(user_id=current_holder.id, property_id=p.id, date=date.today(),
                          category=cat if cat in rules.CATEGORIES else None,
                          allocation=rules.CATEGORIES[cat].allocation if cat in rules.CATEGORIES else "anual")
    if request.method == "POST":
        errors = _fill_expense(e, request.form, request.files)
        if errors:
            for msg in errors:
                flash(msg, "danger")
            return _render_keep("rentals/expense_form.html", p=p, e=e, categories=rules.CATEGORIES,
                                allocations=rules.ALLOCATIONS)
        else:
            db.session.add(e)
            db.session.commit()
            flash("Gasto guardado.", "success")
            return redirect(url_for("rentals.detail", pid=p.id, tab="gastos", ejercicio=e.date.year))
    return render_template("rentals/expense_form.html", p=p, e=e, categories=rules.CATEGORIES,
                           allocations=rules.ALLOCATIONS)


@bp.route("/gastos/<int:eid>/eliminar", methods=["POST"])
@login_required
def expense_delete(eid):
    e = _own(RentalExpense, eid)
    pid, y = e.property_id, e.date.year
    db.session.delete(e)
    db.session.commit()
    flash("Gasto eliminado.", "success")
    return redirect(url_for("rentals.detail", pid=pid, tab="gastos", ejercicio=y))


def save_carryover(p: Property, origin: int | None, amount) -> str | None:
    """Gastos de reparación/conservación e intereses pendientes de años anteriores (art. 23.1.a LIRPF)."""
    if not origin or origin < 2000 or origin > date.today().year or amount is None or amount < 0:
        return "Indica un año válido y un importe pendiente mayor o igual que 0."
    c = RentalCarryover.query.filter_by(property_id=p.id, origin_year=origin).first()
    if amount == 0 and c:
        db.session.delete(c)
    elif amount > 0:
        if not c:
            c = RentalCarryover(user_id=p.user_id, property_id=p.id, origin_year=origin)
            db.session.add(c)
        c.amount = money(amount)
    return None


@bp.route("/<int:pid>/pendientes", methods=["POST"])
@login_required
def carryover_save(pid):
    p = _own_property(pid)
    error = save_carryover(p, request.form.get("origin_year", type=int),
                           parse_amount(request.form.get("amount")))
    if error:
        flash(error, "danger")
    else:
        db.session.commit()
        flash("Pendiente de años anteriores guardado.", "success")
    return redirect(url_for("rentals.detail", pid=p.id, tab="pendientes", ejercicio=_year()))


# ---------------------------------------------------------------------------
# Histórico de rentas
# ---------------------------------------------------------------------------
@bp.route("/contratos/<int:lid>/rentas", methods=["POST"])
@login_required
def rent_update(lid):
    lz = _own(Lease, lid)
    f = request.form
    try:
        row, done, pending = service.update_rent(
            lz, f.get("effective_date"), amount=f.get("monthly_rent"), pct=f.get("pct"),
            reason=f.get("reason") or "acuerdo", notes=f.get("notes"), recalc=f.get("recalc") == "on")
    except service.RentalError as exc:
        db.session.rollback()
        flash(str(exc), "danger")
    else:
        audit("lease_rent", f"{lz.property.alias}: {lz.tenant_name}, {row.monthly_rent} € desde "
                            f"{row.effective_date:%d/%m/%Y}")
        db.session.commit()
        flash("Renta actualizada." + (f" Se han recalculado {done} mensualidad(es)." if done else "") +
              (f" {pending} mensualidad(es) ya creadas siguen con la renta anterior: revísalas en Ingresos."
               if pending else ""), "success")
    return redirect(url_for("rentals.detail", pid=lz.property_id, tab="historial"))


@bp.route("/rentas/<int:rid>/eliminar", methods=["POST"])
@login_required
def rent_delete(rid):
    row = _own(LeaseRent, rid)
    pid = row.lease.property_id
    audit("lease_rent_delete", f"{row.lease.property.alias}: {row.lease.tenant_name}, {row.monthly_rent} € desde "
                               f"{row.effective_date:%d/%m/%Y}")
    _, pending = service.delete_rent(row)
    db.session.commit()
    flash("Actualización eliminada." + (f" Revisa {pending} mensualidad(es) ya creadas con esa renta." if pending
                                        else ""), "success")
    return redirect(url_for("rentals.detail", pid=pid, tab="historial"))


@bp.route("/<int:pid>/historial.csv")
@login_required
def history_csv(pid):
    p = _own_property(pid)
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["Inquilino", "NIF", "Tipo", "Inicio del contrato", "Fin del contrato", "Renta desde", "Renta hasta",
                "Renta mensual", "Variación %", "Motivo", "Notas"])
    for e in service.property_history(p)["entries"]:
        lz = e["lease"]
        for s in e["history"]:
            w.writerow(csv_row([lz.tenant_name, lz.tenant_nif or "", lz.kind, f"{lz.start_date:%d/%m/%Y}",
                                f"{lz.end_date:%d/%m/%Y}" if lz.end_date else "", f"{s['from']:%d/%m/%Y}",
                                f"{s['to']:%d/%m/%Y}" if s["to"] else "", str(s["rent"]).replace(".", ","),
                                str(s["change"]).replace(".", ",") if s["change"] is not None else "", s["reason"],
                                s["notes"] or ""]))
    name = re.sub(r"[^A-Za-z0-9_-]+", "_", p.alias)[:40] or "inmueble"
    return Response("\ufeff" + buf.getvalue(), mimetype="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f"attachment; filename=historial_{name}.csv"})


# ---------------------------------------------------------------------------
# Inquilinos
# ---------------------------------------------------------------------------
@bp.route("/inquilinos")
@login_required
def tenants():
    q = (request.args.get("q") or "").strip().casefold()
    rows = [(t, service.tenant_history(t)) for t in service.tenants_of(current_holder.id)
            if not q or q in t.name.casefold() or q in (t.nif or "").casefold()]
    return render_template("rentals/tenants.html", rows=rows, q=request.args.get("q") or "")


@bp.route("/inquilinos/<int:tid>")
@login_required
def tenant_detail(tid):
    t = _own(Tenant, tid)
    return render_template("rentals/tenant_detail.html", t=t, entries=service.tenant_history(t),
                           lease_kinds=rules.LEASE_KINDS)


@bp.route("/inquilinos/nuevo", methods=["GET", "POST"])
@bp.route("/inquilinos/<int:tid>/editar", methods=["GET", "POST"])
@login_required
def tenant_form(tid=None):
    t = _own(Tenant, tid) if tid else Tenant(user_id=current_holder.id)
    if request.method == "POST":
        errors = service.fill_tenant(t, request.form)
        if errors:
            for e in errors:
                flash(e, "danger")
            return _render_keep("rentals/tenant_form.html", t=t)
        db.session.add(t)
        audit("tenant_save", t.name)
        db.session.commit()
        flash("Inquilino guardado.", "success")
        return redirect(url_for("rentals.tenant_detail", tid=t.id))
    return render_template("rentals/tenant_form.html", t=t)


@bp.route("/inquilinos/<int:tid>/eliminar", methods=["POST"])
@login_required
def tenant_delete(tid):
    t = _own(Tenant, tid)
    name = t.name
    try:
        service.delete_tenant(t)
    except service.RentalError as exc:
        flash(str(exc), "warning")
        return redirect(url_for("rentals.tenant_detail", tid=tid))
    audit("tenant_delete", name)
    db.session.commit()
    flash("Inquilino eliminado.", "success")
    return redirect(url_for("rentals.tenants"))
