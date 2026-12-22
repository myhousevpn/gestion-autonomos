"""Cálculo del rendimiento del capital inmobiliario de cada inmueble y ejercicio.

Todos los importes de entrada (ingresos, gastos, valores) son del inmueble
completo; el resultado es la parte del usuario (× % de titularidad), que es lo
que declara en su Renta. Los pendientes de años anteriores introducidos a mano
se consideran ya en su parte.
"""
from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from ..models import Property, money
from ..utils import fmt_eur, fmt_num
from . import rules

ZERO = Decimal("0")
HUNDRED = Decimal("100")


def _d(v) -> Decimal:
    return Decimal(str(v or 0))


def days_in_year(year: int) -> int:
    return 366 if calendar.isleap(year) else 365


def owned_days(prop: Property, year: int) -> set[int]:
    start = max(date(year, 1, 1), prop.acquisition_date or date(year, 1, 1))
    end = date(year, 12, 31)
    if prop.sale_date:
        end = min(end, prop.sale_date - timedelta(days=1))
    if end < start:
        return set()
    return set(range(start.toordinal(), end.toordinal() + 1))


def lease_days(lease, year: int, owned: set[int]) -> set[int]:
    start = max(lease.start_date, date(year, 1, 1))
    end = min(lease.end_date or date(year, 12, 31), date(year, 12, 31))
    if end < start:
        return set()
    return set(range(start.toordinal(), end.toordinal() + 1)) & owned


def rented_days(prop: Property, year: int, since: date | None = None) -> set[int]:
    owned = owned_days(prop, year)
    out: set[int] = set()
    for lease in prop.leases:
        out |= lease_days(lease, year, owned)
    if since:
        out = {d for d in out if d >= since.toordinal()}
    return out


def imputation_rate(prop: Property) -> Decimal:
    return Decimal("1.1") if prop.cadastral_revised or not _d(prop.cadastral_value) else Decimal("2")


# Escala de imputación de rentas inmobiliarias desde el 1-1-2027 (art. 85.1 LIRPF, RDL 29/2026): se aplica a la
# SUMA de los valores catastrales (cada uno en proporción a los días a disposición), no inmueble a inmueble.
#   (hasta, cuota acumulada hasta ahí, % del tramo siguiente)
IMPUTATION_SCALE_2027 = ((Decimal("0"), Decimal("0"), Decimal("1.1")),
                         (Decimal("100000"), Decimal("1100"), Decimal("1.5")),
                         (Decimal("500000"), Decimal("7100"), Decimal("2")),
                         (Decimal("1000000"), Decimal("17100"), Decimal("3")))


def scale_imputation(total: Decimal) -> Decimal:
    """Renta imputada que corresponde a una suma de valores catastrales, según la escala de 2027."""
    total = max(_d(total), ZERO)
    for start, quota, pct in reversed(IMPUTATION_SCALE_2027):
        if total >= start:
            return quota + (total - start) * pct / HUNDRED
    return ZERO


def effective_imputation_rate(user_id: int, year: int) -> Decimal | None:
    """Porcentaje medio efectivo de imputación del año (desde 2027), en %; None si no hay nada que imputar.

    Es la renta imputada por la escala dividida entre la suma de valores catastrales. En la suma entran los
    inmuebles a disposición (por sus días sin alquilar) y, para el mínimo de los alquileres a parientes, también
    los alquilados a parientes (art. 24 LIRPF). Solo se conocen los inmuebles registrados en la app.
    """
    dy = Decimal(days_in_year(year))
    total = ZERO
    for prop in Property.query.filter_by(user_id=user_id).all():
        if not prop.urban:
            continue
        factor = _d(prop.ownership_pct) / HUNDRED
        owned = owned_days(prop, year)
        rented = rented_days(prop, year)
        related: set[int] = set()
        for lease in prop.leases:
            if lease.related_party:
                related |= lease_days(lease, year, owned)
        days = len(owned) - len(rented) + len(related)
        if days > 0:
            total += imputation_base(prop) * Decimal(days) / dy * factor
    if total <= 0:
        return None
    return scale_imputation(total) / total * HUNDRED


