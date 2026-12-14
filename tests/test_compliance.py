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

from .conftest import login, make_user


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
    c = Contact(user_id=user.id, kind="cliente", name="Acme", nif="B12345674", address="C/ Uno 1", postal_code="28001")
    db.session.add(c)
    db.session.flush()
    issue(_draft(user, c))
    db.session.commit()
    r = auth_client.get("/libros-registro.xlsx?ejercicio=2026")
    assert r.status_code == 200
    assert "2026" in r.headers["Content-Disposition"] and "12345678ZC" in r.headers["Content-Disposition"]
    wb = load_workbook(io.BytesIO(r.data))
    assert wb.sheetnames == ["EXPEDIDAS", "RECIBIDAS"]
    ws = wb["EXPEDIDAS"]
    assert ws["A7"].value == "Ejercicio" and ws["F6"].value == "Tipo de factura"
    assert ws["A8"].value == "2026" and ws["B8"].value == "2T" and ws["P8"].value == "B12345674"
    assert ws["V8"].value == 100 and ws["W8"].value == 21 and ws["X8"].value == 21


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


def test_admin_cannot_delete_user_with_invoices(client, app):
    admin = make_user("adm@x.es", role="admin")
    other = make_user("other@x.es")
    c = Contact(user_id=other.id, kind="cliente", name="Acme", nif="B12345674", address="C/ Uno 1")
    db.session.add(c)
    db.session.flush()
    issue(_draft(other, c))
    db.session.commit()
    login(client, admin, app)
    client.post(f"/admin/usuarios/{other.id}/eliminar")
    assert db.session.get(User, other.id) is not None
    empty = make_user("empty@x.es")
    client.post(f"/admin/usuarios/{empty.id}/eliminar")
    assert db.session.get(User, empty.id) is None
