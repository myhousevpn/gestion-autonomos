"""Inmuebles en alquiler: cálculo del rendimiento del capital inmobiliario."""
from datetime import date
from decimal import Decimal as D

import pytest

from app.extensions import db
from app.models import Lease, Property, RentalCarryover, RentalExpense, RentalIncome
from app.rentals import rules
from app.rentals.calculator import compute, renta_sheet
from app.rentals.routes import generate_monthly_incomes
from tests.conftest import login, make_user


def _prop(user, **kw):
    data = dict(user_id=user.id, alias="Piso Mayor", use="vivienda", urban=True, catastral_ref="1234567AB1234C0001DE",
                postal_code="28013", ownership_pct=D("100"), acquisition_kind="onerosa",
                acquisition_date=date(2015, 3, 1), acquisition_price=D("150000"), acquisition_costs=D("12000"),
                cadastral_value=D("80000"), cadastral_building_value=D("48000"), cadastral_revised=True,
                depreciation_pct=D("3"), prior_depreciation=D("0"))
    data.update(kw)
    p = Property(**data)
    db.session.add(p)
    db.session.flush()
    return p


def _lease(p, **kw):
    data = dict(user_id=p.user_id, property_id=p.id, tenant_name="Inquilino", tenant_nif="12345678Z", kind="vivienda",
                contract_date=date(2024, 1, 15), start_date=date(2024, 2, 1), monthly_rent=D("900"),
                vat_rate=D(0), withholding_rate=D(0), price_limit="sin_limite")
    data.update(kw)
    lz = Lease(**data)
    db.session.add(lz)
    db.session.flush()
    return lz


def _exp(p, d, cat, amount, alloc=None, **kw):
    db.session.add(RentalExpense(user_id=p.user_id, property_id=p.id, date=d, category=cat, amount=D(amount),
                                 allocation=alloc or rules.CATEGORIES[cat].allocation, **kw))


def _incomes(lz, year):
    n = generate_monthly_incomes(lz, year)
    db.session.flush()
    db.session.expire_all()
    return n


@pytest.fixture()
def piso(app, user):
    p = _prop(user)
    lz = _lease(p)
    for y in (2024, 2025, 2026):
        _incomes(lz, y)
    for y in (2025, 2026):
        _exp(p, date(y, 6, 1), "tributos", "600")
        _exp(p, date(y, 1, 1), "comunidad", "1200")
        _exp(p, date(y, 3, 1), "seguros", "300")
    _exp(p, date(2025, 12, 31), "intereses", "3000")
    _exp(p, date(2025, 9, 10), "reparacion", "8500")
    _exp(p, date(2026, 12, 31), "intereses", "2800")
    db.session.commit()
    return db.session.get(Property, p.id)


def test_monthly_incomes_prorated_and_idempotent(app, user):
    p = _prop(user)
    lz = _lease(p, start_date=date(2025, 3, 16), end_date=date(2025, 6, 10))
    assert _incomes(lz, 2025) == 4
    amounts = sorted((i.date, i.amount) for i in db.session.get(Property, p.id).incomes)
    assert amounts[0] == (date(2025, 3, 16), D("464.52"))   # 16/31 de 900
    assert amounts[1][1] == D("900.00") and amounts[2][1] == D("900.00")
    assert amounts[3] == (date(2025, 6, 1), D("300.00"))    # 10/30 de 900
    assert _incomes(lz, 2025) == 0                          # no duplica


def test_limit_interest_repairs_and_carryover(piso):
    r = compute(piso, 2025)
    assert r.days_rented == 365 and r.income == D("10800.00")
    assert r.limited_current == {"intereses": D("3000.00"), "reparacion": D("8500.00")}
    assert r.limited_applied_current == D("10800.00")           # límite: ingresos íntegros
    assert r.pending_left == {2025: D("700.00")}
    assert r.general == {"tributos": D("600.00"), "comunidad": D("1200.00"), "seguros": D("300.00")}
    # amortización: mayor de (162.000 × 48/80 = 97.200) y valor catastral construcción 48.000 → 3 %
    assert r.depreciation_building == D("2916.00")
    assert r.net == D("-5016.00")
    assert r.reduction == 0 and r.reduced_net == D("-5016.00")   # sin reducción si es negativo
    assert r.imputed_days == 0

    r26 = compute(piso, 2026)
    assert r26.limited_applied_current == D("2800.00")
    assert r26.pending_applied == {2025: D("700.00")}           # primero el año, después pendientes
    assert r26.pending_left == {}
    assert r26.net == D("2284.00")                              # 10.800 − 3.500 − 2.100 − 2.916
    assert r26.leases[0].pct == D("50") and r26.reduction == D("1142.00")
    assert r26.reduced_net == D("1142.00")


