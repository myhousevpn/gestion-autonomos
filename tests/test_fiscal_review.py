"""Escenarios numéricos de la revisión fiscal previa a producción (comprobados a mano con las instrucciones
oficiales de cada modelo)."""
from datetime import date
from decimal import Decimal as D

from app.extensions import db
from app.fiscal.calculators import calculate
from app.models import Contact, Invoice, InvoiceLine, TaxFiling, TaxProfile
from tests.conftest import make_user


def _income(user, base, d, irpf="0", vat="21"):
    inv = Invoice(user_id=user.id, direction="emitida", status="emitida", number=f"A-{d.isoformat()}-{base}", issue_date=d,
                  year=d.year, invoice_type="F1", operation_kind="nacional", irpf_rate=D(irpf),
                  contact_name="Cliente SL", contact_nif="B12345674", contact_address="C/ Uno 1")
    inv.lines.append(InvoiceLine(position=0, description="x", quantity=D(1), unit_price=D(base), vat_rate=D(vat)))
    inv.recompute_totals()
    db.session.add(inv)
    db.session.commit()
    return inv


def _expense(user, base, d, vat="21", number=None, itype=None):
    inv = Invoice(user_id=user.id, direction="recibida", status="pagada", number=number or f"G-{d.isoformat()}-{base}",
                  issue_date=d, year=d.year, category="otros", operation_kind="nacional", deductible=True,
                  deductible_pct=D(100), contact_name="Proveedor SL", contact_nif="B11111111")
    if itype:
        inv.invoice_type = itype
    inv.lines.append(InvoiceLine(position=0, description="x", quantity=D(1), unit_price=D(base), vat_rate=D(vat)))
    inv.recompute_totals()
    db.session.add(inv)
    db.session.commit()
    return inv


def _130(user, q):
    return calculate("130", user.id, 2026, f"{q}T", {"dificil_justificacion": "0"})


# ------------------------------------------------------------------ modelo 130
def test_130_minoracion_is_applied_every_quarter(app):
    """Casilla 05 = casillas 07 positivas anteriores (no los resultados): la minoración no se devuelve después."""
    u = make_user("a130@x.es")
    TaxProfile.query.filter_by(user_id=u.id).first().rendimiento_neto_anterior = D("8000")
    _income(u, "5000", date(2026, 2, 1))
    _income(u, "5000", date(2026, 5, 1))
    q1, q2 = _130(u, 1), _130(u, 2)
    assert (q1.box("07"), q1.box("13"), q1.result) == (D("1000.00"), D("100"), D("900.00"))
    assert (q2.box("05"), q2.box("07"), q2.box("13"), q2.result) == (D("1000.00"), D("1000.00"), D("100"), D("900.00"))


def test_130_excess_withholding_is_not_carried_forward(app):
    """Casilla 12 = 0 si 07 es negativa: el exceso de retenciones no reduce los trimestres siguientes."""
    u = make_user("b130@x.es")
    _income(u, "10000", date(2026, 2, 1), irpf="15")
    _expense(u, "9500", date(2026, 2, 2))
    _income(u, "10000", date(2026, 5, 1), irpf="15")
    _expense(u, "500", date(2026, 5, 2))
    _income(u, "10000", date(2026, 8, 1))
    _expense(u, "500", date(2026, 8, 2))
    q1, q2, q3 = _130(u, 1), _130(u, 2), _130(u, 3)
    assert (q1.box("07"), q1.box("12"), q1.result, q1.result_type) == (D("-1400.00"), D("0"), D("0.00"), "cero")
    assert (q2.box("07"), q2.result) == (D("-1000.00"), D("0.00"))
    assert (q3.box("04"), q3.box("05"), q3.box("06"), q3.box("15"), q3.result) == \
        (D("3900.00"), D("0"), D("3000.00"), D("0"), D("900.00"))


