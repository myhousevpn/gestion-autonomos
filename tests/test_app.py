"""End-to-end and unit tests for the critical paths."""
from __future__ import annotations

import base64
import io
import json
from datetime import date
from decimal import Decimal

import pytest

from app.extensions import db
from app.fiscal.calculators import calculate
from app.fiscal.calendar import deadlines_for_fiscal_year, next_business_day
from app.models import (ApiToken, Contact, Document, Invoice, InvoiceLine, InvoiceSeries, TaxFiling, UserSettings,
                        VerifactuImmutableError, VerifactuRecord)
from app.verifactu.service import hash_alta, verify_chain

from .conftest import PASSWORD, admin_confirm, login, make_user

PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF"


# ---------------------------------------------------------------------------
# Auth & security
# ---------------------------------------------------------------------------
def test_pages_require_login(client, user):
    for url in ["/inicio", "/facturas/", "/modelos", "/calendario", "/ajustes/", "/dashboards/"]:
        r = client.get(url)
        assert r.status_code == 302 and "/login" in r.headers["Location"]


def test_password_alone_does_not_log_in(client, user):
    client.post("/login", data={"email": user.email, "password": PASSWORD})
    assert client.get("/inicio").status_code == 302  # still needs 2FA


def test_full_login_with_2fa_and_replay_protection(client, user, app):
    secret = login(client, user, app)
    assert client.get("/inicio").status_code == 200
    client.post("/logout")
    # second login: same TOTP code in same window must be rejected (replay)
    import pyotp

    db.session.refresh(user)
    used = pyotp.TOTP(secret).at(user.totp_last_counter * 30)  # exactly the code already accepted
    client.post("/login", data={"email": user.email, "password": PASSWORD})
    r = client.post("/2fa/verificar", data={"code": used})
    assert r.status_code == 200  # rejected, form re-rendered


def test_wrong_password_and_lockout(client, user, app):
    for _ in range(app.config["LOGIN_MAX_FAILED"]):
        client.post("/login", data={"email": user.email, "password": "mala"})
    db.session.refresh(user)
    assert user.is_locked()
    # Bloqueada: ni con la contraseña correcta se entra, y la respuesta es idéntica a la de un correo que no
    # existe (el formulario no revela qué cuentas hay ni cuáles están bloqueadas).
    r = client.post("/login", data={"email": user.email, "password": PASSWORD})
    ghost = client.post("/login", data={"email": "nadie@example.com", "password": PASSWORD})
    assert r.status_code == ghost.status_code == 401
    assert "la cuenta se bloquea" in r.data.decode() and "la cuenta se bloquea" in ghost.data.decode()


def test_setup_first_admin(client):
    r = client.post("/setup", data={"name": "Admin", "email": "a@b.es", "password": PASSWORD, "password2": PASSWORD})
    assert r.status_code == 302
    assert client.get("/setup").status_code == 302  # closed once a user exists


def test_secret_encrypted_at_rest(client, user, app):
    secret = login(client, user, app)
    db.session.refresh(user)
    assert secret not in user.totp_secret_enc


def test_admin_can_create_users(client, app):
    admin = make_user("admin@x.es", role="admin")
    login(client, admin, app)
    from app.models import User

    # sin confirmar el código 2FA, gestionar cuentas no hace nada
    client.post("/admin/usuarios/nuevo", data={"name": "Luis", "email": "luis@x.es", "role": "user"})
    assert User.query.filter_by(email="luis@x.es").first() is None
    admin_confirm(client, admin)
    r = client.post("/admin/usuarios/nuevo", data={"name": "Luis", "email": "luis@x.es", "role": "user"})
    assert r.status_code == 302
    u = User.query.filter_by(email="luis@x.es").first()
    assert u and u.must_change_password and not u.totp_confirmed


def test_non_admin_forbidden(auth_client):
    assert auth_client.get("/admin/usuarios").status_code == 403


# ---------------------------------------------------------------------------
# Invoices
# ---------------------------------------------------------------------------
def _client_contact(user_id, country="ES", nif="B12345674"):
    c = Contact(user_id=user_id, kind="cliente", name=f"Cliente {country}", nif=nif, country=country,
                is_eu_operator=country != "ES", address="Calle Mayor 10", postal_code="28013", city="Madrid")
    db.session.add(c)
    db.session.commit()
    return c


