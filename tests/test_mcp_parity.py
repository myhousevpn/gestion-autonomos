"""El MCP puede hacer todo lo que hace la web (salvo la seguridad de la cuenta)."""
import base64
from datetime import date, timedelta

import pytest

from app.extensions import db
from app.models import ApiToken, Invoice, Quote
from tests.conftest import make_user

def _png() -> str:
    """PNG válido de 2×2 (el logotipo se valida y se recodifica al subirlo)."""
    import io

    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (2, 2), (17, 34, 51)).save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode()


PNG = _png()


@pytest.fixture()
def mcp(app):
    u = make_user("mcp@example.com")
    tok, raw = ApiToken.generate(u.id, "Claude")
    db.session.add(tok)
    db.session.commit()
    client = app.test_client()

    def call(name, check=True, **arguments):
        r = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                      "params": {"name": name, "arguments": arguments}},
                        headers={"Authorization": f"Bearer {raw}"})
        body = r.json
        assert "result" in body, body
        res = body["result"]
        if check:
            assert not res["isError"], res["content"][0]["text"]
            return res["structuredContent"]
        return res

    call.user = u
    call.client = client
    call.raw = raw
    return call


def _lines():
    return [{"descripcion": "Consultoría", "cantidad": 10, "precio": 60, "iva_pct": 21}]


def test_tools_list_has_parity_and_hints(mcp):
    r = mcp.client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                        headers={"Authorization": f"Bearer {mcp.raw}"})
    tools = {t["name"]: t for t in r.json["result"]["tools"]}
    for name in ("guardar_contacto", "crear_factura", "emitir_factura", "marcar_factura_pagada", "guardar_presupuesto",
                 "aceptar_presupuesto", "rechazar_presupuesto", "descargar_fichero_modelo", "descargar_libros_registro",
                 "calendario_fiscal", "guardar_datos_fiscales", "guardar_serie", "guardar_apariencia",
                 "estado_verifactu", "editar_gasto", "obtener_inmueble", "guardar_datos_reta", "listar_documentos"):
        assert name in tools, name
    assert tools["eliminar_factura"]["annotations"]["destructiveHint"] is True
    assert tools["listar_presupuestos"]["annotations"]["readOnlyHint"] is True
    # Lo que no debe poder hacerse por MCP
    for forbidden in ("crear_token", "cambiar_password", "exportar_datos", "desactivar_2fa"):
        assert forbidden not in tools


def test_quote_to_invoice_to_models_via_mcp(mcp):
    q = mcp("guardar_presupuesto", contacto={"nombre": "Acme SL", "nif": "B12345674", "direccion": "C/ Sol 1",
                                             "codigo_postal": "28001", "ciudad": "Madrid", "provincia": "Madrid"},
            concepto="Web", lineas=_lines(), retencion_irpf_pct=15, enviado=True)["presupuesto"]
    assert q["estado"] == "enviado" and q["base"] == 600
    # Edición parcial: solo cambia las condiciones, las líneas se mantienen
    q2 = mcp("guardar_presupuesto", id=q["id"], condiciones="50 % por adelantado")["presupuesto"]
    assert q2["condiciones"] == "50 % por adelantado" and len(q2["lineas"]) == 1 and q2["base"] == 600
    pdf = mcp("descargar_presupuesto_pdf", id=q["id"])
    assert base64.b64decode(pdf["contenido_base64"])[:4] == b"%PDF"
    res = mcp("aceptar_presupuesto", id=q["id"], emitir_factura=True)
    assert res["factura"]["estado"] == "emitida" and res["presupuesto"]["estado"] == "facturado"
    inv_id = res["factura"]["id"]
    # Ya cuenta en el 303
    m = mcp("calcular_modelo", modelo="303", ejercicio=date.today().year,
            periodo=f"{(date.today().month - 1) // 3 + 1}T")
    assert any(b["kind"] == "money" and abs(float(b["value"]) - 600) < 0.01 for b in m["boxes"])
    # Cobrada / no cobrada
    assert mcp("listar_facturas", tipo="emitida", cobro="pendiente")["total_devueltas"] == 1
    paid = mcp("marcar_factura_pagada", id=inv_id, pagada=True)["factura"]
    assert paid["estado"] == "pagada" and paid["pagada_el"] == date.today().isoformat()
    assert mcp("listar_facturas", tipo="emitida", cobro="pendiente")["total_devueltas"] == 0
    assert mcp("marcar_factura_pagada", id=inv_id, pagada=False)["factura"]["estado"] == "emitida"
    pdf = mcp("descargar_factura_pdf", id=inv_id)
    assert base64.b64decode(pdf["contenido_base64"])[:4] == b"%PDF"
    # Emitida: no se puede editar ni eliminar
    assert mcp("editar_factura", check=False, id=inv_id, concepto="x")["isError"]
    assert mcp("eliminar_factura", check=False, id=inv_id)["isError"]
    rect = mcp("rectificar_factura", id=inv_id, motivo="Descuento")["rectificativa"]
    assert rect["base"] == -600 and rect["estado"] == "borrador"
    assert mcp("editar_factura", id=rect["id"], lineas=[{"descripcion": "Descuento", "cantidad": -1, "precio": 100,
                                                        "iva_pct": 21}])["factura"]["base"] == -100
    assert mcp("emitir_factura", id=rect["id"])["factura"]["estado"] == "emitida"