def imputation_base(prop: Property) -> Decimal:
    """Valor catastral; si no tiene, el 50 % del valor de adquisición (art. 85 LIRPF)."""
    cv = _d(prop.cadastral_value)
    return cv if cv > 0 else _d(prop.acquisition_price) / 2


def _allocated(exp, year: int, rented: set[int]) -> Decimal:
    """Parte deducible de un gasto según su reparto. Los intereses y reparaciones «íntegros» de un año sin
    alquiler se conservan: el límite de ingresos (0) los traslada a los 4 años siguientes."""
    amount = _d(exp.amount)
    if exp.allocation == "integro" and exp.category in rules.LIMITED:
        return amount
    if exp.allocation == "fecha":
        return amount if exp.date.toordinal() in rented else ZERO
    if exp.allocation == "anual":
        return amount * len(rented) / days_in_year(year)
    return amount if rented else ZERO  # integro


@dataclass
class LeaseResult:
    lease: object
    days: int
    income: Decimal = ZERO
    share: Decimal = ZERO          # parte del rendimiento neto atribuida al contrato
    pct: Decimal = ZERO            # reducción efectiva (ponderada por días si hay prórroga tácita)
    reduction: Decimal = ZERO
    minimum: Decimal = ZERO        # rendimiento mínimo por parentesco
    reduced: Decimal = ZERO
    reasons: list[str] = field(default_factory=list)


@dataclass
class RentalYear:
    prop: Property
    year: int
    factor: Decimal
    days_year: int
    days_owned: int
    days_rented: int
    income_total: Decimal = ZERO             # inmueble completo
    income: Decimal = ZERO                   # tu parte
    income_by_concept: dict = field(default_factory=dict)
    withholding: Decimal = ZERO
    limited_current: dict = field(default_factory=dict)   # intereses / reparacion del año (deducibles por días)
    limited_applied_current: Decimal = ZERO
    pending_applied: dict = field(default_factory=dict)   # año de origen → importe aplicado
    pending_left: dict = field(default_factory=dict)      # año de origen → pendiente para años siguientes
    pending_expired: dict = field(default_factory=dict)
    general: dict = field(default_factory=dict)           # categoría → deducible
    providers: dict = field(default_factory=dict)         # categoría → [(nombre, nif, importe)]
    depreciation_base: Decimal = ZERO
    depreciation_building: Decimal = ZERO
    depreciation_improvements: Decimal = ZERO
    depreciation_furniture: Decimal = ZERO
    net: Decimal = ZERO
    leases: list[LeaseResult] = field(default_factory=list)
    unassigned_net: Decimal = ZERO
    reduction: Decimal = ZERO
    reduced_net: Decimal = ZERO
    imputed_days: int = 0
    imputed_income: Decimal = ZERO
    imputation_rate: Decimal = ZERO
    non_deductible: Decimal = ZERO
    warnings: list[str] = field(default_factory=list)

    @property
    def limited_total(self) -> Decimal:
        return self.limited_applied_current + sum(self.pending_applied.values(), ZERO)

    @property
    def general_total(self) -> Decimal:
        return sum(self.general.values(), ZERO)

    @property
    def depreciation(self) -> Decimal:
        return self.depreciation_building + self.depreciation_improvements + self.depreciation_furniture

    @property
    def expenses_total(self) -> Decimal:
        return self.limited_total + self.general_total + self.depreciation

    @property
    def has_activity(self) -> bool:
        return bool(self.days_rented or self.income or self.imputed_days)


# ---------------------------------------------------------------------------
def _income_rows(prop: Property, year: int):
    return [i for i in prop.incomes if i.date.year == year]


def _expense_rows(prop: Property, year: int):
    return [e for e in prop.expenses if e.date.year == year]


def _limited_for_year(prop: Property, year: int, factor: Decimal) -> tuple[Decimal, dict]:
    rented = rented_days(prop, year)
    out = {"intereses": ZERO, "reparacion": ZERO}
    for e in _expense_rows(prop, year):
        if e.category in out:
            out[e.category] += _allocated(e, year, rented) * factor
    income = sum((_d(i.amount) for i in _income_rows(prop, year)), ZERO) * factor
    return income, {k: money(v) for k, v in out.items()}


def _is_company(prop: Property) -> bool:
    from .service import tax_regime

    return tax_regime(prop.user_id) == "empresa"