def _issue(auth_client, user, contact, price="1000", d="2026-02-10", irpf="15", kind="nacional"):
    series = InvoiceSeries.query.filter_by(user_id=user.id, is_default=True).first()
    r = auth_client.post("/facturas/nueva/emitida", data={
        "series_id": series.id, "invoice_type": "F1", "contact_id": contact.id, "issue_date": d,
        "category": "servicios", "operation_kind": kind, "irpf_rate": irpf, "action": "issue",
        "line_desc": ["Consultoría"], "line_qty": ["1"], "line_price": [price], "line_discount": ["0"],
        "line_vat": ["21"], "line_surcharge": ["0"],
    })
    assert r.status_code == 302, r.data[:500]
    return Invoice.query.order_by(Invoice.id.desc()).first()


def test_issue_invoice_numbering_and_totals(auth_client, user):
    c = _client_contact(user.id)
    a = _issue(auth_client, user, c, d="2026-02-10")
    b = _issue(auth_client, user, c, d="2026-02-11")
    assert a.number == "A2026-0001" and b.number == "A2026-0002"
    assert a.base_total == Decimal("1000.00") and a.vat_total == Decimal("210.00")
    assert a.irpf_total == Decimal("150.00") and a.total == Decimal("1060.00")
    assert a.is_locked


def test_chronology_enforced(auth_client, user):
    c = _client_contact(user.id)
    _issue(auth_client, user, c, d="2026-03-10")
    series = InvoiceSeries.query.filter_by(user_id=user.id, is_default=True).first()
    r = auth_client.post("/facturas/nueva/emitida", data={
        "series_id": series.id, "contact_id": c.id, "issue_date": "2026-03-01", "action": "issue",
        "line_desc": ["x"], "line_qty": ["1"], "line_price": ["10"], "line_vat": ["21"]})
    assert r.status_code == 400  # earlier date than an already issued invoice


def test_issued_invoice_cannot_be_edited_or_deleted(auth_client, user):
    inv = _issue(auth_client, user, _client_contact(user.id))
    r = auth_client.post(f"/facturas/{inv.id}/eliminar")
    assert db.session.get(Invoice, inv.id) is not None
    r = auth_client.get(f"/facturas/{inv.id}/editar")
    assert r.status_code == 302


def test_rectificative(auth_client, user):
    inv = _issue(auth_client, user, _client_contact(user.id))
    r = auth_client.post(f"/facturas/{inv.id}/rectificar", data={"reason": "Precio erróneo"})
    rect = Invoice.query.filter_by(rectified_invoice_id=inv.id).first()
    assert rect and rect.invoice_type == "R1" and rect.total < 0


def test_invoice_pdf(auth_client, user):
    inv = _issue(auth_client, user, _client_contact(user.id))
    r = auth_client.get(f"/facturas/{inv.id}/pdf")
    assert r.status_code == 200 and r.data.startswith(b"%PDF")
    assert Document.query.filter_by(invoice_id=inv.id, generated=True).count() == 1


# ---------------------------------------------------------------------------
# Documents
# ---------------------------------------------------------------------------
def test_upload_and_view_document_isolation(client, app):
    u1 = make_user("u1@x.es")
    u2 = make_user("u2@x.es")
    login(client, u1, app)
    r = client.post("/documentos/subir", data={"files": (io.BytesIO(PDF), "f.pdf")}, content_type="multipart/form-data")
    assert r.status_code == 302
    doc = Document.query.filter_by(user_id=u1.id).first()
    assert client.get(f"/documentos/{doc.id}/ver").status_code == 200
    client.post("/logout")
    login(client, u2, app)
    assert client.get(f"/documentos/{doc.id}/ver").status_code == 404


def test_upload_rejects_fake_pdf(auth_client):
    auth_client.post("/documentos/subir", data={"files": (io.BytesIO(b"<html>evil</html>"), "x.pdf")},
                     content_type="multipart/form-data")
    assert Document.query.count() == 0


# ---------------------------------------------------------------------------
# Verifactu
# ---------------------------------------------------------------------------
def test_hash_matches_aeat_reference_vectors():
    h1, _ = hash_alta("89890001K", "12345678/G33", "01-01-2024", "F1", "12.35", "123.45", "",
                      "2024-01-01T19:20:30+01:00")
    assert h1 == "3C464DAF61ACB827C65FDA19F352A4E3BDC2C640E9E9FC4CC058073F38F12F60"
    h2, _ = hash_alta("89890001K", "12345679/G34", "01-01-2024", "F1", "12.35", "123.45", h1,
                      "2024-01-01T19:20:35+01:00")
    assert h2 == "F7B94CFD8924EDFF273501B01EE5153E4CE8F259766F88CF6ACB8935802A2B97"