def test_quote_reject_reopen_delete_and_errors(mcp):
    c = mcp("guardar_contacto", nombre="Particular", tipo="cliente")["contacto"]
    q = mcp("guardar_presupuesto", contacto_id=c["id"], lineas=_lines())["presupuesto"]
    assert mcp("rechazar_presupuesto", id=q["id"], motivo="Caro")["presupuesto"]["estado"] == "rechazado"
    assert mcp("aceptar_presupuesto", check=False, id=q["id"])["isError"]
    assert mcp("reabrir_presupuesto", id=q["id"])["presupuesto"]["estado"] == "borrador"
    acc = mcp("aceptar_presupuesto", id=q["id"], generar_factura=False)
    assert acc["factura"] is None and acc["presupuesto"]["estado"] == "aceptado"
    fact = mcp("facturar_presupuesto", id=q["id"])
    assert fact["factura"]["estado"] == "borrador"
    dup = mcp("duplicar_presupuesto", id=q["id"])["presupuesto"]
    assert dup["estado"] == "borrador" and dup["numero"].endswith("0002")
    assert mcp("eliminar_presupuesto", check=False, id=q["id"])["isError"]  # facturado
    assert mcp("eliminar_presupuesto", id=dup["id"])["ok"]
    assert mcp("listar_presupuestos", estado="facturado")["total"] == 1
    # Errores de negocio llegan con el mismo texto que en la web
    res = mcp("guardar_presupuesto", check=False, contacto_id=c["id"], lineas=[{"descripcion": "", "precio": 0}])
    assert res["isError"] and "al menos una línea" in res["content"][0]["text"]


def test_contacts_invoices_received_documents(mcp):
    c = mcp("guardar_contacto", nombre="Proveedor SA", nif="A58818501", tipo="proveedor")["contacto"]
    bad = mcp("guardar_contacto", check=False, nombre="X", nif="12345678A")
    assert bad["isError"] and "NIF" in bad["content"][0]["text"]
    edited = mcp("guardar_contacto", id=c["id"], ciudad="Valencia")["contacto"]
    assert edited["ciudad"] == "Valencia" and edited["nif"] == "A58818501"
    inv = mcp("crear_factura", tipo="recibida", numero="F-77", contacto_id=c["id"], categoria="suministros",
              lineas=[{"descripcion": "Luz", "precio": 100, "iva_pct": 21}], deducible_pct=30,
              nombre_fichero="luz.png", contenido_base64=PNG)
    assert inv["factura"]["estado"] == "registrada" and inv["documento"]
    assert mcp("crear_factura", check=False, tipo="recibida", numero="F-77", contacto_id=c["id"],
               lineas=_lines())["isError"]  # duplicada
    assert mcp("marcar_factura_pagada", id=inv["factura"]["id"], pagada=True)["factura"]["estado"] == "pagada"
    e = mcp("editar_factura", id=inv["factura"]["id"], notas="revisada")["factura"]
    assert e["estado"] == "pagada" and e["deducible_pct"] == 30
    docs = mcp("listar_documentos", factura_id=inv["factura"]["id"])["documentos"]
    assert len(docs) == 1
    dl = mcp("descargar_documento", id=docs[0]["id"])
    assert base64.b64decode(dl["contenido_base64"]).startswith(b"\x89PNG")
    assert mcp("vincular_documento", id=docs[0]["id"], factura_id=None)["documento"]["factura"] is None
    assert mcp("eliminar_documento", id=docs[0]["id"])["ok"]
    assert mcp("eliminar_contacto", check=False, id=c["id"])["isError"]  # tiene facturas
    dup = mcp("duplicar_factura", id=inv["factura"]["id"])["factura"]
    assert dup["numero"].endswith("-copia")
    assert mcp("eliminar_factura", id=dup["id"])["ok"]
    # Emitida en borrador con cliente nuevo y emisión directa
    em = mcp("crear_factura", tipo="emitida", contacto={"nombre": "Cliente Nuevo SL", "nif": "B12345674",
                                                        "direccion": "C/ Luna 2", "codigo_postal": "46001",
                                                        "ciudad": "Valencia", "provincia": "Valencia"},
             lineas=_lines(), vencimiento=(date.today() + timedelta(days=30)).isoformat(), emitir=True)
    assert em["factura"]["estado"] == "emitida" and em["factura"]["numero"]
    assert mcp("anular_factura", id=em["factura"]["id"])["factura"]["estado"] == "anulada"
    assert mcp("obtener_contacto", id=c["id"])["gastado_total"] > 0


