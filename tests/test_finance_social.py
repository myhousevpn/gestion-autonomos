"""Mis gastos (finanzas personales con etiqueta fiscal) y Seguridad Social."""
import base64
from datetime import date
from decimal import Decimal as D

import pytest

from app.extensions import db
from app.finance import rules as frules
from app.finance.services import FinanceError, classify, import_received_invoices, overview
from app.models import (ApiToken, Invoice, InvoiceLine, PersonalExpense, Property, RentalExpense,
                        SocialSecurityPayment, SocialSecurityProfile)
from app.social import rules as srules
from app.social.services import estimate_regularization, generate_year, get_profile, mark_paid
from app.stats import totals_between
from tests.conftest import make_user
from freezegun import freeze_time

PDF = b"%PDF-1.4 ticket"


def _issued(user, d, base):
    inv = Invoice(user_id=user.id, direction="emitida", status="emitida", number=f"F{d:%m%d}", issue_date=d,
                  year=d.year, category="servicios", contact_name="Cliente", contact_nif="B12345674",
                  operation_kind="nacional")
    inv.lines.append(InvoiceLine(position=0, description="Servicio", quantity=D(1), unit_price=D(base),
                                 vat_rate=D(21)))
    inv.recompute_totals()
    db.session.add(inv)
    return inv


# --- Reglas de cotización ---------------------------------------------------------
@pytest.mark.parametrize("income,index", [(D("0"), 0), (D("670"), 0), (D("670.01"), 1), (D("1166.69"), 2),
                                          (D("1166.70"), 3), (D("1700"), 5), (D("4050"), 12), (D("6000"), 13),
                                          (D("6000.01"), 14)])
def test_tramos_2026(income, index):
    assert srules.tramo_for(income, 2026).index == index


def test_rates_and_dates_2026():
    yr = srules.year_rules(2026)
    assert yr.rate == D("31.50") and yr.max_base == D("5101.20") and yr.flat_rate == D("88.64")
    assert srules.monthly_fee(D("950.98"), 2026) == D("299.56")       # 950,98 × 31,5 %
    assert srules.monthly_fee(D("653.59"), 2026) == D("205.88")
    assert srules.tramos(2026)[-1].max_base == D("5101.20")
    assert srules.year_rules(2025).rate == D("31.40") and srules.year_rules(2025).max_base == D("4909.50")
    assert not srules.year_rules(2027).official
    assert srules.last_business_day(2026, 5) == date(2026, 5, 29)     # 31 de mayo es domingo
    assert srules.last_business_day(2026, 10) == date(2026, 10, 30)   # 31 de octubre es sábado
    assert srules.next_base_change(date(2026, 12, 14)) == (date(2026, 12, 31), date(2027, 1, 1))
    assert srules.next_base_change(date(2026, 3, 5)) == (date(2026, 4, 30), date(2026, 5, 1))
    assert srules.computable_income(D("20000"), D("3600"), "persona_fisica") == D("21948.00")
    assert srules.computable_income(D("20000"), D("3600"), "societario") == D("22892.00")


# --- Cuotas ---------------------------------------------------------------------
def test_generate_year_prorates_and_flat_rate(app, user):
    p = get_profile(user.id)
    p.start_date = date(2026, 3, 16)
    p.expected_monthly_income = D("1500")
    db.session.commit()
    assert generate_year(user.id, 2026) == 10
    pays = {x.month: x for x in SocialSecurityPayment.query.filter_by(user_id=user.id, year=2026)}
    assert set(pays) == set(range(3, 13))
    assert pays[4].base == D("960.78") and pays[4].amount == D("302.65")
    assert pays[3].amount == D("156.21")                                # 16 de 31 días
    assert pays[5].due_date == date(2026, 5, 29)
    p.flat_rate_start, p.flat_rate_months = date(2026, 3, 16), 12
    db.session.commit()
    generate_year(user.id, 2026)
    pays = {x.month: x for x in SocialSecurityPayment.query.filter_by(user_id=user.id, year=2026)}
    assert pays[4].amount == D("88.64") and pays[3].amount == D("45.75")
    # Los societarios cotizan como mínimo por su base propia
    p.flat_rate_months, p.kind = 0, "societario"
    db.session.commit()
    generate_year(user.id, 2026)
    assert SocialSecurityPayment.query.filter_by(user_id=user.id, year=2026, month=6).one().base == D("1424.40")  # base mínima del grupo 7 (art. 308.1.a regla 4.ª LGSS)


