"""Sociedades de la cuenta con lo que protege los datos: certificado, baja, registro de consultas y cifrado."""
import json
from datetime import date, datetime

import pytest
import sqlalchemy as sa

from app import tenancy
from app.extensions import db
from app.models import ApiToken, AuditLog, Employee, User, UserSettings, VerifactuRecord, utcnow
from app.verifactu import service as vf
from tests.conftest import admin_confirm, login, make_user
from tests.test_mcp_parity import mcp  # noqa: F401


def _sl(owner, name="Obras Norte SL", forma="sl"):
    h = tenancy.create_entity(owner, name, forma)
    db.session.commit()
    return h


def test_cada_sociedad_necesita_su_propia_autorizacion_del_certificado(app, client):
    admin, ana = make_user("admin@x.es", role="admin"), make_user("ana@x.es")
    sl = _sl(ana)
    login(client, admin, app)
    url = f"/admin/usuarios/{sl.id}/certificado"
    client.post(url)  # sin confirmar el 2FA no hace nada
    db.session.refresh(sl)
    assert not sl.can_use_certificate
    admin_confirm(client, admin)

    client.post(f"/admin/usuarios/{ana.id}/certificado")
    db.session.expire_all()
    assert vf.certificate_authorized(ana.id) and not vf.certificate_authorized(sl.id)
    assert any("te autorice" in b for b in vf.production_blockers(admin.id))
    assert any("autorice a «Obras Norte SL»" in b for b in vf.production_blockers(sl.id))
    assert not any("autoric" in b for b in vf.production_blockers(ana.id))

    html = client.get("/admin/usuarios").data.decode()
    assert "Obras Norte SL" in html and url in html and "entidad.invalid" not in html
    client.post(url)
    db.session.expire_all()
    assert vf.certificate_authorized(sl.id)
    detail = AuditLog.query.filter_by(action="user_certificate").order_by(AuditLog.id.desc()).first().detail
    assert "Obras Norte SL" in detail and "ana@x.es" in detail and "entidad.invalid" not in detail


def test_los_demas_actos_de_administracion_no_alcanzan_a_una_sociedad(app, client):
    admin, ana = make_user("admin@x.es", role="admin"), make_user("ana@x.es")
    sl = _sl(ana)
    login(client, admin, app)
    admin_confirm(client, admin)
    for action in ("rol", "activo", "reset-2fa", "reset-password", "eliminar"):
        assert client.post(f"/admin/usuarios/{sl.id}/{action}").status_code == 404, action
    assert db.session.get(User, sl.id).is_active


def test_no_se_remite_en_produccion_por_una_sociedad_sin_autorizar(app, monkeypatch):
    from app.verifactu import sender

    monkeypatch.setattr(sender, "certificate_configured", lambda: True)

    ana = make_user()
    ana.can_use_certificate = True
    sl = _sl(ana)
    db.session.add(VerifactuRecord(user_id=sl.id, record_type="alta", chain_seq=1, nif_emisor="B12345674",
                                   num_serie="1", fecha_expedicion="01-12-2026", fecha_hora_huso="x", hash="A" * 64,
                                   hash_input="x", environment="produccion"))
    db.session.commit()
    out = sender.send_pending(sl.id)
    assert out["sent"] == 0 and "no ha autorizado" in out["error"]


def test_ticketbai_en_produccion_mira_la_autorizacion_de_la_sociedad(app, client):
    from app.ticketbai import service

    ana = make_user()
    ana.can_use_certificate = True
    sl = _sl(ana)
    login(client, ana, app)
    client.post("/sociedades/cambiar", data={"holder_id": sl.id})
    form = {"territorio": "bizkaia", "licencia": "TBAILIC", "entorno": "produccion"}
    r = client.post("/foral/", data=form, follow_redirects=True).data.decode()
    assert "autorice a «Obras Norte SL»" in r
    assert UserSettings.query.filter_by(user_id=sl.id).one().ticketbai_environment != "produccion"
    assert service.production_blocker(ana.id, "TBAILIC") is None
    sl = db.session.get(User, sl.id)
    sl.can_use_certificate = True
    db.session.commit()
    client.post("/foral/", data=form)
    db.session.expire_all()
    assert UserSettings.query.filter_by(user_id=sl.id).one().ticketbai_environment == "produccion"


def test_la_solicitud_de_baja_cuenta_lo_que_deben_conservar_las_sociedades(app, client):
    import time

    import pyotp

    from app.models import Invoice
    from app.security import decrypt_secret

    ana = make_user()
    sl = _sl(ana)
    db.session.add(Invoice(user_id=sl.id, direction="recibida", status="recibida", number="A1", contact_name="X",
                           issue_date=date.today(), year=date.today().year))
    sl.is_active_flag = False  # también si está archivada
    db.session.commit()
    login(client, ana, app)
    db.session.refresh(ana)
    code = pyotp.TOTP(decrypt_secret(ana.totp_secret_enc)).at(time.time() + 30)
    html = client.post("/ajustes/seguridad/solicitar-baja", data={"code": code}, follow_redirects=True).data.decode()
    assert "facturas emitidas o recibidas" in html and "suprimirá por completo.</" not in html
    db.session.expire_all()
    assert ana.deletion_requested_at and not sl.deletion_requested_at


