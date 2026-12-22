"""Regresiones de la revisión de seguridad previa a producción."""
import io
import re
from datetime import date
from decimal import Decimal as D

import pytest

from app.extensions import db
from app.models import ApiToken, Contact, Document, Invoice, InvoiceLine, InvoiceSeries, TaxFiling, TaxProfile
from tests.conftest import PASSWORD, admin_confirm, login, make_user


def _issued(user, number_date=date(2026, 5, 4)):
    from app.invoices.services import contact_snapshot, issue

    c = Contact(user_id=user.id, kind="cliente", name="Acme SL", nif="B12345674", address="C/ Uno 1")
    db.session.add(c)
    db.session.flush()
    s = InvoiceSeries.query.filter_by(user_id=user.id, is_default=True).first()
    inv = Invoice(user_id=user.id, direction="emitida", status="borrador", series_id=s.id, issue_date=number_date,
                  year=number_date.year, invoice_type="F1", operation_kind="nacional")
    contact_snapshot(inv, c)
    inv.lines.append(InvoiceLine(position=0, description="Servicio", quantity=D(1), unit_price=D(100), vat_rate=D(21)))
    inv.recompute_totals()
    db.session.add(inv)
    db.session.flush()
    issue(inv)
    db.session.commit()
    return inv


def _other_browser():
    """Los tests comparten un contexto de aplicación y Flask-Login guarda en él el usuario ya cargado: al cambiar
    de navegador (otro cliente de pruebas) hay que olvidarlo, como ocurre en producción en cada petición."""
    from flask import g

    g.pop("_login_user", None)


def _pdf_text(data: bytes) -> str:
    import pypdf

    return "".join(p.extract_text() for p in pypdf.PdfReader(io.BytesIO(data)).pages)


# ------------------------------------------------------------------ sesiones
def test_secret_key_must_be_strong(monkeypatch):
    from app import create_app
    from app.config import Config

    monkeypatch.setattr(Config, "SECRET_KEY", "cambia-esto-por-una-clave-larga-y-aleatoria")
    with pytest.raises(RuntimeError):
        create_app("production")
    monkeypatch.setattr(Config, "SECRET_KEY", "corta")
    with pytest.raises(RuntimeError):
        create_app("production")


def test_testing_config_cannot_come_from_environment(monkeypatch):
    from app.config import Config, TestingConfig, get_config

    monkeypatch.setenv("FLASK_ENV", "testing")
    assert get_config() is Config and get_config("testing") is TestingConfig


def test_logout_and_password_change_revoke_old_sessions(app, user):
    a, b = app.test_client(), app.test_client()
    login(a, user, app)
    import time

    import pyotp

    from app.security import decrypt_secret

    # segundo dispositivo (otro paso de tiempo del TOTP para no chocar con la protección de repetición)
    _other_browser()
    b.post("/login", data={"email": user.email, "password": PASSWORD})
    db.session.refresh(user)
    b.post("/2fa/verificar", data={"code": pyotp.TOTP(decrypt_secret(user.totp_secret_enc)).at(time.time() + 30)})
    def status(c):
        _other_browser()
        return c.get("/inicio").status_code

    assert status(a) == 200 and status(b) == 200
    # cambiar la contraseña en A cierra B y mantiene A
    new = "OtraClaveSegura5678"
    _other_browser()
    r = a.post("/cambiar-password", data={"current": PASSWORD, "password": new, "password2": new})
    assert r.status_code == 302
    assert status(a) == 200
    assert status(b) == 302
    # una copia de la cookie de A deja de valer al cerrar sesión
    stolen = app.test_client()
    stolen.set_cookie("session", a.get_cookie("session").value)
    assert status(stolen) == 200
    _other_browser()
    a.post("/logout")
    assert status(stolen) == 302