def test_130_negative_from_minoracion_is_deducted_later(app):
    """Si la minoración supera la casilla 12, el resultado negativo se descuenta en el trimestre siguiente (casilla 15)."""
    u = make_user("c130@x.es")
    TaxProfile.query.filter_by(user_id=u.id).first().rendimiento_neto_anterior = D("8000")
    _income(u, "200", date(2026, 2, 1))       # 20 % = 40 < minoración de 100
    _income(u, "5000", date(2026, 5, 1))
    q1, q2 = _130(u, 1), _130(u, 2)
    assert (q1.box("12"), q1.box("14"), q1.result, q1.result_type) == (D("40.00"), D("-60.00"), D("-60.00"), "negativa")
    # 2T: 04 = 1.040; 05 = 40; 07 = 1.000; 14 = 900; 15 = 60 → 840
    assert (q2.box("05"), q2.box("14"), q2.box("15"), q2.result) == (D("40.00"), D("900.00"), D("60.00"), D("840.00"))


# ------------------------------------------------------------------ modelo 303
def test_303_credit_survives_the_year_end(app):
    """El saldo a compensar que queda en la casilla 87 del 4T pasa al 1T del año siguiente (casilla 110)."""
    u = make_user("a303@x.es")
    _expense(u, "5000", date(2026, 8, 1))                 # 3T: −1.050 a compensar
    _income(u, "1500", date(2026, 11, 1))                 # 4T: 315 devengado; aplica 315 y deja 735
    _income(u, "10000", date(2027, 2, 1))                 # 1T 2027: 2.100 devengado
    q4 = calculate("303", u.id, 2026, "4T", {})
    assert (q4.box("110"), q4.box("78"), q4.box("87"), q4.result) == (D("1050.00"), D("315.00"), D("735.00"), D("0.00"))
    q1 = calculate("303", u.id, 2027, "1T", {})
    assert (q1.box("110"), q1.box("78"), q1.result) == (D("735.00"), D("735.00"), D("1365.00"))
    assert calculate("390", u.id, 2026, "0A", {}).box("662") == D("735.00")
    # y si el 4T consta presentado, se toma lo presentado
    import json

    db.session.add(TaxFiling(user_id=u.id, model="303", year=2026, period="4T", status="presentado",
                             result_amount=D("0"), result_type="cero", data_json=json.dumps(q4.to_dict())))
    db.session.commit()
    assert calculate("303", u.id, 2027, "1T", {}).box("110") == D("735.00")


# ------------------------------------------------------------------ nóminas y finiquitos
def _contract(**kw):
    from types import SimpleNamespace

    base = dict(tipo="indefinido", start_date=date(2025, 1, 1), end_date=None, extinction_date=None,
                salario_bruto_anual=D("21000"), num_pagas=14, pagas_prorrateadas=False, complementos_mes=None,
                plus_no_salarial_mes=None, jornada="completa", horas_semana=D(40), grupo_cotizacion=5,
                atep_pct=D("1.50"), vacaciones_dias=30)
    base.update(kw)
    return SimpleNamespace(**base)


def test_short_contract_always_withholds_the_minimum():
    """Contrato inferior al año: 2 % aunque no se llegue al límite excluyente (arts. 81.3 y 86.2 RIRPF)."""
    from app.labor import irpf

    r = irpf.calcular(2026, D("8000"), D("520"), irpf.Perceptor(), contrato_inferior_anio=True)
    assert r.tipo == D("2.00")
    assert irpf.calcular(2026, D("8000"), D("520"), irpf.Perceptor(ceuta_melilla=True),
                         contrato_inferior_anio=True).tipo == D("0.80")
    assert irpf.calcular(2026, D("8000"), D("520"), irpf.Perceptor()).tipo == 0


def test_unemployment_rate_by_contract_type():
    """Solo el temporal por circunstancias de la producción cotiza por desempleo al 6,70 % + 1,60 %."""
    from types import SimpleNamespace

    from app.labor.payroll import unemployment_is_temporary

    emp = SimpleNamespace(discapacidad="")
    assert unemployment_is_temporary(_contract(tipo="temporal_produccion"), emp)
    for tipo in ("sustitucion", "formacion_alternancia", "practica_profesional", "indefinido"):
        assert not unemployment_is_temporary(_contract(tipo=tipo), emp), tipo
    assert not unemployment_is_temporary(_contract(tipo="temporal_produccion"), SimpleNamespace(discapacidad="33"))