def test_verifactu_activation_chain_and_immutability(auth_client, user):
    r = auth_client.post("/verifactu/activar", data={"confirm": "ACTIVAR", "environment": "pruebas"})
    assert UserSettings.query.filter_by(user_id=user.id).first().verifactu_enabled
    c = _client_contact(user.id)
    a = _issue(auth_client, user, c, d="2026-04-01")
    b = _issue(auth_client, user, c, d="2026-04-02")
    recs = VerifactuRecord.query.order_by(VerifactuRecord.chain_seq).all()
    assert [r.chain_seq for r in recs] == [1, 2]
    assert recs[1].prev_hash == recs[0].hash
    assert "prewww2.aeat.es" in recs[0].qr_url and "numserie=A2026-0001" in recs[0].qr_url
    assert verify_chain(user.id)["ok"]
    # cancel → anulación record chained
    auth_client.post(f"/facturas/{b.id}/anular")
    assert VerifactuRecord.query.count() == 3 and verify_chain(user.id)["ok"]
    # immutability
    recs[0].hash = "0" * 64
    with pytest.raises(VerifactuImmutableError):
        db.session.flush()
    db.session.rollback()
    with pytest.raises(VerifactuImmutableError):
        db.session.delete(VerifactuRecord.query.first())
        db.session.flush()
    db.session.rollback()
    # PDF contains the QR block
    assert auth_client.get(f"/facturas/{a.id}/pdf").status_code == 200


def test_verifactu_requires_confirmation(auth_client, user):
    auth_client.post("/verifactu/activar", data={"confirm": "no"})
    assert not UserSettings.query.filter_by(user_id=user.id).first().verifactu_enabled


# ---------------------------------------------------------------------------
# Fiscal calculators & calendar
# ---------------------------------------------------------------------------
def _expense(user_id, base, vat="21", irpf="0", cat="otros", kind="nacional", d=date(2026, 2, 15), nif="B11111111"):
    sup = Contact.query.filter_by(user_id=user_id, nif=nif).first()
    if not sup:
        sup = Contact(user_id=user_id, kind="proveedor", name=f"Prov {nif}", nif=nif, country="ES" if not nif[:2].isalpha() or nif[0] in "AB" else nif[:2])
        db.session.add(sup)
        db.session.flush()
    inv = Invoice(user_id=user_id, direction="recibida", status="registrada", number=f"F-{base}-{cat}", issue_date=d,
                  year=d.year, category=cat, operation_kind=kind, irpf_rate=Decimal(irpf), contact_id=sup.id,
                  contact_name=sup.name, contact_nif=sup.nif, contact_country=sup.country)
    inv.lines.append(InvoiceLine(position=0, description="x", quantity=Decimal(1), unit_price=Decimal(base),
                                 vat_rate=Decimal(vat)))
    inv.recompute_totals()
    db.session.add(inv)
    db.session.commit()
    return inv


def test_303_and_130(auth_client, user):
    c = _client_contact(user.id)
    _issue(auth_client, user, c, price="1000", d="2026-02-10")
    _expense(user.id, "200")
    r303 = calculate("303", user.id, 2026, "1T", {})
    assert r303.box("09") == Decimal("210.00") and r303.box("29") == Decimal("42.00")
    assert r303.result == Decimal("168.00") and r303.result_type == "ingresar"
    r130 = calculate("130", user.id, 2026, "1T", {"dificil_justificacion": "0"})
    # (1000-200)*20% = 160 − retención 150 = 10
    assert r130.box("03") == Decimal("800.00") and r130.box("04") == Decimal("160.00")
    assert r130.box("06") == Decimal("150.00") and r130.result == Decimal("10.00")


def test_130_accumulates_previous_quarters(auth_client, user):
    c = _client_contact(user.id)
    _issue(auth_client, user, c, price="1000", d="2026-02-10", irpf="0")
    _issue(auth_client, user, c, price="1000", d="2026-05-10", irpf="0")
    r = calculate("130", user.id, 2026, "2T", {"dificil_justificacion": "0"})
    assert r.box("01") == Decimal("2000.00") and r.box("05") == Decimal("200.00") and r.result == Decimal("200.00")


