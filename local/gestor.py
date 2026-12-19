#!/usr/bin/env python3
"""Gestor de la instalación local de Gestión Autónomos.

    python local/gestor.py instalar        configura .env, base de datos, arranque automático y Claude Desktop
    python local/gestor.py arrancar        lo que se ejecuta al encender el ordenador: busca actualizaciones,
                                           arranca la web en http://127.0.0.1:8710 y lanza los avisos cada día
    python local/gestor.py parar           detiene la web local
    python local/gestor.py actualizar      descarga la última versión de GitHub si la hay (--comprobar: solo mira)
    python local/gestor.py avisos          muestra los avisos de plazos (--notificar: notificación del sistema)
    python local/gestor.py estado          versión, actualizaciones, web, arranque automático (JSON)
    python local/gestor.py abrir [ruta]    abre la app en el navegador (arranca la web si hace falta)
    python local/gestor.py claude-desktop  añade el MCP local a Claude Desktop (--quitar para quitarlo)
    python local/gestor.py autoarranque    instala el arranque al iniciar sesión (--quitar para quitarlo)
    python local/gestor.py desinstalar     quita el arranque automático y la entrada de Claude Desktop (no borra datos)

Solo usa la biblioteca estándar: tiene que poder reparar una instalación aunque una actualización la haya dejado
a medias. Lo que necesita la app (base de datos, avisos) lo lanza como proceso aparte con el Python del entorno.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import secrets
import signal
import subprocess
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from local import comun as c  # noqa: E402

SERVICIO = "gestion-autonomos"
LAUNCHD_ID = "es.gestionautonomos.local"
FLAG_REINICIO = "reiniciar.flag"


# =================================================================================================================
# Utilidades
# =================================================================================================================
def _flask(*args: str, timeout: int = 600) -> subprocess.CompletedProcess:
    kw = {"creationflags": 0x08000000} if c.ES_WINDOWS else {}
    return subprocess.run([c.python_app(), "-m", "flask", "--app", "wsgi", *args], cwd=str(c.APP_DIR),
                          capture_output=True, text=True, timeout=timeout, **kw)  # noqa: S603


def _pip_install() -> subprocess.CompletedProcess:
    kw = {"creationflags": 0x08000000} if c.ES_WINDOWS else {}
    return subprocess.run([c.python_app(), "-m", "pip", "install", "--disable-pip-version-check", "-q", "-r",
                           str(c.APP_DIR / "requirements.txt")], cwd=str(c.APP_DIR), capture_output=True, text=True,
                          timeout=1800, **kw)  # noqa: S603


def _hash(path: Path) -> str:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return ""


def _salida(data: dict, como_json: bool) -> None:
    if como_json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        for k, v in data.items():
            print(f"{k}: {v}")


# =================================================================================================================
# .env de la instalación local
# =================================================================================================================
def valores_env_local(puerto: int) -> dict[str, str]:
    """Lo que distingue una instalación local de una en la nube: sin HTTPS (solo 127.0.0.1), sin proxy delante y
    titular = el propio usuario (no hay un tercero que trate sus datos)."""
    return {
        "LOCAL_MODE": "true",
        "FLASK_ENV": "production",
        "SESSION_COOKIE_SECURE": "false",     # http://127.0.0.1: el navegador no enviaría una cookie «Secure»
        "CLIENT_IP_HEADER": "",               # no hay proxy inverso: la IP es la de la conexión
        "PUBLIC_BASE_URL": f"http://127.0.0.1:{puerto}",
        "ALLOW_WEB_SETUP": "true",            # la cuenta se crea desde la web local (solo escucha en 127.0.0.1)
        "HOSTING_PROVIDER": "Tu propio ordenador (instalación local)",
        "HOSTING_LOCATION": "Tu ordenador: los datos no salen de él",
    }


def escribir_env(puerto: int) -> str:
    """Crea .env (clave secreta aleatoria) o completa uno existente sin tocar lo que ya tenga."""
    path = c.APP_DIR / ".env"
    lineas = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    existentes = {ln.split("=", 1)[0].strip() for ln in lineas if "=" in ln and not ln.lstrip().startswith("#")}
    nuevas = []
    if "SECRET_KEY" not in existentes:
        nuevas.append(f"SECRET_KEY={secrets.token_urlsafe(64)}")
    for k, v in valores_env_local(puerto).items():
        if k not in existentes:
            nuevas.append(f"{k}={v}")
    if not nuevas:
        return "sin cambios"
    cabecera = [] if lineas else ["# Gestión Autónomos · instalación local (creado por local/gestor.py).",
                                  "# La SECRET_KEY cifra el 2FA: si la pierdes o la cambias, hay que volver a "
                                  "configurarlo.", ""]
    path.write_text("\n".join(lineas + cabecera + nuevas) + "\n", encoding="utf-8")
    if not c.ES_WINDOWS:
        os.chmod(path, 0o600)
    return "creado" if not lineas else f"completado ({len(nuevas)} valores)"


# =================================================================================================================
# Arranque automático al iniciar sesión
# =================================================================================================================
def _orden_arranque() -> list[str]:
    return [str(c.venv_python(ventana=False)), str(c.APP_DIR / "local" / "gestor.py"), "arrancar"]


def unidad_systemd() -> str:
    py, gestor = str(c.venv_python()), str(c.APP_DIR / "local" / "gestor.py")
    return (
        "[Unit]\n"
        "Description=Gestión Autónomos (web local, actualizaciones y avisos)\n"
        "After=network-online.target\n\n"
        "[Service]\n"
        f'ExecStart="{py}" "{gestor}" arrancar --gestionado\n'
        f"WorkingDirectory={c.APP_DIR}\n"
        "Restart=on-failure\n"
        "RestartSec=15\n"
        "Environment=PYTHONUNBUFFERED=1\n"
        + (f"Environment=GA_HOME={c.ga_home()}\n" if c.ga_home_personalizado() else "")
        + "\n[Install]\nWantedBy=default.target\n")


def escritorio_xdg() -> str:
    """Alternativa a systemd (WSL, escritorios sin sesión de systemd): se lanza al entrar en el escritorio."""
    py, gestor = str(c.venv_python()), str(c.APP_DIR / "local" / "gestor.py")
    return ("[Desktop Entry]\nType=Application\nName=Gestión Autónomos\n"
            "Comment=Web local, actualizaciones y avisos de plazos\n"
            f'Exec="{py}" "{gestor}" arrancar\nX-GNOME-Autostart-enabled=true\nNoDisplay=true\nTerminal=false\n')


def plist_launchd() -> str:
    from xml.sax.saxutils import escape

    args = "".join(f"\n      <string>{escape(a)}</string>" for a in
                   [str(c.venv_python()), str(c.APP_DIR / "local" / "gestor.py"), "arrancar", "--gestionado"])
    logs = c.ga_home() / "logs"
    env = (f"\n    <key>EnvironmentVariables</key>\n    <dict><key>GA_HOME</key><string>{escape(str(c.ga_home()))}"
           f"</string></dict>" if c.ga_home_personalizado() else "")
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
  <dict>
    <key>Label</key>
    <string>{LAUNCHD_ID}</string>
    <key>ProgramArguments</key>
    <array>{args}
    </array>
    <key>WorkingDirectory</key>
    <string>{escape(str(c.APP_DIR))}</string>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <dict><key>SuccessfulExit</key><false/></dict>
    <key>ThrottleInterval</key>
    <integer>30</integer>
    <key>ProcessType</key>
    <string>Background</string>
    <key>StandardOutPath</key>
    <string>{escape(str(logs / "launchd.log"))}</string>
    <key>StandardErrorPath</key>
    <string>{escape(str(logs / "launchd.log"))}</string>{env}
  </dict>
</plist>
"""