def test_partial_year_and_imputation(piso):
    r = compute(piso, 2024)                                     # bisiesto, alquilado desde el 1 de febrero
    assert r.days_year == 366 and r.days_rented == 335 and r.imputed_days == 31
    assert r.depreciation_building == D("2669.02")              # 97.200 × 3 % × 335/366
    assert r.imputed_income == D("74.54")                       # 80.000 × 1,1 % × 31/366
    piso.cadastral_revised = False
    assert compute(piso, 2024).imputed_income == D("135.52")    # 2 %


def test_ownership_share_and_sheet(piso):
    piso.ownership_pct = D("50")
    r = compute(piso, 2026)
    assert r.income == D("5400.00") and r.income_total == D("10800.00")
    assert r.net == D("1142.00") and r.reduction == D("571.00")
    labels = {row["label"]: row for row in renta_sheet(r)}
    assert labels["Ingresos íntegros computables"]["value"] == D("5400.00")
    assert labels["% de titularidad"]["kind"] == "pct"
    assert "Rendimiento neto reducido" in labels


def test_manual_example_figures(app, user):
    """Cifras del caso práctico del Manual de Renta de la AEAT: amortización 3 % de 66.228,60 = 1.986,86;
    muebles 10 % de 8.500 = 850; reducción 90 % de 3.287,09 = 2.958,38 → 328,71."""
    p = _prop(user, acquisition_price=D("1000"), acquisition_costs=D("0"), cadastral_value=D("100000"),
              cadastral_building_value=D("66228.60"))
    lz = _lease(p, contract_date=date(2024, 6, 1), start_date=date(2025, 1, 1), tense_zone=True,
                previous_rent=D("1000"), monthly_rent=D("900"))
    _exp(p, date(2024, 12, 1), "mobiliario", "8500")
    db.session.add(RentalIncome(user_id=user.id, property_id=p.id, lease_id=lz.id, date=date(2025, 1, 1),
                                concept="renta", amount=D("6123.95"), collected=True))
    db.session.commit()
    r = compute(db.session.get(Property, p.id), 2025)
    assert r.depreciation_building == D("1986.86")
    assert r.depreciation_furniture == D("850.00")
    assert r.net == D("3287.09")
    assert r.leases[0].pct == D("90")
    assert r.reduction == D("2958.38") and r.reduced_net == D("328.71")


def test_related_party_minimum(app, user):
    p = _prop(user)
    lz = _lease(p, related_party=True, monthly_rent=D("100"), contract_date=date(2022, 1, 1),
                start_date=date(2022, 1, 1))
    _incomes(lz, 2025)
    db.session.commit()
    r = compute(db.session.get(Property, p.id), 2025)
    # neto 1.200 − 2.916 < 0 → se declara el mínimo: 1,1 % × 80.000 = 880
    assert r.leases[0].minimum == D("880.00") and r.reduced_net == D("880.00")


def test_improvement_and_furniture_depreciation(app, user):
    p = _prop(user)
    lz = _lease(p, contract_date=date(2025, 1, 1), start_date=date(2025, 1, 1))
    _incomes(lz, 2025)
    _exp(p, date(2025, 7, 2), "mejora", "10000")                 # 183 días alquilados desde la obra
    _exp(p, date(2025, 7, 2), "mobiliario", "3650")
    _exp(p, date(2025, 5, 5), "no_deducible", "500")
    db.session.commit()
    r = compute(db.session.get(Property, p.id), 2025)
    assert r.depreciation_improvements == D("150.41")            # 10.000 × 3 % × 183/365
    assert r.depreciation_furniture == D("183.00")               # 3.650 × 10 % × 183/365
    assert r.non_deductible == D("500.00")
    assert "mejora" not in r.general and "mobiliario" not in r.general


def test_vacant_period_expenses_not_deductible(app, user):
    p = _prop(user)
    lz = _lease(p, contract_date=date(2025, 7, 1), start_date=date(2025, 7, 1))
    _incomes(lz, 2025)
    _exp(p, date(2025, 3, 1), "suministros", "100", "fecha")      # mes vacío → no
    _exp(p, date(2025, 8, 1), "suministros", "100", "fecha")      # mes alquilado → sí
    _exp(p, date(2025, 1, 10), "tributos", "730", "anual")        # IBI: 184/365
    db.session.commit()
    r = compute(db.session.get(Property, p.id), 2025)
    assert r.days_rented == 184
    assert r.general["suministros"] == D("100.00")
    assert r.general["tributos"] == D("368.00")


