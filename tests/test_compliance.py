"""Compliance: invoice legal content, libros registro, RGPD, Verifactu declaration."""
import io
import zipfile
from datetime import date
from decimal import Decimal as D

import pyotp
from openpyxl import load_workbook

from app.extensions import db
from app.invoices.services import InvoiceError, issue, legal_checks
from app.models import Contact, Invoice, InvoiceLine, InvoiceSeries, User
from app.security import decrypt_secret

from .conftest import admin_confirm, login, make_user


def _draft(user, contact=None, kind="nacional", itype="F1", price="100", legal=None):
    s = InvoiceSeries.query.filter_by(user_id=user.id, is_default=True).first()
    inv = Invoice(user_id=user.id, direction="emitida", status="borrador", series_id=s.id, issue_date=date(2026, 5, 1),
                  year=2026, invoice_type=itype, operation_kind=kind, legal_mention=legal)
    if contact:
        from app.invoices.services import contact_snapshot

        contact_snapshot(inv, contact)
    inv.lines.append(InvoiceLine(position=0, description="x", quantity=D(1), unit_price=D(price), vat_rate=D(21)))
    inv.recompute_totals()
    db.session.add(inv)
    db.session.flush()
    return inv


def test_complete_invoice_requires_recipient_data(app, user):
    c = Contact(user_id=user.id, kind="cliente", name="Sin domicilio SL", nif="B12345674")
    db.session.add(c)
    db.session.flush()
    errors = legal_checks(_draft(user, c))
    assert any("domicilio" in e for e in errors)
    c2 = Contact(user_id=user.id, kind="cliente", name="Sin NIF", address="C/ Uno 1")
    db.session.add(c2)
    db.session.flush()
    assert any("NIF" in e for e in legal_checks(_draft(user, c2)))


def test_simplified_limit_and_exempt_mention(app, user):
    s = InvoiceSeries.query.filter_by(user_id=user.id, is_default=True).first()
    big = _draft(user, itype="F2", price="3000")  # 3.630 € con IVA
    assert any("simplificada" in e for e in legal_checks(big))
    c = Contact(user_id=user.id, kind="cliente", name="Paciente", nif="12345678Z", address="C/ Dos 2")
    db.session.add(c)
    db.session.flush()
    ex = _draft(user, c, kind="exenta")
    assert any("Mención legal" in e for e in legal_checks(ex))
    ex.legal_mention = "Exenta art. 20.Uno.3º LIVA"
    assert legal_checks(ex) == []
    try:
        issue(big)
        assert False, "should fail"
    except InvoiceError:
        pass


def test_intracom_requires_eu_client(app, user):
    c = Contact(user_id=user.id, kind="cliente", name="Local", nif="B12345674", address="C/ Tres 3", country="ES")
    db.session.add(c)
    db.session.flush()
    assert any("Estado miembro" in e for e in legal_checks(_draft(user, c, kind="intracomunitaria")))