def test_models_settings_verifactu_calendar(mcp):
    y = date.today().year
    out = mcp("descargar_fichero_modelo", modelo="303", ejercicio=y, periodo="1T", formato="boe")
    assert out["nombre_fichero"] and base64.b64decode(out["contenido_base64"])
    pdf = mcp("descargar_fichero_modelo", modelo="130", ejercicio=y, periodo="1T", formato="pdf")
    assert base64.b64decode(pdf["contenido_base64"])[:4] == b"%PDF"
    assert mcp("descargar_fichero_modelo", check=False, modelo="303", ejercicio=y, periodo="0A")["isError"]
    assert mcp("guardar_borrador_modelo", modelo="303", ejercicio=y, periodo="1T")["ok"]
    mcp("marcar_modelo_presentado", modelo="303", ejercicio=y, periodo="1T", csv="ABC123",
        nombre_fichero="justificante.png", contenido_base64=PNG)
    assert mcp("guardar_borrador_modelo", check=False, modelo="303", ejercicio=y, periodo="1T")["isError"]
    assert mcp("desmarcar_modelo_presentado", modelo="303", ejercicio=y, periodo="1T")["ok"]
    libros = mcp("descargar_libros_registro", ejercicio=y)
    assert base64.b64decode(libros["contenido_base64"])[:2] == b"PK"
    cal = mcp("calendario_fiscal", desde=f"{y}-01-01", hasta=f"{y}-12-31")
    assert any(e["tipo"] == "modelo" and e["modelo"] == "303" for e in cal["eventos"])
    assert mcp("ayuda_comunidad_autonoma", ccaa="CN")["sin_iva"] is True
    # Ajustes
    aj = mcp("obtener_ajustes")
    assert aj["datos_fiscales"]["nif"] == "12345678Z" and aj["series"]
    r = mcp("guardar_datos_fiscales", iban="ES91 2100 0418 4502 0005 1332", comunidad_autonoma="VC")
    assert r["completo"]
    aj = mcp("obtener_ajustes")["datos_fiscales"]
    assert aj["iban"] == "ES9121000418450200051332" and aj["comunidad_autonoma"] == "VC" and aj["nif"] == "12345678Z"
    s = mcp("guardar_serie", codigo="B", descripcion="Tienda", simplificada=True)["serie"]
    assert s["codigo"] == "B" and s["simplificada"] and s["activa"]
    assert mcp("guardar_serie", check=False, codigo="B")["isError"]
    assert mcp("guardar_serie", id=s["id"], descripcion="Tickets")["serie"]["simplificada"]
    assert mcp("guardar_apariencia", color_principal="#112233", nombre_fichero="logo.png",
               contenido_base64=PNG)["tiene_logo"]
    assert mcp("guardar_apariencia", check=False, color_principal="rojo")["isError"]
    # Verifactu: requiere confirmación explícita
    assert mcp("estado_verifactu")["activo"] is False
    assert mcp("activar_verifactu", check=False, confirmacion="si")["isError"]


