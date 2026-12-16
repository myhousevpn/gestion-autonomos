"""Contabilidad (PGC de pymes): asientos automáticos, plantillas, libros, cuentas anuales, cierre y cuadre."""
import json
from datetime import date, datetime
from decimal import Decimal as D

import pytest

from app.accounting import engine, exports, pgc, reports
from app.bio.routes import apply_bio, get_profile
from app.extensions import db
from app.fiscal.calculators import calc_200, calc_202
from app.models import ApiToken, Contact, Invoice, InvoiceLine, JournalEntry, TaxFiling
from tests.conftest import make_user

EMPRESA = {"situacion": "empresa", "actividad": "Consultoría", "tipo_actividad": "profesional", "clientes": "empresas",
           "comunidad_autonoma": "MD", "forma_juridica": "sl", "cifra_negocios_anterior": "300000",
           "cuota_200_positiva": "on", "operaciones_347": "on"}


def _empresa(user):
    p = get_profile(user.id)
    assert apply_bio(p, dict(EMPRESA)) == []
    db.session.commit()
    return p


def _contact(user, name, nif):
    c = Contact(user_id=user.id, kind="ambos", name=name, nif=nif)
    db.session.add(c)
    db.session.commit()
    return c


def _inv(user, direction, day, base, vat=21, irpf=0, contact=None, paid=None, category=None, **kw):
    inv = Invoice(user_id=user.id, direction=direction, status="pagada" if paid else
                  ("emitida" if direction == "emitida" else "registrada"), number=kw.pop("number", f"N-{day}-{base}"),
                  issue_date=day, year=day.year, contact_id=contact.id if contact else None,
                  contact_name=contact.name if contact else "Varios", contact_nif=contact.nif if contact else None,
                  category=category or ("servicios" if direction == "emitida" else "otros"), irpf_rate=D(irpf),
                  paid_date=paid, **kw)
    inv.lines.append(InvoiceLine(position=0, description=kw.get("concept") or "Servicio", quantity=D(1),
                                 unit_price=D(base), vat_rate=D(vat)))
    inv.recompute_totals()
    db.session.add(inv)
    db.session.commit()
    return inv


def _lines(entry):
    return {(ln.account, float(ln.debit), float(ln.credit)) for ln in entry.lines}


def test_catalogo_pgc():
    assert pgc.name_of("572") == "Bancos e instituciones de crédito c/c vista, euros"
    assert pgc.name_of("43000012") == "Clientes"
    assert pgc.is_postable("629") and not pgc.is_postable("62")
    assert pgc.balance_slot("572", D(100)) == ("A", "EFE")
    assert pgc.balance_slot("572", D(-100)) == ("P", "DEC")          # descubierto: deuda con el banco
    assert pgc.balance_slot("2817", D(-50)) == ("A", "MAT")          # amortización acumulada resta
    assert pgc.balance_slot("4750", D(-10)) == ("P", "OAC")
    assert pgc.balance_slot("551", D(-10)) == ("P", "ODC") and pgc.balance_slot("551", D(10)) == ("A", "IFC")
    assert pgc.pyg_slot("705") == "P01" and pgc.pyg_slot("640") == "P06" and pgc.pyg_slot("6300") == "P19"
    assert pgc.pyg_slot("629") == "P07" and pgc.pyg_slot("681") == "P08" and pgc.pyg_slot("662") == "P15"