def test_libros_registro_xlsx(auth_client, user):
    """Libros unificados con la cabecera y las claves de la plantilla oficial de la AEAT."""
    c = Contact(user_id=user.id, kind="cliente", name="Acme", nif="B12345674", address="C/ Uno 1", postal_code="28001")
    sup = Contact(user_id=user.id, kind="proveedor", name="Telefónica", nif="A28015865", address="Gran Vía 28")
    tgss = Contact(user_id=user.id, kind="proveedor", name="TGSS", nif="Q2827003A", address="Madrid")
    db.session.add_all([c, sup, tgss])
    db.session.flush()
    inv = _draft(user, c)
    inv.irpf_rate = D(15)
    inv.recompute_totals()
    issue(inv)
    tel = Invoice(user_id=user.id, direction="recibida", status="pagada", number="TF-1", issue_date=date(2026, 5, 3),
                  year=2026, category="suministros", contact_id=sup.id, contact_name="Telefónica",
                  contact_nif="A28015865", deductible=True, deductible_pct=D(30))
    tel.lines.append(InvoiceLine(position=0, description="Fibra", quantity=D(1), unit_price=D(50), vat_rate=D(21)))
    tel.recompute_totals()
    reta = Invoice(user_id=user.id, direction="recibida", status="pagada", number="RETA-05", issue_date=date(2026, 5, 31),
                   year=2026, category="seguridad_social", contact_id=tgss.id, contact_name="TGSS",
                   contact_nif="Q2827003A")
    reta.lines.append(InvoiceLine(position=0, description="Cuota", quantity=D(1), unit_price=D(300), vat_rate=D(0)))
    reta.recompute_totals()
    db.session.add_all([tel, reta])
    db.session.commit()
    r = auth_client.get("/libros-registro.xlsx?ejercicio=2026&amortizacion=120")
    assert r.status_code == 200
    cd = r.headers["Content-Disposition"]
    assert "202612345678ZT" in cd
    wb = load_workbook(io.BytesIO(r.data))
    assert wb.sheetnames == ["EXPEDIDAS_INGRESOS", "RECIBIDAS_GASTOS", "BIENES-INVERSIÓN"]
    ws = wb["EXPEDIDAS_INGRESOS"]
    assert ws.max_column == 36
    assert ws["A1"].value == "Autoliquidación" and ws["G1"].value == "Concepto de\nIngreso" and ws["A3"].value == "Decimal (4,0)"
    assert ws["A4"].value == 2026 and ws["B4"].value == "2T" and ws["C4"].value == "A" and ws["D4"].value == "05"
    assert ws["F4"].value == "F1" and ws["G4"].value == "I01" and ws["H4"].value == 100
    assert ws["P4"].value == "B12345674" and ws["R4"].value == "01" and ws["S4"].value == "S1"
    assert ws["U4"].value == 121 and ws["V4"].value == 100 and ws["W4"].value == 21 and ws["X4"].value == 21
    assert ws["AE4"].value == 15 and ws["AF4"].value == 15
    assert ws["I4"].number_format == "dd/mm/yyyy"
    ws = wb["RECIBIDAS_GASTOS"]
    assert ws.max_column == 42 and ws["AP1"].value == "RefErencia Externa"
    rows = {ws.cell(row=r, column=11).value: r for r in range(4, ws.max_row + 1)}
    t = rows["TF-1"]
    assert ws.cell(t, 6).value == "F1" and ws.cell(t, 7).value == "GY4" and ws.cell(t, 8).value == 15
    assert ws.cell(t, 13).value is not None and ws.cell(t, 14).value == "1" and ws.cell(t, 20).value == "01"
    assert ws.cell(t, 29).value == 10.5 and ws.cell(t, 30).value == 3.15  # cuota y cuota deducible (30 %)
    s = rows["RETA-05"]
    assert ws.cell(s, 6).value == "SF" and ws.cell(s, 7).value == "G45" and ws.cell(s, 8).value == 300
    assert ws.cell(s, 14).value == "1" and ws.cell(s, 20).value is None  # numeración SF propia, sin clave IVA
    a = rows["AMORTIZACION"]
    assert ws.cell(a, 7).value == "GY8" and ws.cell(a, 8).value == 120 and ws.cell(a, 16).value is None


def test_libros_for_130_until_quarter(auth_client, user):
    c = Contact(user_id=user.id, kind="cliente", name="Acme", nif="B12345674", address="C/ Uno 1")
    db.session.add(c)
    db.session.flush()
    issue(_draft(user, c))   # 2T
    db.session.commit()
    wb = load_workbook(io.BytesIO(auth_client.get("/libros-registro.xlsx?ejercicio=2026&hasta=1T").data))
    assert wb["EXPEDIDAS_INGRESOS"].max_row == 3  # solo cabecera
    wb = load_workbook(io.BytesIO(auth_client.get("/libros-registro.xlsx?ejercicio=2026&hasta=2T").data))
    assert wb["EXPEDIDAS_INGRESOS"].max_row == 4


def test_privacy_and_declaration_pages(client, auth_client):
    assert client.get("/privacidad").status_code == 200
    assert auth_client.get("/verifactu/declaracion-responsable").status_code == 200


def test_data_export_requires_2fa(client, app):
    u = make_user("exp@x.es")
    secret = login(client, u, app)
    assert client.post("/ajustes/seguridad/exportar-datos", data={"code": "000000"}).status_code == 302
    import time

    code = pyotp.TOTP(secret).at(time.time() + 30)
    r = client.post("/ajustes/seguridad/exportar-datos", data={"code": code})
    assert r.status_code == 200 and r.mimetype == "application/zip"
    z = zipfile.ZipFile(io.BytesIO(r.data))
    assert "datos.json" in z.namelist() and "LEEME.txt" in z.namelist()


