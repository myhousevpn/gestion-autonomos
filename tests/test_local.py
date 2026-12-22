"""Instalación local: MCP local para Claude Desktop, avisos, actualizador, arranque automático e instaladores."""
import json
import os
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

from app.extensions import db
from app.models import Document, Invoice, TaxProfile, User

from .conftest import make_user

ROOT = Path(__file__).resolve().parent.parent
LOCAL = ROOT / "local"


@pytest.fixture()
def ga(tmp_path, monkeypatch):
    """Carpeta de configuración local y carpeta de documentos temporales; nada se abre de verdad."""
    from local import comun as c

    monkeypatch.setenv("GA_HOME", str(tmp_path / "ga"))
    monkeypatch.setattr(c, "abrir_url", lambda url: True)
    monkeypatch.setattr(c, "abrir_carpeta", lambda p: True)
    monkeypatch.setattr(c, "asegurar_servidor", lambda espera=40: True)
    c.guardar_config({"carpeta_documentos": str(tmp_path / "docs")})
    return c


@pytest.fixture()
def srv(app, ga):
    from local.mcp_local import ServidorLocal

    return ServidorLocal(app)


def rpc(srv, method, params=None, id_=1):
    return srv.atender({"jsonrpc": "2.0", "id": id_, "method": method, "params": params or {}})


def call(srv, name, args=None):
    return rpc(srv, "tools/call", {"name": name, "arguments": args or {}})["result"]


def sc(res):
    assert not res.get("isError"), res
    return json.loads(res["content"][-1]["text"])


# ---------------------------------------------------------------------------------------------------------------
# MCP local
# ---------------------------------------------------------------------------------------------------------------
def test_initialize_lista_y_prompts(srv):
    init = rpc(srv, "initialize", {"protocolVersion": "2025-06-18"})["result"]
    assert "MODO LOCAL" in init["instructions"] and "avisos_pendientes" in init["instructions"]
    assert "solo se gestiona en la web" not in init["instructions"]
    tools = {t["name"]: t for t in rpc(srv, "tools/list")["result"]["tools"]}
    for local in ("estado_instalacion", "abrir_aplicacion", "avisos_pendientes", "comparar_modelos",
                  "buscar_archivos", "leer_archivo", "preparar_presentacion_aeat", "actualizar_aplicacion"):
        assert local in tools
    assert "panel_inicio" in tools and len(tools) > 150
    # todas las herramientas que admiten un fichero aceptan su ruta en el disco
    t = tools["registrar_factura_recibida"]["inputSchema"]
    assert "ruta_archivo" in t["properties"] and "contenido_base64" not in t.get("required", [])
    prompts = {p["name"] for p in rpc(srv, "prompts/list")["result"]["prompts"]}
    assert {"empezar", "revisar_avisos", "presentar_modelo", "subir_gastos"} <= prompts
    msg = rpc(srv, "prompts/get", {"name": "presentar_modelo", "arguments": {"modelo": "303", "periodo": "4T"}})
    assert "modelo 303 del periodo 4T" in msg["result"]["messages"][0]["content"]["text"]


def test_las_herramientas_locales_no_estan_en_el_mcp_de_la_nube(client):
    from app.mcp.tools import TOOLS

    assert "buscar_archivos" not in TOOLS and "restablecer_2fa" not in TOOLS and "leer_archivo" not in TOOLS


def test_sin_cuenta_guia_hacia_el_alta(srv):
    est = sc(call(srv, "estado_instalacion"))
    assert est["cuenta"]["existe"] is False and "crear_cuenta" in est["siguiente_paso"]
    res = call(srv, "panel_inicio")
    assert res["isError"] and "crear_cuenta" in res["content"][0]["text"]
    out = sc(call(srv, "abrir_aplicacion", {"nombre": "Ana Pérez", "email": "ana@ejemplo.es"}))
    assert "/setup?" in out["url"] and "email=ana@ejemplo.es" in out["url"] and out["que_hace_el_usuario"]


def test_alta_desde_la_web_local_sin_condiciones_de_terceros(app, client, srv):
    app.config["LOCAL_MODE"] = True
    page = client.get("/setup?nombre=Ana%20P%C3%A9rez&email=ana@ejemplo.es").get_data(as_text=True)
    assert "Ana Pérez" in page and "ana@ejemplo.es" in page and "Crear mi cuenta" in page
    r = client.post("/setup", data={"name": "Ana Pérez", "email": "ana@ejemplo.es", "password": "SuperSegura1234",
                                    "password2": "SuperSegura1234"})
    assert r.status_code == 302
    u = User.query.filter_by(email="ana@ejemplo.es").one()
    from app.legal.operator import LEGAL_VERSION

    assert u.terms_version == LEGAL_VERSION and u.role == "admin"
    # el MCP local ya actúa como esa cuenta (con su propio token, sin secreto que copiar)
    est = sc(call(srv, "estado_instalacion"))
    assert est["cuenta"]["existe"] and est["cuenta"]["email"] == "ana@ejemplo.es"
    assert "lo_que_te_toca" in sc(call(srv, "panel_inicio"))


def test_entrevista_y_comparar_modelos(srv, app):
    make_user("pepe@x.es", role="admin")
    r = sc(call(srv, "guardar_perfil_fiscal", {"situacion": "autonomo", "actividad": "Diseño gráfico",
                                               "tipo_actividad": "profesional", "clientes": "empresas",
                                               "alquila_local": True}))
    assert "115" in r["modelos_nuevos"]
    cmp_ = sc(call(srv, "comparar_modelos", {"modelos_que_crees": ["303", "Modelo 130", "349"]}))
    assert "303" in cmp_["coinciden"] and "130" in cmp_["coinciden"]
    assert any(x["modelo"] == "115" for x in cmp_["te_tocan_y_no_los_dijiste"])
    assert any(x["modelo"] == "349" and x["por_que_no"] for x in cmp_["dijiste_pero_no_te_tocan"])


def _pdf(path: Path, texto: str) -> Path:
    from reportlab.pdfgen import canvas

    cv = canvas.Canvas(str(path))
    cv.drawString(72, 720, texto)
    cv.save()
    return path


def test_ficheros_del_ordenador(srv, tmp_path):
    make_user("pepe@x.es", role="admin")
    descargas = tmp_path / "Descargas"
    descargas.mkdir()
    _pdf(descargas / "factura-luz.pdf", "Iberdrola factura 2026-11 base 100,00 IVA 21,00")
    (descargas / "notas.txt").write_text("hola", encoding="utf-8")
    from PIL import Image

    Image.new("RGB", (40, 30), "white").save(descargas / "ticket.jpg")

    found = sc(call(srv, "buscar_archivos", {"carpeta": str(descargas)}))
    names = {a["nombre"] for a in found["archivos"]}
    assert names == {"factura-luz.pdf", "ticket.jpg"}
    leido = sc(call(srv, "leer_archivo", {"ruta": str(descargas / "factura-luz.pdf")}))
    assert "Iberdrola" in leido["texto"]
    img = call(srv, "leer_archivo", {"ruta": str(descargas / "ticket.jpg")})
    assert img["content"][0]["type"] == "image" and img["content"][0]["mimeType"] == "image/jpeg"

    # adjuntar por ruta: el servidor lee el fichero del disco
    res = sc(call(srv, "registrar_factura_recibida", {
        "proveedor_nombre": "Iberdrola", "proveedor_nif": "A95758389", "numero": "F-1", "fecha": "2026-11-30",
        "base_imponible": 100, "tipo_iva": 21, "categoria": "suministros",
        "ruta_archivo": str(descargas / "factura-luz.pdf")}))
    inv = db.session.get(Invoice, res["id"]) if "id" in res else Invoice.query.filter_by(number="F-1").one()
    assert inv.documents and Document.query.count() == 1
    mal = call(srv, "registrar_factura_recibida", {"proveedor_nombre": "X", "numero": "2", "base_imponible": 1,
                                                    "ruta_archivo": str(descargas / "notas.txt")})
    assert mal["isError"] and "PDF o imágenes" in mal["content"][0]["text"]


def test_las_descargas_se_guardan_en_disco(srv, ga, app):
    u = make_user("pepe@x.es", role="admin")
    sc(call(srv, "crear_factura", {"tipo": "emitida", "fecha": date.today().isoformat(), "emitir": True,
                                   "contacto": {"nombre": "Cliente SL", "nif": "B12345674", "direccion": "Calle 1",
                                                "codigo_postal": "28001", "ciudad": "Madrid"},
                                   "lineas": [{"descripcion": "Servicio", "cantidad": 1, "precio": 100,
                                               "iva_pct": 21}]}))
    inv = Invoice.query.filter_by(user_id=u.id, direction="emitida").one()
    pdf = sc(call(srv, "descargar_factura_pdf", {"id": inv.id}))
    assert "contenido_base64" not in json.dumps(pdf)
    ruta = Path(pdf["ruta_local"])
    assert ruta.exists() and ruta.read_bytes().startswith(b"%PDF") and ga.carpeta_documentos() in ruta.parents