def test_admin_password_reset_revokes_sessions_and_tokens(app, client):
    admin = make_user("admin@x.es", role="admin")
    victim = make_user("u@x.es")
    tok, raw = ApiToken.generate(victim.id, "Claude")
    db.session.add(tok)
    db.session.commit()
    vc = app.test_client()
    login(vc, victim, app)
    _other_browser()
    login(client, admin, app)
    admin_confirm(client, admin)
    r = client.post(f"/admin/usuarios/{victim.id}/reset-password", follow_redirects=True)
    html = r.data.decode()
    assert "Contraseña temporal para" in html and victim.email in html
    assert "Contraseña temporal para" not in client.get("/admin/usuarios").data.decode()  # solo se muestra una vez
    _other_browser()
    assert vc.get("/inicio").status_code == 302
    r = app.test_client().post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"},
                               headers={"Authorization": f"Bearer {raw}"})
    assert r.status_code == 401


def test_one_time_secrets_are_not_readable_in_the_cookie(app, auth_client, user):
    import base64

    auth_client.post("/ajustes/mcp/tokens", data={"name": "Claude"})
    cookie = auth_client.get_cookie("session").value
    payload = cookie.split(".")[1] if cookie.startswith(".") else cookie.split(".")[0]
    raw = base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4))
    if cookie.startswith("."):
        import zlib

        raw = zlib.decompress(raw)
    assert b"ga_" not in raw
    html = auth_client.get("/ajustes/?tab=mcp").data.decode()
    assert re.search(r"ga_[A-Za-z0-9_\-]{20,}", html)  # el usuario sí lo ve, una vez


def test_step_up_failures_lock_and_close_the_session(app, auth_client, user):
    for _ in range(app.config["LOGIN_MAX_FAILED"]):
        r = auth_client.post("/ajustes/seguridad/exportar-datos", data={"code": "000000"})
    assert "/login" in r.headers["Location"]
    db.session.refresh(user)
    assert user.is_locked()
    assert auth_client.get("/inicio").status_code == 302


# ------------------------------------------------------------------ redirecciones
@pytest.mark.parametrize("target,ok", [
    ("/facturas/", True), ("/modelos?x=1", True), ("//evil.example", False), ("/\t/evil.example", False),
    ("/\\evil.example", False), ("https://evil.example", False), ("/\n/evil", False), ("", False), (None, False),
])
def test_safe_next(target, ok):
    from app.utils import safe_next

    assert bool(safe_next(target)) is ok and safe_next(target) in (target, None)


def test_login_does_not_redirect_outside(app, client, user):
    secret = login(client, user, app)
    client.post("/logout")
    import time

    import pyotp

    client.post("/login?next=/%09/evil.example", data={"email": user.email, "password": PASSWORD})
    r = client.post("/2fa/verificar?next=/%09/evil.example", data={"code": pyotp.TOTP(secret).at(time.time() + 30)})
    assert r.status_code == 302 and "evil" not in r.headers["Location"]


# ------------------------------------------------------------------ facturas
def test_issued_invoice_pdf_never_changes(app, auth_client, user):
    inv = _issued(user)
    first = auth_client.get(f"/facturas/{inv.id}/pdf").data
    assert "12345678Z" in _pdf_text(first)
    p = TaxProfile.query.filter_by(user_id=user.id).first()
    p.nif, p.nombre_fiscal = "87654321X", "Otro Nombre"
    db.session.commit()
    again = auth_client.get(f"/facturas/{inv.id}/pdf").data
    assert again == first and "87654321X" not in _pdf_text(again)
    # el PDF archivado no se puede desvincular (y por tanto tampoco borrar)
    doc = Document.query.filter_by(invoice_id=inv.id, generated=True).one()
    auth_client.post(f"/documentos/{doc.id}/vincular", data={"invoice_id": ""})
    db.session.refresh(doc)
    assert doc.invoice_id == inv.id
    auth_client.post(f"/documentos/{doc.id}/eliminar")
    assert db.session.get(Document, doc.id) is not None


# ------------------------------------------------------------------ MCP
def _mcp(app, raw, method="tools/call", **params):
    return app.test_client().post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
                                  headers={"Authorization": f"Bearer {raw}"})