def test_asiento_manual_valida(app, user):
    with pytest.raises(engine.AccountingError, match="no cuadra"):
        engine.post(user.id, date(2026, 3, 1), "Mal", [{"cuenta": "572", "debe": 100}, {"cuenta": "100", "haber": 90}])
    with pytest.raises(engine.AccountingError, match="grupo o subgrupo"):
        engine.post(user.id, date(2026, 3, 1), "Mal", [{"cuenta": "57", "debe": 100}, {"cuenta": "100", "haber": 100}])
    with pytest.raises(engine.AccountingError, match="al menos dos"):
        engine.post(user.id, date(2026, 3, 1), "Mal", [{"cuenta": "572", "debe": 100}])
    with pytest.raises(engine.AccountingError, match="no existe"):
        engine.post(user.id, date(2026, 3, 1), "Mal", [{"cuenta": "999", "debe": 1}, {"cuenta": "100", "haber": 1}])
    e = engine.post(user.id, date(2026, 3, 1), "Capital", [{"cuenta": "572", "debe": "3000"},
                                                           {"cuenta": "100", "haber": "3000"}])
    assert e.year == 2026 and e.total == D(3000)
    # Importes negativos pasan al otro lado
    e2 = engine.post(user.id, date(2026, 3, 2), "Abono", [{"cuenta": "572", "debe": "-50"},
                                                          {"cuenta": "626", "haber": "-50"}])
    assert _lines(e2) == {("572", 0.0, 50.0), ("626", 50.0, 0.0)}
    engine.save_account(user.id, "5720001", "Banco 2")
    engine.post(user.id, date(2026, 3, 3), "Traspaso", [{"cuenta": "5720001", "debe": 10}, {"cuenta": "572", "haber": 10}])
    with pytest.raises(engine.AccountingError, match="tiene apuntes"):
        engine.delete_account(user.id, "5720001")


def test_asientos_de_facturas_empresa(app, user):
    _empresa(user)
    cli, prov = _contact(user, "Cliente SA", "A28015865"), _contact(user, "Gestoría SL", "B12345678")
    inv = _inv(user, "emitida", date(2026, 2, 10), 1000, irpf=15, contact=cli, paid=date(2026, 3, 1))
    rec = _inv(user, "recibida", date(2026, 2, 12), 200, irpf=15, contact=prov, category="servicios_profesionales",
               number="G-1")
    coche = _inv(user, "recibida", date(2026, 2, 20), 1000, contact=prov, category="vehiculo", number="G-2",
                 deductible_pct=D(50))
    rep = engine.sync(user.id, 2026)
    db.session.commit()
    assert rep.created == 4
    e = JournalEntry.query.filter_by(user_id=user.id, source=f"inv:{inv.id}").one()
    party = f"430{cli.id:05d}"
    assert _lines(e) == {(party, 1060.0, 0.0), ("473", 150.0, 0.0), ("705", 0.0, 1000.0), ("477", 0.0, 210.0)}
    pay = JournalEntry.query.filter_by(user_id=user.id, source=f"pay:{inv.id}").one()
    assert _lines(pay) == {("572", 1060.0, 0.0), (party, 0.0, 1060.0)}
    r = JournalEntry.query.filter_by(user_id=user.id, source=f"inv:{rec.id}").one()
    assert _lines(r) == {("623", 200.0, 0.0), ("472", 42.0, 0.0), ("4751", 0.0, 30.0),
                         (f"410{prov.id:05d}", 0.0, 212.0)}
    c = JournalEntry.query.filter_by(user_id=user.id, source=f"inv:{coche.id}").one()
    # 50 % deducible: IVA 105 deducible; gasto 1105 = 500 deducible + 605 no deducible (base e IVA de la otra mitad)
    nd = [ln for ln in c.lines if ln.nondeductible]
    assert sum(float(ln.debit) for ln in c.lines if ln.account == "624") == 1105.0 and float(nd[0].debit) == 605.0
    # Idempotente y sigue a la factura
    assert engine.sync(user.id, 2026).changes == 0
    rec.lines[0].unit_price = D(300)
    rec.recompute_totals()
    db.session.commit()
    assert engine.sync(user.id, 2026).updated == 1
    db.session.delete(rec)
    db.session.commit()
    assert engine.sync(user.id, 2026).deleted == 1
    with pytest.raises(engine.AccountingError, match="origen"):
        engine.delete_entry(e)