def _carryover_chain(prop: Property, year: int, factor: Decimal):
    """Aplica el límite de intereses + reparación año a año hasta ``year``.

    Devuelve (aplicado del año, aplicados de pendientes por origen, pendientes que quedan por origen,
    caducados por origen) para ``year``.
    """
    manual = {c.origin_year: _d(c.amount) for c in prop.carryovers}
    years = {i.date.year for i in prop.incomes} | {e.date.year for e in prop.expenses
                                                   if e.category in rules.LIMITED}
    first = min([y for y in years | set(manual) if y <= year] or [year])
    pending: dict[int, Decimal] = {}
    result = None
    for y in range(first, year + 1):
        if y in manual:
            pending[y] = pending.get(y, ZERO) + manual[y]
        expired = {o: v for o, v in pending.items() if o < y - 4 and v > 0}
        for o in expired:
            pending.pop(o)
        income, current = _limited_for_year(prop, y, factor)
        cur_total = sum(current.values(), ZERO)
        applied_cur = min(cur_total, income)
        room = income - applied_cur
        applied_prev: dict[int, Decimal] = {}
        for o in sorted(pending):
            if o >= y or room <= 0:
                continue
            take = min(pending[o], room)
            if take > 0:
                applied_prev[o] = take
                pending[o] -= take
                room -= take
        excess = cur_total - applied_cur
        pending = {o: v for o, v in pending.items() if v > 0}
        if excess > 0:
            pending[y] = pending.get(y, ZERO) + excess
        if y == year:
            result = (current, applied_cur, applied_prev, dict(pending), expired)
    return result


def _building_base(prop: Property) -> tuple[Decimal, list[str]]:
    warnings = []
    cost = _d(prop.acquisition_price) + _d(prop.acquisition_costs)
    total, building = _d(prop.cadastral_value), _d(prop.cadastral_building_value)
    if total <= 0 or building <= 0:
        warnings.append("Falta el valor catastral total o el de la construcción (recibo del IBI): sin ellos no se "
                        "puede separar el suelo y la amortización del inmueble queda a 0.")
        return ZERO, warnings
    if building > total:
        warnings.append("El valor catastral de la construcción no puede superar el valor catastral total.")
        return ZERO, warnings
    cost_building = cost * building / total
    return max(cost_building, building), warnings


def _yearly_building_depr(prop: Property, y: int, base: Decimal, improvements: list) -> Decimal:
    pct = min(max(_d(prop.depreciation_pct), ZERO), Decimal(3)) / HUNDRED
    dy = days_in_year(y)
    amount = base * pct * len(rented_days(prop, y)) / dy
    for imp in improvements:
        if imp.date.year <= y:
            since = imp.date if imp.date.year == y else None
            amount += _d(imp.amount) * pct * len(rented_days(prop, y, since)) / dy
    return amount