def vbs_windows() -> str:
    """Script de la carpeta Inicio de Windows: arranca el gestor sin ventana (pythonw) al iniciar sesión."""
    q = lambda s: '""' + s.replace('"', '""') + '""'  # noqa: E731
    cmd = " ".join(q(a) for a in _orden_arranque()[:2]) + " arrancar"
    env = (f'CreateObject("WScript.Shell").Environment("PROCESS")("GA_HOME") = "{c.ga_home()}"\n'
           if c.ga_home_personalizado() else "")
    return (f"' Gestión Autónomos: web local, actualizaciones y avisos al iniciar sesión (local/gestor.py)\r\n"
            f"{env}CreateObject(\"WScript.Shell\").Run \"{cmd}\", 0, False\r\n")


def _ruta_inicio_windows() -> Path:
    return (Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / "Microsoft" / "Windows"
            / "Start Menu" / "Programs" / "Startup" / "Gestion Autonomos.vbs")


def _systemd_usuario_disponible() -> bool:
    try:
        r = subprocess.run(["systemctl", "--user", "is-system-running"], capture_output=True, text=True, timeout=10)
        return r.stdout.strip() in {"running", "degraded", "starting"}
    except (OSError, subprocess.SubprocessError):
        return False


def instalar_autoarranque() -> str:
    if c.ES_WINDOWS:
        path = _ruta_inicio_windows()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(vbs_windows(), encoding="utf-16", newline="")   # WSH lee UTF-16 con BOM: rutas con acentos
        return f"Carpeta Inicio de Windows: {path}"
    if c.ES_MAC:
        path = Path.home() / "Library" / "LaunchAgents" / f"{LAUNCHD_ID}.plist"
        path.parent.mkdir(parents=True, exist_ok=True)
        (c.ga_home() / "logs").mkdir(parents=True, exist_ok=True)
        uid = str(os.getuid())
        subprocess.run(["launchctl", "bootout", f"gui/{uid}", str(path)], capture_output=True)
        path.write_text(plist_launchd(), encoding="utf-8")
        r = subprocess.run(["launchctl", "bootstrap", f"gui/{uid}", str(path)], capture_output=True, text=True)
        if r.returncode != 0:
            subprocess.run(["launchctl", "load", "-w", str(path)], capture_output=True)
        return f"LaunchAgent de macOS: {path}"
    if _systemd_usuario_disponible():
        path = Path.home() / ".config" / "systemd" / "user" / f"{SERVICIO}.service"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(unidad_systemd(), encoding="utf-8")
        subprocess.run(["systemctl", "--user", "daemon-reload"], capture_output=True)
        subprocess.run(["systemctl", "--user", "enable", "--now", f"{SERVICIO}.service"], capture_output=True)
        return f"Servicio de usuario de systemd: {path}"
    path = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "autostart" / f"{SERVICIO}.desktop"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(escritorio_xdg(), encoding="utf-8")
    return f"Inicio automático del escritorio: {path}"