def test_read_only_token_gets_no_upload_link_and_links_die_with_the_token(app, user):
    ro, raw_ro = ApiToken.generate(user.id, "lectura", can_write=False)
    rw, raw_rw = ApiToken.generate(user.id, "escritura")
    db.session.add_all([ro, rw])
    db.session.commit()
    args = {"modelo": "303", "ejercicio": 2026, "periodo": "1T"}
    g = _mcp(app, raw_ro, name="guia_presentacion_aeat", arguments=args).json["result"]["structuredContent"]
    assert g["enlace_subida_justificante"] is None
    g = _mcp(app, raw_rw, name="guia_presentacion_aeat", arguments=args).json["result"]["structuredContent"]
    link = g["enlace_subida_justificante"]
    path = "/" + link.split("/", 3)[3]
    assert app.test_client().get(path).status_code == 200
    rw.revoked_at = db.func.now()
    db.session.commit()
    c = app.test_client()
    assert c.get(path).status_code == 404
    assert c.post(path, data={"csv_code": "ABC123"}).status_code == 404
    assert TaxFiling.query.filter_by(user_id=user.id, status="presentado").count() == 0


def test_mcp_rejects_big_batches_and_bad_params(app, user):
    tok, raw = ApiToken.generate(user.id, "Claude")
    db.session.add(tok)
    db.session.commit()
    c = app.test_client()
    h = {"Authorization": f"Bearer {raw}"}
    batch = [{"jsonrpc": "2.0", "id": i, "method": "ping"} for i in range(21)]
    assert c.post("/mcp", json=batch, headers=h).status_code == 400
    assert c.post("/mcp", json=batch[:20], headers=h).status_code == 200
    r = c.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": [1, 2]}, headers=h)
    assert r.status_code == 200 and r.json["error"]["code"] == -32602


def test_mcp_needs_current_terms(app):
    u = make_user("sin@x.es", accepted=False)
    tok, raw = ApiToken.generate(u.id, "Claude")
    db.session.add(tok)
    db.session.commit()
    res = _mcp(app, raw, name="panel_inicio", arguments={}).json["result"]
    assert res["isError"] and "condiciones de uso" in res["content"][0]["text"]


# ------------------------------------------------------------------ exportaciones
def test_exports_do_not_carry_formulas_or_markup(app, auth_client, user):
    from openpyxl import load_workbook

    from app.utils import csv_text

    assert csv_text("=HYPERLINK(1)") == "'=HYPERLINK(1)" and csv_text("@x") == "'@x"
    assert csv_text("-12,50") == "-12,50" and csv_text("Acme") == "Acme" and csv_text(5) == 5
    sup = Contact(user_id=user.id, kind="proveedor", name='=HYPERLINK("http://x","y")', nif="A28015865", address="x")
    db.session.add(sup)
    db.session.flush()
    inv = Invoice(user_id=user.id, direction="recibida", status="pagada", number="=1+1", issue_date=date(2026, 5, 3),
                  year=2026, category="suministros", contact_id=sup.id, contact_name=sup.name, contact_nif=sup.nif,
                  deductible=True)
    inv.lines.append(InvoiceLine(position=0, description="Fibra", quantity=D(1), unit_price=D(50), vat_rate=D(21)))
    inv.recompute_totals()
    db.session.add(inv)
    db.session.commit()
    wb = load_workbook(io.BytesIO(auth_client.get("/libros-registro.xlsx?ejercicio=2026").data))
    assert not [c for ws in wb for row in ws.iter_rows() for c in row if c.data_type == "f"]


def test_private_responses_are_not_cached(app, auth_client, user):
    inv = _issued(user)
    assert auth_client.get(f"/facturas/{inv.id}/pdf").headers["Cache-Control"] == "no-store"
    assert auth_client.get("/inicio").headers["Cache-Control"] == "no-store"
    assert "no-store" not in auth_client.get("/static/css/app.css").headers.get("Cache-Control", "")


