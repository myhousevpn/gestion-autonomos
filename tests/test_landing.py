"""Portada pública y estética común (tema fijo inspirado en gastopublico.es)."""
from tests.conftest import login, make_user


def test_root_without_users_goes_to_setup(client):
    r = client.get("/")
    assert r.status_code == 302 and "/setup" in r.headers["Location"]


def test_landing_for_visitors_has_login_button(app, client):
    make_user()
    r = client.get("/")
    assert r.status_code == 200
    html = r.data.decode()
    assert "Iniciar sesión" in html and 'href="/login"' in html
    assert "public-header" in html and "theme.css" in html
    assert "no es un servicio de la AEAT" in html
    assert "Pídesela al administrador" in html


def test_root_when_logged_in_goes_to_dashboard(app, client):
    u = make_user()
    login(client, u, app)
    r = client.get("/")
    assert r.status_code == 302 and "/inicio" in r.headers["Location"]


def test_login_page_uses_public_layout(app, client):
    make_user()
    html = client.get("/login").data.decode()
    assert "public-header" in html and "auth-card" in html


def test_app_theme_is_fixed_not_user_colors(app, client):
    u = make_user()
    login(client, u, app)
    html = client.get("/inicio").data.decode()
    assert "theme.css" in html and "--brand:" not in html
    assert "Color de las cabeceras y los totales" in client.get("/ajustes/?tab=apariencia").data.decode()


def test_labor_month_names_are_not_shifted(app, client):
    u = make_user()
    login(client, u, app)
    html = client.get("/personal/nominas?anio=2026&mes=1").data.decode()
    assert "Nóminas de enero 2026" in html and '<option value="1" selected>Enero</option>' in html
    html = client.get("/personal/seguros-sociales?anio=2026&mes=12").data.decode()
    assert "Seguros sociales de diciembre 2026" in html and '<option value="12" selected>Diciembre</option>' in html


def test_tables_get_scroll_wrapper_and_topbar_wraps(app, client):
    u = make_user()
    login(client, u, app)
    html = client.get("/inicio").data.decode()
    assert "topbar-actions" in html and "flex-wrap" in html
    js = client.get("/static/js/app.js").data.decode()
    assert "table-responsive" in js


def test_legal_pages_are_public_and_linked(app, client):
    """Aviso legal (art. 10 LSSI), privacidad y cookies (art. 13 RGPD, 22.2 LSSI) y condiciones de uso."""
    make_user()
    for path, text in (("/aviso-legal", "artículo 10 de la Ley 34/2002"), ("/privacidad", "Responsable del tratamiento"),
                       ("/condiciones", "no constituyen asesoramiento")):
        r = client.get(path)
        assert r.status_code == 200 and text.lower() in r.data.decode().lower(), path
    html = client.get("/").data.decode()
    assert 'href="/aviso-legal"' in html and 'href="/privacidad"' in html and 'href="/condiciones"' in html
    cookies = client.get("/privacidad").data.decode()
    assert "<code>session</code>" in cookies and "No hay cookies analíticas" in cookies


def test_legal_pages_show_operator_or_pending(app, client):
    make_user()
    html = client.get("/aviso-legal").data.decode()
    assert "Pendiente de configurar" in html and "OPERATOR_NAME" not in html  # sin pistas técnicas al público
    app.config.update(OPERATOR_NAME="Gestoría Ejemplo SL", OPERATOR_NIF="B12345674",
                      OPERATOR_ADDRESS="Calle Mayor 1, 28013 Madrid", OPERATOR_EMAIL="legal@ejemplo.es")
    html = client.get("/aviso-legal").data.decode()
    assert "Gestoría Ejemplo SL" in html and "B12345674" in html and "Pendiente de configurar" not in html
    assert "legal@ejemplo.es" in client.get("/privacidad").data.decode()


def test_terms_must_be_accepted_once(app, client):
    from app.extensions import db
    from app.legal.operator import LEGAL_VERSION
    from app.models import AuditLog

    u = make_user(accepted=False)
    r = client.post("/login", data={"email": u.email, "password": "SuperSegura1234"})
    client.get("/2fa/configurar")
    db.session.refresh(u)
    import pyotp

    from app.security import decrypt_secret

    client.post("/2fa/configurar", data={"code": pyotp.TOTP(decrypt_secret(u.totp_secret_enc)).now()})
    client.get("/2fa/codigos")
    client.post("/2fa/codigos/continuar")
    r = client.get("/inicio")
    assert r.status_code == 302 and "/condiciones/aceptar" in r.headers["Location"]
    assert client.get("/facturas/").status_code == 302
    for path in ("/condiciones", "/privacidad", "/aviso-legal", "/condiciones/aceptar"):  # se pueden leer antes
        assert client.get(path).status_code == 200, path
    assert client.post("/condiciones/aceptar", data={}).status_code == 200  # sin marcar la casilla no pasa
    db.session.refresh(u)
    assert u.terms_version is None
    r = client.post("/condiciones/aceptar", data={"accept": "1"})
    assert r.status_code == 302 and "/inicio" in r.headers["Location"]
    db.session.refresh(u)
    assert u.terms_version == LEGAL_VERSION and u.terms_accepted_at is not None
    assert AuditLog.query.filter_by(user_id=u.id, action="terms_accepted").count() == 1
    assert client.get("/inicio").status_code == 200


def test_audit_log_retention(app):
    """El registro de actividad pierde la IP al año y se borra a los cinco (art. 5.1.e RGPD)."""
    from datetime import timedelta

    from app.extensions import db
    from app.models import AuditLog, utcnow
    from app.security import purge_audit_log

    now = utcnow()
    db.session.add_all([AuditLog(action="login", ip="1.2.3.4", created_at=now - timedelta(days=d)) for d in (1, 400, 2000)])
    db.session.commit()
    assert purge_audit_log(force=True) == (2, 1)
    db.session.commit()
    rows = AuditLog.query.order_by(AuditLog.created_at.desc()).all()
    assert [r.ip for r in rows] == ["1.2.3.4", None]


def test_rate_limit_uses_real_client_ip_behind_proxy(app):
    """Detrás del proxy todos comparten remote_addr: el límite se cuenta por la IP que pone el proxy."""
    from app.extensions import remote_ip

    with app.test_request_context("/", headers={"X-Real-IP": "203.0.113.7"}, environ_base={"REMOTE_ADDR": "10.0.0.1"}):
        assert remote_ip() == "203.0.113.7"
    app.config["CLIENT_IP_HEADER"] = ""  # sin proxy: no se confía en cabeceras que el cliente puede falsear
    with app.test_request_context("/", headers={"X-Real-IP": "203.0.113.7"}, environ_base={"REMOTE_ADDR": "10.0.0.1"}):
        assert remote_ip() == "10.0.0.1"


def test_logo_and_icons_are_served(app, client):
    make_user()
    html = client.get("/").data.decode()
    assert "img/logo-192.png" in html and "img/favicon.ico" in html and "site.webmanifest" in html
    assert client.get("/favicon.ico").status_code == 200
    for f in ("logo.png", "logo-192.png", "apple-touch-icon.png", "icon-512.png", "site.webmanifest"):
        assert client.get(f"/static/img/{f}").status_code == 200, f
