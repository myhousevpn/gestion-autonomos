"""Presupuestos → factura, y cobrada / no cobrada."""
from datetime import date, timedelta

from app.extensions import db
from app.models import Contact, Invoice, Quote


def _client_contact(user_id, nif="B12345674"):
    c = Contact(user_id=user_id, kind="cliente", name="Cliente SL", nif=nif, country="ES",
                address="C/ Uno 1", postal_code="28001", city="Madrid", province="Madrid")
    db.session.add(c)
    db.session.commit()
    return c


def _quote_form(contact_id, **extra):
    data = {"contact_id": contact_id, "issue_date": date.today().isoformat(),
            "valid_until": (date.today() + timedelta(days=30)).isoformat(), "category": "servicios",
            "operation_kind": "nacional", "irpf_rate": "15", "concept": "Web corporativa",
            "line_desc": ["Diseño", "Desarrollo"], "line_qty": ["1", "2"], "line_price": ["500", "250"],
            "line_discount": ["0", "10"], "line_vat": ["21", "21"], "line_surcharge": ["0", "0"],
            "conditions": "50 % a la aceptación"}
    data.update(extra)
    return data


def test_quote_lifecycle_to_issued_invoice(auth_client, user, app):
    c = _client_contact(user.id)
    r = auth_client.post("/presupuestos/nuevo", data=_quote_form(c.id, action="send"))
    assert r.status_code == 302
    q = Quote.query.one()
    assert q.number == f"P{date.today().year}-0001" and q.status == "enviado"
    assert float(q.base_total) == 950.0 and float(q.irpf_total) == 142.5
    assert float(q.total) == round(950 * 1.21 - 142.5, 2)
    assert auth_client.get("/presupuestos/").status_code == 200
    assert auth_client.get(f"/presupuestos/{q.id}").status_code == 200
    pdf = auth_client.get(f"/presupuestos/{q.id}/pdf")
    assert pdf.status_code == 200 and pdf.data[:4] == b"%PDF"
    # Aceptar y emitir
    r = auth_client.post(f"/presupuestos/{q.id}/aceptar", data={"create_invoice": "on", "issue_now": "on"})
    assert r.status_code == 302
    db.session.refresh(q)
    inv = db.session.get(Invoice, q.invoice_id)
    assert q.status == "facturado" and inv.status == "emitida" and inv.number
    assert float(inv.base_total) == 950.0 and len(inv.lines) == 2
    # La factura cuenta en el modelo 303 del trimestre
    from app.fiscal.calculators import calculate
    m303 = calculate("303", user.id, date.today().year, f"{(date.today().month - 1) // 3 + 1}T")
    assert any(b.kind == "money" and abs(float(b.value or 0) - 950.0) < 0.01 for b in m303.boxes)
    # Ya no se puede editar ni eliminar
    assert auth_client.post(f"/presupuestos/{q.id}/eliminar").status_code == 302
    assert Quote.query.count() == 1


def test_quote_accept_without_issue_and_release_on_delete(auth_client, user, app):
    c = _client_contact(user.id)
    auth_client.post("/presupuestos/nuevo", data=_quote_form(c.id))
    q = Quote.query.one()
    assert q.status == "borrador"
    auth_client.post(f"/presupuestos/{q.id}/aceptar", data={"create_invoice": "on"})
    db.session.refresh(q)
    inv = db.session.get(Invoice, q.invoice_id)
    assert inv.status == "borrador" and q.status == "facturado"
    auth_client.post(f"/facturas/{inv.id}/eliminar")
    db.session.refresh(q)
    assert q.status == "aceptado" and q.invoice_id is None
    auth_client.post(f"/presupuestos/{q.id}/facturar")
    db.session.refresh(q)
    assert q.status == "facturado" and q.invoice_id