def compute(prop: Property, year: int) -> RentalYear:
    factor = _d(prop.ownership_pct) / HUNDRED
    dy = days_in_year(year)
    owned = owned_days(prop, year)
    rented = rented_days(prop, year)
    r = RentalYear(prop=prop, year=year, factor=factor, days_year=dy, days_owned=len(owned),
                   days_rented=len(rented))
    if factor <= 0 or factor > 1:
        r.warnings.append("El porcentaje de titularidad debe estar entre 0,01 y 100.")

    # Ingresos íntegros ----------------------------------------------------
    by_lease: dict[int | None, Decimal] = {}
    for inc in _income_rows(prop, year):
        amt = _d(inc.amount)
        r.income_total += amt
        r.income_by_concept[inc.concept] = r.income_by_concept.get(inc.concept, ZERO) + amt * factor
        r.withholding += _d(inc.withholding) * factor
        by_lease[inc.lease_id] = by_lease.get(inc.lease_id, ZERO) + amt
        if inc.date.toordinal() not in owned:
            r.warnings.append(f"Hay un ingreso del {inc.date.strftime('%d/%m/%Y')} fuera del periodo de titularidad.")
        if not inc.collected:
            r.warnings.append("Hay rentas no cobradas: se imputan igualmente (son exigibles). Si pasan más de 6 meses "
                              "desde la primera gestión de cobro, regístralas como «Saldos de dudoso cobro».")
    r.income_total = money(r.income_total)
    r.income = money(r.income_total * factor)
    r.income_by_concept = {k: money(v) for k, v in r.income_by_concept.items()}
    r.withholding = money(r.withholding)
    if rented and not r.income_total:
        r.warnings.append("Hay días alquilados pero ningún ingreso registrado este año.")

    # Intereses y reparación con límite y arrastre de 4 años ---------------
    company = _is_company(prop)
    if company:  # el límite del art. 23.1.a LIRPF y su arrastre no existen en el Impuesto sobre Sociedades
        _, current = _limited_for_year(prop, year, factor)
        applied_cur, applied_prev, left, expired = sum(current.values(), ZERO), {}, {}, {}
        r.warnings.append("Este inmueble es de una sociedad: sus alquileres tributan en el Impuesto sobre Sociedades "
                          "(modelo 200), no en la Renta. No hay reducción por vivienda ni imputación de rentas, y el "
                          "edificio se amortiza con la tabla del Impuesto sobre Sociedades (viviendas y oficinas, 2 % "
                          "al año como máximo). Usa estas cifras como control: la contabilidad es la que manda.")
        if _d(prop.depreciation_pct) > 2 and prop.use in {"vivienda", "local"}:
            r.warnings.append("El porcentaje de amortización supera el 2 % de la tabla para edificios de viviendas y "
                              "oficinas: corrígelo en el inmueble salvo que sea una nave industrial (3 %).")
    else:
        current, applied_cur, applied_prev, left, expired = _carryover_chain(prop, year, factor)
    r.limited_current = current
    r.limited_applied_current = money(applied_cur)
    r.pending_applied = {o: money(v) for o, v in applied_prev.items()}
    r.pending_left = {o: money(v) for o, v in left.items()}
    r.pending_expired = {o: money(v) for o, v in expired.items()}
    if r.pending_expired:
        r.warnings.append("Hay importes pendientes de más de 4 años que ya no se pueden deducir: " + ", ".join(
            f"{o}: {fmt_eur(v)}" for o, v in r.pending_expired.items()))

    # Resto de gastos deducibles -------------------------------------------
    improvements, furniture = [], []
    skipped = ZERO
    for e in prop.expenses:
        if e.category == "mejora":
            improvements.append(e)
        elif e.category == "mobiliario":
            furniture.append(e)
    for e in _expense_rows(prop, year):
        cat = rules.CATEGORIES.get(e.category)
        if not cat:
            continue
        if cat.group == "no_deducible":
            r.non_deductible += _d(e.amount) * factor
            continue
        if cat.group != "general":
            continue
        value = _allocated(e, year, rented) * factor
        if not rented and e.allocation == "integro":
            skipped += _d(e.amount) * factor
        r.general[e.category] = r.general.get(e.category, ZERO) + value
        if e.category == "servicios" and value > 0:
            r.providers.setdefault(e.category, []).append((e.provider_name or "", e.provider_nif or "", money(value)))
            if not e.provider_nif:
                r.warnings.append("Renta WEB pide el NIF de quien presta los servicios personales: complétalo en el gasto.")
    r.general = {k: money(v) for k, v in r.general.items() if money(v)}
    r.non_deductible = money(r.non_deductible)
    if skipped:
        r.warnings.append(f"{fmt_eur(money(skipped))} de gastos generales de un año sin días alquilados no son deducibles.")

    # Amortizaciones --------------------------------------------------------
    base, warns = _building_base(prop)
    r.warnings += warns if rented else []
    r.depreciation_base = money(base * factor)
    pct = _d(prop.depreciation_pct)
    if pct > 3 or pct < 0:
        r.warnings.append("El porcentaje de amortización del inmueble no puede superar el 3 %.")
        pct = min(max(pct, ZERO), Decimal(3))
    imp_total = sum((_d(i.amount) for i in improvements if i.date.year <= year), ZERO)
    cap = (base + imp_total) * factor
    first_year = min([lz.start_date.year for lz in prop.leases] or [year])
    accumulated = _d(prop.prior_depreciation)
    for y in range(first_year, year):
        accumulated += _yearly_building_depr(prop, y, base, improvements) * factor
    this_year = _yearly_building_depr(prop, year, base, improvements) * factor
    if accumulated + this_year > cap:
        this_year = max(cap - accumulated, ZERO)
        r.warnings.append("La amortización acumulada alcanza el valor amortizable: este año solo se deduce el resto.")
    imp_part = ZERO
    for imp in improvements:
        if imp.date.year <= year:
            since = imp.date if imp.date.year == year else None
            imp_part += _d(imp.amount) * pct / HUNDRED * len(rented_days(prop, year, since)) / dy * factor
    imp_part = min(imp_part, this_year)
    r.depreciation_improvements = money(imp_part)
    r.depreciation_building = money(this_year - imp_part)
    furn = ZERO
    for f in furniture:
        if f.date.year > year:
            continue
        cost = _d(f.amount)
        done = sum((cost * Decimal("0.10") * len(rented_days(prop, y, f.date if y == f.date.year else None))
                    / days_in_year(y) for y in range(f.date.year, year)), ZERO)
        now = cost * Decimal("0.10") * len(rented_days(prop, year, f.date if year == f.date.year else None)) / dy
        furn += max(min(now, cost - done), ZERO)
    r.depreciation_furniture = money(furn * factor)

    # Rendimiento neto -------------------------------------------------------
    r.net = money(r.income - r.limited_total - r.general_total - r.depreciation)

    # Reducción por contrato y rendimiento mínimo entre parientes -------------
    rate = imputation_rate(prop)
    ibase = imputation_base(prop)
    scale_2027 = year >= 2027
    if scale_2027:
        # Desde 2027 el porcentaje ya no depende de si el valor catastral está revisado: es el medio efectivo
        # de la escala sobre la suma de valores catastrales de todos los inmuebles a disposición.
        rate = effective_imputation_rate(prop.user_id, year) or IMPUTATION_SCALE_2027[0][2]
    total_income = sum(by_lease.values(), ZERO)
    for lease in prop.leases:
        ld = lease_days(lease, year, owned)
        inc = by_lease.get(lease.id, ZERO)
        if not ld and not inc:
            continue
        lr = LeaseResult(lease=lease, days=len(ld), income=money(inc * factor))
        lr.share = money(r.net * inc / total_income) if total_income else ZERO
        base_red = rules.contract_reduction(lease, prop) if not company else \
            rules.Reduction(ZERO, "Sin reducción: la aplica solo quien declara el alquiler en su Renta (IRPF).")
        vat_warning = rules.short_let_vat_warning(lease, prop)
        if vat_warning and vat_warning not in r.warnings:
            r.warnings.append(vat_warning)
        ext = rules.extension_reduction(lease) if not company else None
        lr.reasons.append(base_red.reason)
        r.warnings += [w for w in base_red.warnings if w not in r.warnings]
        if ext and ld:
            ext_start = lease.tacit_extension_from.toordinal()
            after = sum(1 for d in ld if d >= ext_start)
            before = len(ld) - after
            pct_after = max(base_red.pct, ext.pct)
            lr.pct = ((base_red.pct * before + pct_after * after) / len(ld)).quantize(Decimal("0.01"))
            if after:
                lr.reasons.append(ext.reason)
                r.warnings += [w for w in ext.warnings if w not in r.warnings]
        else:
            lr.pct = base_red.pct
        if lr.share > 0 and lr.pct > 0:
            lr.reduction = money(lr.share * lr.pct / HUNDRED)
        lr.reduced = lr.share - lr.reduction
        if lease.related_party and not company:
            lr.minimum = money(ibase * rate / HUNDRED * len(ld) / dy * factor)
            if lr.reduced < lr.minimum:
                lr.reasons.append(f"Inquilino pariente: se declara el rendimiento mínimo ({fmt_eur(lr.minimum)}).")
                lr.reduced = lr.minimum
        r.leases.append(lr)
    r.unassigned_net = money(r.net * by_lease.get(None, ZERO) / total_income) if total_income else r.net
    if by_lease.get(None):
        r.warnings.append("Hay ingresos sin contrato asignado: esa parte no tiene reducción.")
    r.reduction = money(sum((lr.reduction for lr in r.leases), ZERO))
    r.reduced_net = money(sum((lr.reduced for lr in r.leases), ZERO) + r.unassigned_net)

    # Imputación de rentas por los días no alquilados ------------------------
    r.imputation_rate = rate
    if prop.urban and not company:
        r.imputed_days = len(owned) - len(rented)
        if r.imputed_days > 0:
            r.imputed_income = money(ibase * rate / HUNDRED * r.imputed_days / dy * factor)
            if scale_2027:
                r.warnings.append("Desde 2027 la renta imputada se calcula con una escala sobre la SUMA de los valores "
                                  "catastrales de todos tus inmuebles a disposición (1,1 % hasta 100.000 €, 1,5 % "
                                  "hasta 500.000 €, 2 % hasta 1.000.000 € y 3 % en adelante; art. 85 LIRPF, RDL "
                                  f"29/2026). Con los inmuebles registrados aquí sale un {fmt_num(rate)} % efectivo: "
                                  "si tienes otros inmuebles a tu disposición que no están en la app (segunda "
                                  "residencia, garajes…), el porcentaje real será mayor. Compruébalo en Renta WEB.")
            if not _d(prop.cadastral_value) and scale_2027:
                r.warnings.append("Sin valor catastral, la imputación se calcula sobre el 50 % del valor de "
                                  "adquisición.")
            elif not _d(prop.cadastral_value):
                r.warnings.append("Sin valor catastral, la imputación se calcula al 1,1 % sobre el 50 % del valor de "
                                  "adquisición.")
    return r