def test_autonomo_parte_privada_y_titular(app, user):
    p = get_profile(user.id)
    apply_bio(p, {"situacion": "autonomo", "tipo_actividad": "profesional", "clientes": "empresas",
                  "regimen_irpf": "directa_simplificada", "comunidad_autonoma": "MD"})
    db.session.commit()
    prov = _contact(user, "Telefónica", "A82018474")
    tel = _inv(user, "recibida", date(2026, 4, 3), 100, contact=prov, category="suministros", number="T1",
               deductible_pct=D(30))
    engine.sync(user.id, 2026)
    e = JournalEntry.query.filter_by(source=f"inv:{tel.id}").one()
    # 30 % afecto: 30 de gasto y 6,30 de IVA; el 70 % (70 + 14,70) es privado → 550
    assert _lines(e) == {("628", 30.0, 0.0), ("550", 84.7, 0.0), ("472", 6.3, 0.0), (f"410{prov.id:05d}", 0.0, 121.0)}
    # Pago del 130 → titular
    f = TaxFiling(user_id=user.id, model="130", year=2026, period="1T", status="presentado", result_amount=D(200),
                  result_type="ingresar", presented_at=datetime(2026, 4, 15))
    db.session.add(f)
    db.session.commit()
    engine.sync(user.id, 2026)
    pay = JournalEntry.query.filter_by(source=f"filing:{f.id}").one()
    assert _lines(pay) == {("550", 200.0, 0.0), ("572", 0.0, 200.0)}
    assert {t.key for t in engine.templates_for(p)} >= {"retirada_titular", "aportacion_titular"}
    assert "aportacion_capital" not in {t.key for t in engine.templates_for(p)}


def test_plantillas(app, user):
    _empresa(user)
    n = engine.post_template(user.id, "nomina", date(2026, 1, 31), {"bruto": "2000", "irpf": "300",
                                                                     "ss_trabajador": "130", "ss_empresa": "640"})
    assert _lines(n) == {("640", 2000.0, 0.0), ("642", 640.0, 0.0), ("4751", 0.0, 300.0), ("476", 0.0, 770.0),
                         ("465", 0.0, 1570.0)}
    m = engine.post_template(user.id, "multa", date(2026, 2, 1), {"importe": "100"})
    assert m.lines[0].nondeductible
    p = engine.post_template(user.id, "prestamo_recibido", date(2026, 1, 5), {"importe": "10000", "largo_plazo": "8000"})
    assert _lines(p) == {("572", 10000.0, 0.0), ("170", 0.0, 8000.0), ("5200", 0.0, 2000.0)}
    with pytest.raises(engine.AccountingError):
        engine.post_template(user.id, "prestamo_recibido", date(2026, 1, 5), {"importe": "1", "largo_plazo": "8"})
    with pytest.raises(engine.AccountingError):
        engine.post_template(user.id, "no_existe", date(2026, 1, 5), {})
    for t in engine.TEMPLATES:  # todas las plantillas generan asientos que cuadran
        data = {name: "100" for name, _ in t.fields}
        if t.key == "aplicacion_resultado":
            data["perdida"] = ""
        if t.key == "nomina":
            data.update(bruto="1000")
        if t.key == "prestamo_recibido":
            data.update(largo_plazo="50")
        title, lines = engine.template_lines(t.key, data)
        assert sum(ln.debit for ln in lines) == sum(ln.credit for ln in lines), t.key


def _ejercicio_completo(user):
    _empresa(user)
    cli, prov = _contact(user, "Cliente SA", "A28015865"), _contact(user, "Tienda SL", "B87654321")
    engine.post_template(user.id, "aportacion_capital", date(2026, 1, 2), {"importe": "3000"})
    _inv(user, "emitida", date(2026, 2, 10), 40000, contact=cli, paid=date(2026, 3, 1))
    _inv(user, "emitida", date(2026, 5, 10), 20000, contact=cli)
    _inv(user, "recibida", date(2026, 2, 15), 3000, contact=prov, category="inversion", is_investment_good=True,
         number="PC-1", concept="Ordenadores portátiles", paid=date(2026, 2, 20))
    _inv(user, "recibida", date(2026, 3, 1), 6000, contact=prov, category="alquiler", number="AL-1")
    engine.post_template(user.id, "nomina", date(2026, 6, 30), {"bruto": "10000", "irpf": "1500",
                                                                 "ss_trabajador": "650", "ss_empresa": "3200"})
    engine.post_template(user.id, "multa", date(2026, 7, 1), {"importe": "200"})
    engine.sync(user.id, 2026)
    db.session.commit()
    return cli, prov