def test_severance_months_and_pre_2012_contracts():
    from app.labor import finiquito as fin

    assert fin._months_between(date(2020, 3, 15), date(2026, 3, 14)) == 72
    assert fin._months_between(date(2020, 3, 15), date(2026, 3, 15)) == 73
    assert fin._months_between(date(2025, 1, 15), date(2026, 2, 14)) == 13
    assert fin._months_between(date(2026, 3, 1), date(2026, 3, 20)) == 1
    # improcedente, 21.000 €/año, 6 años exactos: 33 × 6 = 198 días × 57,5342… = 11.391,78 €
    r = fin.compute(_contract(start_date=date(2020, 3, 15)), date(2026, 3, 14), "despido_improcedente", 30)
    assert r["meses_servicio"] == 72 and r["indemnizacion"] == 11391.78
    # contrato de 2005: 45 días/año hasta el 11-2-2012 y 33 después, con el máximo de 720 días (DT 11.ª ET)
    r = fin.compute(_contract(start_date=date(2005, 1, 1)), date(2026, 6, 30), "despido_improcedente", 30)
    assert r["indemnizacion"] == 41424.66
    # objetivo: 20 días/año con el tope de 12 mensualidades, sin perder céntimos por redondear el salario diario
    r = fin.compute(_contract(start_date=date(2000, 1, 1)), date(2026, 6, 30), "despido_objetivo", 30)
    assert r["indemnizacion"] == 21000.00


def test_end_of_temporary_contract_indemnity_is_taxed():
    """12 días por año al terminar un temporal: no es un despido, tributa (art. 7.e LIRPF no se aplica)."""
    from app.labor import finiquito as fin

    c = _contract(tipo="temporal_produccion", start_date=date(2026, 1, 1), end_date=date(2026, 6, 30))
    r = fin.compute(c, date(2026, 6, 30), "fin_contrato", 15)
    line = next(ln for ln in r["lineas"] if ln.get("indemnizacion"))
    assert line["tributa"] is True and line["cotiza"] is False and r["indemnizacion_exenta"] == 0
    assert "Sujeta a IRPF" in line["nota"]
    d = fin.compute(_contract(start_date=date(2024, 1, 1)), date(2026, 6, 30), "despido_objetivo", 15)
    assert next(ln for ln in d["lineas"] if ln.get("indemnizacion"))["tributa"] is False


# ------------------------------------------------------------------ calendario
def test_oss_deadline_does_not_move_and_renta_start():
    from app.fiscal.calendar import deadlines_for_fiscal_year

    oss = {d.period: d.end for d in deadlines_for_fiscal_year(2026, ["369"])}
    assert oss["4T"] == date(2027, 1, 31)                      # domingo: no se traslada
    oss27 = {d.period: d.end for d in deadlines_for_fiscal_year(2027, ["369"])}
    assert oss27["2T"] == date(2027, 7, 31) and oss27["3T"] == date(2027, 10, 31)
    m303 = {d.period: d.end for d in deadlines_for_fiscal_year(2026, ["303"])}
    assert m303["4T"] == date(2027, 2, 1)                      # el 30 de enero de 2027 es sábado
    renta = deadlines_for_fiscal_year(2026, ["100"])[0]
    assert renta.start == date(2027, 4, 6) and renta.end == date(2027, 6, 30) and not renta.approximate


# ------------------------------------------------------------------ parámetros de 2027
def test_2027_statutory_contribution_parameters():
    """Lo que la ley ya fija para 2027 sin esperar a la orden de cotización."""
    from app.labor.params import params_for
    from app.social.rules import year_rules

    p = params_for(2027)
    assert p.provisional and p.bases_min_mes[7] == D("1500.33") == p.tope_min_atep      # SMI 1.286 × 7/6
    assert p.bases_min_mes[1] == D("1989.30") and p.bases_min_mes[3] == D("1500.33")    # nunca por debajo del suelo
    assert sum(p.mei) == D("1.00")
    assert [a + b for _, _, a, b in p.solidaridad] == [D("1.38"), D("1.50"), D("1.75")]  # DT 42.ª LGSS
    assert [a + b for _, _, a, b in params_for(2026).solidaridad] == [D("1.15"), D("1.25"), D("1.46")]
    r = year_rules(2027)
    assert (r.rate, r.mei, r.official) == (D("31.60"), D("1.00"), False)                  # DT 43.ª LGSS
    assert year_rules(2026).rate == D("31.50") and year_rules(2026).official