def quitar_autoarranque() -> list[str]:
    hechos = []
    if c.ES_WINDOWS:
        path = _ruta_inicio_windows()
        if path.exists():
            path.unlink()
            hechos.append(str(path))
        return hechos
    if c.ES_MAC:
        path = Path.home() / "Library" / "LaunchAgents" / f"{LAUNCHD_ID}.plist"
        if path.exists():
            subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}", str(path)], capture_output=True)
            path.unlink()
            hechos.append(str(path))
        return hechos
    unit = Path.home() / ".config" / "systemd" / "user" / f"{SERVICIO}.service"
    if unit.exists():
        subprocess.run(["systemctl", "--user", "disable", "--now", f"{SERVICIO}.service"], capture_output=True)
        unit.unlink()
        subprocess.run(["systemctl", "--user", "daemon-reload"], capture_output=True)
        hechos.append(str(unit))
    desktop = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "autostart" / f"{SERVICIO}.desktop"
    if desktop.exists():
        desktop.unlink()
        hechos.append(str(desktop))
    return hechos


def autoarranque_instalado() -> str:
    if c.ES_WINDOWS:
        return str(_ruta_inicio_windows()) if _ruta_inicio_windows().exists() else ""
    if c.ES_MAC:
        p = Path.home() / "Library" / "LaunchAgents" / f"{LAUNCHD_ID}.plist"
        return str(p) if p.exists() else ""
    for p in (Path.home() / ".config" / "systemd" / "user" / f"{SERVICIO}.service",
              Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "autostart" / f"{SERVICIO}.desktop"):
        if p.exists():
            return str(p)
    return ""