def test_intracom_self_assessment(auth_client, user):
    _expense(user.id, "100", kind="intracomunitaria", cat="publicidad", nif="IE6388047V")
    inv = Invoice.query.filter_by(direction="recibida").first()
    assert inv.total == Decimal("100.00")  # VAT not paid to supplier
    r = calculate("303", user.id, 2026, "1T", {})
    assert r.box("11") == Decimal("21.00") and r.box("37") == Decimal("21.00") and r.result == 0
    r349 = calculate("349", user.id, 2026, "1T", {})
    assert r349.tables[0]["rows"][0]["clave"] == "I"


def test_111_115_347(auth_client, user):
    _expense(user.id, "500", irpf="19", cat="alquiler", nif="B22222222")
    _expense(user.id, "300", irpf="15", cat="servicios_profesionales", nif="50000001J")
    _expense(user.id, "4000", cat="compras", nif="B33333333")
    assert calculate("115", user.id, 2026, "1T").result == Decimal("95.00")
    assert calculate("111", user.id, 2026, "1T").result == Decimal("45.00")
    r347 = calculate("347", user.id, 2026, "0A")
    rows = r347.tables[0]["rows"]
    assert len(rows) == 1 and rows[0]["nif"] == "B33333333" and rows[0]["total"] == Decimal("4840.00")


def test_all_models_compute(auth_client, user):
    for code, period in [("303", "1T"), ("390", "0A"), ("130", "1T"), ("131", "1T"), ("111", "1T"), ("190", "0A"),
                         ("115", "1T"), ("180", "0A"), ("349", "1T"), ("347", "0A"), ("100", "0A"), ("036", "AL")]:
        res = calculate(code, user.id, 2026, period, {})
        assert res.model == code
        json.dumps(res.to_dict())


def test_calendar_rules():
    ds = {(d.model, d.period): d for d in deadlines_for_fiscal_year(2026)}
    assert ds[("303", "1T")].end == date(2026, 4, 20)
    assert ds[("111", "4T")].end == date(2027, 1, 20)
    assert ds[("303", "4T")].end == next_business_day(date(2027, 1, 30))  # 30/01/2027 is Saturday → 1 Feb
    assert ds[("303", "4T")].end == date(2027, 2, 1)
    assert ds[("347", "0A")].end == date(2027, 3, 1)  # 28/02/2027 is Sunday
    assert ds[("303", "3T")].end == date(2026, 10, 20)


def test_mark_filed_and_status(auth_client, user):
    r = auth_client.post("/modelos/303/presentado", data={"ejercicio": 2026, "periodo": "1T", "csv_code": "ABC123",
                                                          "presented_at": "2026-04-15"})
    assert r.status_code == 302
    f = TaxFiling.query.filter_by(model="303", year=2026, period="1T").first()
    assert f.status == "presentado" and f.csv_code == "ABC123"


# ---------------------------------------------------------------------------
# Pages render
# ---------------------------------------------------------------------------
def test_all_pages_render(auth_client, user):
    c = _client_contact(user.id)
    inv = _issue(auth_client, user, c)
    pages = ["/inicio", "/facturas/", "/facturas/?tipo=recibida", "/facturas/nueva/emitida", "/facturas/nueva/recibida",
             f"/facturas/{inv.id}", "/contactos/", "/contactos/nuevo", f"/contactos/{c.id}/editar", "/documentos/",
             "/modelos", "/calendario", "/calendario?anio=2027&mes=1", "/calendario.ics", "/ayuda", "/ayuda?ccaa=CN",
             "/ayuda?ccaa=PV", "/dashboards/", "/dashboards/api/datos", "/dashboards/api/facturas", "/verifactu/",
             "/cambiar-password"]
    pages += [f"/ajustes/?tab={t}" for t in ["perfil", "apariencia", "series", "verifactu", "seguridad", "mcp"]]
    for code in ["303", "390", "130", "131", "111", "190", "115", "180", "349", "347", "100", "036"]:
        pages += [f"/modelos/{code}", f"/modelos/{code}/exportar.pdf", f"/modelos/{code}/exportar.csv",
                  f"/modelos/{code}/exportar.json"]
    for p in pages:
        r = auth_client.get(p)
        assert r.status_code == 200, (p, r.status_code)