def test_data_export_includes_libros_registro(client, app):
    """Regresión UAT-26: con facturas, el ZIP incluye los libros registro (antes daba error 500)."""
    u = make_user("exp2@x.es")
    c = Contact(user_id=u.id, kind="cliente", name="Acme", nif="B12345674", address="C/ Uno 1")
    db.session.add(c)
    db.session.flush()
    issue(_draft(u, c))
    db.session.commit()
    secret = login(client, u, app)
    import time

    r = client.post("/ajustes/seguridad/exportar-datos", data={"code": pyotp.TOTP(secret).at(time.time() + 30)})
    assert r.status_code == 200 and r.mimetype == "application/zip"
    names = zipfile.ZipFile(io.BytesIO(r.data)).namelist()
    assert any(n.startswith("libros_registro/") and n.endswith(".xlsx") for n in names)


def test_347_excludes_social_security_and_withheld(app):
    """Regresión UAT-15: las cuotas de autónomos y las operaciones con retención no van al 347."""
    from app.fiscal.calculators import calculate

    u = make_user("c347@x.es")
    tgss = Contact(user_id=u.id, kind="proveedor", name="Tesorería General de la Seguridad Social", nif="Q2827003A")
    db.session.add(tgss)
    db.session.flush()
    for m in range(1, 13):
        inv = Invoice(user_id=u.id, direction="recibida", status="registrada", number=f"RETA-{m}",
                      issue_date=date(2026, m, 28), contact_id=tgss.id, contact_name=tgss.name, contact_nif=tgss.nif,
                      category="seguridad_social", operation_kind="nacional")
        inv.lines.append(InvoiceLine(description="Cuota", quantity=D(1), unit_price=D("430"), vat_rate=D(0)))
        inv.recompute_totals()
        db.session.add(inv)
    db.session.commit()
    assert sum(i.total for i in Invoice.query.filter_by(user_id=u.id)) > D("3005.06")
    r = calculate("347", u.id, 2026, "0A")
    assert r.tables[0]["rows"] == []


def test_admin_cannot_delete_user_with_invoices(client, app):
    admin = make_user("adm@x.es", role="admin")
    other = make_user("other@x.es")
    c = Contact(user_id=other.id, kind="cliente", name="Acme", nif="B12345674", address="C/ Uno 1")
    db.session.add(c)
    db.session.flush()
    issue(_draft(other, c))
    db.session.commit()
    login(client, admin, app)
    admin_confirm(client, admin)
    client.post(f"/admin/usuarios/{other.id}/eliminar")
    assert db.session.get(User, other.id) is not None
    empty = make_user("empty@x.es")
    client.post(f"/admin/usuarios/{empty.id}/eliminar")
    assert db.session.get(User, empty.id) is None


def test_130_negative_quarter_carries_forward(auth_client, user):
    from app.fiscal.calculators import calculate

    c = Contact(user_id=user.id, kind="cliente", name="Acme", nif="B12345674", address="C/ Uno 1")
    sup = Contact(user_id=user.id, kind="proveedor", name="Prov", nif="B11111111", address="C/ Dos 2")
    db.session.add_all([c, sup])
    db.session.flush()
    # 1T: pérdidas (gasto 2000) ; 2T: ingreso 5000
    rec = Invoice(user_id=user.id, direction="recibida", status="registrada", number="G1", issue_date=date(2026, 2, 1),
                  year=2026, category="otros", contact_id=sup.id, contact_name="Prov", contact_nif="B11111111")
    rec.lines.append(InvoiceLine(position=0, description="x", quantity=D(1), unit_price=D(2000), vat_rate=D(21)))
    rec.recompute_totals()
    db.session.add(rec)
    s = InvoiceSeries.query.filter_by(user_id=user.id, is_default=True).first()
    inv = _draft(user, c, price="5000")
    inv.issue_date = date(2026, 5, 10)
    inv.irpf_rate = D(0)
    inv.recompute_totals()
    issue(inv)
    db.session.commit()
    q1 = calculate("130", user.id, 2026, "1T", {"dificil_justificacion": "0"})
    assert q1.result == 0 and q1.box("03") == D("-2000.00")
    q2 = calculate("130", user.id, 2026, "2T", {"dificil_justificacion": "0"})
    assert q2.box("03") == D("3000.00") and q2.result == D("600.00")