def test_preparar_presentacion_aeat_guarda_el_fichero(srv, ga):
    make_user("pepe@x.es", role="admin")
    year = date.today().year
    g = sc(call(srv, "preparar_presentacion_aeat", {"modelo": "303", "ejercicio": year, "periodo": "1T",
                                                     "abrir_sede": True}))
    ruta = Path(g["fichero"]["ruta_local"])
    assert ruta.exists() and ruta.read_bytes().startswith(b"<T303") and "AEAT" in str(ruta)
    assert g["sede_abierta_en_el_navegador"] is True and "guiada" in g["formas_de_hacerlo"]
    assert any("Nunca escribas" in r for r in g["reglas"])


def test_avisos_dos_dias_antes(srv, ga, app):
    from freezegun import freeze_time

    u = make_user("pepe@x.es", role="admin")
    p = TaxProfile.query.filter_by(user_id=u.id).one()
    from app.bio.routes import apply_bio

    apply_bio(p, {"situacion": "autonomo", "tipo_actividad": "profesional", "clientes": "empresas"},
              bools_present=False)
    db.session.commit()
    from local.avisos import calcular

    with freeze_time("2027-01-26"):   # el 303 y el 130 del 4T de 2026 vencen el 1 de febrero de 2027 (el 30 es sábado)
        lejos = calcular(u, 2)
        assert not [a for a in lejos if a.get("modelo") == "303"]
        cerca = calcular(u, 7)
        a303 = next(a for a in cerca if a.get("modelo") == "303")
        assert a303["periodo"] == "4T" and a303["dias_restantes"] >= 3 and "¿Quieres que" in a303["propuesta"]
    with freeze_time("2027-01-30"):   # 2 días antes del 1 de febrero
        res = sc(call(srv, "avisos_pendientes"))
        assert any(a.get("modelo") == "303" and a["urgente"] for a in res["avisos"])


def test_configurar_avisos(srv, ga):
    out = sc(call(srv, "configurar_avisos", {"dias_antes": 5, "hora": 8, "actualizacion_automatica": False}))
    assert out["avisos"]["dias_antes"] == 5 and out["avisos"]["hora"] == 8
    cfg = ga.leer_config()
    assert cfg["avisos"]["activados"] is True and cfg["actualizacion_automatica"] is False


def test_restablecer_2fa_pide_confirmacion(srv):
    u = make_user("pepe@x.es", role="admin")
    u.totp_confirmed = True
    db.session.commit()
    assert call(srv, "restablecer_2fa", {"confirmacion": "si"})["isError"]
    sc(call(srv, "restablecer_2fa", {"confirmacion": "RESTABLECER"}))
    assert User.query.filter_by(email="pepe@x.es").one().totp_confirmed is False


def test_exportar_todos_mis_datos(srv, ga):
    make_user("pepe@x.es", role="admin")
    out = sc(call(srv, "exportar_todos_mis_datos", {"abrir_carpeta": False}))
    import zipfile

    with zipfile.ZipFile(out["ruta_local"]) as z:
        assert "datos.json" in z.namelist()


def test_stdio_no_mezcla_logs_con_el_protocolo(tmp_path):
    """El proceso real: lo que imprima la app va a stderr; stdout solo lleva JSON-RPC."""
    env = dict(os.environ, GA_HOME=str(tmp_path / "ga"), DATABASE_URL=f"sqlite:///{tmp_path / 'a.db'}",
               SECRET_KEY="k" * 48, UPLOAD_FOLDER=str(tmp_path / "up"), LOCAL_MODE="true")
    subprocess.run([sys.executable, "-m", "flask", "--app", "wsgi", "db", "upgrade"], cwd=ROOT, env=env, check=True,
                   capture_output=True)
    msgs = "\n".join(json.dumps(m) for m in [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "estado_instalacion", "arguments": {}}},
    ]) + "\n"
    out = subprocess.run([sys.executable, str(LOCAL / "mcp_local.py")], input=msgs.encode(), env=env,
                         capture_output=True, timeout=120)
    lines = [json.loads(x) for x in out.stdout.decode().splitlines()]
    assert [x["id"] for x in lines] == [1, 2]
    assert json.loads(lines[1]["result"]["content"][0]["text"])["cuenta"]["existe"] is False


@pytest.mark.skipif(os.name == "nt", reason="el reinicio con execv es de macOS y Linux")
def test_stdio_reinicio_con_codigo_nuevo_sin_perder_peticiones(tmp_path):
    """Tras una actualización el servidor se reinicia (os.execv) cuando ya no tiene nada leído pendiente: las
    peticiones que llegaron juntas se responden todas y el proceso nuevo sigue hablando por el mismo canal."""
    env = dict(os.environ, GA_HOME=str(tmp_path / "ga"), DATABASE_URL=f"sqlite:///{tmp_path / 'a.db'}",
               SECRET_KEY="k" * 48, UPLOAD_FOLDER=str(tmp_path / "up"), LOCAL_MODE="true")
    subprocess.run([sys.executable, "-m", "flask", "--app", "wsgi", "db", "upgrade"], cwd=ROOT, env=env, check=True,
                   capture_output=True)
    lanzador = tmp_path / "lanzar.py"
    lanzador.write_text(
        "import sys\n"
        f"sys.path.insert(0, {str(ROOT)!r})\n"
        "from local import mcp_local\n"
        "orig = mcp_local.ServidorLocal.atender\n"
        "def atender(self, msg):\n"
        "    r = orig(self, msg)\n"
        "    if msg.get('id') == 2:\n"
        "        self.reiniciar_tras_responder = True   # como tras actualizar_aplicacion\n"
        "    return r\n"
        "mcp_local.ServidorLocal.atender = atender\n"
        "sys.exit(mcp_local.main())\n")
    p = subprocess.Popen([sys.executable, str(lanzador)], env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL)
    pid = p.pid

    def llamada(i):
        return json.dumps({"jsonrpc": "2.0", "id": i, "method": "tools/call",
                           "params": {"name": "configurar_avisos", "arguments": {}}}).encode() + b"\n"

    try:
        p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                  "params": {"protocolVersion": "2025-06-18"}}).encode() + b"\n"
                      + llamada(2) + llamada(3) + llamada(4))
        p.stdin.flush()
        vistos = [json.loads(p.stdout.readline()) for _ in range(4)]
        assert [m["id"] for m in vistos] == [1, 2, 3, 4]
        p.stdin.write(llamada(5))
        p.stdin.flush()
        despues = [json.loads(p.stdout.readline()) for _ in range(2)]
        assert despues[0]["method"] == "notifications/tools/list_changed"     # ya es el proceso nuevo
        assert despues[1]["id"] == 5 and not despues[1]["result"]["isError"]
        assert p.pid == pid and p.poll() is None
    finally:
        p.stdin.close()
        p.wait(30)


# ---------------------------------------------------------------------------------------------------------------
# Gestor: .env, Claude Desktop, arranque automático, actualizaciones
# ---------------------------------------------------------------------------------------------------------------
def test_env_local(tmp_path, monkeypatch):
    from local import comun as c
    from local import gestor

    monkeypatch.setattr(c, "APP_DIR", tmp_path)
    assert gestor.escribir_env(8710) == "creado"
    env = (tmp_path / ".env").read_text()
    assert "LOCAL_MODE=true" in env and "SESSION_COOKIE_SECURE=false" in env and "CLIENT_IP_HEADER=\n" in env
    assert "PUBLIC_BASE_URL=http://127.0.0.1:8710" in env
    key = [ln for ln in env.splitlines() if ln.startswith("SECRET_KEY=")][0]
    assert len(key) > 60
    # volver a ejecutarlo no cambia la clave (el 2FA depende de ella)
    assert gestor.escribir_env(8710) == "sin cambios" and key in (tmp_path / ".env").read_text()


def test_claude_desktop_conserva_lo_que_hay(tmp_path, monkeypatch):
    from local import comun as c

    cfg = tmp_path / "Claude" / "claude_desktop_config.json"
    cfg.parent.mkdir()
    cfg.write_text(json.dumps({"mcpServers": {"otro": {"command": "x"}}, "globalShortcut": "Ctrl+Space"}))
    monkeypatch.setattr(c, "rutas_config_claude_desktop", lambda: [cfg])
    assert c.configurar_claude_desktop() == [str(cfg)]
    data = json.loads(cfg.read_text())
    assert data["globalShortcut"] == "Ctrl+Space" and "otro" in data["mcpServers"]
    entry = data["mcpServers"]["gestion-autonomos"]
    assert entry["args"][0].endswith(os.path.join("local", "mcp_local.py"))
    assert cfg.with_suffix(".json.bak").exists()
    c.configurar_claude_desktop(quitar=True)
    assert "gestion-autonomos" not in json.loads(cfg.read_text())["mcpServers"]