# ---------------------------------------------------------------------------
# MCP
# ---------------------------------------------------------------------------
def _rpc(client, token, method, params=None, id_=1):
    return client.post("/mcp", json={"jsonrpc": "2.0", "id": id_, "method": method, "params": params or {}},
                       headers={"Authorization": f"Bearer {token}"})


def test_mcp_flow(client, app):
    u = make_user("mcp@x.es")
    tok, raw = ApiToken.generate(u.id, "test")
    db.session.add(tok)
    db.session.commit()
    assert client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"}).status_code == 401
    r = _rpc(client, raw, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                         "clientInfo": {"name": "t", "version": "1"}})
    assert r.json["result"]["protocolVersion"] == "2025-06-18"
    n = client.post("/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"},
                    headers={"Authorization": f"Bearer {raw}"})
    assert n.status_code == 202
    tools = {t["name"] for t in _rpc(client, raw, "tools/list").json["result"]["tools"]}
    assert {"listar_facturas", "resumen_ingresos_gastos", "proximos_modelos", "estado_presentaciones",
            "subir_documento", "registrar_factura_recibida"} <= tools
    r = _rpc(client, raw, "tools/call", {"name": "registrar_factura_recibida", "arguments": {
        "proveedor_nombre": "Papelería", "numero": "P-1", "base_imponible": 100, "tipo_iva": 21,
        "fecha": "2026-03-01", "categoria": "material_oficina",
        "nombre_fichero": "p.pdf", "contenido_base64": base64.b64encode(PDF).decode()}})
    res = r.json["result"]
    assert not res["isError"], res
    assert res["structuredContent"]["factura"]["total"] == 121.0 and res["structuredContent"]["documento"]
    r = _rpc(client, raw, "tools/call", {"name": "resumen_ingresos_gastos", "arguments": {"desde": "2026-01-01", "hasta": "2026-12-31"}})
    assert r.json["result"]["structuredContent"]["gastos_deducibles"] == 100.0
    r = _rpc(client, raw, "tools/call", {"name": "proximos_modelos", "arguments": {"dias": 120}})
    assert "obligaciones" in r.json["result"]["structuredContent"]
    r = _rpc(client, raw, "tools/call", {"name": "estado_presentaciones", "arguments": {"ejercicio": 2026}})
    assert r.json["result"]["structuredContent"]["presentaciones"]
    r = _rpc(client, raw, "tools/call", {"name": "calcular_modelo", "arguments": {"modelo": "303", "ejercicio": 2026, "periodo": "1T"}})
    assert r.json["result"]["structuredContent"]["model"] == "303"
    r = _rpc(client, raw, "tools/call", {"name": "obtener_factura", "arguments": {"id": 99999}})
    assert r.json["result"]["isError"]


def test_mcp_readonly_token(client, app):
    u = make_user("ro@x.es")
    tok, raw = ApiToken.generate(u.id, "ro", can_write=False)
    db.session.add(tok)
    db.session.commit()
    names = {t["name"] for t in _rpc(client, raw, "tools/list").json["result"]["tools"]}
    assert "subir_documento" not in names
    r = _rpc(client, raw, "tools/call", {"name": "subir_documento", "arguments": {"contenido_base64": "x"}})
    assert r.json["result"]["isError"]