# ---------------------------------------------------------------------------
def renta_sheet(r: RentalYear) -> list[dict]:
    """Datos para copiar en Renta WEB (apartado «Rendimientos del capital inmobiliario»).

    Se devuelven por concepto, en el orden del formulario de datos del alquiler; la numeración
    de casillas cambia cada año, así que la app no la fija.
    """
    p = r.prop
    rows: list[dict] = []

    def add(section, label, value, hint="", kind=None):
        if kind is None:
            kind = "eur" if isinstance(value, Decimal) else "int" if isinstance(value, int) else "text"
        rows.append({"section": section, "label": label, "value": value, "hint": hint, "kind": kind})

    add("Inmueble", "Referencia catastral", p.catastral_ref or "—")
    add("Inmueble", "Situación", p.situacion, kind="text", hint="1 España (salvo P. Vasco y Navarra), 2 P. Vasco, 3 Navarra, "
                                               "4 sin referencia catastral")
    add("Inmueble", "% de titularidad", p.ownership_pct, kind="pct")
    add("Inmueble", "Valor catastral", money(p.cadastral_value))
    add("Inmueble", "Días arrendado", r.days_rented)
    for lr in r.leases:
        add("Contratos", f"Arrendatario: {lr.lease.tenant_name}", lr.lease.tenant_nif or "—",
            f"Contrato de {lr.lease.contract_date.strftime('%d/%m/%Y')} · {lr.days} días en {r.year}")
    add("Ingresos", "Ingresos íntegros computables", r.income, "Todo lo cobrado o exigible del inquilino, sin IVA")
    if r.pending_applied:
        add("Intereses y reparación", "Pendiente de ejercicios anteriores aplicado este año",
            money(sum(r.pending_applied.values(), ZERO)),
            ", ".join(f"{o}: {fmt_eur(v)}" for o, v in sorted(r.pending_applied.items())))
    add("Intereses y reparación", "Intereses y gastos de financiación del año", r.limited_current.get("intereses", ZERO))
    add("Intereses y reparación", "Gastos de reparación y conservación del año", r.limited_current.get("reparacion", ZERO))
    add("Intereses y reparación", "Importe aplicado en el ejercicio", r.limited_total,
        "Límite: los ingresos íntegros del inmueble")
    if r.pending_left:
        add("Intereses y reparación", "Pendiente de aplicar en los 4 años siguientes",
            money(sum(r.pending_left.values(), ZERO)),
            ", ".join(f"generado en {o}: {fmt_eur(v)}" for o, v in sorted(r.pending_left.items())))
    for key in rules.GENERAL:
        if r.general.get(key):
            cat = rules.CATEGORIES[key]
            hint = ""
            if key in r.providers:
                hint = "; ".join(f"{n or 'Sin nombre'} ({nif or 'sin NIF'}): {fmt_eur(v)}"
                                 for n, nif, v in r.providers[key])
            add("Otros gastos deducibles", cat.renta_field or cat.label, r.general[key], hint)
    add("Amortización", "Amortización del inmueble", r.depreciation_building,
        f"Base amortizable (sin suelo, tu parte): {fmt_eur(r.depreciation_base)} × {fmt_num(p.depreciation_pct)} % "
        f"× {r.days_rented}/{r.days_year} días alquilados")
    if r.depreciation_improvements:
        add("Amortización", "Amortización de mejoras", r.depreciation_improvements)
    if r.depreciation_furniture:
        add("Amortización", "Amortización de bienes muebles", r.depreciation_furniture, "10 % anual")
    add("Resultado", "Rendimiento neto", r.net)
    for lr in r.leases:
        if lr.reduction or lr.pct:
            add("Resultado", f"Reducción {lr.pct} % — {lr.lease.tenant_name}", lr.reduction, " ".join(lr.reasons))
        if lr.minimum:
            add("Resultado", f"Rendimiento mínimo por parentesco — {lr.lease.tenant_name}", lr.minimum)
    add("Resultado", "Rendimiento neto reducido", r.reduced_net)
    if r.withholding:
        add("Resultado", "Retenciones soportadas", r.withholding, "Retención del 19 % practicada por el inquilino")
    if r.imputed_days:
        add("Imputación de rentas", "Días no arrendados (a disposición)", r.imputed_days,
            f"{fmt_num(r.imputation_rate, 1)} % del valor catastral; se declara en «Imputación de rentas inmobiliarias»")
        add("Imputación de rentas", "Renta inmobiliaria imputada", r.imputed_income)
    return rows