# =================================================================================================================
# Actualizaciones desde GitHub
# =================================================================================================================
class _Cerrojo:
    """Evita dos actualizaciones a la vez (la del arranque y una pedida desde Claude)."""

    def __init__(self, nombre: str):
        self.path = c.ga_home() / nombre

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.exists() and time.time() - self.path.stat().st_mtime > 1800:
            self.path.unlink(missing_ok=True)                     # cerrojo abandonado (proceso muerto)
        try:
            fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            return None
        os.write(fd, str(os.getpid()).encode())
        os.close(fd)
        return self

    def __exit__(self, *exc):
        self.path.unlink(missing_ok=True)


def actualizar(solo_comprobar: bool = False) -> dict:
    """Compara la versión instalada con la de GitHub y, si hay una nueva, la instala de forma segura:
    copia de la base de datos → código nuevo → dependencias (si han cambiado) → migraciones. Si algo falla,
    vuelve al código anterior y la web sigue funcionando con él."""
    cfg = c.leer_config()
    rama = cfg.get("rama") or "main"
    res: dict = {"comprobado": c.ahora(), "rama": rama}
    if not (c.APP_DIR / ".git").exists():
        res.update(ok=False, error="Esta carpeta no es un repositorio git: no se puede actualizar sola.")
        return res
    with _Cerrojo("actualizando.lock") as lock:
        if lock is None:
            return {**res, "ok": False, "error": "Ya hay una actualización en curso."}
        try:
            r = c.git("fetch", "--quiet", "--depth", "1", "origin", rama, autenticado=True)
        except (OSError, subprocess.SubprocessError) as exc:
            r = subprocess.CompletedProcess([], 1, "", str(exc))
        if r.returncode != 0:
            msg = (r.stderr or "").strip().splitlines()[-1:] or ["sin conexión"]
            sin_token = not c.leer_token_github()
            res.update(ok=False, error="No se pudo consultar GitHub: " + msg[0]
                       + (" (falta el token de GitHub de solo lectura)" if sin_token else ""))
            c.guardar_estado({"ultima_comprobacion": res["comprobado"], "ultimo_error": res["error"]})
            return res
        local = c.git("rev-parse", "HEAD").stdout.strip()
        remota = c.git("rev-parse", "FETCH_HEAD").stdout.strip()
        res.update(version_instalada=local[:7], version_github=remota[:7])
        if local == remota:
            res.update(ok=True, actualizada=False, hay_actualizacion=False, mensaje="Ya tienes la última versión.")
            c.guardar_estado({"ultima_comprobacion": res["comprobado"], "version": local[:7],
                              "actualizacion_disponible": False, "ultimo_error": ""})
            return res
        res["hay_actualizacion"] = True
        if solo_comprobar:
            res.update(ok=True, actualizada=False, mensaje=f"Hay una versión nueva ({remota[:7]}).")
            c.guardar_estado({"ultima_comprobacion": res["comprobado"], "actualizacion_disponible": True})
            return res
        if c.git("status", "--porcelain", "--untracked-files=no").stdout.strip():
            res.update(ok=False, actualizada=False,
                       error="Hay cambios hechos a mano en el código; no actualizo para no perderlos.")
            c.guardar_estado({"ultima_comprobacion": res["comprobado"], "ultimo_error": res["error"],
                              "actualizacion_disponible": True})
            return res

        c.log(f"Actualizando {local[:7]} → {remota[:7]}")
        copia = _flask("db-backup", timeout=300)
        if copia.returncode != 0:
            c.log("Aviso: no se pudo hacer la copia previa: " + (copia.stderr or copia.stdout).strip()[-300:])
        req_antes = _hash(c.APP_DIR / "requirements.txt")
        c.git("reset", "--hard", "--quiet", "FETCH_HEAD")
        req_cambiado = _hash(c.APP_DIR / "requirements.txt") != req_antes
        paso = "dependencias"
        try:
            if req_cambiado:
                pip = _pip_install()
                if pip.returncode != 0:
                    raise RuntimeError(pip.stderr.strip()[-500:])
            paso = "base de datos"
            up = _flask("db", "upgrade")
            if up.returncode != 0:
                raise RuntimeError((up.stderr or up.stdout).strip()[-500:])
        except Exception as exc:  # noqa: BLE001
            c.git("reset", "--hard", "--quiet", local)       # vuelta a la versión que funcionaba
            if req_cambiado:
                _pip_install()                                # las dependencias de la versión anterior
            res.update(ok=False, actualizada=False, error=f"Falló la actualización ({paso}); sigues con la "
                       f"versión anterior. Detalle: {exc}")
            c.log(res["error"])
            c.guardar_estado({"ultima_comprobacion": res["comprobado"], "ultimo_error": res["error"]})
            return res
        res.update(ok=True, actualizada=True, mensaje=f"Actualizada de {local[:7]} a {remota[:7]}.")
        c.guardar_estado({"ultima_comprobacion": res["comprobado"], "ultima_actualizacion": res["comprobado"],
                          "version": remota[:7], "actualizacion_disponible": False, "ultimo_error": ""})
        (c.ga_home() / FLAG_REINICIO).write_text(c.ahora(), encoding="utf-8")   # el gestor reinicia la web
        c.log(res["mensaje"])
        return res