def test_ejercicio_completo_cuadra_y_cierra(app, user):
    _ejercicio_completo(user)
    uid = user.id
    for q in (1, 2):
        engine.post_vat_settlement(uid, 2026, q)
    pv = engine.vat_settlement_preview(uid, 2026, 1)
    assert pv["iva_repercutido"] == D("8400.00")
    dep = engine.depreciation_preview(uid, 2026)
    assert len(dep) == 1 and dep[0]["cuenta"] == "217" and dep[0]["porcentaje"] == D(25)
    # 3000 × 25 % × 320/365 días
    assert dep[0]["dotacion"] == D("657.53")
    engine.post_depreciation(uid, 2026)
    st = reports.income_statement(uid, 2026)
    by = {r["clave"]: r["importe"] for r in st["filas"]}
    # Ingresos 60.000 − alquiler 6.000 − personal 13.200 − multa 200 − amortización 657,53
    assert by["P01"] == D(60000) and by["P06"] == D(-13200) and by["P08"] == D("-657.53")
    assert by["RAI"] == D("39942.47")
    r200 = calc_200(uid, 2026, "0A", {"_sin_pf": "1"})
    assert r200.inputs["fuente"] == "contabilidad"
    assert r200.box("RC") == D("39942.47") and r200.box("ND") == D(200)
    assert r200.box("BI") == D("40142.47")                       # + multa no deducible
    # 2026 micro: 19 % de 40.142,47 = 7.627,07
    assert r200.box("CL") == D("7627.07")
    engine.post_corporate_tax(uid, 2026)
    st = reports.income_statement(uid, 2026)
    assert st["impuesto"] == D("-7627.07") and st["resultado"] == D("32315.40")
    bs = reports.balance_sheet(uid, 2026)
    assert bs["cuadra"], bs["diferencia"]
    tb = reports.trial_balance(uid, 2026)
    assert tb["cuadra"]
    checks = {c["titulo"]: c for c in reports.reconciliation(uid, 2026)}
    assert checks["El diario cuadra"]["ok"] and checks["El balance cuadra (activo = patrimonio neto + pasivo)"]["ok"]
    assert checks["Todas las facturas están contabilizadas"]["ok"]
    assert checks["IVA del 1.º trimestre cuadra con el 303"]["ok"]
    # Cierre y apertura
    res = engine.close_year(uid, 2026)
    db.session.commit()
    assert res["resultado"] == D("32315.40") and engine.is_closed(uid, 2026)
    opening = JournalEntry.query.filter_by(user_id=uid, source="open:2027").one()
    assert any(ln.account == "129" and ln.credit == D("32315.40") for ln in opening.lines)
    bs27 = reports.balance_sheet(uid, 2027)
    assert bs27["cuadra"] and bs27["total_activo"] == bs["total_activo"]
    assert next(r["importe"] for r in bs27["pasivo"] if r["clave"] == "RDO") == D("32315.40")
    tb27 = reports.trial_balance(uid, 2027)
    assert tb27["cuadra"]
    with pytest.raises(engine.AccountingError, match="cerrado"):
        engine.post(uid, date(2026, 12, 1), "Tarde", [{"cuenta": "572", "debe": 1}, {"cuenta": "100", "haber": 1}])
    # Aplicación del resultado en 2027
    engine.post_template(uid, "aplicacion_resultado", date(2027, 6, 30),
                         {"reserva_legal": "600", "reservas_voluntarias": "31715.40"})
    bs27 = reports.balance_sheet(uid, 2027)
    by27 = {r["clave"]: r["importe"] for r in bs27["pasivo"]}
    assert by27["RDO"] == 0 and by27["RES"] == D("32315.40") and bs27["cuadra"]
    engine.reopen_year(uid, 2026)
    assert not engine.is_closed(uid, 2026)
    assert not JournalEntry.query.filter_by(user_id=uid, source="open:2027").first()