def test_claude_desktop_repone_el_mcp_solo_si_falta_la_seccion(tmp_path, monkeypatch):
    """Claude Desktop instalado después que la app, o que reescribe su configuración sin «mcpServers»."""
    from local import comun as c

    monkeypatch.setenv("GA_HOME", str(tmp_path / "ga"))
    cfg = tmp_path / "Claude" / "claude_desktop_config.json"
    monkeypatch.setattr(c, "rutas_config_claude_desktop", lambda: [cfg])
    cfg.parent.mkdir()
    cfg.write_text('{"preferences": {"a": 1}}')
    assert c.reparar_claude_desktop() == []                    # lo lleva la extensión: no se toca
    c.guardar_config({"claude_desktop": True})
    assert c.reparar_claude_desktop() == [str(cfg)]
    data = json.loads(cfg.read_text())
    assert data["preferences"] == {"a": 1} and "gestion-autonomos" in data["mcpServers"]
    assert c.reparar_claude_desktop() == []
    cfg.write_text('{"mcpServers": {}}')                        # lo ha quitado el usuario: se respeta
    assert c.reparar_claude_desktop() == [] and json.loads(cfg.read_text()) == {"mcpServers": {}}
    cfg.unlink()                                                # aún sin fichero (recién instalado)
    assert c.reparar_claude_desktop() == [str(cfg)]
    cfg.write_text("{roto")                                     # ilegible: no se pisa
    assert c.reparar_claude_desktop() == [f"{cfg}: no es un JSON válido; no lo toco (añade la entrada a mano)."]
    assert cfg.read_text() == "{roto"


@pytest.mark.parametrize("reiniciar, abierto, pasos", [
    (True, True, ["cerrar", "configurar", "abrir"]),            # nunca se escribe con Claude Desktop abierto
    (False, True, ["configurar"]),                              # sin permiso no se cierra nada
    (True, False, ["configurar"]),
])
def test_claude_desktop_se_reinicia_solo_con_permiso(tmp_path, monkeypatch, reiniciar, abierto, pasos):
    from local import comun as c
    from local import gestor

    monkeypatch.setenv("GA_HOME", str(tmp_path / "ga"))
    hechos = []
    monkeypatch.setattr(c, "claude_desktop_instalado", lambda: True)
    monkeypatch.setattr(c, "pids_claude_desktop", lambda: [123] if abierto else [])
    monkeypatch.setattr(c, "cerrar_claude_desktop", lambda: hechos.append("cerrar") or True)
    monkeypatch.setattr(c, "configurar_claude_desktop", lambda: hechos.append("configurar") or ["x"])
    monkeypatch.setattr(c, "abrir_claude_desktop", lambda: hechos.append("abrir") or True)
    gestor._conectar_claude_desktop(reiniciar)
    assert hechos == pasos and c.leer_config()["claude_desktop"] is True


def test_claude_desktop_no_se_confunde_con_claude_code(monkeypatch):
    from local import comun as c

    monkeypatch.setattr(c, "ES_MAC", True)
    monkeypatch.setattr(c, "ES_WINDOWS", False)
    ps = ("  10 /Applications/Claude.app/Contents/MacOS/Claude\n  11 /Applications/Claude.app/Contents/Frameworks/"
          "Claude Helper.app/Contents/MacOS/Claude Helper\n  12 /Users/x/.local/bin/claude\n  13 claude\n")
    monkeypatch.setattr(c.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, ps, ""))
    assert c.pids_claude_desktop() == [10]


def test_actualizar_prueba_sin_token_y_solo_despues_con_el(tmp_path, monkeypatch):
    """Con el repositorio público, un token antiguo caducado no puede impedir las actualizaciones."""
    from local import comun as c
    from local import gestor

    monkeypatch.setenv("GA_HOME", str(tmp_path / "ga"))
    monkeypatch.delenv("GA_GITHUB_TOKEN", raising=False)
    monkeypatch.setattr(gestor, "_rama_actual", lambda: "main")
    llamadas = []

    def git(*args, autenticado=False, timeout=0):
        if args[0] == "fetch":
            llamadas.append(autenticado)
            return subprocess.CompletedProcess(args, 0 if publico else 1, "", "fatal: no")
        return subprocess.CompletedProcess(args, 0, "abc", "")

    monkeypatch.setattr(c, "git", git)
    c.guardar_token_github("caducado")
    publico = True
    assert gestor.consultar_github("main")["estado"] == "al_dia" and llamadas == [False]
    publico, llamadas[:] = False, []
    assert gestor.consultar_github("main")["estado"] == "sin_conexion" and llamadas == [False, True]


def test_ficheros_de_arranque_automatico():
    from local import gestor

    unit = gestor.unidad_systemd()
    assert "gestor.py\" arrancar --gestionado" in unit and "WantedBy=default.target" in unit
    plist = gestor.plist_launchd()
    import plistlib

    data = plistlib.loads(plist.encode())
    assert data["RunAtLoad"] is True
    assert data["ProgramArguments"][-3:] == ["arrancar", "--gestionado", "--al-iniciar-sesion"]
    assert data["KeepAlive"] == {"SuccessfulExit": False}
    vbs = gestor.vbs_windows()
    assert "gestor.py" in vbs and ", 0, False" in vbs and 'arrancar --al-iniciar-sesion"' in vbs
    assert 'gestor.py" arrancar --al-iniciar-sesion\n' in gestor.escritorio_xdg()
    # con systemd el servicio no tiene pantalla: no abre nada; lo abre una entrada aparte del escritorio
    assert "--al-iniciar-sesion" not in unit
    assert 'gestor.py" abrir --al-iniciar-sesion\n' in gestor.escritorio_xdg_abrir()


def test_ordenes_de_arranque_validas(monkeypatch):
    """Las órdenes que escriben los ficheros de arranque las acepta la línea de órdenes del gestor."""
    import shlex

    from local import gestor

    vistos = []
    monkeypatch.setattr(gestor, "arrancar", lambda *a: vistos.append(("arrancar", a)) or 0)
    monkeypatch.setattr(gestor, "debe_abrir_al_iniciar", lambda g: vistos.append(("debe", g)) or False)
    for texto in (gestor.escritorio_xdg(), gestor.escritorio_xdg_abrir()):
        exec_ = next(ln for ln in texto.splitlines() if ln.startswith("Exec="))[5:]
        assert gestor.main(shlex.split(exec_)[2:]) == 0
    import plistlib

    assert gestor.main(plistlib.loads(gestor.plist_launchd().encode())["ProgramArguments"][2:]) == 0
    assert gestor.main(["arrancar", "--tras-reinicio", "--gestionado", "--al-iniciar-sesion"]) == 0
    assert vistos == [("arrancar", (False, False, True)), ("debe", False), ("arrancar", (True, False, True)),
                      ("arrancar", (True, True, True))]


def _estado_apertura(monkeypatch, tmp_path, arranque):
    from local import comun as c

    monkeypatch.setenv("GA_HOME", str(tmp_path / "ga"))
    monkeypatch.setattr(c, "arranque_del_sistema", lambda: arranque)
    return c


def test_abrir_al_iniciar_una_vez_por_sesion(monkeypatch, tmp_path):
    import time as _t

    from local import gestor

    ahora = _t.time()
    c = _estado_apertura(monkeypatch, tmp_path, ahora - 120)          # encendido hace 2 minutos
    assert gestor.debe_abrir_al_iniciar(False) and gestor.debe_abrir_al_iniciar(True)

    # recién instalada (el instalador ya abrió la web): nada
    gestor.marcar_apertura()
    assert not gestor.debe_abrir_al_iniciar(False) and not gestor.debe_abrir_al_iniciar(True)
    # ...pero si después se reinicia el ordenador, sí
    c.guardar_estado({"ultima_apertura_automatica": ahora - 300})
    assert gestor.debe_abrir_al_iniciar(False)

    # launchd relanza un gestor caído en la misma sesión (más de 10 min después): no repite
    c.guardar_estado({"ultima_apertura_automatica": ahora - 3600, "web_abierta_en_sesion": ahora - 60})
    assert not gestor.debe_abrir_al_iniciar(True)
    assert gestor.debe_abrir_al_iniciar(False)            # Windows/escritorio: una vez por inicio de sesión
    # cierre normal (fin de sesión): en el siguiente inicio de sesión vuelve a abrirse
    c.guardar_estado({"web_abierta_en_sesion": 0})
    assert gestor.debe_abrir_al_iniciar(True)
    # quedó marcada antes de encender el ordenador (se apagó de golpe): se abre
    c.guardar_estado({"web_abierta_en_sesion": ahora - 600})
    assert gestor.debe_abrir_al_iniciar(True)

    # desactivado por el usuario
    c.guardar_config({"abrir_al_iniciar": False})
    assert not gestor.debe_abrir_al_iniciar(False) and not gestor.debe_abrir_al_iniciar(True)