# =================================================================================================================
# Avisos de plazos (los calcula la app; aquí solo se lanzan y se notifican)
# =================================================================================================================
def avisos(notificar: bool = False) -> dict:
    kw = {"creationflags": 0x08000000} if c.ES_WINDOWS else {}
    args = [c.python_app(), str(c.APP_DIR / "local" / "avisos.py"), "--json"] + (["--notificar"] if notificar else [])
    r = subprocess.run(args, cwd=str(c.APP_DIR), capture_output=True, text=True, timeout=300, **kw)  # noqa: S603
    try:
        return json.loads(r.stdout)
    except ValueError:
        return {"ok": False, "error": (r.stderr or r.stdout).strip()[-500:]}


# =================================================================================================================
# Servidor web local y gestor que se queda en marcha
# =================================================================================================================
def _orden_servidor() -> list[str]:
    puerto = int(c.leer_config()["puerto"])
    return [c.python_app(), "-m", "waitress", "--listen", f"127.0.0.1:{puerto}", "--threads", "6",
            "--ident", "gestion-autonomos", "wsgi:app"]


def _pidfile() -> Path:
    return c.ga_home() / "gestor.pid"


def _otro_gestor() -> int:
    try:
        pid = int(_pidfile().read_text().strip())
    except (OSError, ValueError):
        return 0
    return pid if pid != os.getpid() and c.pid_vivo(pid) else 0