def test_ejercicio_sin_cerrar_arrastra_saldos(app, user):
    _ejercicio_completo(user)
    bs27 = reports.balance_sheet(user.id, 2027)
    assert bs27["cuadra"] and bs27["resultados_anteriores_sin_cerrar"] != 0
    assert reports.trial_balance(user.id, 2027)["cuadra"]
    m = reports.ledger(user.id, 2027, "572")
    assert m["saldo_inicial"] == reports.ledger(user.id, 2026, "572")["saldo_final"]


def test_202_base_desde_contabilidad(app, user):
    _ejercicio_completo(user)
    p = get_profile(user.id)
    p.modalidad_202 = "base"
    db.session.commit()
    r = calc_202(user.id, 2026, "1P", {})
    # Ene-mar: 40.000 − 6.000 = 34.000 (13 % de 34.000 = 4.420); la nómina de junio no entra
    assert r.inputs.get("fuente") == "contabilidad" and r.box("BASE") == D(34000) and r.result == D(4420)
    assert calc_202(user.id, 2026, "1P", {"fuente": "facturas"}).inputs.get("fuente") != "contabilidad"


def test_exportes(app, user):
    _ejercicio_completo(user)
    for book in ("diario", "sumas", "balance", "pyg"):
        for fmt in ("xlsx", "csv", "pdf"):
            data, name, mime = exports.export(user.id, book, 2026, fmt, "Empresa SL")
            assert data and name.endswith(fmt)
    data, name, _ = exports.export(user.id, "mayor", 2026, "csv", "X", account="572")
    assert "572" in name and b"Saldo inicial" in data


def test_web_contabilidad(auth_client, user):
    _ejercicio_completo(user)
    for url in ("/contabilidad/?ejercicio=2026", "/contabilidad/asientos?ejercicio=2026", "/contabilidad/plan?q=62",
                "/contabilidad/mayor?cuenta=572&ejercicio=2026", "/contabilidad/sumas-y-saldos?ejercicio=2026&nivel=3",
                "/contabilidad/balance?ejercicio=2026", "/contabilidad/perdidas-y-ganancias?ejercicio=2026",
                "/contabilidad/cuadre?ejercicio=2026", "/contabilidad/cierre?ejercicio=2026",
                "/contabilidad/asientos/nuevo?ejercicio=2026", "/contabilidad/exportar/diario.pdf?ejercicio=2026",
                "/modelos/200?ejercicio=2026"):
        r = auth_client.get(url)
        assert r.status_code == 200, url
    r = auth_client.post("/contabilidad/asientos/nuevo", data={
        "mode": "libre", "date": "2026-09-01", "concept": "Comisión",
        "line_account": ["626", "572"], "line_debit": ["12,50", ""], "line_credit": ["", "12,50"],
        "line_desc": ["", ""]})
    assert r.status_code == 302
    e = JournalEntry.query.filter_by(user_id=user.id, concept="Comisión").one()
    r = auth_client.post(f"/contabilidad/asientos/{e.id}/editar", data={
        "date": "2026-09-02", "concept": "Comisión banco", "line_account": ["626", "572"],
        "line_debit": ["15", ""], "line_credit": ["", "15"], "line_desc": ["", ""]})
    assert r.status_code == 302 and e.total == D(15)
    r = auth_client.post("/contabilidad/asientos/nuevo", data={"mode": "plantilla", "template": "tributo",
                                                               "date": "2026-10-01", "importe": "90"})
    assert r.status_code == 302
    r = auth_client.post("/contabilidad/asientos/nuevo", data={"mode": "libre", "date": "2026-09-01", "concept": "X",
                                                               "line_account": ["626", "572"],
                                                               "line_debit": ["10", ""], "line_credit": ["", "9"]})
    assert r.status_code == 200 and "no cuadra" in r.get_data(as_text=True)
    assert auth_client.post(f"/contabilidad/asientos/{e.id}/eliminar").status_code == 302
    assert not db.session.get(JournalEntry, e.id)
    r = auth_client.post("/contabilidad/plan", data={"code": "5720001", "name": "Banco 2"})
    assert r.status_code == 302
    r = auth_client.post("/contabilidad/cierre?ejercicio=2026", data={"action": "iva", "trimestre": "1"})
    assert r.status_code == 302 and JournalEntry.query.filter_by(source="iva:2026:1").first()
    r = auth_client.post("/contabilidad/cierre?ejercicio=2026", data={"action": "cerrar"})
    assert r.status_code == 302
    assert engine.is_closed(user.id, 2026)
    page = auth_client.get("/modelos/200?ejercicio=2026").get_data(as_text=True)
    assert "00325" in page