def test_quote_accept_only_and_reject_and_duplicate(auth_client, user, app):
    c = _client_contact(user.id)
    auth_client.post("/presupuestos/nuevo", data=_quote_form(c.id))
    auth_client.post("/presupuestos/nuevo", data=_quote_form(c.id))
    q1, q2 = Quote.query.order_by(Quote.id).all()
    assert q2.number.endswith("0002")
    auth_client.post(f"/presupuestos/{q1.id}/aceptar", data={"create_invoice": "off"})
    db.session.refresh(q1)
    assert q1.status == "aceptado" and q1.invoice_id is None and Invoice.query.count() == 0
    auth_client.post(f"/presupuestos/{q2.id}/rechazar", data={"reason": "Precio"})
    db.session.refresh(q2)
    assert q2.status == "rechazado" and q2.rejection_reason == "Precio"
    # No se puede aceptar uno rechazado sin reabrirlo
    auth_client.post(f"/presupuestos/{q2.id}/aceptar", data={})
    db.session.refresh(q2)
    assert q2.status == "rechazado"
    auth_client.post(f"/presupuestos/{q2.id}/reabrir")
    db.session.refresh(q2)
    assert q2.status == "borrador"
    auth_client.post(f"/presupuestos/{q2.id}/duplicar")
    assert Quote.query.count() == 3
    auth_client.post(f"/presupuestos/{q2.id}/eliminar")
    assert Quote.query.count() == 2


def test_quote_issue_failure_keeps_draft(auth_client, user, app):
    c = _client_contact(user.id, nif=None)  # sin NIF → no se puede emitir factura completa a empresa
    c.address = None
    db.session.commit()
    auth_client.post("/presupuestos/nuevo", data=_quote_form(c.id))
    q = Quote.query.one()
    r = auth_client.post(f"/presupuestos/{q.id}/aceptar", data={"create_invoice": "on", "issue_now": "on"},
                         follow_redirects=True)
    db.session.refresh(q)
    inv = db.session.get(Invoice, q.invoice_id)
    assert inv.status == "borrador" and "no se ha podido emitir" in r.get_data(as_text=True)


def test_quote_other_user_forbidden(auth_client, user, app):
    from tests.conftest import make_user

    other = make_user("otro@example.com")
    c = _client_contact(other.id)
    q = Quote(user_id=other.id, seq=1, year=2026, number="P2026-0001", contact_id=c.id, issue_date=date.today())
    db.session.add(q)
    db.session.commit()
    assert auth_client.get(f"/presupuestos/{q.id}").status_code == 404
    assert auth_client.post(f"/presupuestos/{q.id}/aceptar").status_code == 404
    # Tampoco puede usar un cliente ajeno
    auth_client.post("/presupuestos/nuevo", data=_quote_form(c.id))
    assert Quote.query.filter_by(user_id=user.id).count() == 0


def test_invoice_paid_unpaid_explicit_and_filters(auth_client, user, app):
    c = _client_contact(user.id)
    auth_client.post("/presupuestos/nuevo", data=_quote_form(c.id))
    q = Quote.query.one()
    auth_client.post(f"/presupuestos/{q.id}/aceptar", data={"create_invoice": "on", "issue_now": "on"})
    inv = db.session.get(Invoice, Quote.query.one().invoice_id)
    inv.due_date = date.today() - timedelta(days=1)
    db.session.commit()
    page = auth_client.get("/facturas/?tipo=emitida").get_data(as_text=True)
    assert "sin cobrar" in page and "vencida" in page
    assert inv.number in auth_client.get("/facturas/?tipo=emitida&cobro=vencida").get_data(as_text=True)
    # Marcar cobrada (explícito, idempotente)
    for _ in range(2):
        auth_client.post(f"/facturas/{inv.id}/pagada", data={"estado": "pagada", "paid_date": date.today().isoformat(),
                                                             "next": "/facturas/?tipo=emitida"})
    db.session.refresh(inv)
    assert inv.status == "pagada" and inv.paid_date == date.today()
    assert f"/facturas/{inv.id}\"" not in auth_client.get("/facturas/?tipo=emitida&cobro=pendiente").get_data(as_text=True)
    assert f"/facturas/{inv.id}\"" in auth_client.get("/facturas/?tipo=emitida&cobro=pagada").get_data(as_text=True)
    # No cobrada
    r = auth_client.post(f"/facturas/{inv.id}/pagada", data={"estado": "pendiente", "next": "//evil.com"})
    assert "evil.com" not in r.headers["Location"]
    db.session.refresh(inv)
    assert inv.status == "emitida" and inv.paid_date is None
    # Fecha de cobro anterior a la factura: rechazada
    auth_client.post(f"/facturas/{inv.id}/pagada", data={"estado": "pagada", "paid_date": "2000-01-01"})
    db.session.refresh(inv)
    assert inv.status == "emitida"