def arrancar(gestionado: bool = False) -> int:
    """Proceso que se lanza al iniciar sesión. Se queda en marcha y:
    1. busca actualizaciones en GitHub (si están activadas) antes de arrancar la web;
    2. arranca la web local (waitress en 127.0.0.1) y la vuelve a levantar si se cae;
    3. una vez al día, a la hora elegida (o al encender si ya ha pasado), lanza los avisos de plazos;
    4. cada 24 h vuelve a buscar actualizaciones; tras instalar una, se reinicia con el código nuevo."""
    if _otro_gestor():
        c.log("El gestor ya está en marcha.")
        return 0
    if c.servidor_activo():
        c.log("Ya hay una web local respondiendo en " + c.url_base() + ": no arranco otra.")
        return 0
    (c.ga_home() / "logs").mkdir(parents=True, exist_ok=True)
    _pidfile().write_text(str(os.getpid()))
    parar = {"si": False}

    def _senal(*_):
        parar["si"] = True

    signal.signal(signal.SIGTERM, _senal)
    signal.signal(signal.SIGINT, _senal)

    cfg = c.leer_config()
    if cfg.get("actualizacion_automatica", True):
        res = actualizar()
        c.log("Actualización al arrancar: " + (res.get("mensaje") or res.get("error") or ""))
        if res.get("actualizada"):
            (c.ga_home() / FLAG_REINICIO).unlink(missing_ok=True)
            return _reiniciarse(gestionado)
    puerto = int(cfg["puerto"])
    if c.puerto_ocupado(puerto) and not c.servidor_activo():
        c.log(f"El puerto {puerto} lo usa otra aplicación. Cambia «puerto» en {c.ga_home() / 'config.json'}.")
    hijo = None
    fallos = 0
    proxima_actualizacion = time.time() + 24 * 3600
    inicio = time.time()
    try:
        while not parar["si"]:
            if hijo is None or hijo.poll() is not None:
                if hijo is not None:
                    fallos += 1
                    c.log(f"La web local se ha parado (código {hijo.returncode}); la vuelvo a arrancar.")
                    time.sleep(min(60, 5 * fallos))
                log = open(c.ga_home() / "logs" / "servidor.log", "a", encoding="utf-8")  # noqa: SIM115
                kw = {"creationflags": 0x08000000} if c.ES_WINDOWS else {}
                hijo = subprocess.Popen(_orden_servidor(), cwd=str(c.APP_DIR), stdout=log, stderr=log,  # noqa: S603
                                        stdin=subprocess.DEVNULL, **kw)
                c.log(f"Web local en {c.url_base()} (pid {hijo.pid}).")
            if (c.ga_home() / FLAG_REINICIO).exists():
                (c.ga_home() / FLAG_REINICIO).unlink(missing_ok=True)
                c.log("Versión nueva instalada: reinicio para usarla.")
                _parar_hijo(hijo)
                return _reiniciarse(gestionado)
            # avisos: una vez al día, a partir de la hora elegida (o 1 minuto después de arrancar si ya pasó)
            cfg = c.leer_config()
            av = cfg.get("avisos") or {}
            hoy = date.today().isoformat()
            if av.get("activados", True) and c.leer_estado().get("avisos_ultimo_dia") != hoy and \
                    datetime.now().hour >= int(av.get("hora", 9)) and time.time() - inicio > 60:
                res = avisos(notificar=True)
                c.guardar_estado({"avisos_ultimo_dia": hoy})
                c.log(f"Avisos del día: {len(res.get('avisos', []))} ({res.get('notificados', 0)} notificados).")
            if cfg.get("actualizacion_automatica", True) and time.time() > proxima_actualizacion:
                proxima_actualizacion = time.time() + 24 * 3600
                res = actualizar()
                c.log("Actualización diaria: " + (res.get("mensaje") or res.get("error") or ""))
            for _ in range(30):                                   # revisa cada 30 s; responde rápido a «parar»
                if parar["si"]:
                    break
                time.sleep(1)
    finally:
        _parar_hijo(hijo)
        _pidfile().unlink(missing_ok=True)
    return 0


def _parar_hijo(hijo) -> None:
    if hijo is not None and hijo.poll() is None:
        hijo.terminate()
        try:
            hijo.wait(15)
        except subprocess.TimeoutExpired:
            hijo.kill()


def _reiniciarse(gestionado: bool) -> int:
    _pidfile().unlink(missing_ok=True)
    args = [str(c.venv_python(ventana=False) if c.ES_WINDOWS else c.python_app()),
            str(c.APP_DIR / "local" / "gestor.py"), "arrancar"] + (["--gestionado"] if gestionado else [])
    if c.ES_WINDOWS:
        c.lanzar_en_segundo_plano(args)
        return 0
    os.execv(args[0], args)   # mismo proceso (systemd y launchd lo siguen viendo), código nuevo
    return 0