# ---------------------------------------------------------------------------
# MCP y trámites
# ---------------------------------------------------------------------------
@pytest.fixture()
def mcp(app):
    u = make_user("conta@example.com")
    tok, raw = ApiToken.generate(u.id, "Claude")
    db.session.add(tok)
    db.session.commit()
    client = app.test_client()

    def call(name, check=True, **arguments):
        res = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                        "params": {"name": name, "arguments": arguments}},
                          headers={"Authorization": f"Bearer {raw}"}).json["result"]
        if check:
            assert not res["isError"], res["content"][0]["text"]
            return res["structuredContent"]
        return res

    call.user = u
    return call


def test_mcp_contabilidad_completa(mcp):
    u = mcp.user
    _empresa(u)
    cli = _contact(u, "Cliente SA", "A28015865")
    _inv(u, "emitida", date(2026, 2, 10), 10000, contact=cli, paid=date(2026, 2, 28))
    r = mcp("contabilidad_resumen", ejercicio=2026)
    assert r["cifra_negocios_00255"] == 10000 and r["balance_cuadra"]
    assert any(p["grupo"] == "6" for p in mcp("plan_de_cuentas", grupo="6")["grupos"])
    assert all(c["cuenta"].startswith("62") for c in mcp("plan_de_cuentas", grupo="62")["cuentas"])
    a = mcp("crear_asiento", fecha="2026-03-01", concepto="Comisión", apuntes=[
        {"cuenta": "626", "debe": 20}, {"cuenta": "572", "haber": 20}])["asiento"]
    bad = mcp("crear_asiento", check=False, fecha="2026-03-01", concepto="Mal",
              apuntes=[{"cuenta": "626", "debe": 20}, {"cuenta": "572", "haber": 10}])
    assert bad["isError"] and "no cuadra" in bad["content"][0]["text"]
    mcp("editar_asiento", id=a["id"], concepto="Comisión mantenimiento")
    assert mcp("obtener_asiento", id=a["id"])["concepto"] == "Comisión mantenimiento"
    assert {p["plantilla"] for p in mcp("plantillas_asiento")["plantillas"]} >= {"nomina", "aportacion_capital"}
    mcp("usar_plantilla", plantilla="aportacion_capital", fecha="2026-01-02", datos={"importe": 3000})
    mcp("guardar_subcuenta", cuenta="5720001", nombre="Banco 2")
    assert mcp("libro_mayor", cuenta="572", ejercicio=2026)["saldo_final"] == 10000 * 1.21 + 3000 - 20
    assert mcp("balance_sumas_y_saldos", ejercicio=2026, nivel=3)["cuadra"]
    assert mcp("balance_de_situacion", ejercicio=2026)["cuadra"]
    pyg = mcp("cuenta_perdidas_ganancias", ejercicio=2026)
    assert pyg["resultado_antes_impuestos_00325"] == 9980
    assert mcp("liquidar_iva_trimestre", ejercicio=2026, trimestre=1)["hecho"]
    assert mcp("amortizaciones", ejercicio=2026)["bienes"] == []
    assert mcp("contabilizar_impuesto_sociedades", ejercicio=2026)["asiento"]
    assert mcp("cuadre_contable", ejercicio=2026)["comprobaciones"]
    assert mcp("listar_asientos", ejercicio=2026)["total"] >= 5
    f = mcp("descargar_libro_contable", libro="diario", formato="pdf", ejercicio=2026)
    assert f["tipo_mime"] == "application/pdf" and f["contenido_base64"]
    assert mcp("cerrar_ejercicio", ejercicio=2026)["resultado"] > 0
    assert mcp("eliminar_asiento", check=False, id=a["id"])["isError"]          # ejercicio cerrado
    mcp("reabrir_ejercicio", ejercicio=2026)
    mcp("eliminar_asiento", id=a["id"])
    assert mcp("actualizar_asientos_automaticos", ejercicio=2026)["ok"]