def test_mark_paid_registers_deductible_expense_once(app, user):
    p = get_profile(user.id)
    p.start_date = date(2026, 1, 1)
    p.chosen_base = D("1000")
    db.session.commit()
    generate_year(user.id, 2026)
    pay = SocialSecurityPayment.query.filter_by(user_id=user.id, year=2026, month=2).one()
    before = totals_between(user.id, date(2026, 1, 1), date(2026, 12, 31))["expenses"]
    mark_paid(user, pay, date(2026, 2, 27))
    inv = db.session.get(Invoice, pay.invoice_id)
    assert inv.category == "seguridad_social" and inv.total == D("315.00") and inv.vat_total == 0
    assert totals_between(user.id, date(2026, 1, 1), date(2026, 12, 31))["expenses"] == before + D("315.00")
    e = db.session.get(PersonalExpense, pay.personal_expense_id)
    assert e.fiscal_status == "actividad" and e.invoice_id == inv.id and e.category == "cuota_autonomos"
    # Un movimiento de la ficha de facturas no se duplica al importarlo en Mis gastos
    assert import_received_invoices(user.id) == 0
    # Si el usuario ya tenía la cuota como factura recibida, se enlaza en vez de duplicarla
    pay3 = SocialSecurityPayment.query.filter_by(user_id=user.id, year=2026, month=3).one()
    manual = Invoice(user_id=user.id, direction="recibida", status="registrada", number="TGSS-03",
                     issue_date=date(2026, 3, 31), year=2026, category="seguridad_social", contact_name="TGSS")
    manual.lines.append(InvoiceLine(position=0, description="Cuota", quantity=D(1), unit_price=D("315"),
                                    vat_rate=D(0)))
    manual.recompute_totals()
    db.session.add(manual)
    db.session.commit()
    mark_paid(user, pay3)
    assert pay3.invoice_id == manual.id


def test_regularization_estimate(app, user):
    p = get_profile(user.id)
    p.start_date = date(2024, 6, 1)
    p.chosen_base = D("960.78")
    db.session.commit()
    generate_year(user.id, 2025)
    for m in range(1, 13):
        _issued(user, date(2025, m, 10), "2500")
    db.session.commit()
    for pay in SocialSecurityPayment.query.filter_by(user_id=user.id, year=2025):
        mark_paid(user, pay)
    reg = estimate_regularization(user.id, 2025, today=date(2026, 6, 1))
    fee = srules.monthly_fee(D("960.78"), 2025)
    assert reg.fees_paid == fee * 12 and not reg.projected
    expected_monthly = srules.money((D(30000) - fee * 12 + fee * 12) * D("0.93") / 12)
    assert reg.computable_month == expected_monthly == D("2325.00")
    assert reg.tramo.index == 8 and reg.tramo.min_base == D("1274.51")   # tabla general tramo 6
    assert reg.kind == "pagar"
    assert reg.difference == srules.money((D("1274.51") - D("960.78")) * D("31.40") / 100 * 12)


# --- Mis gastos -----------------------------------------------------------------
def test_classify_rules():
    e = PersonalExpense(amount=D("100"), fiscal_status="pendiente", deductible_pct=D(0))
    classify(e, "actividad", 30, "Luz de casa: 30 % de la parte afecta", "Claude")
    assert e.deductible_amount == D("30.00") and e.classified_by == "Claude" and e.is_deductible
    classify(e, "no_deducible", 50, "Personal")
    assert e.deductible_pct == 0 and e.deductible_amount == 0
    with pytest.raises(FinanceError):
        classify(e, "actividad", 0, "x")
    with pytest.raises(FinanceError):
        classify(e, "inventado", 10)
    assert frules.suggest("alimentacion")[0] == "no_deducible"
    assert frules.suggest("cuota_autonomos")[:2] == ("actividad", 100)
    g = frules.guide_dict()
    assert {"reglas", "categorias", "requisitos_gasto_actividad"} <= set(g)