def parar() -> dict:
    pid = _otro_gestor()
    if pid:
        if c.ES_WINDOWS:
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
        else:
            os.kill(pid, signal.SIGTERM)
        for _ in range(20):
            if not c.pid_vivo(pid):
                break
            time.sleep(0.5)
    if not c.ES_MAC and not c.ES_WINDOWS and autoarranque_instalado().endswith(".service"):
        subprocess.run(["systemctl", "--user", "stop", f"{SERVICIO}.service"], capture_output=True)
    return {"parado": not c.servidor_activo()}


# =================================================================================================================
# Estado e instalación
# =================================================================================================================
def estado() -> dict:
    cfg, est = c.leer_config(), c.leer_estado()
    return {
        "version": c.version_actual() or est.get("version", ""),
        "web_local": c.url_base(), "web_en_marcha": c.servidor_activo(),
        "gestor_en_marcha": bool(_otro_gestor()),
        "arranque_automatico": autoarranque_instalado() or "no instalado",
        "claude_desktop": [str(p) for p in c.rutas_config_claude_desktop() if p.exists() and
                           c.NOMBRE_MCP in p.read_text(encoding="utf-8-sig")],
        "actualizacion_automatica": cfg.get("actualizacion_automatica", True),
        "ultima_comprobacion": est.get("ultima_comprobacion"), "ultima_actualizacion": est.get("ultima_actualizacion"),
        "actualizacion_disponible": est.get("actualizacion_disponible", False),
        "ultimo_error": est.get("ultimo_error", ""), "avisos": cfg.get("avisos"),
        "token_github": "guardado" if c.leer_token_github() else "no",
        "carpeta_documentos": str(c.carpeta_documentos()), **c.info_equipo(),
    }


def instalar(claude_desktop: bool = True, autoarranque: bool = True, abrir: bool = True) -> int:
    total = 5
    try:
        c.progreso_instalacion("Configuración", paso=4, total=total + 3)
        cambios = {}
        if os.environ.get("GA_PUERTO", "").isdigit():
            cambios["puerto"] = int(os.environ["GA_PUERTO"])
        if os.environ.get("GA_RAMA"):
            cambios["rama"] = os.environ["GA_RAMA"]
        if os.environ.get("GA_DIAS_AVISO", "").isdigit():
            cambios["avisos"] = {"dias_antes": int(os.environ["GA_DIAS_AVISO"])}
        cfg = c.guardar_config(cambios)
        if os.environ.get("GA_GITHUB_TOKEN"):
            c.guardar_token_github(os.environ["GA_GITHUB_TOKEN"])
        print(f"· Configuración local: {c.ga_home() / 'config.json'}")
        print(f"· Fichero .env: {escribir_env(int(cfg['puerto']))}")
        c.carpeta_documentos().mkdir(parents=True, exist_ok=True)

        c.progreso_instalacion("Base de datos", paso=5, total=total + 3)
        up = _flask("db", "upgrade")
        if up.returncode != 0:
            raise RuntimeError("No se pudo crear la base de datos:\n" + (up.stderr or up.stdout)[-1500:])
        print("· Base de datos lista.")
        v = c.version_actual()
        c.guardar_estado({"version": v, "instalada": c.ahora()})

        c.progreso_instalacion("Arranque automático", paso=6, total=total + 3)
        if autoarranque:
            print("· Arranque al iniciar sesión: " + instalar_autoarranque())
        if claude_desktop:
            hechos = c.configurar_claude_desktop()
            print("· Claude Desktop: " + (", ".join(hechos) or "no encontrado"))

        c.progreso_instalacion("Arrancando la web local", paso=7, total=total + 3)
        for _ in range(10):                  # systemd o launchd la acaban de lanzar: dales unos segundos
            if c.gestor_en_marcha() or c.servidor_activo() or not autoarranque:
                break
            time.sleep(1)
        ok = c.asegurar_servidor(espera=60)
        print(f"· Web local: {c.url_base()} ({'en marcha' if ok else 'no responde todavía: mira los logs'})")
        if abrir and ok:
            sin_cuenta = _sin_cuenta()
            c.abrir_url(c.url_base() + ("/setup" if sin_cuenta else "/"))
        c.progreso_instalacion("Terminada", estado="ok", paso=total + 3, total=total + 3, mensaje=(
            f"Gestión Autónomos instalada en {c.APP_DIR} (versión {v}). Web: {c.url_base()}"))
        return 0
    except Exception as exc:  # noqa: BLE001
        c.progreso_instalacion("Error", estado="error", mensaje=str(exc))
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


