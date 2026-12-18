"""Escenarios no funcionales: diseño adaptable (móvil), seguridad, instalación en PythonAnywhere, base de datos,
puente MCP para Claude Desktop y pruebas automáticas de regresión."""
from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
import time

from .env import PASSWORDS, ROOT, YEAR
from .framework import CheckFailed, expect_flash, fill, see

ANA, BRUNO = "ana@uat.es", "bruno@uat.es"


def need(cond, msg):
    if not cond:
        raise CheckFailed(msg)


_OFFENDERS_JS = r"""
() => {
  const vw = document.documentElement.clientWidth, out = [];
  const inScroller = el => { for (let p = el.parentElement; p && p !== document.body; p = p.parentElement) {
      if (/(auto|scroll|hidden)/.test(getComputedStyle(p).overflowX)) return true; } return false; };
  for (const el of document.querySelectorAll('body *')) {
    const r = el.getBoundingClientRect(), cs = getComputedStyle(el);
    if (!r.width || cs.visibility === 'hidden' || cs.position === 'fixed') continue;
    if ((r.right > vw + 1 || r.left < -1) && !inScroller(el)) out.push(el.tagName.toLowerCase() + '.' + String(el.className).split(' ')[0]);
  }
  return [document.documentElement.scrollWidth, vw, [...new Set(out)].slice(0, 4)];
}
"""


def _no_overflow(page) -> str:
    sw, vw, bad = page.evaluate(_OFFENDERS_JS)
    need(sw <= vw + 1 and not bad, f"La página se sale de la pantalla ({sw} px en {vw} px): {', '.join(bad)}")
    return f"Sin desbordamiento horizontal ({sw} ≤ {vw} px)"


def _sweep(page, width: int) -> str:
    """Abre todas las pantallas del menú y sus pestañas con el ancho dado y comprueba que nada se sale."""
    page.set_viewport_size({"width": width, "height": 800})
    base = page.url.split("/", 3)[:3]
    page.goto("/".join(base) + "/inicio")
    paths = page.eval_on_selector_all("#sidebar a[href^='/']", "els => els.map(e => e.getAttribute('href'))")
    paths = [p for p in dict.fromkeys(paths) if "logout" not in p and not p.endswith((".pdf", ".ics"))]
    extra = []
    for p in paths:
        page.goto("/".join(base) + p)
        page.wait_for_load_state("networkidle")
        _no_overflow(page)
        extra += [h for h in page.eval_on_selector_all(".nav-tabs a[href^='/'], .nav-pills a[href^='/']",
                                                       "els => els.map(e => e.getAttribute('href'))") if h not in paths]
    for p in list(dict.fromkeys(extra))[:40]:
        page.goto("/".join(base) + p)
        page.wait_for_load_state("networkidle")
        _no_overflow(page)
    return f"{len(paths)} pantallas del menú y {min(len(set(extra)), 40)} pestañas a {width} px: nada se sale"


def _run(cmd, cwd=ROOT, timeout=600, env=None):
    t0 = time.time()
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout, env=env)
    return p.returncode, (p.stdout + p.stderr).strip(), round(time.time() - t0, 1)