def test_las_consultas_del_asistente_se_anotan_por_titular(mcp):  # noqa: F811
    sl = _sl(mcp.user, "100% Obras_SL")
    for _ in range(2):
        mcp("listar_facturas", titular_id=sl.id)
    mcp("panel_inicio", titular_id=sl.id)
    mcp("listar_facturas", titular_id=mcp.user.id)
    rows = [r.detail for r in AuditLog.query.filter_by(action="mcp_consultas", user_id=mcp.user.id).order_by(AuditLog.id)]
    assert len(rows) == 2
    assert rows[0].startswith("[100% Obras_SL] token «") and "3 consultas" in rows[0] and "panel_inicio" in rows[0]
    assert rows[1].startswith("token «") and "1 consultas" in rows[1]


def test_un_enlace_del_asistente_deja_de_valer_al_caducar_su_token(app, client):
    from datetime import timedelta

    from flask import g

    from app.fiscal import presentacion as pres

    ana = make_user()
    tok, _ = ApiToken.generate(ana.id, "Claude", days=1)
    db.session.add(tok)
    db.session.commit()
    with app.test_request_context():
        g.mcp_token = tok
        link = pres.make_token(ana.id, "libros", "303", 2026, "1T")
    g.pop("mcp_token", None)
    assert client.get(f"/presentar/fichero/{link}").status_code == 200
    tok.expires_at = utcnow() - timedelta(minutes=1)
    db.session.commit()
    assert client.get(f"/presentar/fichero/{link}").status_code == 404


def test_los_trabajadores_de_una_sociedad_tambien_se_guardan_cifrados(app):
    from app.account_data import export_rows

    sl = _sl(make_user())
    db.session.add(Employee(user_id=sl.id, first_name="Luis", last_names="Gil", nif="12345678Z", iban="ES1234"))
    db.session.commit()
    raw = db.session.execute(sa.text("SELECT iban FROM employees")).scalar()
    assert raw.startswith("enc:v1:")
    assert "ES1234" in json.dumps(export_rows(sl.id))


@pytest.mark.parametrize("before", ["4c3db5bdaad9", "a41c7e90b2d5", "dc39bc430d6e"])
def test_se_actualiza_desde_cualquiera_de_las_dos_ramas(tmp_path, monkeypatch, before):
    """Titulares y cifrado salen de la misma migración: una instalación puede tener ya una de las dos, o ninguna."""
    from flask_migrate import downgrade, upgrade

    from app import create_app
    from app.config import TestingConfig

    monkeypatch.setattr("logging.config.fileConfig", lambda *a, **k: None)  # no tocar los logs de otros tests
    monkeypatch.setattr(TestingConfig, "SQLALCHEMY_DATABASE_URI", f"sqlite:///{tmp_path / 'm.db'}")
    app = create_app("testing")
    with app.app_context():
        upgrade(revision=before)
        cols = {c["name"] for c in sa.inspect(db.engine).get_columns("users")}
        assert ("owner_id" in cols) == (before == "a41c7e90b2d5")
        assert ("can_use_certificate" in cols) == (before == "dc39bc430d6e")
        upgrade()
        insp = sa.inspect(db.engine)
        assert {"owner_id", "can_use_certificate"} <= {c["name"] for c in insp.get_columns("users")}
        assert insp.has_table("tenants")
        downgrade(revision="4c3db5bdaad9")
        assert not sa.inspect(db.engine).has_table("tenants")
        db.engine.dispose()


def test_al_cifrar_no_quedan_restos_en_claro_en_el_fichero(tmp_path, monkeypatch):
    """SQLite no borra de verdad lo que sustituye: sin secure_delete el IBAN seguía legible en las páginas libres."""
    from flask_migrate import upgrade

    from app import create_app
    from app.config import TestingConfig

    monkeypatch.setattr("logging.config.fileConfig", lambda *a, **k: None)
    path = tmp_path / "m.db"
    monkeypatch.setattr(TestingConfig, "SQLALCHEMY_DATABASE_URI", f"sqlite:///{path}")
    app = create_app("testing")
    iban = "ES9121000418450200051332"
    with app.app_context():
        upgrade(revision="4c3db5bdaad9")
        meta = sa.MetaData()
        rows = {"users": {"email": "a@ejemplo.es", "name": "Ana", "password_hash": "x"},
                "employees": {"user_id": 1, "first_name": "Luis", "last_names": "Gil", "nif": "12345678Z", "iban": iban}}
        with db.engine.begin() as c:
            for name, values in rows.items():
                table = sa.Table(name, meta, autoload_with=c, resolve_fks=False)
                for col in table.columns:  # las columnas obligatorias que no importan aquí
                    if not col.nullable and not col.primary_key and col.name not in values and col.server_default is None:
                        kind = col.type.python_type
                        values[col.name] = datetime(2026, 1, 1) if kind is datetime else kind(1)
                # varias páginas de trabajadores: con una sola fila SQLite reutiliza el hueco y no queda resto
                c.execute(table.insert(), [values] * (300 if name == "employees" else 1))
        db.engine.dispose()
        assert iban.encode() in path.read_bytes()
        upgrade()
        assert db.session.execute(sa.text("SELECT iban FROM employees")).scalar().startswith("enc:v1:")
        db.session.remove()
        db.engine.dispose()
    assert not [f.name for f in tmp_path.glob("m.db*") if iban.encode() in f.read_bytes()]
