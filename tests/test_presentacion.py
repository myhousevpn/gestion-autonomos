"""Presentación en la AEAT guiada (persona o asistente de IA con navegador), con permiso del usuario."""
import base64
import io
from datetime import date
from decimal import Decimal as D

import pytest

from app.extensions import db
from app.fiscal import presentacion as pres
from app.models import ApiToken, AuditLog, Contact, Invoice, InvoiceLine, TaxFiling, TaxProfile
from tests.conftest import make_user

PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF"


@pytest.fixture()
def mcp(app):
    u = make_user("aeat@example.com")
    p = TaxProfile.query.filter_by(user_id=u.id).first()
    p.iban, p.apellidos, p.nombre_pila = "ES9121000418450200051332", "García López", "Ana"
    c = Contact(user_id=u.id, kind="cliente", name="Acme SL", nif="B12345674", country="ES", postal_code="28001",
                address="Calle Mayor 1", city="Madrid")
    db.session.add(c)
    db.session.flush()
    inv = Invoice(user_id=u.id, direction="emitida", status="emitida", number="A-1", issue_date=date(2026, 2, 3),
                  year=2026, contact_id=c.id, contact_name=c.name, contact_nif=c.nif, category="servicios",
                  irpf_rate=D(15))
    inv.lines.append(InvoiceLine(position=0, description="Consultoría", quantity=D(10), unit_price=D(100),
                                 vat_rate=D(21)))
    inv.recompute_totals()
    db.session.add(inv)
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

    call.user, call.client, call.raw = u, client, raw
    return call


def test_guia_303_completa(mcp):
    g = mcp("guia_presentacion_aeat", modelo="303", ejercicio=2026, periodo="1T", incluir_fichero=True)
    assert g["via"] == "importar_fichero" and g["resultado"]["importe"] == 210.0
    assert {c["casilla"] for c in g["casillas_a_comprobar"]} >= {"27", "45", "71"}
    assert g["pagina_oficial"].startswith("https://sede.agenciatributaria.gob.es/")
    assert g["pago_o_devolucion"]["iban_del_perfil"] == "ES9121000418450200051332"
    texts = " ".join(s["accion"] for s in g["pasos"])
    for words in ("Importar", "Validar declaración", "Firmar y enviar", "Conforme", "autorizar_envio_aeat",
                  "marcar_modelo_presentado"):
        assert words in texts, words
    assert any(s["quien"] == "usuario" and s["parar_y_preguntar"] for s in g["pasos"])
    assert any("contraseñas" in r for r in g["reglas"])
    content = base64.b64decode(g["fichero"]["base64"]["contenido_base64"])
    assert content.startswith(b"<T3030") or b"303" in content[:20]
    # El enlace temporal descarga el mismo fichero sin iniciar sesión
    link = g["fichero"]["enlace_descarga"]
    r = mcp.client.get(link.split("localhost", 1)[-1])
    assert r.status_code == 200 and r.data == content
    assert mcp.client.get("/presentar/fichero/token-falso").status_code == 404


def test_autorizar_y_justificante(mcp, app):
    bad = mcp("autorizar_envio_aeat", check=False, modelo="303", ejercicio=2026, periodo="1T",
              usuario_ha_confirmado=False, resumen_confirmado="x")
    assert bad["isError"]
    ok = mcp("autorizar_envio_aeat", modelo="303", ejercicio=2026, periodo="1T", usuario_ha_confirmado=True,
             resumen_confirmado="303 1T 2026, 210 € a ingresar, domiciliación en ES91…")
    assert ok["referencia_autorizacion"]
    assert AuditLog.query.filter_by(user_id=mcp.user.id, action="aeat_envio_autorizado").count() == 1
    tools = {t["name"]: t for t in mcp.client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                                                    headers={"Authorization": f"Bearer {mcp.raw}"}).json["result"]["tools"]}
    assert tools["autorizar_envio_aeat"]["annotations"]["destructiveHint"] is True
    assert tools["guia_presentacion_aeat"]["annotations"]["readOnlyHint"] is True
    # Enlace de subida del justificante
    g = mcp("guia_presentacion_aeat", modelo="303", ejercicio=2026, periodo="1T")
    path = g["enlace_subida_justificante"].split("localhost", 1)[-1]
    c = app.test_client()
    page = c.get(path)
    assert page.status_code == 200 and b"Justificante del modelo 303" in page.data
    r = c.post(path, data={"csv_code": "ABCD1234EFGH5678", "receipt_number": "3030123456789",
                           "presented_at": "2026-04-15", "receipt": (io.BytesIO(PDF), "justificante.pdf")},
               content_type="multipart/form-data")
    assert r.status_code == 200 and "Hecho".encode() in r.data
    f = TaxFiling.query.filter_by(user_id=mcp.user.id, model="303", year=2026, period="1T").one()
    assert f.status == "presentado" and f.csv_code == "ABCD1234EFGH5678" and f.result_amount == D(210)
    g2 = mcp("guia_presentacion_aeat", modelo="303", ejercicio=2026, periodo="1T")
    assert g2["ya_presentado"] and "atencion" in g2


def test_guias_de_cada_via(mcp):
    p = TaxProfile.query.filter_by(user_id=mcp.user.id).first()
    p.situacion = "empresa"
    db.session.commit()
    assert mcp("guia_presentacion_aeat", modelo="347", ejercicio=2026, periodo="0A")["via"] == "fichero_tgvi"
    g = mcp("guia_presentacion_aeat", modelo="202", ejercicio=2026, periodo="2P")
    assert g["via"] == "formulario" and g["fichero"] is None
    assert mcp("guia_presentacion_aeat", modelo="200", ejercicio=2026, periodo="0A")["via"] == "sociedades_web"
    r = mcp("guia_presentacion_aeat", modelo="100", ejercicio=2026, periodo="0A")
    assert r["via"] == "renta_web" and r["fichero"]["nombre"].endswith(".xlsx")
    assert mcp("guia_presentacion_aeat", check=False, modelo="303", ejercicio=2026, periodo="9T")["isError"]


def test_marcar_presentado_usa_datos_guardados(mcp):
    mcp("guardar_borrador_modelo", modelo="130", ejercicio=2026, periodo="1T", datos_adicionales={"amortizaciones": 100})
    r = mcp("marcar_modelo_presentado", modelo="130", ejercicio=2026, periodo="1T", csv="X1")
    f = TaxFiling.query.filter_by(user_id=mcp.user.id, model="130", year=2026, period="1T").one()
    assert '"amortizaciones"' in f.data_json and r["ok"]


def test_web_tarjeta_presentar(auth_client, user):
    page = auth_client.get("/modelos/303?ejercicio=2026&periodo=1T").get_data(as_text=True)
    assert "Presentarlo en la AEAT" in page and "guia_presentacion_aeat" in page and "/presentar/fichero/" in page
    assert "Firmar y enviar" in page


def test_token_caducado(app, user):
    tok = pres.make_token(user.id, "boe", "303", 2026, "1T")
    assert pres.read_token(tok, 60)["m"] == "303"
    assert pres.read_token(tok + "x", 60) is None
    assert pres.read_token(tok, -1) is None