def test_overview_and_screens(auth_client, user):
    c = auth_client
    assert c.get("/gastos/").status_code == 200
    r = c.post("/gastos/nuevo", data={"concept": "Supermercado", "amount": "84,30", "date": "2026-05-04",
                                      "category": "alimentacion", "payment_method": "tarjeta",
                                      "fiscal_status": "no_deducible", "fiscal_reason": "Gasto personal",
                                      "tags": "casa, comida"})
    assert r.status_code == 302
    r = c.post("/gastos/nuevo", data={"concept": "Hosting web", "amount": "121", "date": "2026-05-06",
                                      "category": "suscripciones", "fiscal_status": "actividad",
                                      "deductible_pct": "100", "merchant": "Hosting SL", "merchant_nif": "B12345674"})
    assert r.status_code == 302
    r = c.post("/gastos/nuevo", data={"concept": "Regalo", "amount": "40", "date": "2026-05-07", "category": "otros"})
    hosting = PersonalExpense.query.filter_by(concept="Hosting web").one()
    assert hosting.classified_by == "usuario" and hosting.fiscal_status == "actividad"
    data = overview(user.id, date(2026, 1, 1), date(2026, 12, 31))
    assert data["total"] == D("245.30") and data["deductible"] == D("121.00")
    assert data["non_deductible"] == D("84.30") and data["pending_count"] == 1
    page = c.get("/gastos/?periodo=rango&desde=2026-01-01&hasta=2026-12-31").get_data(as_text=True)
    assert "Hosting web" in page and "No deducible" in page and "#casa" in page
    # Pasar a la actividad: crea la factura recibida y no la duplica en el registro
    r = c.post(f"/gastos/{hosting.id}/a-la-actividad", data={"numero": "H-77", "tipo_iva": "21",
                                                              "categoria": "software"})
    assert r.status_code == 302
    db.session.refresh(hosting)
    inv = db.session.get(Invoice, hosting.invoice_id)
    assert inv.base_total == D("100.00") and inv.vat_total == D("21.00") and inv.category == "software"
    assert import_received_invoices(user.id) == 0
    # Validaciones
    r = c.post("/gastos/nuevo", data={"concept": "", "amount": "-3", "date": "2026-05-06"})
    assert r.status_code == 200 and PersonalExpense.query.count() == 3
    csv = c.get("/gastos/exportar.csv?periodo=rango&desde=2026-01-01&hasta=2026-12-31").get_data(as_text=True)
    assert "Hosting web" in csv and "Deducible · actividad" in csv
    assert c.get("/gastos/guia").status_code == 200
    assert c.get(f"/gastos/{hosting.id}/editar").status_code == 200


def test_expense_to_rental_property(auth_client, user):
    p = Property(user_id=user.id, alias="Piso", ownership_pct=D(100))
    db.session.add(p)
    e = PersonalExpense(user_id=user.id, date=date(2026, 6, 1), amount=D("412.60"), concept="IBI piso",
                        category="inmueble_alquilado", fiscal_status="pendiente", deductible_pct=D(0))
    db.session.add(e)
    db.session.commit()
    auth_client.post(f"/gastos/{e.id}/clasificar", data={"fiscal_status": "alquiler", "deductible_pct": "100"})
    r = auth_client.post(f"/gastos/{e.id}/al-inmueble", data={"property_id": p.id, "rental_category": "tributos"})
    assert r.status_code == 302
    rexp = RentalExpense.query.one()
    assert rexp.amount == D("412.60") and rexp.category == "tributos" and rexp.allocation == "anual"


@freeze_time("2026-06-15 10:00:00")  # usa «hoy»: se fija para que no dependa del año en que se ejecute
def test_social_screens(auth_client, user):
    c = auth_client
    assert c.get("/seguridad-social/").status_code == 200
    assert c.get("/seguridad-social/tramites").status_code == 200
    r = c.post("/seguridad-social/perfil", data={"kind": "persona_fisica", "start_date": "2026-01-01",
                                                  "expected_monthly_income": "1500", "chosen_base": "5000",
                                                  "direct_debit": "on", "register_as_expense": "on"})
    assert r.status_code == 200 and "base debe estar entre" in r.get_data(as_text=True)
    r = c.post("/seguridad-social/perfil", data={"kind": "persona_fisica", "start_date": "2026-01-01",
                                                  "expected_monthly_income": "1500", "direct_debit": "on",
                                                  "register_as_expense": "on"})
    assert r.status_code == 302
    assert SocialSecurityPayment.query.filter_by(user_id=user.id, year=2026).count() == 12
    page = c.get("/seguridad-social/?ejercicio=2026").get_data(as_text=True)
    assert "302,65" in page and "Regularización" in page
    pay = SocialSecurityPayment.query.filter_by(user_id=user.id, year=2026, month=1).one()
    r = c.post(f"/seguridad-social/pagos/{pay.id}", data={"amount": "302,65", "due_date": "2026-01-30",
                                                          "paid_date": "2026-01-30", "action": "pay"})
    assert r.status_code == 302
    db.session.refresh(pay)
    assert pay.status == "pagada" and pay.invoice_id
    cal = c.get("/calendario?anio=2026&mes=3").get_data(as_text=True)
    assert "Cuota autónomos 03/2026" in cal
    ics = c.get("/calendario.ics").get_data(as_text=True)
    assert "Cuota autónomos" in ics
    home = c.get("/inicio").get_data(as_text=True)
    assert "Mis gastos" in home and "Seguridad Social" in home