def test_pre_rental_repairs_carry_forward_and_expire(app, user):
    p = _prop(user)
    _exp(p, date(2025, 5, 1), "reparacion", "4000")               # sin alquilar en 2025
    db.session.add(RentalCarryover(user_id=user.id, property_id=p.id, origin_year=2020, amount=D("999")))
    lz = _lease(p, contract_date=date(2026, 1, 1), start_date=date(2026, 1, 1), monthly_rent=D("500"))
    _incomes(lz, 2026)
    db.session.commit()
    r25 = compute(db.session.get(Property, p.id), 2025)
    assert r25.pending_left.get(2025) == D("4000.00")
    r26 = compute(db.session.get(Property, p.id), 2026)
    assert r26.pending_applied == {2025: D("4000.00")}
    assert 2020 not in r26.pending_applied                       # 2020 caducó (solo hasta 2024)
    assert r26.pending_expired == {} and r25.pending_expired == {2020: D("999.00")}


@pytest.mark.parametrize("kw,expected", [
    (dict(contract_date=date(2023, 5, 25)), 60),
    (dict(contract_date=date(2024, 1, 1)), 50),
    (dict(contract_date=date(2024, 1, 1), tense_zone=True, previous_rent=D("1000"), monthly_rent=D("940")), 90),
    (dict(contract_date=date(2024, 1, 1), tense_zone=True, previous_rent=D("1000"), monthly_rent=D("960")), 50),
    (dict(contract_date=date(2024, 1, 1), first_rental=True, tense_zone=True, young_tenant=True), 70),
    (dict(contract_date=date(2024, 1, 1), social_rental=True), 70),
    (dict(contract_date=date(2024, 1, 1), rehabilitated=True), 60),
    (dict(contract_date=date(2026, 12, 1), previous_rent=D("1000"), monthly_rent=D("900"), renewal_same_tenant=True), 100),
    (dict(contract_date=date(2026, 12, 1), previous_rent=D("1000"), monthly_rent=D("900"), price_limit="debajo"), 100),
    (dict(contract_date=date(2026, 12, 1), previous_rent=D("1000"), monthly_rent=D("900"), tense_zone=True,
          young_tenant=True), 95),
    (dict(contract_date=date(2026, 12, 1), previous_rent=D("1000"), monthly_rent=D("900"), tense_zone=True), 90),
    (dict(contract_date=date(2026, 12, 1), previous_rent=D("1000"), monthly_rent=D("900"), young_tenant=True), 85),
    (dict(contract_date=date(2026, 12, 1), previous_rent=D("1000"), monthly_rent=D("900")), 70),
    (dict(contract_date=date(2026, 12, 1), previous_rent=D("1000"), monthly_rent=D("1000")), 50),
    (dict(contract_date=date(2026, 12, 1), previous_rent=D("1000"), monthly_rent=D("1050")), 40),
    (dict(contract_date=date(2026, 12, 1), previous_rent=D("1000"), monthly_rent=D("1080")), 30),
    (dict(contract_date=date(2026, 12, 1), previous_rent=D("1000"), monthly_rent=D("1150")), 25),
    (dict(contract_date=date(2026, 12, 1), previous_rent=D("1000"), monthly_rent=D("1200")), 20),
    (dict(contract_date=date(2026, 12, 1), previous_rent=D("1000"), monthly_rent=D("1300")), 15),
    (dict(contract_date=date(2026, 12, 1), first_rental=True, price_limit="debajo"), 100),
    (dict(contract_date=date(2026, 12, 1), first_rental=True, tense_zone=True), 90),
    # renta igual o superior al límite: 95/90/85 % si hay zona tensionada o inquilino joven (art. 23.2.b 2.º-4.º
    # «cuando no dándose el requisito» de estar por debajo del límite) y 50 % si no (5.º); se aplica la mayor
    (dict(contract_date=date(2026, 12, 1), first_rental=True, price_limit="igual_superior", tense_zone=True), 90),
    (dict(contract_date=date(2026, 12, 1), first_rental=True, price_limit="igual_superior", tense_zone=True,
          young_tenant=True), 95),
    (dict(contract_date=date(2026, 12, 1), first_rental=True, price_limit="igual_superior", young_tenant=True), 85),
    (dict(contract_date=date(2026, 12, 1), first_rental=True, price_limit="igual_superior"), 50),
    (dict(contract_date=date(2026, 12, 1), first_rental=True), 50),
    (dict(contract_date=date(2026, 12, 1), first_rental=True, price_limit="debajo", large_holder=True), 0),
    (dict(contract_date=date(2026, 12, 1), large_holder=True, social_rental=True, rehabilitated=True), 70),
    (dict(contract_date=date(2026, 12, 1)), 0),
    (dict(contract_date=date(2026, 12, 1), kind="temporada", first_rental=True, price_limit="debajo"), 0),
    (dict(contract_date=date(2026, 12, 1), first_rental=True, reduction_override=D("33")), 33),
])
def test_reduction_rules(app, user, kw, expected):
    p = _prop(user)
    lz = _lease(p, **kw)
    assert rules.contract_reduction(lz, p).pct == D(expected)