def test_territory_cannot_change_after_registered_invoices(app, auth_client, user):
    from app.models import UserSettings
    from app.ticketbai.service import territory_of

    app.config.update(VERIFACTU_CERT_PEM="/x/c.pem", VERIFACTU_KEY_PEM="/x/k.pem", OPERATOR_NIF="B12345674")
    user.can_use_certificate = True
    db.session.commit()
    auth_client.post("/verifactu/activar", data={"confirm": "ACTIVAR", "environment": "produccion"})
    assert UserSettings.query.filter_by(user_id=user.id).first().verifactu_environment == "produccion"
    _issued(user, date.today())
    auth_client.post("/foral/", data={"territorio": "navarra"})
    p = TaxProfile.query.filter_by(user_id=user.id).first()
    db.session.refresh(p)
    assert territory_of(p) == "comun"


# ------------------------------------------------------------------ segunda tanda: cifrado, tokens, administración
def test_employee_sensitive_data_is_encrypted_at_rest(app, user):
    """IBAN, afiliación, discapacidad y situación familiar no quedan en claro en la base de datos (art. 32 RGPD)."""
    from sqlalchemy import text

    from app.account_data import export_rows
    from app.crypto_fields import PREFIX, encrypt_pending, pending_plaintext
    from app.labor import service
    from app.models import Employee

    e = service.save_employee(user.id, {"first_name": "Ana", "last_names": "Sol", "nif": "00000000T",
                                        "naf": "281234567890", "iban": "ES7921000813610123456789",
                                        "discapacidad": "33"})
    db.session.commit()
    raw = db.session.execute(text("SELECT naf, iban, discapacidad FROM employees")).one()
    assert all(v.startswith(PREFIX) for v in raw) and "ES79" not in "".join(raw)
    db.session.expire_all()
    e = Employee.query.one()
    assert (e.naf, e.iban, e.discapacidad) == ("281234567890", "ES7921000813610123456789", "33")
    assert export_rows(user.id)["employees"][0]["iban"] == "ES7921000813610123456789"   # la exportación, legible
    # datos de una instalación anterior, en claro: se leen igual y «encrypt-data» los cifra
    db.session.execute(text("UPDATE employees SET iban = 'ES0000000000000000000001'"))
    db.session.commit()
    db.session.expire_all()
    assert Employee.query.one().iban == "ES0000000000000000000001" and pending_plaintext() == 1
    assert encrypt_pending() == 1
    db.session.commit()
    assert pending_plaintext() == 0
    db.session.expire_all()
    assert Employee.query.one().iban == "ES0000000000000000000001"


def test_tokens_expire(app, user):
    from datetime import timedelta

    from app.models import utcnow

    tok, raw = ApiToken.generate(user.id, "Claude", days=30)
    db.session.add(tok)
    db.session.commit()
    assert tok.expires_at and tok.usable
    assert _mcp(app, raw, method="ping").status_code == 200
    tok.expires_at = utcnow() - timedelta(minutes=1)
    db.session.commit()
    assert tok.expired and not tok.usable
    assert _mcp(app, raw, method="ping").status_code == 401


def test_new_tokens_default_to_90_days_and_read_only(app, auth_client, user):
    auth_client.post("/ajustes/mcp/tokens", data={"name": "Claude"})
    tok = ApiToken.query.filter_by(user_id=user.id).one()
    assert not tok.can_write and 89 <= (tok.expires_at - tok.created_at).days <= 90
    auth_client.post("/ajustes/mcp/tokens", data={"name": "Eterno", "days": "0", "can_write": "on"})
    tok = ApiToken.query.filter_by(name="Eterno").one()
    assert tok.can_write and tok.expires_at is None


def test_assistant_reads_are_logged_once_per_day(app, user):
    from app.models import AuditLog

    tok, raw = ApiToken.generate(user.id, "Claude", can_write=False)
    db.session.add(tok)
    db.session.commit()
    for name in ("panel_inicio", "panel_inicio", "listar_facturas"):
        assert not _mcp(app, raw, name=name, arguments={}).json["result"]["isError"]
    rows = AuditLog.query.filter_by(user_id=user.id, action="mcp_consultas").all()
    assert len(rows) == 1
    assert "3 consultas" in rows[0].detail and "panel_inicio, listar_facturas" in rows[0].detail