def test_supplier_credit_note_goes_to_rectification_boxes(app):
    """Un abono de proveedor va con su signo a las casillas 40-41 (303) y 639-62 (390), no a la 28-29."""
    from app.fiscal.boe import BoeError, fmt_num

    u = make_user("a9@x.es")
    _income(u, "1000", date(2026, 2, 1))
    _expense(u, "300", date(2026, 2, 5))
    _expense(u, "-100", date(2026, 2, 20), number="AB-1", itype="R1")
    r = calculate("303", u.id, 2026, "1T", {})
    assert (r.box("28"), r.box("29")) == (D("300.00"), D("63.00"))
    assert (r.box("40"), r.box("41"), r.box("45")) == (D("-100.00"), D("-21.00"), D("42.00"))
    assert r.result == D("168.00")
    a = calculate("390", u.id, 2026, "0A", {})
    assert (a.box("639"), a.box("62"), a.box("64")) == (D("-100.00"), D("-21.00"), D("42.00"))
    import pytest

    with pytest.raises(BoeError):
        fmt_num(D("-21"), 17, 2, signed=False)
    assert fmt_num(D("-21"), 17, 2, signed=True).startswith("N")


def test_supplier_withholding_follows_payment_date(app):
    """La retención a un profesional se declara en el trimestre en que se le paga (art. 78.1 RIRPF)."""
    u = make_user("a8@x.es")
    inv = Invoice(user_id=u.id, direction="recibida", status="pagada", number="ABG-1", issue_date=date(2026, 12, 28),
                  paid_date=date(2027, 1, 10), year=2026, category="servicios_profesionales", irpf_rate=D(15),
                  contact_name="Abogada", contact_nif="12345678Z", deductible=True, deductible_pct=D(100))
    inv.lines.append(InvoiceLine(position=0, description="Minuta", quantity=D(1), unit_price=D(1000), vat_rate=D(21)))
    inv.recompute_totals()
    db.session.add(inv)
    db.session.commit()
    assert calculate("111", u.id, 2026, "4T", {}).result == 0
    assert calculate("111", u.id, 2027, "1T", {}).result == D("150.00")


# ------------------------------------------------------------------ RDL 29/2026 y 43/2026
def test_130_rate_for_new_activities_and_ceuta_expenses():
    from app.fiscal import sociedades as soc

    assert soc.pf_reference_year(2027) == 2025
    assert soc.irpf_pf_rate(2027, None) == 20 and soc.irpf_pf_rate(2027, D("100000")) == 19
    assert soc.irpf_pf_rate(2027, None, date(2026, 5, 1)) == 19      # en 2025 aún no ejercía la actividad
    assert soc.irpf_pf_rate(2027, D("300000"), date(2020, 1, 1)) == 20
    assert soc.irpf_pf_rate(2026, D("100000"), date(2026, 5, 1)) == 20
    # iniciada a mitad del ejercicio de referencia: la cifra de negocios se eleva al año (150.000 € en 184 días)
    assert soc.irpf_pf_rate(2027, D("150000"), date(2025, 7, 1)) == 20
    assert soc.irpf_pf_rate(2027, D("100000"), date(2025, 7, 1)) == 19
    assert soc.dificil_justificacion(2026, 4) == (D("10"), D("3000"))
    assert soc.dificil_justificacion(2026, None, ceuta=True) == (D("15"), D("3000"))
    assert soc.dificil_justificacion(2026, 2, ceuta=True) == (D("5"), D("2000"))
    assert soc.dificil_justificacion(2027, 1) == (D("5"), D("2000"))