def test_abrir_al_iniciar_sin_hora_de_arranque(monkeypatch, tmp_path):
    import time as _t

    from local import gestor

    c = _estado_apertura(monkeypatch, tmp_path, None)
    assert gestor.debe_abrir_al_iniciar(True)
    gestor.marcar_apertura(sesion=True)
    assert not gestor.debe_abrir_al_iniciar(False)
    c.guardar_estado({"ultima_apertura_automatica": _t.time() - 3600, "web_abierta_en_sesion": _t.time() - 3600})
    assert gestor.debe_abrir_al_iniciar(False) and not gestor.debe_abrir_al_iniciar(True)
    c.guardar_estado({"web_abierta_en_sesion": _t.time() - 13 * 3600})
    assert gestor.debe_abrir_al_iniciar(True)
    c.guardar_estado({"web_abierta_en_sesion": "basura"})
    assert gestor.debe_abrir_al_iniciar(True)


def test_abrir_al_iniciar_espera_a_la_web(monkeypatch, tmp_path):
    from local import comun as c
    from local import gestor

    monkeypatch.setenv("GA_HOME", str(tmp_path / "ga"))
    respuestas = iter([False, False, True])
    abiertas = []
    monkeypatch.setattr(c, "servidor_activo", lambda *a, **k: next(respuestas, True))
    monkeypatch.setattr(c, "abrir_url", lambda u: abiertas.append(u) or True)
    monkeypatch.setattr(gestor.time, "sleep", lambda s: None)
    assert gestor.abrir_al_iniciar(gestionado=True)
    assert abiertas == [c.url_base() + "/"]
    est = c.leer_estado()
    assert est["web_abierta_en_sesion"] and est["ultima_apertura_automatica"]
    # cancelado (p. ej. el gestor se reinicia antes): no abre
    monkeypatch.setattr(c, "servidor_activo", lambda *a, **k: False)
    assert not gestor.abrir_al_iniciar(cancelar=lambda: True)
    # no responde nunca: no abre
    monkeypatch.setattr(c, "asegurar_servidor", lambda *a, **k: False)
    assert not gestor.abrir_al_iniciar(espera=-1, lanzar_si_no_responde=True)
    assert len(abiertas) == 1


def test_reinicio_hereda_la_apertura_pendiente(monkeypatch):
    from local import gestor

    visto = []
    monkeypatch.setattr(gestor.os, "execv", lambda p, a: visto.append(a))
    monkeypatch.setattr(gestor.c, "ES_WINDOWS", False)
    gestor._reiniciarse(True, abrir=True)
    gestor._reiniciarse(False)
    assert visto[0][-3:] == ["--tras-reinicio", "--gestionado", "--al-iniciar-sesion"]
    assert "--al-iniciar-sesion" not in visto[1]


def test_autoarranque_linux_con_y_sin_systemd(monkeypatch, tmp_path):
    from local import comun as c
    from local import gestor

    monkeypatch.setattr(c, "ES_WINDOWS", False)
    monkeypatch.setattr(c, "ES_MAC", False)
    monkeypatch.setattr(gestor.Path, "home", lambda: tmp_path)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / ".config"))
    monkeypatch.delenv("GA_HOME", raising=False)
    activado = {"si": True}

    def _run(args, *a, **k):
        salida = "enabled" if "is-enabled" in args and activado["si"] else ""
        return subprocess.CompletedProcess(args, 0, salida, "")

    monkeypatch.setattr(gestor.subprocess, "run", _run)
    version = {"v": "v1"}
    monkeypatch.setattr(c, "version_actual", lambda: version["v"])
    xdg = tmp_path / ".config" / "autostart"
    unidad = tmp_path / ".config" / "systemd" / "user" / "gestion-autonomos.service"

    monkeypatch.setattr(gestor, "_systemd_usuario_disponible", lambda: False)
    gestor.instalar_autoarranque()
    assert sorted(p.name for p in xdg.iterdir()) == ["gestion-autonomos.desktop"]

    monkeypatch.setattr(gestor, "_systemd_usuario_disponible", lambda: True)
    gestor.instalar_autoarranque()            # sin la entrada que arrancaba otro gestor; con la que abre la web
    assert sorted(p.name for p in xdg.iterdir()) == ["gestion-autonomos-abrir.desktop"]
    assert unidad.exists() and gestor.autoarranque_instalado().endswith(".service")

    # Tras una actualización: el usuario la quitó → no vuelve; la desactivó en su escritorio → no se toca
    (xdg / "gestion-autonomos-abrir.desktop").unlink()
    version["v"] = "v2"
    assert gestor.refrescar_autoarranque() == []
    assert not (xdg / "gestion-autonomos-abrir.desktop").exists()
    (xdg / "gestion-autonomos-abrir.desktop").write_text(gestor.escritorio_xdg_abrir().replace(
        "X-GNOME-Autostart-enabled=true", "X-GNOME-Autostart-enabled=false").replace("abrir --al", "abrir  --al"))
    version["v"] = "v3"
    assert gestor.refrescar_autoarranque() == []
    assert "enabled=false" in (xdg / "gestion-autonomos-abrir.desktop").read_text()

    # Una vez por versión
    (xdg / "gestion-autonomos-abrir.desktop").write_text(gestor.escritorio_xdg_abrir().replace(" --al-iniciar-sesion",
                                                                                              ""))
    assert gestor.refrescar_autoarranque() == []                       # misma versión: no mira
    version["v"] = "v4"
    assert gestor.refrescar_autoarranque() == [str(xdg / "gestion-autonomos-abrir.desktop")]

    # Vuelta a una instalación sin systemd: se quita el servicio (no arrancan dos gestores)
    monkeypatch.setattr(gestor, "_systemd_usuario_disponible", lambda: False)
    gestor.instalar_autoarranque()
    assert not unidad.exists() and sorted(p.name for p in xdg.iterdir()) == ["gestion-autonomos.desktop"]

    quitados = gestor.quitar_autoarranque()
    assert len(quitados) == 1 and not list(xdg.iterdir()) and gestor.autoarranque_instalado() == ""
    version["v"] = "v5"
    assert gestor.refrescar_autoarranque() == []


def test_refrescar_instalacion_antigua_con_systemd(monkeypatch, tmp_path):
    """Instalada con systemd antes de esta función (y con un .desktop de antes): se arregla una vez."""
    from local import comun as c
    from local import gestor

    monkeypatch.setattr(c, "ES_WINDOWS", False)
    monkeypatch.setattr(c, "ES_MAC", False)
    monkeypatch.setattr(gestor.Path, "home", lambda: tmp_path)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / ".config"))
    monkeypatch.delenv("GA_HOME", raising=False)
    monkeypatch.setattr(gestor.subprocess, "run",
                        lambda args, *a, **k: subprocess.CompletedProcess(args, 0, "enabled", ""))
    monkeypatch.setattr(c, "version_actual", lambda: "v2")
    xdg = tmp_path / ".config" / "autostart"
    xdg.mkdir(parents=True)
    unidad = tmp_path / ".config" / "systemd" / "user" / "gestion-autonomos.service"
    unidad.parent.mkdir(parents=True)
    unidad.write_text(gestor.unidad_systemd())
    viejo = gestor.escritorio_xdg().replace(" --al-iniciar-sesion", "")
    (xdg / "gestion-autonomos.desktop").write_text(viejo)
    hechos = gestor.refrescar_autoarranque()
    assert sorted(p.name for p in xdg.iterdir()) == ["gestion-autonomos-abrir.desktop"] and len(hechos) == 2
    assert c.leer_estado()["entrada_abrir_creada"] is True


def test_refrescar_no_toca_los_de_otra_instalacion(monkeypatch, tmp_path):
    """Un gestor de otra carpeta (o con otro GA_HOME) no reescribe los ficheros de arranque de la instalación real."""
    from local import comun as c
    from local import gestor

    monkeypatch.setattr(c, "ES_WINDOWS", False)
    monkeypatch.setattr(c, "ES_MAC", True)
    monkeypatch.setattr(gestor.Path, "home", lambda: tmp_path)
    monkeypatch.delenv("GA_HOME", raising=False)
    monkeypatch.setattr(c, "version_actual", lambda: "v9")
    plist = gestor._ruta_plist()
    plist.parent.mkdir(parents=True)
    ajeno = gestor.plist_launchd().replace(str(c.APP_DIR), "/Users/otra/gestion-autonomos")
    plist.write_text(ajeno.replace("--al-iniciar-sesion", "--gestionado"))
    assert gestor.refrescar_autoarranque() == []
    # con GA_HOME de pruebas y el HOME real, tampoco
    monkeypatch.setenv("GA_HOME", str(tmp_path / "pruebas"))
    plist.write_text(gestor.plist_launchd().replace("<key>EnvironmentVariables</key>", "").replace(
        str(tmp_path / "pruebas"), "").replace("--al-iniciar-sesion", "--gestionado"))
    assert gestor.refrescar_autoarranque() == []