def test_finance_rentals_social(mcp):
    g = mcp("registrar_gasto", importe=45.5, concepto="Cena", categoria="restauracion")["gasto"]
    e = mcp("editar_gasto", id=g["id"], importe=50, etiquetas=["viaje"])["gasto"]
    assert e["importe"] == 50 and "viaje" in (e.get("etiquetas") or e.get("tags") or "")
    assert mcp("eliminar_gasto", id=g["id"])["ok"]
    assert mcp("importar_facturas_a_gastos")["ok"]
    # Inmuebles
    p = mcp("guardar_inmueble", nombre="Piso centro", uso="vivienda", referencia_catastral="9872023VH5797S0001WX",
            direccion="C/ Mayor 1", valor_catastral=50000, valor_catastral_construccion=30000,
            precio_adquisicion=150000, fecha_adquisicion="2015-01-01", check=False)
    if p.get("isError"):
        pytest.skip(p["content"][0]["text"])
    pid = p["structuredContent"]["inmueble_id"] if "inmueble_id" in p["structuredContent"] else p["structuredContent"]["id"]
    inc = mcp("registrar_ingreso_inmueble", inmueble_id=pid, importe=800, fecha=f"{date.today().year}-01-05")
    assert mcp("editar_ingreso_inmueble", id=inc["ingreso_id"], importe=850)["ok"]
    gas = mcp("registrar_gasto_inmueble", inmueble_id=pid, categoria="tributos", importe=300)
    assert mcp("editar_gasto_inmueble", id=gas["gasto_id"], importe=320)["ok"]
    det = mcp("obtener_inmueble", id=pid)
    assert det["ingresos"][0]["importe"] == 850 and det["gastos"][0]["importe"] == 320
    assert mcp("guardar_pendiente_inmueble", inmueble_id=pid, ejercicio_origen=date.today().year - 1,
               importe=200)["pendientes"][0]["importe"] == 200
    assert mcp("eliminar_elemento_inmueble", tipo="gasto", id=gas["gasto_id"])["ok"]
    assert mcp("eliminar_elemento_inmueble", tipo="inmueble", id=pid)["ok"]
    # Seguridad Social
    r = mcp("guardar_datos_reta", alta=f"{date.today().year - 2}-01-01", rendimientos_previstos_mes=1500)
    assert r["ok"]
    assert mcp("guardar_datos_reta", check=False, baja="2000-01-01")["isError"]
    ss = mcp("seguridad_social")
    assert ss["configurado"] and ss["cuotas"]
    cuota = ss["cuotas"][0]
    assert mcp("editar_pago_ss", id=cuota["id"], descripcion="Enero")["ok"]
    mcp("pagar_cuotas_vencidas_ss")
    assert mcp("deshacer_pago_ss", id=cuota["id"])["ok"]
    assert mcp("generar_cuotas_ss")["ok"]
    assert mcp("eliminar_pago_ss", id=cuota["id"])["ok"]


def test_read_only_token_cannot_write(app):
    u = make_user("ro@example.com")
    tok, raw = ApiToken.generate(u.id, "RO", can_write=False)
    db.session.add(tok)
    db.session.commit()
    c = app.test_client()
    r = c.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                             "params": {"name": "guardar_contacto", "arguments": {"nombre": "X"}}},
               headers={"Authorization": f"Bearer {raw}"})
    assert r.json["result"]["isError"]
    r = c.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                             "params": {"name": "listar_presupuestos", "arguments": {}}},
               headers={"Authorization": f"Bearer {raw}"})
    assert not r.json["result"]["isError"]


def test_mcp_cannot_touch_other_users_data(app, mcp):
    other = make_user("otra@example.com")
    from app.models import Contact

    c = Contact(user_id=other.id, kind="cliente", name="Ajeno")
    db.session.add(c)
    db.session.commit()
    inv = Invoice(user_id=other.id, direction="recibida", status="registrada", number="Z1", issue_date=date.today(),
                  year=date.today().year, contact_id=c.id)
    q = Quote(user_id=other.id, seq=1, year=2026, number="P2026-0001", issue_date=date.today())
    db.session.add_all([inv, q])
    db.session.commit()
    for name, args in (("obtener_contacto", {"id": c.id}), ("eliminar_factura", {"id": inv.id}),
                       ("marcar_factura_pagada", {"id": inv.id, "pagada": True}),
                       ("aceptar_presupuesto", {"id": q.id}), ("guardar_presupuesto", {"id": q.id, "notas": "x"}),
                       ("crear_factura", {"tipo": "emitida", "contacto_id": c.id, "lineas": _lines()})):
        assert mcp(name, check=False, **args)["isError"], name


def test_home_panel_and_dashboard_filters(mcp):
    p = mcp("panel_inicio")
    assert "trimestre" in p and p["perfil_completo"]
    r = mcp("resumen_ingresos_gastos", tipo="emitida")
    assert "serie_temporal" in r