def test_local_has_no_reduction_but_withholding(app, user):
    p = _prop(user, use="local")
    lz = _lease(p, kind="local", withholding_rate=D("19"), contract_date=date(2025, 1, 1), start_date=date(2025, 1, 1),
                monthly_rent=D("1000"))
    _incomes(lz, 2025)
    db.session.commit()
    r = compute(db.session.get(Property, p.id), 2025)
    assert r.reduction == 0 and r.withholding == D("2280.00")


def test_tacit_extension_weighted(app, user):
    p = _prop(user)
    lz = _lease(p, contract_date=date(2022, 1, 1), start_date=date(2022, 1, 1), monthly_rent=D("1000"),
                tacit_extension_from=date(2027, 1, 1))
    _incomes(lz, 2027)
    db.session.commit()
    r = compute(db.session.get(Property, p.id), 2027)
    assert r.leases[0].pct == D("80.00")                          # todo el año en prórroga: 80 % > 60 %
    lz.tacit_extension_from = date(2027, 7, 2)
    r = compute(db.session.get(Property, p.id), 2027)
    assert r.leases[0].pct == D("70.03")                          # 182 días al 60 % y 183 al 80 %


def test_guide_lists_every_category():
    g = rules.guide_dict()
    keys = {c["categoria"] for k in ("deducibles_con_limite", "deducibles", "amortizables", "no_deducibles")
            for c in g[k]}
    assert keys == set(rules.CATEGORIES)
    assert any("4 años" in r for r in g["reglas_generales"])


# --- Pantallas ---------------------------------------------------------------
def test_screens_end_to_end(auth_client, user):
    c = auth_client
    assert c.get("/inmuebles/").status_code == 200
    r = c.post("/inmuebles/nuevo", data={
        "alias": "Piso Sol", "use": "vivienda", "urban": "1", "catastral_ref": "1234567ab1234c0001de",
        "postal_code": "28013", "ownership_pct": "100", "acquisition_kind": "onerosa",
        "acquisition_date": "2015-03-01", "acquisition_price": "150.000,00", "acquisition_costs": "12000",
        "cadastral_value": "80000", "cadastral_building_value": "48000", "cadastral_revised": "on",
        "depreciation_pct": "3"})
    assert r.status_code == 302
    p = Property.query.filter_by(user_id=user.id).one()
    assert p.catastral_ref == "1234567AB1234C0001DE" and p.acquisition_price == D("150000.00")
    r = c.post(f"/inmuebles/{p.id}/contratos/nuevo", data={
        "tenant_name": "Laura", "tenant_nif": "12345678Z", "kind": "vivienda", "contract_date": "2025-01-01",
        "start_date": "2025-01-01", "monthly_rent": "900", "vat_rate": "0", "withholding_rate": "0",
        "price_limit": "sin_limite"})
    assert r.status_code == 302
    lz = Lease.query.one()
    assert c.post(f"/inmuebles/contratos/{lz.id}/generar-rentas?ejercicio=2025").status_code == 302
    assert RentalIncome.query.count() == 12
    r = c.post(f"/inmuebles/{p.id}/gastos/nuevo", data={
        "category": "tributos", "date": "2025-06-01", "amount": "600", "allocation": "anual"})
    assert r.status_code == 302
    page = c.get(f"/inmuebles/{p.id}?ejercicio=2025").get_data(as_text=True)
    assert "Ficha para Renta WEB" in page and "10.800,00" in page
    for tab in ("contratos", "ingresos", "gastos", "pendientes"):
        assert c.get(f"/inmuebles/{p.id}?ejercicio=2025&tab={tab}").status_code == 200
    csv = c.get(f"/inmuebles/{p.id}/ficha.csv?ejercicio=2025")
    assert csv.status_code == 200 and "Ingresos íntegros computables;10800,00" in csv.get_data(as_text=True)
    assert c.get("/inmuebles/guia-gastos").status_code == 200
    assert c.get(f"/inmuebles/{p.id}/gastos/nuevo?categoria=reparacion").status_code == 200
    # Validación: no guarda importes negativos ni NIF erróneos, y conserva lo tecleado
    r = c.post(f"/inmuebles/{p.id}/gastos/nuevo", data={"category": "tributos", "date": "2025-06-01",
                                                         "amount": "-5", "provider_nif": "12345678A"})
    assert r.status_code == 200 and RentalExpense.query.count() == 1
    r = c.post(f"/inmuebles/contratos/{lz.id}/editar", data={"tenant_name": "", "contract_date": "2025-01-01"})
    assert r.status_code == 200
    db.session.expire_all()
    assert Lease.query.one().tenant_name == "Laura"


