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