def as_dict(r: RentalYear) -> dict:
    """Resultado serializable (MCP, exportaciones)."""
    f = float
    return {
        "inmueble_id": r.prop.id, "inmueble": r.prop.alias, "ejercicio": r.year,
        "referencia_catastral": r.prop.catastral_ref, "titularidad_pct": f(r.prop.ownership_pct),
        "dias": {"ejercicio": r.days_year, "titularidad": r.days_owned, "arrendado": r.days_rented,
                 "no_arrendado": r.imputed_days},
        "ingresos_integros": f(r.income), "ingresos_inmueble_completo": f(r.income_total),
        "ingresos_por_concepto": {k: f(v) for k, v in r.income_by_concept.items()},
        "intereses_y_reparacion": {
            "del_ejercicio": {k: f(v) for k, v in r.limited_current.items()},
            "aplicado_del_ejercicio": f(r.limited_applied_current),
            "pendientes_aplicados": {str(k): f(v) for k, v in r.pending_applied.items()},
            "pendiente_para_anos_siguientes": {str(k): f(v) for k, v in r.pending_left.items()},
            "caducado": {str(k): f(v) for k, v in r.pending_expired.items()}},
        "otros_gastos": {k: f(v) for k, v in r.general.items()},
        "amortizacion": {"inmueble": f(r.depreciation_building), "mejoras": f(r.depreciation_improvements),
                         "muebles": f(r.depreciation_furniture), "base_amortizable": f(r.depreciation_base)},
        "gastos_no_deducibles_registrados": f(r.non_deductible),
        "rendimiento_neto": f(r.net),
        "contratos": [{"arrendatario": lr.lease.tenant_name, "nif": lr.lease.tenant_nif, "dias": lr.days,
                       "rendimiento_neto_atribuido": f(lr.share), "reduccion_pct": f(lr.pct),
                       "reduccion": f(lr.reduction), "minimo_parentesco": f(lr.minimum),
                       "rendimiento_neto_reducido": f(lr.reduced), "motivo": lr.reasons} for lr in r.leases],
        "reduccion_total": f(r.reduction), "rendimiento_neto_reducido": f(r.reduced_net),
        "retenciones": f(r.withholding),
        "imputacion_rentas": {"dias": r.imputed_days, "porcentaje": f(r.imputation_rate),
                              "importe": f(r.imputed_income)},
        "avisos": r.warnings,
    }