def test_mcp_cuenta_contable_en_factura(mcp):
    u = mcp.user
    _empresa(u)
    base = dict(tipo="recibida", fecha="2026-05-02", categoria="otros",
                contacto={"nombre": "Proveedor SL", "nif": "B84444447"},
                lineas=[{"descripcion": "Asesoría", "cantidad": 1, "precio": 100, "iva_pct": 21}])
    bad = mcp("crear_factura", check=False, numero="R-0", cuenta_contable="999", **base)
    assert bad["isError"] and "Cuenta contable" in bad["content"][0]["text"]
    res = mcp("crear_factura", numero="R-1", cuenta_contable="623", **base)
    inv_id = res["factura"]["id"] if "factura" in res else res["id"]
    assert db.session.get(Invoice, inv_id).accounting_account == "623"
    engine.sync(u.id, 2026)
    e = JournalEntry.query.filter_by(source=f"inv:{inv_id}").one()
    assert any(ln.account == "623" and ln.debit == D(100) for ln in e.lines)


def test_tramites_con_enlaces(app, user, auth_client):
    from app.fiscal import tramites
    p = _empresa(user)
    d = tramites.as_dict(p)
    codes = {t["codigo"] for t in d["tus_tramites"]}
    assert {"200", "202", "303", "LIBROS", "CUENTAS"} <= codes
    reg = next(t for t in d["tus_tramites"] if t["codigo"] == "CUENTAS")
    assert reg["enlace_oficial"].startswith("https://www.registradores.org") and len(reg["pasos"]) >= 3
    assert all(t["enlace_oficial"].startswith("https://") for t in d["tus_tramites"])
    assert any(t["codigo"] == "DEHU" for t in d["antes_de_empezar"])
    page = auth_client.get("/seguridad-social/tramites").get_data(as_text=True)
    assert "registradores.org" in page and "Ir a Hacienda" in page and "dehu.redsara.es" in page
    bio = auth_client.get("/mi-perfil/").get_data(as_text=True)
    assert "Ir a hacerlo" in bio and "sede.agenciatributaria.gob.es" in bio


def test_reconcile_quarter_without_vat_is_green(app):
    """Regresión UAT-35: un trimestre sin IVA no pide liquidar nada."""
    from app.accounting.reports import reconciliation

    u = make_user("sinIVA@x.es")
    checks = [c for c in reconciliation(u.id, 2025) if "liquidado en la contabilidad" in c["titulo"]]
    assert len(checks) == 4 and all(c["ok"] for c in checks)


def test_111_takes_payroll_from_books(app):
    """Regresión UAT-36: las nóminas contabilizadas con plantilla alimentan el 111 y el cuadre."""
    from app.fiscal.calculators import calculate

    u = make_user("nominas@x.es")
    engine.post_template(u.id, "nomina", date(2026, 5, 31),
                         {"bruto": "2000", "irpf": "300", "ss_trabajador": "130", "ss_empresa": "640"})
    db.session.commit()
    r = calculate("111", u.id, 2026, "2T", {})
    assert r.box("02") == D("2000.00") and r.box("03") == D("300.00") and r.result == D("300.00")
    typed = calculate("111", u.id, 2026, "2T", {"trabajo_perceptores": "2", "trabajo_base": "100",
                                                 "trabajo_retenciones": "10"})
    assert typed.box("03") == D("10")
    checks = {c["titulo"]: c for c in reports.reconciliation(u.id, 2026)}
    assert checks["Retenciones practicadas cuadran con 111, 115 y 123"]["ok"]