def _sin_cuenta() -> bool:
    kw = {"creationflags": 0x08000000} if c.ES_WINDOWS else {}
    code = "from app import create_app\nfrom app.models import User\napp=create_app()\n" \
           "with app.app_context(): print(User.query.count())"
    out = subprocess.run([c.python_app(), "-c", code], cwd=str(c.APP_DIR), capture_output=True, text=True,
                         timeout=60, **kw)  # noqa: S603
    return out.stdout.strip().splitlines()[-1:] == ["0"]


def desinstalar() -> dict:
    parar()
    return {"arranque_automatico_quitado": quitar_autoarranque(),
            "claude_desktop": c.configurar_claude_desktop(quitar=True),
            "datos_conservados": [str(c.APP_DIR / "instance"), str(c.APP_DIR / ".env"), str(c.ga_home())],
            "nota": "Tus datos no se han borrado. Para eliminarlo todo, borra esas carpetas a mano."}


# =================================================================================================================
def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="gestor.py", description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="orden", required=True)
    s = sub.add_parser("instalar")
    s.add_argument("--sin-claude-desktop", action="store_true")
    s.add_argument("--sin-autoarranque", action="store_true")
    s.add_argument("--no-abrir", action="store_true")
    s = sub.add_parser("arrancar")
    s.add_argument("--gestionado", action="store_true", help="lo lanza systemd o launchd")
    sub.add_parser("servidor")
    sub.add_parser("parar")
    s = sub.add_parser("actualizar")
    s.add_argument("--comprobar", action="store_true")
    s = sub.add_parser("avisos")
    s.add_argument("--notificar", action="store_true")
    sub.add_parser("estado")
    s = sub.add_parser("abrir")
    s.add_argument("ruta", nargs="?", default="/")
    s = sub.add_parser("claude-desktop")
    s.add_argument("--quitar", action="store_true")
    s = sub.add_parser("autoarranque")
    s.add_argument("--quitar", action="store_true")
    sub.add_parser("desinstalar")
    a = p.parse_args(argv)

    if a.orden == "instalar":
        return instalar(not a.sin_claude_desktop, not a.sin_autoarranque, not a.no_abrir)
    if a.orden == "arrancar":
        return arrancar(a.gestionado)
    if a.orden == "servidor":
        return subprocess.call(_orden_servidor(), cwd=str(c.APP_DIR))  # noqa: S603
    if a.orden == "parar":
        _salida(parar(), True)
    elif a.orden == "actualizar":
        res = actualizar(a.comprobar)
        _salida(res, True)
        return 0 if res.get("ok") else 1
    elif a.orden == "avisos":
        _salida(avisos(a.notificar), True)
    elif a.orden == "estado":
        _salida(estado(), True)
    elif a.orden == "abrir":
        ok = c.asegurar_servidor()
        ruta = a.ruta if a.ruta.startswith("/") else "/" + a.ruta
        print(c.url_base() + ruta if ok and c.abrir_url(c.url_base() + ruta) else "No se pudo abrir la web local.")
    elif a.orden == "claude-desktop":
        print("\n".join(c.configurar_claude_desktop(quitar=a.quitar)) or "Nada que cambiar.")
    elif a.orden == "autoarranque":
        print("\n".join(quitar_autoarranque()) if a.quitar else instalar_autoarranque())
    elif a.orden == "desinstalar":
        _salida(desinstalar(), True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