def test_verifactu_production_needs_certificate_and_starts_new_chain(app, auth_client, user):
    """La leyenda VERI*FACTU solo aparece si el registro se remite a la AEAT: producción exige certificado."""
    import io

    import pypdf

    def pdf_text(inv):
        return "".join(p.extract_text() for p in pypdf.PdfReader(io.BytesIO(
            auth_client.get(f"/facturas/{inv.id}/pdf").data)).pages)

    s = UserSettings.query.filter_by(user_id=user.id).first()
    auth_client.post("/verifactu/activar", data={"confirm": "ACTIVAR", "environment": "produccion"})
    db.session.refresh(s)
    assert not s.verifactu_enabled  # sin certificado ni productor no se puede activar en producción
    auth_client.post("/verifactu/activar", data={"confirm": "ACTIVAR", "environment": "pruebas"})
    c = _client_contact(user.id)
    a = _issue(auth_client, user, c, d="2026-04-01")
    text = pdf_text(a)
    assert "ENTORNO DE PRUEBAS" in text and "VERI*FACTU" not in text
    auth_client.post("/verifactu/produccion", data={"confirm": "PRODUCCION"})
    db.session.refresh(s)
    assert s.verifactu_environment == "pruebas"  # sigue faltando el certificado
    app.config.update(VERIFACTU_CERT_PEM="/x/cert.pem", VERIFACTU_KEY_PEM="/x/key.pem", OPERATOR_NIF="B12345674",
                      OPERATOR_NAME="Gestoría Ejemplo SL")
    auth_client.post("/verifactu/produccion", data={"confirm": "PRODUCCION"})
    db.session.refresh(s)
    assert s.verifactu_environment == "pruebas"  # falta que el administrador autorice el uso del certificado
    user.can_use_certificate = True
    db.session.commit()
    auth_client.post("/verifactu/produccion", data={"confirm": "PRODUCCION"})
    db.session.refresh(s)
    assert s.verifactu_environment == "produccion"
    b = _issue(auth_client, user, c, d="2026-04-02")
    recs = VerifactuRecord.query.order_by(VerifactuRecord.chain_seq).all()
    assert [(r.chain_seq, r.environment, r.prev_hash) for r in recs] == [(1, "pruebas", ""), (2, "produccion", "")]
    assert "www2.agenciatributaria.gob.es" in recs[1].qr_url and "<sum1:NIF>B12345674</sum1:NIF>" in recs[1].xml_payload
    text = pdf_text(b)
    assert "VERI*FACTU" in text and "ENTORNO DE PRUEBAS" not in text
    # la anulación de la factura de pruebas sigue la cadena de pruebas; la integridad se comprueba por entorno
    auth_client.post(f"/facturas/{a.id}/anular")
    last = VerifactuRecord.query.order_by(VerifactuRecord.chain_seq.desc()).first()
    assert (last.chain_seq, last.environment, last.prev_hash) == (3, "pruebas", recs[0].hash)
    assert verify_chain(user.id)["ok"]


def test_series_format_is_whitelisted_and_numbers_never_repeat(auth_client, user):
    """Numeración (art. 6.1.a RD 1619/2012): formato acotado y ningún número emitido repetido."""
    from app.invoices.services import InvoiceError, issue
    from app.settings.routes import apply_series

    def errors(fmt, **extra):
        return apply_series(user.id, InvoiceSeries(user_id=user.id), {"code": "Z", "number_format": fmt, **extra})[0]

    assert errors("FIJA-{year}")                               # sin {num}: todas las facturas con el mismo número
    assert errors("{serie.__class__}{num}")                    # acceso a atributos
    assert errors("{num:0300000000d}")                         # ancho desmesurado
    assert errors("{num}-{num}") and errors('A"{num}')
    assert errors("B-{num:05d}", reset_yearly="on")            # reinicio anual sin el año en el formato
    assert errors("B-{num:05d}") == [] and errors("{serie}/{yy}/{num:04d}", reset_yearly="on") == []

    # dos series que generan el mismo número: la segunda emisión se rechaza
    a = InvoiceSeries.query.filter_by(user_id=user.id, is_default=True).first()
    twin = InvoiceSeries(user_id=user.id, code="A2", number_format="A{year}-{num:04d}", reset_yearly=True)
    db.session.add(twin)
    db.session.commit()
    c = _client_contact(user.id)
    first = _issue(auth_client, user, c, d="2026-04-01")
    assert first.number == "A2026-0001"
    dup = Invoice(user_id=user.id, direction="emitida", status="borrador", series_id=twin.id, issue_date=date(2026, 4, 2),
                  year=2026, invoice_type="F1", operation_kind="nacional", contact_id=c.id, contact_name=c.name,
                  contact_nif=c.nif, contact_address=c.address)
    dup.lines.append(InvoiceLine(position=0, description="x", quantity=Decimal(1), unit_price=Decimal(10), vat_rate=Decimal(21)))
    dup.recompute_totals()
    db.session.add(dup)
    db.session.flush()
    with pytest.raises(InvoiceError):
        issue(dup)
    db.session.rollback()
    # una serie con facturas emitidas no cambia ni de formato ni de reinicio anual
    apply_series(user.id, a, {"code": a.code, "number_format": a.number_format, "active": "on"})
    assert a.reset_yearly is True