def test_other_users_cannot_see_properties(app, client, user):
    p = _prop(user)
    db.session.commit()
    other = make_user("otro@example.com")
    login(client, other, app)
    assert client.get(f"/inmuebles/{p.id}").status_code == 404
    assert client.post(f"/inmuebles/{p.id}/eliminar").status_code == 404
    assert "Piso Mayor" not in client.get("/inmuebles/").get_data(as_text=True)


# --- MCP -----------------------------------------------------------------------
def test_mcp_rental_tools(client, app):
    import base64

    from app.models import ApiToken

    u = make_user("mcpinm@x.es")
    tok, raw = ApiToken.generate(u.id, "t")
    db.session.add(tok)
    db.session.commit()

    def call(name, args):
        r = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                      "params": {"name": name, "arguments": args}},
                        headers={"Authorization": f"Bearer {raw}"})
        return r.json["result"]

    names = {t["name"] for t in client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                                            headers={"Authorization": f"Bearer {raw}"}).json["result"]["tools"]}
    assert {"listar_inmuebles", "calcular_rendimiento_alquiler", "guia_gastos_alquiler", "guardar_inmueble",
            "guardar_contrato_alquiler", "generar_rentas_alquiler", "registrar_ingreso_inmueble",
            "registrar_gasto_inmueble"} <= names
    res = call("guardar_inmueble", {"nombre": "Piso", "referencia_catastral": "1234567AB1234C0001DE",
                                    "titularidad_pct": 50, "precio_adquisicion": 150000, "gastos_adquisicion": 12000,
                                    "valor_catastral": 80000, "valor_catastral_construccion": 48000,
                                    "fecha_adquisicion": "2015-03-01"})
    assert not res["isError"], res
    pid = res["structuredContent"]["inmueble_id"]
    res = call("guardar_contrato_alquiler", {"inmueble_id": pid, "arrendatario": "Laura", "nif_arrendatario": "12345678Z",
                                    "fecha_contrato": "2025-01-01", "renta_mensual": 900,
                                    "generar_rentas_ejercicio": 2025})
    assert not res["isError"], res
    assert res["structuredContent"]["mensualidades_creadas"] == 12
    assert res["structuredContent"]["contrato"]["reduccion_sugerida_pct"] == 50.0
    res = call("registrar_gasto_inmueble", {"inmueble_id": pid, "categoria": "tributos", "importe": 600,
                                            "fecha": "2025-06-01", "nombre_fichero": "ibi.pdf",
                                            "contenido_base64": base64.b64encode(b"%PDF-1.4 test").decode()})
    assert not res["isError"], res
    assert res["structuredContent"]["deducible"] and res["structuredContent"]["documento"]
    res = call("registrar_gasto_inmueble", {"inmueble_id": pid, "categoria": "tributos", "importe": -3})
    assert res["isError"]
    res = call("calcular_rendimiento_alquiler", {"inmueble_id": pid, "ejercicio": 2025})
    assert not res["isError"], res
    data = res["structuredContent"]["inmuebles"][0]
    assert data["ingresos_integros"] == 5400.0                     # 50 % de 10.800
    assert data["otros_gastos"]["tributos"] == 300.0
    assert any(row["dato"] == "Rendimiento neto reducido" for row in data["ficha_renta_web"])
    assert call("guia_gastos_alquiler", {})["structuredContent"]["deducibles_con_limite"]
    assert call("listar_inmuebles", {"ejercicio": 2025})["structuredContent"]["inmuebles"][0]["id"] == pid
    # Aislamiento entre usuarios
    other = make_user("x2@x.es")
    p2 = Property(user_id=other.id, alias="Ajeno")
    db.session.add(p2)
    db.session.commit()
    assert call("calcular_rendimiento_alquiler", {"inmueble_id": p2.id})["isError"]
    assert call("registrar_gasto_inmueble", {"inmueble_id": p2.id, "categoria": "otros", "importe": 1})["isError"]