def test_303_compensation_chain(auth_client, user):
    from app.fiscal.calculators import calculate

    sup = Contact(user_id=user.id, kind="proveedor", name="Prov", nif="B11111111", address="C/ Dos 2")
    c = Contact(user_id=user.id, kind="cliente", name="Acme", nif="B12345674", address="C/ Uno 1")
    db.session.add_all([sup, c])
    db.session.flush()
    rec = Invoice(user_id=user.id, direction="recibida", status="registrada", number="G1", issue_date=date(2026, 1, 15),
                  year=2026, category="otros", contact_id=sup.id, contact_name="Prov", contact_nif="B11111111")
    rec.lines.append(InvoiceLine(position=0, description="x", quantity=D(1), unit_price=D(1000), vat_rate=D(21)))
    rec.recompute_totals()
    db.session.add(rec)
    inv = _draft(user, c, price="500")      # 2T: IVA 105 → absorbe 105 de 210
    inv.issue_date = date(2026, 5, 10)
    inv.recompute_totals()
    issue(inv)
    db.session.commit()
    assert calculate("303", user.id, 2026, "1T").result == D("-210.00")
    q2 = calculate("303", user.id, 2026, "2T")
    assert q2.box("110") == D("210.00") and q2.box("78") == D("105.00") and q2.box("87") == D("105.00")
    assert q2.result == 0
    q3 = calculate("303", user.id, 2026, "3T")
    assert q3.box("110") == D("105.00")


def test_duplicate_received_invoice_rejected(auth_client, user):
    sup = Contact(user_id=user.id, kind="proveedor", name="Prov", nif="B11111111", address="C/ Dos 2")
    db.session.add(sup)
    db.session.commit()
    data = {"number": "F-77", "contact_id": sup.id, "issue_date": "2026-03-01", "category": "otros",
            "operation_kind": "nacional", "irpf_rate": "0", "deductible": "on", "deductible_pct": "100",
            "line_desc": ["x"], "line_qty": ["1"], "line_price": ["10"], "line_vat": ["21"]}
    assert auth_client.post("/facturas/nueva/recibida", data=data).status_code == 302
    assert auth_client.post("/facturas/nueva/recibida", data=data).status_code == 400


def test_manual_page(auth_client):
    r = auth_client.get("/manual")
    assert r.status_code == 200
    body = r.get_data(as_text=True)
    assert "Flujo de modelos AEAT" in body and "<table" in body and "&lt;!--" not in body


def test_vat_rates_in_force(auth_client, user):
    c = Contact(user_id=user.id, kind="cliente", name="Acme", nif="B12345674", address="C/ Uno 1")
    db.session.add(c)
    db.session.flush()
    inv = _draft(user, c)
    inv.lines[0].vat_rate = D("5")
    inv.recompute_totals()
    assert any("no está vigente" in e for e in legal_checks(inv))
    inv.lines[0].vat_rate = D("10")
    assert not any("no está vigente" in e for e in legal_checks(inv))
    old = _draft(user, c)
    old.issue_date = date(2024, 11, 5)
    old.lines[0].vat_rate = D("5")
    assert not any("no está vigente" in e for e in legal_checks(old))


def test_non_eu_service_is_reverse_charged_and_import_with_dua(auth_client, user):
    from app.fiscal.calculators import calculate

    us = Contact(user_id=user.id, kind="proveedor", name="Cloud Inc", nif="US123", country="US", address="SF")
    db.session.add(us)
    db.session.flush()
    svc = Invoice(user_id=user.id, direction="recibida", status="pagada", number="INV-9", issue_date=date(2026, 4, 2),
                  year=2026, category="software", operation_kind="exportacion", contact_id=us.id,
                  contact_name="Cloud Inc", contact_nif="US123", contact_country="US")
    svc.lines.append(InvoiceLine(position=0, description="SaaS", quantity=D(1), unit_price=D(100), vat_rate=D(21)))
    svc.recompute_totals()
    dua = Invoice(user_id=user.id, direction="recibida", status="pagada", number="26ES28000112345678", issue_date=date(2026, 4, 9),
                  year=2026, category="compras", operation_kind="exportacion", contact_id=us.id,
                  contact_name="Aduana", contact_nif="US123", contact_country="US")
    dua.lines.append(InvoiceLine(position=0, description="Mercancía", quantity=D(1), unit_price=D(200), vat_rate=D(21)))
    dua.recompute_totals()
    db.session.add_all([svc, dua])
    db.session.commit()
    assert svc.is_self_assessed and svc.total == D("100.00")
    r = calculate("303", user.id, 2026, "2T")
    assert r.box("12") == D("100.00") and r.box("13") == D("21.00")
    assert r.box("32") == D("200.00") and r.box("33") == D("42.00")