def run(u, env, P):
    A, B, X, M = P["A"], P["B"], P["X"], P["M"]

    # ------------------------------------------------------------------ UAT-48
    with u.scenario("UAT-48", "Uso desde el móvil (diseño adaptable, 390 px)", "Usabilidad",
                    "Comprobar que las pantallas principales se leen y se usan en un móvil: menú lateral plegable, "
                    "tablas que caben, formularios y botones a mano.", "Ana García (móvil)", ["Datos de la autónoma."],
                    ["Pantalla de 390 × 844 px (iPhone 12/13/14)"],
                    [("Inicio", "Entrar desde el móvil"), ("Entrar desde el móvil", "Abrir el menú"),
                     ("Abrir el menú", "Pantallas principales"), ("Pantallas principales", "¿Cabe sin desplazarse a "
                                                                                          "los lados?"),
                     ("¿Cabe sin desplazarse a los lados?", "Fin", "Sí"),
                     ("¿Cabe sin desplazarse a los lados?", "Defecto de diseño", "No"), ("Defecto de diseño", "Fin")],
                    kind="No funcional"):
        u.step("Entrar desde el móvil con 2FA", "Inicio adaptado al móvil.",
               lambda: (env.login(M, ANA), _no_overflow(M))[1], M)
        u.step("Abrir el menú lateral", "El menú se despliega por encima del contenido.",
               lambda: (M.locator("button[aria-controls='sidebar']").click(), M.wait_for_timeout(500),
                        need(M.locator("#sidebar.show").count() == 1, "El menú no se abre"), "Menú abierto")[3], M)
        u.step("Ir a Facturas desde el menú", "Lista de facturas adaptada.",
               lambda: (M.locator("#sidebar a[href='/facturas/']").first.click(), M.wait_for_load_state("networkidle"),
                        _no_overflow(M))[2], M)
        for path, label in [("/facturas/nueva/emitida", "Nueva factura"), (f"/modelos/303?ejercicio={YEAR}&periodo=4T",
                                                                            "Modelo 303"),
                            ("/gastos/nuevo", "Nuevo gasto"), ("/calendario", "Calendario"),
                            ("/seguridad-social/tramites", "Trámites"), ("/mi-perfil/", "Mi perfil"),
                            (f"/inmuebles/{env.ids.get('prop', 1)}", "Inmueble"), ("/ajustes/?tab=mcp", "Ajustes MCP")]:
            u.step(f"Abrir «{label}» en el móvil", "Se ve completo, sin desplazamiento lateral.",
                   (lambda p=path: (env.go(M, p), _no_overflow(M))[1]), M)
        u.step("Recorrer todas las pantallas del menú y sus pestañas en un móvil pequeño (360 px)",
               "Ninguna pantalla se sale por los lados.", lambda: _sweep(M, 360), M)
        u.step("Recorrer todas las pantallas en una tableta (768 px)", "Ninguna pantalla se sale por los lados.",
               lambda: _sweep(M, 768), M)

        def public_mobile():
            ctx = M.context.browser.new_context(viewport={"width": 360, "height": 780})
            pg = ctx.new_page()
            try:
                pg.goto(env.base + "/")
                pg.wait_for_load_state("networkidle")
                _no_overflow(pg)
                pg.click(".public-menu-btn")
                pg.wait_for_timeout(450)
                need(pg.locator("#publicMobileNav.open a:has-text('Iniciar sesión')").is_visible(), "El menú móvil no se abre")
                pg.click("#publicMobileNav a:has-text('Iniciar sesión')")
                pg.wait_for_load_state("networkidle")
                need("/login" in pg.url, pg.url)
                return "Portada sin desbordes; el menú móvil se abre y «Iniciar sesión» lleva al acceso. " + _no_overflow(pg)
            finally:
                ctx.close()
        u.step("Abrir la portada en el móvil y entrar por el menú", "Portada adaptada y menú móvil operativo.",
               public_mobile, M)
        M.set_viewport_size({"width": 390, "height": 844})

    # ------------------------------------------------------------------ UAT-49
    with u.scenario("UAT-49", "Seguridad: accesos, aislamiento de datos y protecciones", "Seguridad",
                    "Comprobar que sin sesión no se ve nada, que un usuario no ve los datos de otro, que las acciones "
                    "requieren token CSRF, las cabeceras de seguridad, las cookies, el cifrado de secretos y el "
                    "bloqueo por intentos fallidos.", "Equipo de pruebas", ["Ana y Bruno con datos propios."],
                    ["Factura, inmueble y documento de Ana", "Usuario temporal «Dani Prueba» para el bloqueo (8 fallos → 15 min)"],
                    [("Inicio", "Petición"), ("Petición", "¿Sesión?"), ("¿Sesión?", "Pantalla de acceso", "No"),
                     ("¿Sesión?", "¿Es suyo el dato?", "Sí"), ("¿Es suyo el dato?", "404", "No"),
                     ("¿Es suyo el dato?", "¿Token CSRF?", "Sí"), ("¿Token CSRF?", "400", "No"),
                     ("¿Token CSRF?", "Acción permitida", "Sí"), ("Pantalla de acceso", "Fin"), ("404", "Fin"),
                     ("400", "Fin"), ("Acción permitida", "Fin")], kind="Seguridad"):
        env.go(B, "/inicio")
        if "/login" in B.url:
            env.login(B, BRUNO)
        u.step("Abrir páginas privadas sin sesión", "Todas redirigen a la pantalla de acceso.",
               lambda: _private(env, X), X)
        u.step("Un usuario sin rol de administrador abre la administración", "403 Prohibido.",
               lambda: (env.go(B, "/admin/usuarios"), see(B, "403"))[1], B)

        def idor():
            from app.models import Document, Invoice, Property

            ana = env.user_id(ANA)
            inv = env.q(lambda db: Invoice.query.filter_by(user_id=ana).first().id)
            prop = env.q(lambda db: Property.query.filter_by(user_id=ana).first().id)
            doc = env.q(lambda db: (Document.query.filter_by(user_id=ana).first() or Document(id=1)).id)
            out = []
            for path in (f"/facturas/{inv}", f"/facturas/{inv}/pdf", f"/inmuebles/{prop}", f"/documentos/{doc}/ver",
                         f"/contactos/{env.ids['c_acme']}/editar"):
                r = B.request.get(env.base + path, max_redirects=0)
                u.hit(env.base + path, "GET")
                need(r.status == 404, f"{path} devuelve {r.status} a otro usuario")
                out.append(f"{path} → 404")
            env.go(B, f"/facturas/{inv}")
            return "; ".join(out)
        u.step("Bruno intenta abrir una factura, un inmueble, un documento y un contacto de Ana",
               "404 en todos: no existen para él.", idor, B)

        def csrf():
            r = B.request.post(env.base + "/contactos/nuevo", form={"name": "Sin CSRF", "kind": "cliente"},
                               max_redirects=0)
            need(r.status == 400, f"Sin CSRF devuelve {r.status}")
            return "POST sin token CSRF → 400 (rechazado)"
        u.step("Enviar un formulario sin token CSRF", "400: petición rechazada.", csrf, B)

        def headers():
            r = X.request.get(env.base + "/login")
            h = r.headers
            want = ["content-security-policy", "x-frame-options", "referrer-policy", "x-content-type-options"]
            missing = [k for k in want if k not in h]
            u.evidence("Cabeceras de seguridad de /login", "GET /login", {k: h.get(k) for k in want})
            need(not missing, f"Faltan cabeceras: {missing}")
            return "CSP, X-Frame-Options, Referrer-Policy y X-Content-Type-Options presentes"
        u.step("Revisar las cabeceras de seguridad", "Presentes.", headers, u.evidence_page)

        def cookies():
            ck = [c for c in A.context.cookies() if c["name"] == "session"]
            need(ck and ck[0]["httpOnly"] and ck[0]["sameSite"] in ("Lax", "Strict"), f"Cookie insegura: {ck}")
            u.evidence("Cookie de sesión", None, {k: ck[0][k] for k in ("name", "httpOnly", "secure", "sameSite")})
            return f"Cookie de sesión HttpOnly, SameSite={ck[0]['sameSite']}, Secure={ck[0]['secure']}"
        u.step("Revisar la cookie de sesión", "HttpOnly y SameSite.", cookies, u.evidence_page)

        def secrets():
            con = sqlite3.connect(env.db_path)
            pw, totp = con.execute("select password_hash, totp_secret_enc from users where email=?", (ANA,)).fetchone()
            tok = con.execute("select token_hash from api_tokens limit 1").fetchone()
            con.close()
            need(not pw.startswith(PASSWORDS[ANA][:4]) and len(pw) > 50, "Contraseña sin hash")
            need(totp and len(totp) > 40, "Secreto 2FA sin cifrar")
            u.evidence("Secretos en la base de datos", "SELECT password_hash, totp_secret_enc FROM users …",
                       {"password_hash": pw[:32] + "…", "totp_secret_enc": totp[:24] + "… (cifrado)",
                        "token_mcp": (tok[0][:16] + "… (solo el hash)") if tok else None})
            return "Contraseña con hash, secreto 2FA cifrado y tokens MCP guardados solo como hash"
        u.step("Comprobar cómo se guardan contraseñas, 2FA y tokens", "Nunca en claro.", secrets, u.evidence_page)

        def lock():
            env.go(A, "/admin/usuarios")
            fill(A, {"name": "Dani Prueba", "email": "dani@uat.es", "role": "user"}, "form[action$='/usuarios/nuevo']")
            A.locator("form[action$='/usuarios/nuevo'] button").click()
            A.wait_for_load_state("networkidle")
            time.sleep(61)  # la pantalla de acceso admite 10 intentos por minuto y dirección: se empieza limpio
            for _ in range(9):
                env.go(X, "/login")
                fill(X, {"email": "dani@uat.es", "password": "mala-mala-123"})
                X.click("form button.btn-primary")
                X.wait_for_load_state()
            # El aviso es el mismo para cualquier fallo (no revela qué cuentas existen ni cuáles están bloqueadas):
            # el bloqueo se comprueba en la base de datos y en que la contraseña correcta ya no entra.
            r = expect_flash(X, "la cuenta se bloquea")
            from app.models import User as _User

            need(env.q(lambda db: _User.query.filter_by(email="dani@uat.es").first().is_locked()),
                 "La cuenta no ha quedado bloqueada")
            env.go(A, "/admin/usuarios")
            A.locator("tbody tr:has-text('dani@uat.es') form[action$='/eliminar'] button").click()
            A.wait_for_load_state("networkidle")
            return r + " · (usuario de prueba eliminado después)"
        u.step("Ocho contraseñas erróneas seguidas y un noveno intento", "La cuenta se bloquea 15 minutos.", lock, X)

    # ------------------------------------------------------------------ UAT-50
    with u.scenario("UAT-50", "Instalación, base de datos y conexión con Claude Desktop", "Operación",
                    "Comprobar el instalador de PythonAnywhere, el bloque para pegar, la base de datos SQLite en modo "
                    "WAL, el puente MCP para Claude Desktop y la batería completa de pruebas automáticas.",
                    "Equipo de pruebas", ["Código del repositorio."], ["deploy/instalar_pythonanywhere.sh",
                                                                       "mcp_stdio_bridge.py", "tests/"],
                    [("Inicio", "Instalador"), ("Instalador", "Bloque para pegar"), ("Bloque para pegar", "Base de datos WAL"),
                     ("Base de datos WAL", "Puente MCP stdio"), ("Puente MCP stdio", "Pruebas automáticas"),
                     ("Pruebas automáticas", "Fin")], kind="No funcional"):
        def installer():
            code, out, t = _run(["bash", "-n", "deploy/instalar_pythonanywhere.sh"])
            lines = open(ROOT / "deploy/instalar_pythonanywhere.sh", encoding="utf-8").read().splitlines()
            u.evidence("Instalador de PythonAnywhere: comprobación de sintaxis",
                       "bash -n deploy/instalar_pythonanywhere.sh",
                       {"codigo_salida": code, "salida": out or "(sin errores)", "lineas": len(lines),
                        "inicio_del_script": "\n".join(lines[:22])})
            need(code == 0, out)
            return f"Sintaxis correcta ({len(lines)} líneas)"
        u.step("Comprobar el instalador", "Sin errores de sintaxis.", installer, u.evidence_page)

        def deploy_tests():
            code, out, t = _run([sys.executable, "-m", "pytest", "-q", "tests/test_deploy.py"])
            u.evidence("Pruebas del despliegue (bloque para pegar, instalador, wsgi)", "pytest tests/test_deploy.py",
                       out[-2400:])
            need(code == 0, out[-400:])
            return out.splitlines()[-1]
        u.step("Probar el bloque para pegar y el arranque wsgi", "Todas las pruebas pasan.", deploy_tests,
               u.evidence_page)

        def wal():
            con = sqlite3.connect(env.db_path)
            mode = con.execute("pragma journal_mode").fetchone()[0]
            integ = con.execute("pragma integrity_check").fetchone()[0]
            tables = con.execute("select count(*) from sqlite_master where type='table'").fetchone()[0]
            con.close()
            u.evidence("Base de datos SQLite", "PRAGMA journal_mode; PRAGMA integrity_check",
                       {"journal_mode": mode, "integrity_check": integ, "tablas": tables})
            need(mode == "wal" and integ == "ok", f"{mode} / {integ}")
            return f"journal_mode={mode}, integridad={integ}, {tables} tablas"
        u.step("Comprobar la base de datos tras toda la UAT", "Modo WAL e integridad correcta.", wal, u.evidence_page)

        def bridge():
            tok = _new_token(env, A)
            msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
                    {"jsonrpc": "2.0", "method": "notifications/initialized"},
                    {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                    {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                     "params": {"name": "proximos_modelos", "arguments": {"dias": 45}}}]
            e = dict(os.environ, GA_MCP_URL=env.base + "/mcp", GA_MCP_TOKEN=tok)
            p = subprocess.run([sys.executable, "mcp_stdio_bridge.py"], cwd=ROOT, input="\n".join(json.dumps(m) for m in msgs)
                               + "\n", capture_output=True, text=True, timeout=60, env=e)
            u.mark_tool("proximos_modelos")
            outs = [json.loads(x) for x in p.stdout.splitlines() if x.strip()]
            u.evidence("Puente MCP stdio (Claude Desktop)", "python3 mcp_stdio_bridge.py  (GA_MCP_URL, GA_MCP_TOKEN)",
                       {"respuestas": len(outs), "initialize": outs[0]["result"]["serverInfo"] if outs else None,
                        "tools_list": len(outs[1]["result"]["tools"]) if len(outs) > 1 else None,
                        "proximos_modelos": (outs[2]["result"]["structuredContent"] if len(outs) > 2 else None)})
            from app.mcp.tools import TOOLS

            need(len(outs) == 3 and len(outs[1]["result"]["tools"]) == len(TOOLS), p.stderr[-300:] or p.stdout[-300:])
            return (f"El puente responde a initialize, tools/list ({len(TOOLS)}) y tools/call (la notificación no "
                    "tiene respuesta)")
        u.step("Conectar por el puente stdio como Claude Desktop", "Responde igual que el servidor HTTP.", bridge,
               u.evidence_page)

        def full_suite():
            e = dict(os.environ)
            for k in ("DATABASE_URL", "UPLOAD_FOLDER"):
                e.pop(k, None)
            code, out, t = _run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"], timeout=900, env=e)
            last = out.splitlines()[-1] if out else ""
            u.evidence("Batería completa de pruebas automáticas", "pytest -q", out[-2400:],
                       f"Duración: {t} s")
            need(code == 0, out[-600:])
            return f"{last} ({t} s)"
        u.step("Ejecutar todas las pruebas automáticas de regresión", "Todas pasan.", full_suite, u.evidence_page)


def _private(env, page) -> str:
    out = []
    for path in ("/inicio", "/facturas/", "/modelos", "/contabilidad/", "/ajustes/", "/admin/usuarios", "/gastos/",
                 "/inmuebles/", "/documentos/", "/seguridad-social/"):
        env.go(page, path)
        need("/login" in page.url, f"{path} se abre sin sesión")
        out.append(path)
    return f"{len(out)} páginas privadas → pantalla de acceso"


def _new_token(env, page) -> str:
    env.go(page, "/ajustes/?tab=mcp")
    f = page.locator("form[action$='/mcp/tokens']")
    f.locator("[name='name']").fill("Claude Desktop (puente)")
    f.locator("[name='can_write']").set_checked(True)  # por defecto los tokens son de solo lectura
    f.locator("button").click()
    page.wait_for_load_state("networkidle")
    return page.locator("#newTok").input_value()