def test_xdg_con_ga_home_personalizado(monkeypatch, tmp_path):
    import shlex

    from local import gestor

    monkeypatch.setenv("GA_HOME", str(tmp_path / "mi config"))
    for texto in (gestor.escritorio_xdg(), gestor.escritorio_xdg_abrir()):
        exec_ = next(ln for ln in texto.splitlines() if ln.startswith("Exec="))[5:]
        partes = shlex.split(exec_)
        assert partes[:2] == ["env", f"GA_HOME={tmp_path / 'mi config'}"] and "--al-iniciar-sesion" in partes


def test_opciones_futuras_no_impiden_arrancar(monkeypatch):
    from local import gestor

    vistos = []
    monkeypatch.setattr(gestor, "arrancar", lambda *a: vistos.append(a) or 0)
    assert gestor.main(["arrancar", "--gestionado", "--opcion-de-una-version-nueva"]) == 0
    assert vistos == [(True, False, False)]
    with pytest.raises(SystemExit):
        gestor.main(["estado", "--opcion-rara"])


def test_estado_desde_dos_hilos(monkeypatch, tmp_path):
    import threading

    from local import comun as c

    monkeypatch.setenv("GA_HOME", str(tmp_path / "ga"))
    errores = []

    def _escribe(k):
        try:
            for i in range(150):
                c.guardar_estado({k: i})
        except Exception as exc:  # noqa: BLE001
            errores.append(exc)

    hilos = [threading.Thread(target=_escribe, args=(k,)) for k in ("a", "b")]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    assert not errores and c.leer_estado() == {"a": 149, "b": 149}


def test_dos_aperturas_a_la_vez_una_pestana(monkeypatch, tmp_path):
    """La entrada del escritorio y un gestor intentan abrir a la vez: una sola pestaña."""
    import threading

    from local import comun as c
    from local import gestor

    monkeypatch.setenv("GA_HOME", str(tmp_path / "ga"))
    monkeypatch.setattr(c, "servidor_activo", lambda *a, **k: True)
    abiertas = []
    monkeypatch.setattr(c, "abrir_url", lambda u: (abiertas.append(u), __import__("time").sleep(0.2)) and True)
    hilos = [threading.Thread(target=gestor.abrir_al_iniciar) for _ in range(3)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    assert len(abiertas) == 1


def test_actualizacion_al_arrancar_hereda_la_apertura(monkeypatch, tmp_path):
    """Si al encender se instala una actualización antes de que responda la web, el gestor reiniciado la abre."""
    import time as _t

    from local import comun as c
    from local import gestor

    monkeypatch.setenv("GA_HOME", str(tmp_path / "ga"))
    monkeypatch.setattr(c, "APP_DIR", tmp_path)
    monkeypatch.setattr(gestor, "refrescar_autoarranque", lambda: [])
    monkeypatch.setattr(gestor, "debe_abrir_al_iniciar", lambda g: True)
    monkeypatch.setattr(gestor, "actualizar", lambda **k: {"actualizada": True, "mensaje": "v2"})
    cancelado = []

    def _abrir_lento(gestionado=False, cancelar=None, **k):
        fin = _t.time() + 5
        while not cancelar():
            if _t.time() > fin:
                return False
            _t.sleep(0.01)
        cancelado.append(True)
        return False

    monkeypatch.setattr(gestor, "abrir_al_iniciar", _abrir_lento)
    reinicios = []
    monkeypatch.setattr(gestor, "_reiniciarse", lambda g, abrir=False: reinicios.append((g, abrir)) or 0)
    assert gestor._supervisar(True, al_iniciar=True) == 0
    assert reinicios == [(True, True)]
    for _ in range(200):
        if cancelado:
            break
        _t.sleep(0.01)
    assert cancelado == [True]            # el hilo de este proceso no la abre: lo hará el reiniciado
    # sin el indicador, el reinicio no abre nada
    reinicios.clear()
    assert gestor._supervisar(True) == 0
    assert reinicios == [(True, False)]


def test_refrescar_autoarranque_windows_y_mac(monkeypatch, tmp_path):
    from local import comun as c
    from local import gestor

    monkeypatch.setattr(gestor.Path, "home", lambda: tmp_path)
    monkeypatch.setenv("APPDATA", str(tmp_path / "AppData"))
    monkeypatch.delenv("GA_HOME", raising=False)
    version = {"v": "v1"}
    monkeypatch.setattr(c, "version_actual", lambda: version["v"])
    monkeypatch.setattr(c, "ES_MAC", False)
    monkeypatch.setattr(c, "ES_WINDOWS", True)
    vbs = gestor._ruta_inicio_windows()
    assert gestor.refrescar_autoarranque() == []                     # no instalado: no se crea
    assert not vbs.exists()
    vbs.parent.mkdir(parents=True)
    vbs.write_text(gestor.vbs_windows().replace(" --al-iniciar-sesion", ""), encoding="utf-16", newline="")
    version["v"] = "v2"
    assert gestor.refrescar_autoarranque() == [str(vbs)]
    assert vbs.read_bytes().decode("utf-16") == gestor.vbs_windows()   # con BOM y \r\n
    version["v"] = "v3"
    assert gestor.refrescar_autoarranque() == []                     # ya al día: no se reescribe

    monkeypatch.setattr(c, "ES_WINDOWS", False)
    monkeypatch.setattr(c, "ES_MAC", True)
    plist = gestor._ruta_plist()
    plist.parent.mkdir(parents=True)
    plist.write_text(gestor.plist_launchd().replace("\n      <string>--al-iniciar-sesion</string>", ""))
    version["v"] = "v4"
    assert gestor.refrescar_autoarranque() == [str(plist)]
    assert "--al-iniciar-sesion" in plist.read_text(encoding="utf-8")


@pytest.mark.skipif(not shutil.which("git"), reason="sin git")
def test_actualizador_con_repositorio_de_prueba(tmp_path, monkeypatch):
    """Un «GitHub» local: detecta la versión nueva, la instala y no toca los datos (instance/ y .env)."""
    from local import comun as c
    from local import gestor

    def g(*a, cwd):
        subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *a], cwd=cwd, check=True,
                       capture_output=True)

    remoto = tmp_path / "remoto"
    remoto.mkdir()
    g("init", "-q", "-b", "main", cwd=remoto)
    (remoto / "requirements.txt").write_text("")
    (remoto / ".gitignore").write_text("instance/\n.env\n")
    (remoto / "VERSION").write_text("1")
    g("add", "-A", cwd=remoto)
    g("commit", "-qm", "v1", cwd=remoto)
    app_dir = tmp_path / "app"
    subprocess.run(["git", "clone", "-q", str(remoto), str(app_dir)], check=True)
    (app_dir / ".env").write_text("SECRET_KEY=x\n")
    monkeypatch.setattr(c, "APP_DIR", app_dir)
    monkeypatch.setenv("GA_HOME", str(tmp_path / "ga"))
    llamadas = []
    monkeypatch.setattr(gestor, "_flask", lambda *a, **k: (llamadas.append(a),
                                                           subprocess.CompletedProcess(a, 0, "", ""))[1])

    assert gestor.actualizar()["hay_actualizacion"] is False
    (remoto / "VERSION").write_text("2")
    g("commit", "-qam", "v2", cwd=remoto)
    res = gestor.actualizar(solo_comprobar=True)
    assert res["hay_actualizacion"] and not res["actualizada"] and (app_dir / "VERSION").read_text() == "1"
    res = gestor.actualizar()
    assert res["actualizada"] and (app_dir / "VERSION").read_text() == "2"
    assert ("db-backup",) in llamadas and ("db", "upgrade") in llamadas
    assert (app_dir / ".env").read_text() == "SECRET_KEY=x\n"
    assert (tmp_path / "ga" / gestor.FLAG_REINICIO).exists()      # el gestor reinicia la web con el código nuevo
    assert c.leer_estado()["version"] == res["version_github"]

    # si las migraciones fallan, vuelve a la versión anterior
    (remoto / "VERSION").write_text("3")
    g("commit", "-qam", "v3", cwd=remoto)
    monkeypatch.setattr(gestor, "_flask", lambda *a, **k: subprocess.CompletedProcess(
        a, 1 if a[:2] == ("db", "upgrade") else 0, "", "boom"))
    res = gestor.actualizar()
    assert not res["ok"] and "versión anterior" in res["error"] and (app_dir / "VERSION").read_text() == "2"