def test_issued_invoice_imputed_by_operation_date(auth_client, user):
    from app.fiscal.calculators import calculate

    c = Contact(user_id=user.id, kind="cliente", name="Acme", nif="B12345674", address="C/ Uno 1")
    db.session.add(c)
    db.session.flush()
    inv = _draft(user, c)
    inv.issue_date = date(2026, 4, 10)
    inv.operation_date = date(2026, 3, 28)  # servicio de marzo facturado en abril
    issue(inv)
    db.session.commit()
    assert calculate("303", user.id, 2026, "1T").box("09") == D("21.00")
    assert calculate("303", user.id, 2026, "2T").box("09") == D("0.00")


def test_cif_control_character():
    """Regresión UAT-30: el NIF de una entidad se valida con su dígito o letra de control."""
    from app.contacts.routes import validate_spanish_nif as ok

    assert ok("B12345674") and ok("A28015865") and ok("Q2827003A") and ok("B84444447")
    assert not ok("B12345678") and not ok("B87654321") and not ok("Q2827003B")
    assert ok("12345678Z") and not ok("12345678A") and ok("X1234567L")


def test_issued_reverse_charge_invoice_has_no_vat(app, user):
    """ISP emitida: sin cuota repercutida y con la mención «Inversión del sujeto pasivo» (art. 84.Uno.2.º LIVA)."""
    from app.invoices.services import apply_tax_rules
    from app.models import TaxProfile, UserSettings
    from app.pdf import invoice_pdf

    c = Contact(user_id=user.id, kind="cliente", name="Constructora SL", nif="B12345674", address="C/ Obra 1")
    db.session.add(c)
    db.session.flush()
    inv = _draft(user, c, kind="isp", price="1000")
    profile = TaxProfile.query.filter_by(user_id=user.id).first()
    apply_tax_rules(inv, profile)
    inv.recompute_totals()
    assert inv.vat_total == 0 and inv.total == D("1000.00")
    assert legal_checks(inv) == []
    issue(inv)
    db.session.commit()
    import pypdf

    text = "".join(p.extract_text() for p in pypdf.PdfReader(io.BytesIO(
        invoice_pdf(inv, profile, UserSettings.query.filter_by(user_id=user.id).first()))).pages)
    assert "Inversión del sujeto pasivo" in text and "210,00" not in text


def test_simplified_invoice_limit_depends_on_activity(app, user):
    """400 € con carácter general; 3.000 € solo en las actividades del art. 4.2 RD 1619/2012."""
    from app.models import TaxProfile

    ticket = _draft(user, itype="F2", price="1000")          # 1.210 € con IVA
    assert any("400" in e for e in legal_checks(ticket))     # perfil profesional
    TaxProfile.query.filter_by(user_id=user.id).first().tipo_actividad = "comercio_minorista"
    db.session.flush()
    assert legal_checks(ticket) == []
    small = _draft(user, itype="F2", price="300")            # 363 €
    TaxProfile.query.filter_by(user_id=user.id).first().tipo_actividad = "profesional"
    db.session.flush()
    assert legal_checks(small) == []


def test_rectificative_always_identifies_the_original(app, user):
    """Art. 15 RD 1619/2012: la rectificativa identifica la factura rectificada y la causa, también en el PDF."""
    import pypdf

    from app.invoices.services import create_rectificative
    from app.models import TaxProfile, UserSettings
    from app.pdf import invoice_pdf

    c = Contact(user_id=user.id, kind="cliente", name="Acme", nif="B12345674", address="C/ Uno 1")
    db.session.add(c)
    db.session.flush()
    original = _draft(user, c)
    issue(original)
    rect = create_rectificative(original, "Error en el precio")
    db.session.flush()
    rect.legal_mention = None                                # el usuario borra la mención al editar el borrador
    assert legal_checks(rect) == []
    profile = TaxProfile.query.filter_by(user_id=user.id).first()
    text = "".join(p.extract_text() for p in pypdf.PdfReader(io.BytesIO(
        invoice_pdf(rect, profile, UserSettings.query.filter_by(user_id=user.id).first()))).pages)
    assert original.number in text and "Error en el precio" in text
    # hecha a mano, sin enlazar con la original ni mención: no se puede emitir
    s = InvoiceSeries.query.filter_by(user_id=user.id, is_rectificative=True).first()
    loose = _draft(user, c, itype="R1")
    loose.series_id = s.id
    db.session.flush()
    assert any("identificar la factura que rectifica" in e for e in legal_checks(loose))