def test_verifactu_classifies_goods_exports_as_exempt(app):
    """Exportación y entrega intracomunitaria de bienes: operación exenta (E2 / E5), no «no sujeta» (N2)."""
    from types import SimpleNamespace

    from app.verifactu.service import _desglose_xml

    def inv(kind, key, country):
        return SimpleNamespace(tax_kind="IVA", operation_kind=kind, intracom_key=key, contact_country=country,
                               direction="emitida", is_investment_good=False,
                               category=None, vat_breakdown=lambda: [{"rate": D(0), "base": D(1000), "vat": D(0),
                                                                      "surcharge": D(0), "surcharge_rate": D(0)}])

    assert "<sum1:OperacionExenta>E2</sum1:OperacionExenta>" in _desglose_xml(inv("exportacion", "E", "US"))
    assert "<sum1:OperacionExenta>E5</sum1:OperacionExenta>" in _desglose_xml(inv("intracomunitaria", "E", "FR"))
    assert "<sum1:CalificacionOperacion>N2</sum1:CalificacionOperacion>" in _desglose_xml(inv("intracomunitaria", "S", "FR"))
    assert "<sum1:CalificacionOperacion>N2</sum1:CalificacionOperacion>" in _desglose_xml(inv("exportacion", "S", "US"))
    assert "<sum1:CalificacionOperacion>N1</sum1:CalificacionOperacion>" in _desglose_xml(inv("no_sujeta", None, "ES"))
    assert "<sum1:OperacionExenta>E1</sum1:OperacionExenta>" in _desglose_xml(inv("exenta", None, "ES"))


def test_imputed_income_uses_the_progressive_scale_from_2027(app):
    """Art. 85.1 LIRPF (RDL 29/2026): escala sobre la suma de valores catastrales desde el 1-1-2027."""
    from app.models import Property
    from app.rentals.calculator import compute, scale_imputation

    assert scale_imputation(D("80000")) == D("880.000")
    assert scale_imputation(D("100000")) == D("1100")
    assert scale_imputation(D("300000")) == D("4100.0")          # 1.100 + 200.000 × 1,5 %
    assert scale_imputation(D("500000")) == D("7100")
    assert scale_imputation(D("1000000")) == D("17100")
    assert scale_imputation(D("1500000")) == D("32100")          # 17.100 + 500.000 × 3 %

    u = make_user("imp@x.es")

    def prop(alias, value, revised):
        p = Property(user_id=u.id, alias=alias, use="vivienda", urban=True, catastral_ref="1234567AB1234C0001DE",
                     postal_code="28013", ownership_pct=D("100"), acquisition_kind="onerosa",
                     acquisition_date=date(2015, 3, 1), acquisition_price=D("150000"), acquisition_costs=D("0"),
                     cadastral_value=D(value), cadastral_building_value=D(value) / 2, cadastral_revised=revised,
                     depreciation_pct=D("3"), prior_depreciation=D("0"))
        db.session.add(p)
        db.session.flush()
        return p

    a, b = prop("Piso A", "200000", True), prop("Piso B", "100000", False)
    db.session.commit()
    # 2026: inmueble a inmueble, 1,1 % (catastro revisado) o 2 %
    assert compute(a, 2026).imputed_income == D("2200.00") and compute(b, 2026).imputed_income == D("2000.00")
    # 2027: suma 300.000 € → 4.100 € (1,3667 % efectivo), repartidos en proporción al valor de cada uno
    ra, rb = compute(a, 2027), compute(b, 2027)
    assert ra.imputed_income + rb.imputed_income == D("4100.00")
    assert (ra.imputed_income, rb.imputed_income) == (D("2733.33"), D("1366.67"))
    assert any("escala" in w for w in ra.warnings)