@pytest.mark.skipif(not shutil.which("git"), reason="sin git")
def test_actualizador_nunca_pisa_trabajo_local(tmp_path, monkeypatch):
    """Commits propios, otra rama o una copia «corta»: o actualiza sin perder nada, o no toca la carpeta."""
    from local import comun as c
    from local import gestor

    def g(*a, cwd):
        return subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *a], cwd=cwd, check=True,
                              capture_output=True, text=True).stdout.strip()

    remoto = tmp_path / "remoto"
    remoto.mkdir()
    g("init", "-q", "-b", "main", cwd=remoto)
    for n in ("1", "2"):
        (remoto / "VERSION").write_text(n)
        g("add", "-A", cwd=remoto)
        g("commit", "-qm", "v" + n, cwd=remoto)
    monkeypatch.setenv("GA_HOME", str(tmp_path / "ga"))
    monkeypatch.setattr(gestor, "_flask", lambda *a, **k: subprocess.CompletedProcess(a, 0, "", ""))

    # 1. commits propios que no están en GitHub (por delante o divergentes): no se tocan
    app_dir = tmp_path / "app"
    subprocess.run(["git", "clone", "-q", str(remoto), str(app_dir)], check=True)
    monkeypatch.setattr(c, "APP_DIR", app_dir)
    (app_dir / "MIO").write_text("trabajo")
    g("add", "-A", cwd=app_dir)
    g("commit", "-qm", "mío", cwd=app_dir)
    mio = g("rev-parse", "HEAD", cwd=app_dir)
    res = gestor.actualizar()
    assert not res["ok"] and "commits" in res["error"] and g("rev-parse", "HEAD", cwd=app_dir) == mio
    (remoto / "VERSION").write_text("3")
    g("commit", "-qam", "v3", cwd=remoto)
    res = gestor.actualizar()
    assert not res["ok"] and g("rev-parse", "HEAD", cwd=app_dir) == mio and (app_dir / "MIO").exists()
    assert gestor.descargar() == 0 and g("rev-parse", "HEAD", cwd=app_dir) == mio       # el instalador, igual

    # 2. otra rama: no se toca (aunque esté por detrás de main)
    g("checkout", "-q", "-b", "desarrollo", "HEAD~1", cwd=app_dir)
    antes = g("rev-parse", "HEAD", cwd=app_dir)
    res = gestor.actualizar()
    assert not res["ok"] and "rama" in res["error"]
    assert g("rev-parse", "--abbrev-ref", "HEAD", cwd=app_dir) == "desarrollo"
    assert g("rev-parse", "HEAD", cwd=app_dir) == antes

    # 3. copia «corta» (git clone --depth 1): se completa y avanza con normalidad
    corta = tmp_path / "corta"
    subprocess.run(["git", "clone", "-q", "--depth", "1", f"file://{remoto}", str(corta)], check=True)
    monkeypatch.setattr(c, "APP_DIR", corta)
    (remoto / "VERSION").write_text("4")
    g("commit", "-qam", "v4", cwd=remoto)
    res = gestor.actualizar()
    assert res["actualizada"] and (corta / "VERSION").read_text() == "4"
    assert g("rev-parse", "--is-shallow-repository", cwd=corta) == "false"
    # 4. y con cambios a mano en un fichero del repositorio, tampoco
    (remoto / "VERSION").write_text("5")
    g("commit", "-qam", "v5", cwd=remoto)
    (corta / "VERSION").write_text("cambiado a mano")
    res = gestor.actualizar()
    assert not res["ok"] and "a mano" in res["error"] and (corta / "VERSION").read_text() == "cambiado a mano"


def test_cerrojos_del_sistema(tmp_path, monkeypatch):
    """Un solo gestor y una sola actualización; un PID antiguo no cuenta; el que no consigue el cerrojo no lo suelta."""
    from local import comun as c
    from local import gestor

    monkeypatch.setenv("GA_HOME", str(tmp_path / "ga"))
    with c.Cerrojo(c.CERROJO_ACTUALIZACION) as primero:
        assert primero is not None
        with c.Cerrojo(c.CERROJO_ACTUALIZACION) as segundo:
            assert segundo is None
        assert c.cerrojo_ocupado(c.CERROJO_ACTUALIZACION)        # sigue siendo del primero
        assert gestor.actualizar()["error"] == "Ya hay una actualización en curso."
    assert not c.cerrojo_ocupado(c.CERROJO_ACTUALIZACION)

    (tmp_path / "ga" / "gestor.pid").write_text(str(os.getppid()))   # un PID vivo que no es un gestor
    assert not c.gestor_en_marcha() and gestor._otro_gestor() == 0
    monkeypatch.setattr(gestor, "ESPERA_OTRO_GESTOR", 1)
    cerrojo = c.Cerrojo(c.CERROJO_GESTOR)
    assert cerrojo.adquirir()
    try:
        assert c.gestor_en_marcha() and gestor.arrancar() == 0      # otro gestor: sale sin hacer nada
    finally:
        cerrojo.soltar()


def test_env_sigue_al_puerto(tmp_path, monkeypatch):
    from local import comun as c
    from local import gestor

    monkeypatch.setattr(c, "APP_DIR", tmp_path)
    gestor.escribir_env(8710)
    key = [ln for ln in (tmp_path / ".env").read_text().splitlines() if ln.startswith("SECRET_KEY=")][0]
    assert gestor.escribir_env(8799).startswith("completado")
    env = (tmp_path / ".env").read_text()
    assert "PUBLIC_BASE_URL=http://127.0.0.1:8799" in env and "8710" not in env and key in env


def test_lectura_de_stdin_sin_perder_mensajes_al_reiniciar():
    """Lo que no se ha procesado se queda en la tubería (sobrevive a os.execv) y solo se reinicia con el búfer
    vacío: «quedan» dice si hay más mensajes ya leídos."""
    from local.mcp_local import _mensajes

    r, w = os.pipe()
    os.write(w, b'{"id":1}\n{"id":2}\n{"id":3}')
    os.close(w)
    try:
        assert list(_mensajes(r)) == [(b'{"id":1}', True), (b'{"id":2}', True), (b'{"id":3}', False)]
    finally:
        os.close(r)


def test_abrir_en_el_ordenador_solo_documentos_y_enlaces_seguros(srv, tmp_path):
    from local.herramientas_locales import url_permitida

    for nombre in ("factura.pdf", "programa.exe", "script.sh", "acceso.lnk", "pagina.html"):
        (tmp_path / nombre).write_text("x")
    (tmp_path / "Algo.app").mkdir()
    assert sc(call(srv, "abrir_en_el_ordenador", {"ruta": str(tmp_path / "factura.pdf")}))["abierto"]
    assert sc(call(srv, "abrir_en_el_ordenador", {"ruta": str(tmp_path)}))["abierto"]
    for nombre in ("programa.exe", "script.sh", "acceso.lnk", "pagina.html", "Algo.app"):
        assert call(srv, "abrir_en_el_ordenador", {"ruta": str(tmp_path / nombre)})["isError"], nombre
    assert url_permitida("https://sede.agenciatributaria.gob.es/") and url_permitida("http://127.0.0.1:8710/modelos")
    for url in ("http://127.0.0.1@evil.com/", "http://localhost.evil.com/", "http://evil.com", "file:///etc/passwd",
                "javascript:alert(1)", "https://usuario:clave@example.com/"):
        assert not url_permitida(url), url
    tools = {t["name"]: t for t in rpc(srv, "tools/list")["result"]["tools"]}
    for nombre in ("abrir_en_el_ordenador", "preparar_presentacion_aeat", "abrir_aplicacion"):
        assert tools[nombre]["annotations"]["readOnlyHint"] is False, nombre
    assert tools["buscar_archivos"]["annotations"]["readOnlyHint"] is True


def test_web_local_solo_atiende_a_127_0_0_1(app, client, monkeypatch):
    """DNS rebinding: un dominio de Internet que apunte a 127.0.0.1 no puede usar la web local."""
    monkeypatch.setitem(app.config, "LOCAL_MODE", True)
    assert client.get("/login", headers={"Host": "atacante.example:8710"}).status_code == 400
    assert client.post("/setup", headers={"Host": "atacante.example"}, data={}).status_code == 400
    for host in ("127.0.0.1:8710", "localhost:8710", "localhost"):
        assert client.get("/login", headers={"Host": host}).status_code != 400, host
    monkeypatch.setitem(app.config, "LOCAL_MODE", False)
    assert client.get("/login", headers={"Host": "midominio.es"}).status_code != 400


# ---------------------------------------------------------------------------------------------------------------
# Instaladores y extensión de Claude Desktop
# ---------------------------------------------------------------------------------------------------------------
@pytest.mark.skipif(not shutil.which("bash"), reason="sin bash")
def test_instalador_sh_sintaxis():
    subprocess.run(["bash", "-n", str(LOCAL / "instalar.sh")], check=True)