@freeze_time("2026-06-15 10:00:00")  # usa «hoy»: se fija para que no dependa del año en que se ejecute
def test_mcp_finance_and_social(client, app):
    u = make_user("ia@x.es")
    tok, raw = ApiToken.generate(u.id, "Grok")
    db.session.add(tok)
    db.session.commit()

    def call(name, args):
        r = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                      "params": {"name": name, "arguments": args}},
                        headers={"Authorization": f"Bearer {raw}"})
        return r.json["result"]

    assert call("guia_deducibilidad", {})["structuredContent"]["reglas"]
    res = call("registrar_gasto", {"importe": 23.5, "concepto": "Menú del día con cliente en Valencia",
                                   "comercio": "Bar Pepe", "categoria": "restauracion", "clasificacion": "actividad",
                                   "porcentaje_deducible": 100, "asistente": "Grok", "fecha": "2026-05-04",
                                   "motivo": "Dieta en desplazamiento profesional pagada con tarjeta (< 26,67 €).",
                                   "nombre_fichero": "ticket.pdf",
                                   "contenido_base64": base64.b64encode(PDF).decode()})
    assert not res["isError"], res
    g = res["structuredContent"]["gasto"]
    assert g["clasificacion"] == "actividad" and g["clasificado_por"] == "Grok" and g["documento"]
    assert any("número de factura" in n for n in res["structuredContent"]["notas"])
    res = call("registrar_gasto", {"importe": 10, "concepto": "Cine", "clasificacion": "no_deducible"})
    assert res["isError"]                                     # falta el motivo
    res = call("registrar_gastos", {"asistente": "Claude", "gastos": [
        {"importe": 55.2, "concepto": "Supermercado", "categoria": "alimentacion", "clasificacion": "no_deducible",
         "motivo": "Gasto personal"},
        {"importe": 60.5, "concepto": "Fibra de casa", "categoria": "suministros_hogar", "clasificacion": "actividad",
         "porcentaje_deducible": 6, "motivo": "30 % de la parte afecta (20 % de la vivienda)",
         "numero_factura": "FIB-1", "tipo_iva": 21, "comercio": "Teleco SA", "nif_comercio": "A12345674"},
        {"importe": -1, "concepto": "Mal"},
        {"importe": 12, "concepto": "Algo dudoso"}]})
    sc = res["structuredContent"]
    assert sc["registrados"] == 3 and len(sc["errores"]) == 1 and sc["errores"][0]["posicion"] == 2
    fibra = PersonalExpense.query.filter_by(concept="Fibra de casa").one()
    assert fibra.invoice_id and db.session.get(Invoice, fibra.invoice_id).deductible_pct == D("6")
    pend = call("listar_gastos", {"clasificacion": "pendiente"})["structuredContent"]["gastos"]
    assert len(pend) == 1
    res = call("clasificar_gasto", {"id": pend[0]["id"], "clasificacion": "no_deducible", "motivo": "Personal",
                                    "asistente": "Claude"})
    assert res["structuredContent"]["gasto"]["clasificado_por"] == "Claude"
    s = call("resumen_finanzas", {"desde": "2026-01-01", "hasta": "2026-12-31"})["structuredContent"]
    assert s["sin_clasificar"]["numero"] == 0 and s["total_gastado"] == 151.2
    assert call("seguridad_social", {})["structuredContent"]["configurado"] is False
    prof = SocialSecurityProfile.query.filter_by(user_id=u.id).one()
    prof.start_date, prof.expected_monthly_income = date(2026, 1, 1), D("2000")
    db.session.commit()
    ss = call("seguridad_social", {"ejercicio": 2026})["structuredContent"]
    assert len(ss["cuotas"]) == 12 and ss["cuotas"][0]["base"] == 1209.15 and ss["tramites"]
    res = call("registrar_pago_seguridad_social", {"anio": 2026, "mes": 1, "fecha_pago": "2026-01-30"})
    assert not res["isError"] and res["structuredContent"]["registrado_como_gasto"]
    assert call("registrar_pago_seguridad_social", {"anio": 2026, "mes": 1})["isError"]   # ya pagada
    res = call("registrar_pago_seguridad_social", {"anio": 2026, "mes": 6, "tipo": "recargo", "importe": 30})
    assert not res["isError"]
    assert PersonalExpense.query.filter_by(user_id=u.id, concept="Recargo").one().fiscal_status == "no_deducible"
    # Aislamiento entre usuarios
    other = make_user("otro2@x.es")
    foreign = PersonalExpense(user_id=other.id, date=date(2026, 1, 1), amount=D(1), concept="x",
                              fiscal_status="pendiente", deductible_pct=D(0))
    db.session.add(foreign)
    db.session.commit()
    assert call("clasificar_gasto", {"id": foreign.id, "clasificacion": "no_deducible", "motivo": "x"})["isError"]