# ------------------------------------------------------------------ segunda tanda
def test_130_la_palma_reduced_rate_only_from_third_quarter_2026(app):
    """DA 57.ª LIRPF (RDL 23/2026): residentes en La Palma, pago fraccionado reducido un 60 % en 3T y 4T de 2026."""
    u = make_user("palma@x.es")
    p = TaxProfile.query.filter_by(user_id=u.id).first()
    p.comunidad_autonoma, p.codigo_postal = "CN", "38700"
    _income(u, "5000", date(2026, 2, 1))
    _income(u, "5000", date(2026, 8, 1))
    db.session.commit()
    q1 = calculate("130", u.id, 2026, "1T", {"dificil_justificacion": "0"})
    assert q1.box("04") == D("1000.00") and q1.inputs["ceuta_melilla"] == "0"
    q3 = calculate("130", u.id, 2026, "3T", {"dificil_justificacion": "0"})
    # 3T: 8 % de 10.000 = 800; ya se pagaron 1.000 en el 1T (al 20 %) → casilla 07 negativa, resultado 0
    assert (q3.box("04"), q3.box("05"), q3.box("07"), q3.result) == (D("800.00"), D("1000.00"), D("-200.00"), D("0.00"))
    assert any("La Palma" in w for w in q3.warnings)
    # otro municipio canario, o 2027: tipo general
    p.codigo_postal = "35001"
    db.session.commit()
    assert calculate("130", u.id, 2026, "3T", {"dificil_justificacion": "0"}).box("04") == D("2000.00")


def test_short_let_vat_warning():
    from types import SimpleNamespace

    from app.rentals.rules import short_let_vat_warning

    piso = SimpleNamespace(use="vivienda")

    def lease(start, end, kind="turistico", vat="0"):
        return SimpleNamespace(kind=kind, start_date=start, end_date=end, vat_rate=D(vat), tenant_name="Turista")

    w = short_let_vat_warning(lease(date(2026, 12, 5), date(2026, 12, 12)), piso)
    assert w and "10 %" in w and "7 noche" in w
    assert short_let_vat_warning(lease(date(2026, 12, 5), date(2027, 1, 4)), piso)                 # 30 noches
    assert short_let_vat_warning(lease(date(2026, 12, 5), date(2027, 1, 5)), piso) is None          # 31 noches
    assert short_let_vat_warning(lease(date(2026, 11, 20), date(2026, 11, 27)), piso) is None       # antes del 1-12
    assert short_let_vat_warning(lease(date(2026, 12, 5), date(2026, 12, 12), vat="10"), piso) is None
    assert short_let_vat_warning(lease(date(2026, 12, 5), None, kind="vivienda"), piso) is None     # indefinido
    assert short_let_vat_warning(lease(date(2026, 12, 5), date(2026, 12, 12), kind="local"),
                                 SimpleNamespace(use="local")) is None


def test_foral_deadlines_move_to_next_business_day():
    from app.fiscal import foral

    for territory in ("bizkaia", "gipuzkoa", "araba", "navarra"):
        for d in foral.deadlines(territory, 2026) + foral.deadlines(territory, 2027):
            assert d["fin"].weekday() < 5, (territory, d["modelo"], d["periodo"], d["fin"])


def test_payroll_is_refused_for_years_without_parameters(app, user):
    import pytest

    from app.labor.service import FIRST_PAYROLL_YEAR, LaborError, generate_month

    assert FIRST_PAYROLL_YEAR == 2026
    with pytest.raises(LaborError):
        generate_month(user.id, 2025, 6)


def test_layout_year_note():
    from app.fiscal.boe import layout_year_note

    assert layout_year_note("190", 2026) is None
    assert "diseño de registro de 2026" in layout_year_note("190", 2027)
    assert layout_year_note("303", 2027) is None        # sin diseños por ejercicio


def test_invoice_qr_keeps_quiet_zone_and_size():
    """QR de 30 a 40 mm de lado con la zona de silencio de 4 módulos (ISO/IEC 18004)."""
    from reportlab.lib.units import mm

    from app.pdf import _qr_image

    for url in ("https://www2.agenciatributaria.gob.es/wlpl/TIKE-CONT/ValidarQR?nif=12345678Z&numserie=A1&fecha=01-01-2027&importe=1.00",
                "https://www2.agenciatributaria.gob.es/wlpl/TIKE-CONT/ValidarQR?nif=B12345674&numserie=A2026-0001234567&fecha=31-12-2026&importe=123456.78"):
        img = _qr_image(url)
        side = img.drawWidth / mm
        assert 34 <= side <= 46          # código de 31 mm más el margen