def test_comandos_para_copiar_y_pegar():
    """Los mismos comandos en el README, en el manual y en la cabecera de cada instalador."""
    base = "https://raw.githubusercontent.com/myhousevpn/gestion-autonomos/main/local/"
    mac = f"curl -fsSL {base}instalar.sh -o /tmp/instalar-ga.sh && bash /tmp/instalar-ga.sh"
    win = (f'irm {base}instalar.ps1 -OutFile "$env:TEMP\\instalar-ga.ps1"; '
           'powershell -ExecutionPolicy Bypass -File "$env:TEMP\\instalar-ga.ps1"')
    raiz = LOCAL.parent
    for doc in ("README.md", "docs/MANUAL_INSTALACION_Y_PRIMEROS_PASOS.md"):
        texto = (raiz / doc).read_text(encoding="utf-8")
        assert mac in texto and win in texto, doc
    assert mac in (LOCAL / "instalar.sh").read_text(encoding="utf-8")
    assert win in (LOCAL / "instalar.ps1").read_text(encoding="utf-8-sig")


def test_enlaces_de_la_documentacion():
    """Ficheros y anclas a los que enlazan el README y los manuales."""
    import re

    raiz = LOCAL.parent

    def anclas(path):
        texto = re.sub(r"```.*?```", "", path.read_text(encoding="utf-8"), flags=re.S)
        return {re.sub(r"[^\w\- ]", "", t.lower()).strip().replace(" ", "-")
                for t in re.findall(r"^#+ (.+)$", texto, flags=re.M)}

    fallos = []
    for doc in [raiz / "README.md", raiz / "local" / "README.md", *(raiz / "docs").glob("*.md")]:
        for enlace in re.findall(r"\]\(([^)\s]+)\)", doc.read_text(encoding="utf-8")):
            if re.match(r"[a-z]+:", enlace):
                continue
            ruta, _, ancla = enlace.partition("#")
            destino = (doc.parent / ruta).resolve() if ruta else doc
            if not destino.exists() or (ancla and destino.suffix == ".md" and ancla not in anclas(destino)):
                fallos.append(f"{doc.name}: {enlace}")
    assert not fallos, fallos


def test_instalador_ps1_utf8_con_bom():
    raw = (LOCAL / "instalar.ps1").read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf"), "PowerShell 5.1 lee como ANSI un .ps1 sin BOM (rompe los acentos)"
    text = raw.decode("utf-8-sig")
    assert "??" not in text.replace("'??'", ""), "Operadores de PowerShell 7 no disponibles en Windows PowerShell 5.1"
    assert "local\\gestor.py" in text or "local', 'gestor.py'" in text or "gestor.py" in text


def test_instalador_ps1_sin_comillas_dobles_en_codigo_python():
    """Windows PowerShell 5.1 quita las comillas dobles de los argumentos de programas externos: el código Python que
    se pasa con -c no puede llevarlas."""
    import re

    texto = (LOCAL / "instalar.ps1").read_text(encoding="utf-8-sig")
    for codigo in re.findall(r"'-c',\s*(\"[^\"]*\"|'[^']*')", texto):
        assert '"' not in codigo[1:-1], codigo
    assert '["puerto"]' not in texto


@pytest.mark.skipif(not shutil.which("pwsh"), reason="sin PowerShell")
def test_instalador_ps1_sintaxis():
    script = f"$e=$null; [System.Management.Automation.Language.Parser]::ParseFile('{LOCAL / 'instalar.ps1'}', " \
             "[ref]$null, [ref]$e) > $null; if ($e.Count) { $e | % { $_.ToString() }; exit 1 }"
    subprocess.run(["pwsh", "-NoProfile", "-Command", script], check=True)


def test_extension_claude_desktop():
    ext = LOCAL / "claude-extension"
    m = json.loads((ext / "manifest.json").read_text(encoding="utf-8"))
    assert m["server"]["type"] == "node" and (ext / m["server"]["entry_point"]).exists()
    assert "github_token" not in m["user_config"], "el repositorio es público: la extensión no pide token"
    assert (ext / m["icon"]).exists()


def test_paquete_mcpb_al_dia():
    import importlib.util

    spec = importlib.util.spec_from_file_location("build", LOCAL / "construir_extension.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert (LOCAL / "dist" / "gestion-autonomos.mcpb").read_bytes() == mod.construir(), \
        "Ejecuta: python local/construir_extension.py"


@pytest.mark.skipif(not shutil.which("node"), reason="sin node")
def test_extension_sin_instalar_ofrece_instalar(tmp_path):
    env = dict(os.environ, HOME=str(tmp_path), USERPROFILE=str(tmp_path), GA_DIR=str(tmp_path / "ga-app"))
    msgs = "\n".join(json.dumps(m) for m in [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "comprobar_equipo", "arguments": {}}},
        {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "panel_inicio", "arguments": {}}},
    ]) + "\n"
    out = subprocess.run(["node", str(LOCAL / "claude-extension" / "server" / "index.js")], input=msgs.encode(),
                         env=env, capture_output=True, timeout=60)
    res = {r["id"]: r for r in map(json.loads, out.stdout.decode().splitlines()) if "id" in r}
    assert "instalar" in res[1]["result"]["instructions"].lower()
    names = {t["name"] for t in res[2]["result"]["tools"]}
    assert {"comprobar_equipo", "instalar_gestion_autonomos", "progreso_instalacion"} <= names
    eq = json.loads(res[3]["result"]["content"][0]["text"])
    assert eq["instalada"] is False
    assert res[4]["result"]["isError"] and "instalar_gestion_autonomos" in res[4]["result"]["content"][0]["text"]


@pytest.mark.skipif(not shutil.which("node") or os.name == "nt", reason="sin node")
def test_extension_no_confunde_un_pid_antiguo_con_una_instalacion(tmp_path):
    """Tras reiniciar el ordenador a mitad de instalación, el PID guardado puede ser de otro programa: no cuenta, y
    progreso_instalacion dice que se interrumpió (para repetirla)."""
    ga_home = tmp_path / ".gestion-autonomos"
    ga_home.mkdir()
    otro = subprocess.Popen(["sleep", "60"])
    try:
        (ga_home / "instalador.pid").write_text(str(otro.pid))
        from datetime import datetime

        (ga_home / "instalacion.json").write_text(json.dumps({
            "fase": "Entorno de Python y dependencias", "estado": "en_curso", "paso": 3, "total": 8,
            "actualizado": datetime.now().isoformat(timespec="seconds")}))
        env = dict(os.environ, HOME=str(tmp_path), GA_DIR=str(tmp_path / "ga-app"), GA_HOME=str(ga_home))
        msgs = "\n".join(json.dumps(m) for m in [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "comprobar_equipo"}},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "progreso_instalacion"}},
        ]) + "\n"
        out = subprocess.run(["node", str(LOCAL / "claude-extension" / "server" / "index.js")], input=msgs.encode(),
                             env=env, capture_output=True, timeout=60)
        res = {r["id"]: r for r in map(json.loads, out.stdout.decode().splitlines()) if "id" in r}
        assert json.loads(res[2]["result"]["content"][0]["text"])["instalacion_en_curso"] is False
        prog = json.loads(res[3]["result"]["content"][0]["text"])
        assert prog["en_curso"] is False and prog["estado"] == "error" and "interrumpi" in prog["mensaje"]
    finally:
        otro.kill()
        otro.wait()


def test_token_de_github_guardado_manda_y_sin_marcadores(tmp_path, monkeypatch):
    from local import comun as c

    monkeypatch.setenv("GA_HOME", str(tmp_path / "ga"))
    monkeypatch.setenv("GA_GITHUB_TOKEN", "${user_config.github_token}")     # Claude Desktop sin sustituir
    assert c.leer_token_github() == "" and not c.sincronizar_token_github()
    c.guardar_token_github("bueno")
    assert c.leer_token_github() == "bueno"
    monkeypatch.setenv("GA_GITHUB_TOKEN", "antiguo-heredado")       # un proceso con uno viejo en el entorno…
    c.guardar_token_github("nuevo")                                 # …y el usuario lo cambia en la extensión
    assert c.leer_token_github() == "nuevo"
    assert c.sincronizar_token_github() and c.leer_token_github() == "antiguo-heredado"   # solo el MCP sincroniza
    if os.name != "nt":
        assert (tmp_path / "ga" / "credenciales.json").stat().st_mode & 0o077 == 0