def test_admin_actions_need_2fa_confirmation(app, client):
    admin = make_user("admin2@x.es", role="admin")
    other = make_user("otro@x.es")
    login(client, admin, app)
    html = client.get("/admin/usuarios").data.decode()
    assert "Confirma que eres tú" in html
    r = client.post(f"/admin/usuarios/{other.id}/reset-2fa")
    assert r.status_code == 302 and db.session.get(type(other), other.id).is_active
    client.post(f"/admin/usuarios/{other.id}/activo")
    db.session.refresh(other)
    assert other.is_active                                   # sin confirmar no se desactiva
    assert client.post("/admin/confirmar", data={"code": "000000"}).status_code == 302
    admin_confirm(client, admin)
    assert "Confirma que eres tú" not in client.get("/admin/usuarios").data.decode()
    client.post(f"/admin/usuarios/{other.id}/activo")
    db.session.refresh(other)
    assert not other.is_active
    # autorización del certificado (también para uno mismo)
    client.post(f"/admin/usuarios/{admin.id}/certificado")
    db.session.refresh(admin)
    assert admin.can_use_certificate


def test_user_can_request_account_deletion(app, auth_client, user):
    import time

    import pyotp

    from app.models import AuditLog
    from app.security import decrypt_secret

    assert "Darme de baja" in auth_client.get("/ajustes/?tab=seguridad").data.decode()
    auth_client.post("/ajustes/seguridad/solicitar-baja", data={"code": "000000"})
    db.session.refresh(user)
    assert user.deletion_requested_at is None
    code = pyotp.TOTP(decrypt_secret(user.totp_secret_enc)).at(time.time() + 30)
    r = auth_client.post("/ajustes/seguridad/solicitar-baja", data={"code": code}, follow_redirects=True)
    db.session.refresh(user)
    assert user.deletion_requested_at is not None and "Solicitud de baja registrada" in r.data.decode()
    assert AuditLog.query.filter_by(user_id=user.id, action="account_deletion_requested").count() == 1
    auth_client.post("/ajustes/seguridad/solicitar-baja", data={"cancel": "1"})
    db.session.refresh(user)
    assert user.deletion_requested_at is None


def test_ticketbai_production_needs_license_and_authorisation(app, auth_client, user):
    from app.models import UserSettings

    p = TaxProfile.query.filter_by(user_id=user.id).first()
    p.territorio, p.comunidad_autonoma = "bizkaia", "PV"
    db.session.commit()
    s = UserSettings.query.filter_by(user_id=user.id).first()
    r = auth_client.post("/foral/", data={"territorio": "bizkaia", "entorno": "produccion"}, follow_redirects=True)
    db.session.refresh(s)
    assert s.ticketbai_environment == "pruebas" and "licencia" in r.data.decode()
    auth_client.post("/foral/", data={"territorio": "bizkaia", "entorno": "produccion", "licencia": "TBAIBI00000000PRUEBA"})
    db.session.refresh(s)
    assert s.ticketbai_environment == "pruebas"            # falta la autorización del administrador
    user.can_use_certificate = True
    db.session.commit()
    auth_client.post("/foral/", data={"territorio": "bizkaia", "entorno": "produccion", "licencia": "TBAIBI00000000PRUEBA"})
    db.session.refresh(s)
    assert s.ticketbai_environment == "produccion"


def test_simultaneous_writes_get_a_clear_message(app):
    from sqlalchemy.exc import IntegrityError

    @app.route("/_choque")            # la ruta se añade antes de la primera petición
    def _choque():
        raise IntegrityError("INSERT", {}, Exception("UNIQUE constraint failed"))

    r = app.test_client().get("/_choque")
    assert r.status_code == 409 and "Operación simultánea" in r.data.decode()