@pytest.mark.skipif(not shutil.which("git"), reason="sin git")
def test_actualizador_no_pisa_ficheros_tuyos_fuera_del_repositorio(tmp_path, monkeypatch):
    from local import comun as c
    from local import gestor

    def g(*a, cwd):
        subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *a], cwd=cwd, check=True,
                       capture_output=True)

    remoto = tmp_path / "remoto"
    remoto.mkdir()
    g("init", "-q", "-b", "main", cwd=remoto)
    (remoto / "VERSION").write_text("1")
    g("add", "-A", cwd=remoto)
    g("commit", "-qm", "v1", cwd=remoto)
    app_dir = tmp_path / "app"
    subprocess.run(["git", "clone", "-q", str(remoto), str(app_dir)], check=True)
    monkeypatch.setattr(c, "APP_DIR", app_dir)
    monkeypatch.setenv("GA_HOME", str(tmp_path / "ga"))
    monkeypatch.setattr(gestor, "_flask", lambda *a, **k: subprocess.CompletedProcess(a, 0, "", ""))
    (app_dir / "notas.txt").write_text("lo mío")                    # sin versionar
    (remoto / "notas.txt").write_text("de GitHub")
    (remoto / "VERSION").write_text("2")
    g("add", "-A", cwd=remoto)
    g("commit", "-qm", "v2", cwd=remoto)
    res = gestor.actualizar()
    assert not res["ok"] and "no los piso" in res["error"]
    assert (app_dir / "notas.txt").read_text() == "lo mío" and (app_dir / "VERSION").read_text() == "1"
    assert gestor.descargar() == 1 and (app_dir / "notas.txt").read_text() == "lo mío"
    # sin el conflicto, avanza; y si después falla, vuelve atrás sin tocar los ficheros sin versionar
    (app_dir / "notas.txt").rename(app_dir / "otras-notas.txt")
    monkeypatch.setattr(gestor, "_flask", lambda *a, **k: subprocess.CompletedProcess(
        a, 1 if a[:2] == ("db", "upgrade") else 0, "", "boom"))
    res = gestor.actualizar()
    assert not res["ok"] and (app_dir / "VERSION").read_text() == "1" and not (app_dir / "notas.txt").exists()
    assert (app_dir / "otras-notas.txt").read_text() == "lo mío"


def test_abrir_en_el_ordenador_no_se_salta_con_rutas_ni_enlaces(srv, tmp_path):
    app_falsa = tmp_path / "Evil.app"
    (app_falsa / "Contents").mkdir(parents=True)
    exe = tmp_path / "programa.exe"
    exe.write_text("x")
    for ruta in (app_falsa / "Contents" / "..", str(app_falsa) + "/"):
        assert call(srv, "abrir_en_el_ordenador", {"ruta": str(ruta)})["isError"], ruta
    if os.name != "nt":
        (tmp_path / "factura.pdf").symlink_to(exe)
        (tmp_path / "carpeta").symlink_to(app_falsa)
        for nombre in ("factura.pdf", "carpeta"):
            assert call(srv, "abrir_en_el_ordenador", {"ruta": str(tmp_path / nombre)})["isError"], nombre
    assert not call(srv, "abrir_en_el_ordenador", {"ruta": str(app_falsa / "Contents")}).get("isError")


def test_env_local_tolera_lineas_raras(tmp_path, monkeypatch):
    from local import comun as c
    from local import gestor

    monkeypatch.setattr(c, "APP_DIR", tmp_path)
    (tmp_path / ".env").write_text("PUBLIC_BASE_URL\n# comentario\nSECRET_KEY=x\n")
    assert gestor.escribir_env(8710).startswith("completado")


# ---------------------------------------------------------------------------------------------------------------
# Avisos que abren la app al pulsarlos
# ---------------------------------------------------------------------------------------------------------------
def test_notificacion_de_windows_abre_la_app_al_pulsarla():
    import xml.etree.ElementTree as ET

    from local import comun as c

    url = "http://127.0.0.1:8710/?a=1&b=2"
    xml = c.toast_windows_xml('Gestión "Autónomos"', "El 303 vence <mañana> & l'IVA", url)
    assert '"' not in xml          # Windows PowerShell 5.1 estropea las comillas dobles de los argumentos
    assert "\n" not in c.toast_windows_xml("t", "línea 1\nlínea 2", url)
    assert ET.fromstring(c.toast_windows_xml("t", "línea 1\nlínea 2"))[0][0][1].text == "línea 1\nlínea 2"
    toast = ET.fromstring(xml)
    assert toast.get("activationType") == "protocol" and toast.get("launch") == url
    assert [t.text for t in toast.iter("text")] == ['Gestión "Autónomos"', "El 303 vence <mañana> & l'IVA"]
    assert "activationType" not in c.toast_windows_xml("t", "x")


def test_avisos_de_linux_y_mac_esperan_al_clic(monkeypatch):
    from local import comun as c

    llamadas = []

    def run(cmd, **kw):
        llamadas.append(cmd)
        if cmd[:2] == ["notify-send", "--help"]:
            return subprocess.CompletedProcess(cmd, 0, "  -A, --action=[NAME=]Text  …\n  -w, --wait\n", "")
        if cmd[0] == "notify-send":
            return subprocess.CompletedProcess(cmd, 0, "default\n", "")
        return subprocess.CompletedProcess(cmd, 0, "button returned:Abrir la app, gave up:false\n", "")

    monkeypatch.setattr(c.subprocess, "run", run)
    assert c.aviso_linux_con_accion("Gestión Autónomos", "El 303 vence en 2 días")
    assert "--wait" in llamadas[-1] and "--action=default=Abrir la app" in llamadas[-1]
    assert c.aviso_mac_con_boton('Aviso "1"', "El 303")
    assert 'buttons {"Más tarde", "Abrir la app"}' in llamadas[-1][2] and '\\"1\\"' in llamadas[-1][2]
    monkeypatch.setattr(c.subprocess, "run", lambda cmd, **kw: subprocess.CompletedProcess(
        cmd, 0, "button returned:Abrir la app, gave up:true\n", ""))
    assert not c.aviso_mac_con_boton("t", "x")                      # se cerró sola: no se abre nada
    monkeypatch.setattr(c.subprocess, "run", lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, "Usage…", ""))
    assert not c.aviso_linux_con_accion("t", "x")                    # notify-send antiguo: aviso normal


def test_al_pulsar_el_aviso_se_abre_la_web_local(tmp_path, monkeypatch):
    import importlib.util

    from local import comun as c

    monkeypatch.setenv("GA_HOME", str(tmp_path / "ga"))
    spec = importlib.util.spec_from_file_location("aviso_clic", LOCAL / "aviso_clic.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    abiertas, arrancada = [], []
    monkeypatch.setattr(c, "ES_MAC", False)
    monkeypatch.setattr(c, "asegurar_servidor", lambda espera=40: arrancada.append(True) or True)
    monkeypatch.setattr(c, "abrir_url", lambda url: abiertas.append(url) or True)
    monkeypatch.setattr(c, "aviso_linux_con_accion", lambda t, x: True)
    url = c.url_base() + "/"
    assert mod.main(["Gestión Autónomos", "El 303 vence", url]) == 0
    assert abiertas == [url] and arrancada == [True]
    monkeypatch.setattr(c, "aviso_linux_con_accion", lambda t, x: False)   # lo cierra sin pulsar
    assert mod.main(["t", "x", url]) == 0 and abiertas == [url]

    # notificar con enlace no bloquea: lanza ese proceso aparte
    lanzados = []
    monkeypatch.setattr(c, "ES_WINDOWS", False)
    monkeypatch.setattr(c.shutil, "which", lambda n: "/usr/bin/" + n)
    monkeypatch.setattr(c, "lanzar_en_segundo_plano", lambda args, log_name="salida.log": lanzados.append(args))
    assert c.notificar("t", "x", url=url)
    assert lanzados[0][1].endswith("aviso_clic.py") and lanzados[0][2:] == ["t", "x", url]


def test_los_avisos_del_dia_llevan_el_enlace_a_la_app(tmp_path, monkeypatch):
    import contextlib

    import app as paquete_app
    from local import avisos
    from local import comun as c

    monkeypatch.setenv("GA_HOME", str(tmp_path / "ga"))

    class AppFalsa:
        def app_context(self):
            return contextlib.nullcontext()

    monkeypatch.setattr(paquete_app, "create_app", lambda: AppFalsa())
    monkeypatch.setattr(avisos, "usuario_local", lambda app: object())
    monkeypatch.setattr(avisos, "calcular_todos", lambda user, dias: [{"id": "303-2026-4T", "texto": "El 303 vence"}])
    enviados = []
    monkeypatch.setattr(c, "notificar", lambda t, x, url=None: enviados.append((t, x, url)) or True)
    res = avisos.ejecutar(notificar=True)
    assert res["notificados"] == 1 and enviados[0][2] == c.url_base() + "/" and "Pulsa para abrir" in enviados[0][1]
    assert avisos.ejecutar(notificar=True)["notificados"] == 0          # una vez al día
