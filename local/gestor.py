#!/usr/bin/env python3
"""Gestor de la instalación local de Gestión Autónomos.

    python local/gestor.py instalar        configura .env, base de datos, arranque automático y Claude Desktop
    python local/gestor.py arrancar        lo que se ejecuta al encender el ordenador: busca actualizaciones,
                                           arranca la web en http://127.0.0.1:8710 y lanza los avisos cada día
                                           (--al-iniciar-sesion: además abre la web en el navegador, una vez)
    python local/gestor.py parar           detiene la web local
    python local/gestor.py actualizar      descarga la última versión de GitHub si la hay (--comprobar: solo mira)
    python local/gestor.py descargar       solo trae el código nuevo, si se puede sin perder nada (lo usan los
                                           instaladores al repetir la instalación; funciona sin el entorno virtual)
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
import threading
import time
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from local import comun as c  # noqa: E402

SERVICIO = "gestion-autonomos"
LAUNCHD_ID = "es.gestionautonomos.local"
FLAG_REINICIO = "reiniciar.flag"
AL_INICIAR = "--al-iniciar-sesion"   # solo lo llevan los ficheros de arranque: abre la web en el navegador
ESPERA_OTRO_GESTOR = 25      # segundos que espera «arrancar» a que otro gestor suelte el cerrojo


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
    """Crea .env (clave secreta aleatoria) o completa uno existente sin tocar lo que ya tenga, salvo la dirección de
    la web local, que sigue al puerto configurado."""
    path = c.APP_DIR / ".env"
    lineas = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    url = valores_env_local(puerto)["PUBLIC_BASE_URL"]
    corregidas = 0
    for i, ln in enumerate(lineas):
        if "=" in ln and ln.split("=", 1)[0].strip() == "PUBLIC_BASE_URL" and ln.split("=", 1)[1].strip() != url \
                and ln.split("=", 1)[1].strip().startswith("http://127.0.0.1:"):
            lineas[i] = f"PUBLIC_BASE_URL={url}"
            corregidas += 1
    existentes = {ln.split("=", 1)[0].strip() for ln in lineas if "=" in ln and not ln.lstrip().startswith("#")}
    nuevas = []
    if "SECRET_KEY" not in existentes:
        nuevas.append(f"SECRET_KEY={secrets.token_urlsafe(64)}")
    for k, v in valores_env_local(puerto).items():
        if k not in existentes:
            nuevas.append(f"{k}={v}")
    if not nuevas and not corregidas:
        return "sin cambios"
    cabecera = [] if lineas or not nuevas else ["# Gestión Autónomos · instalación local (creado por local/gestor.py).",
                                  "# La SECRET_KEY cifra el 2FA: si la pierdes o la cambias, hay que volver a "
                                  "configurarlo.", ""]
    path.write_text("\n".join(lineas + cabecera + nuevas) + "\n", encoding="utf-8")
    if not c.ES_WINDOWS:
        os.chmod(path, 0o600)
    return "creado" if not lineas else f"completado ({len(nuevas) + corregidas} valores)"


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
        + (f'Environment="GA_HOME={c.ga_home()}"\n' if c.ga_home_personalizado() else "")
        + "\n[Install]\nWantedBy=default.target\n")


def _exec_xdg(*orden: str) -> str:
    py, gestor = str(c.venv_python()), str(c.APP_DIR / "local" / "gestor.py")
    env = f'env "GA_HOME={c.ga_home()}" ' if c.ga_home_personalizado() else ""
    return f'Exec={env}"{py}" "{gestor}" ' + " ".join(orden) + "\n"


def escritorio_xdg() -> str:
    """Alternativa a systemd (WSL, escritorios sin sesión de systemd): se lanza al entrar en el escritorio."""
    return ("[Desktop Entry]\nType=Application\nName=Gestión Autónomos\n"
            "Comment=Web local, actualizaciones y avisos de plazos\n"
            + _exec_xdg("arrancar", AL_INICIAR) + "X-GNOME-Autostart-enabled=true\nNoDisplay=true\nTerminal=false\n")


def escritorio_xdg_abrir() -> str:
    """Con systemd, el servicio arranca sin pantalla: esta entrada del escritorio solo abre la web al iniciar sesión."""
    return ("[Desktop Entry]\nType=Application\nName=Gestión Autónomos (abrir la web)\n"
            "Comment=Abre la web local en el navegador al iniciar sesión\n"
            + _exec_xdg("abrir", AL_INICIAR) + "X-GNOME-Autostart-enabled=true\nNoDisplay=true\nTerminal=false\n")


def plist_launchd() -> str:
    from xml.sax.saxutils import escape

    args = "".join(f"\n      <string>{escape(a)}</string>" for a in
                   [str(c.venv_python()), str(c.APP_DIR / "local" / "gestor.py"), "arrancar", "--gestionado",
                    AL_INICIAR])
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
    cmd = " ".join(q(a) for a in _orden_arranque()[:2]) + " arrancar " + AL_INICIAR
    env = (f'CreateObject("WScript.Shell").Environment("PROCESS")("GA_HOME") = "{c.ga_home()}"\n'
           if c.ga_home_personalizado() else "")
    return (f"' Gestión Autónomos: web local, actualizaciones y avisos al iniciar sesión (local/gestor.py)\r\n"
            f"{env}CreateObject(\"WScript.Shell\").Run \"{cmd}\", 0, False\r\n")


def _ruta_plist() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{LAUNCHD_ID}.plist"


def _ruta_unidad() -> Path:
    return Path.home() / ".config" / "systemd" / "user" / f"{SERVICIO}.service"


def _ruta_xdg(sufijo: str = "") -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "autostart" / f"{SERVICIO}{sufijo}.desktop"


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
        path = _ruta_plist()
        path.parent.mkdir(parents=True, exist_ok=True)
        (c.ga_home() / "logs").mkdir(parents=True, exist_ok=True)
        uid = str(os.getuid())
        subprocess.run(["launchctl", "bootout", f"gui/{uid}", str(path)], capture_output=True)
        path.write_text(plist_launchd(), encoding="utf-8")
        for intento in range(5):   # justo después de «bootout», «bootstrap» puede fallar (Input/output error)
            r = subprocess.run(["launchctl", "bootstrap", f"gui/{uid}", str(path)], capture_output=True, text=True)
            if r.returncode == 0:
                break
            time.sleep(1 + intento)
        else:
            subprocess.run(["launchctl", "load", "-w", str(path)], capture_output=True)
        return f"LaunchAgent de macOS: {path}"
    if _systemd_usuario_disponible():
        path = _ruta_unidad()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(unidad_systemd(), encoding="utf-8")
        subprocess.run(["systemctl", "--user", "daemon-reload"], capture_output=True)
        subprocess.run(["systemctl", "--user", "enable", "--now", f"{SERVICIO}.service"], capture_output=True)
        _ruta_xdg("-abrir").parent.mkdir(parents=True, exist_ok=True)
        _ruta_xdg("-abrir").write_text(escritorio_xdg_abrir(), encoding="utf-8")
        _ruta_xdg().unlink(missing_ok=True)          # por si antes se instaló sin systemd: no arrancar dos veces
        c.guardar_estado({"entrada_abrir_creada": True, "autoarranque_revisado": c.version_actual()})
        return f"Servicio de usuario de systemd: {path} (y {_ruta_xdg('-abrir')} para abrir la web)"
    path = _ruta_xdg()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(escritorio_xdg(), encoding="utf-8")
    _ruta_xdg("-abrir").unlink(missing_ok=True)      # esta entrada ya abre la web
    if _ruta_unidad().exists():                      # antes con systemd: que no arranquen dos gestores
        subprocess.run(["systemctl", "--user", "disable", f"{SERVICIO}.service"], capture_output=True)
        _ruta_unidad().unlink(missing_ok=True)
        (_ruta_unidad().parent / "default.target.wants" / f"{SERVICIO}.service").unlink(missing_ok=True)
    c.guardar_estado({"autoarranque_revisado": c.version_actual()})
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
        path = _ruta_plist()
        if path.exists():
            subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}", str(path)], capture_output=True)
            path.unlink()
            hechos.append(str(path))
        return hechos
    unit = _ruta_unidad()
    if unit.exists():
        subprocess.run(["systemctl", "--user", "disable", "--now", f"{SERVICIO}.service"], capture_output=True)
        unit.unlink()
        subprocess.run(["systemctl", "--user", "daemon-reload"], capture_output=True)
        hechos.append(str(unit))
    for desktop in (_ruta_xdg(), _ruta_xdg("-abrir")):
        if desktop.exists():
            desktop.unlink()
            hechos.append(str(desktop))
    return hechos


def autoarranque_instalado() -> str:
    if c.ES_WINDOWS:
        return str(_ruta_inicio_windows()) if _ruta_inicio_windows().exists() else ""
    if c.ES_MAC:
        return str(_ruta_plist()) if _ruta_plist().exists() else ""
    for p in (_ruta_unidad(), _ruta_xdg()):
        if p.exists():
            return str(p)
    return ""


def _es_de_esta_instalacion(texto: str) -> bool:
    """¿El fichero de arranque es de esta carpeta y esta configuración? Los de otra copia de la app (o los que se
    instalaron con otro GA_HOME) no se tocan."""
    from xml.sax.saxutils import escape

    def _esta(valor: str) -> bool:
        return valor in texto or escape(valor) in texto

    if not _esta(str(c.APP_DIR / "local" / "gestor.py")):
        return False
    return _esta(str(c.ga_home())) if c.ga_home_personalizado() else "GA_HOME" not in texto


def _desactivado_por_el_usuario(texto: str) -> bool:
    """Los escritorios (GNOME, KDE…) desactivan una entrada de inicio así, sin borrarla: se respeta."""
    t = texto.replace(" ", "")
    return "X-GNOME-Autostart-enabled=false" in t or "\nHidden=true" in t


def _systemd_activado() -> bool:
    try:
        r = subprocess.run(["systemctl", "--user", "is-enabled", f"{SERVICIO}.service"], capture_output=True,
                           text=True, timeout=10)
        return r.stdout.strip() == "enabled"
    except (OSError, subprocess.SubprocessError):
        return False


def refrescar_autoarranque() -> list[str]:
    """Tras una actualización pueden cambiar los ficheros de arranque: una vez por versión se reescriben los de esta
    instalación que estén puestos (sin reiniciar nada; valen desde el próximo inicio de sesión). No se vuelve a poner
    lo que el usuario quitó o desactivó."""
    version = c.version_actual()
    est = c.leer_estado()
    if est.get("autoarranque_revisado") == version:
        return []
    hechos = []

    def _leer(path: Path, enc: str = "utf-8") -> str:
        try:
            return path.read_bytes().decode(enc) if path.exists() else ""
        except (OSError, UnicodeError):
            return ""

    def _reescribir(path: Path, contenido: str, enc: str = "utf-8") -> None:
        actual = _leer(path, enc)
        if not actual or actual == contenido or not _es_de_esta_instalacion(actual) \
                or _desactivado_por_el_usuario(actual):
            return
        try:
            path.write_text(contenido, encoding=enc, newline="" if enc == "utf-16" else None)
            hechos.append(str(path))
        except OSError as exc:
            c.log(f"No se pudo actualizar {path}: {exc}")

    if c.ES_WINDOWS:
        _reescribir(_ruta_inicio_windows(), vbs_windows(), "utf-16")
    elif c.ES_MAC:
        _reescribir(_ruta_plist(), plist_launchd())
    else:
        unidad = _leer(_ruta_unidad())
        con_systemd = bool(unidad) and _es_de_esta_instalacion(unidad) and _systemd_activado()
        xdg = _leer(_ruta_xdg())
        if con_systemd and xdg and _es_de_esta_instalacion(xdg):
            _ruta_xdg().unlink(missing_ok=True)     # arrancaban dos gestores (instalación antigua)
            hechos.append(f"{_ruta_xdg()} (quitado: ya arranca con systemd)")
        else:
            _reescribir(_ruta_xdg(), escritorio_xdg())
        if con_systemd and not est.get("entrada_abrir_creada"):
            # Instalación anterior a esta función: se añade una vez (si luego la quitas, no vuelve).
            try:
                _ruta_xdg("-abrir").parent.mkdir(parents=True, exist_ok=True)
                if not _ruta_xdg("-abrir").exists():
                    _ruta_xdg("-abrir").write_text(escritorio_xdg_abrir(), encoding="utf-8")
                    hechos.append(str(_ruta_xdg("-abrir")))
                c.guardar_estado({"entrada_abrir_creada": True})
            except OSError as exc:
                c.log(f"No se pudo crear {_ruta_xdg('-abrir')}: {exc}")
        else:
            _reescribir(_ruta_xdg("-abrir"), escritorio_xdg_abrir())
    c.guardar_estado({"autoarranque_revisado": version})
    return hechos


# =================================================================================================================
# Abrir la web al encender el ordenador
# =================================================================================================================
APERTURA_RECIENTE = 600     # s: tras instalar (o si se relanza el gestor al momento) no se abre otra pestaña


def debe_abrir_al_iniciar(gestionado: bool) -> bool:
    """¿Hay que abrir la web en el navegador en este inicio de sesión? Solo una vez: no al reiniciarse el gestor tras
    una actualización (no lleva el indicador), ni justo después de instalar (el instalador ya la ha abierto), ni si
    launchd relanza el gestor porque se cayó (ya se abrió en esta sesión)."""
    if not c.leer_config().get("abrir_al_iniciar", True):
        return False
    est, ahora = c.leer_estado(), time.time()
    arranque = c.arranque_del_sistema()
    try:
        ultima = float(est.get("ultima_apertura_automatica") or 0)
        sesion = float(est.get("web_abierta_en_sesion") or 0)
    except (TypeError, ValueError):
        ultima = sesion = 0.0
    if ahora - ultima < APERTURA_RECIENTE and (arranque is None or ultima >= arranque):
        return False
    if gestionado and sesion >= (arranque if arranque is not None else ahora - 12 * 3600):
        return False    # se abrió en esta sesión y el gestor no se cerró bien: lo ha relanzado launchd
    return True


def marcar_apertura(sesion: bool = False) -> None:
    cambios: dict = {"ultima_apertura_automatica": time.time()}
    if sesion:
        cambios["web_abierta_en_sesion"] = time.time()
    c.guardar_estado(cambios)


def abrir_al_iniciar(espera: float = 1800, gestionado: bool = False, cancelar=None,
                     lanzar_si_no_responde: bool = False) -> bool:
    """Espera a que responda la web local (al encender puede estar actualizándose) y la abre en el navegador (la
    portada lleva al inicio de sesión). Con el cerrojo de apertura y comprobando otra vez justo antes: si lo intentan
    dos procesos (o el gestor se reinicia a la vez), solo se abre una pestaña."""
    def _cancelado() -> bool:
        return cancelar is not None and bool(cancelar())

    fin = time.time() + espera
    while not c.servidor_activo():
        if _cancelado():
            return False
        if time.time() > fin:
            if lanzar_si_no_responde and c.asegurar_servidor(60):
                break
            c.log("No abro la web al iniciar sesión: no responde.")
            return False
        time.sleep(2)
    cerrojo = _esperar_cerrojo(c.CERROJO_APERTURA, 30)
    if cerrojo is None:
        return False
    try:
        if _cancelado() or not debe_abrir_al_iniciar(gestionado):
            return False
        ok = c.abrir_url(c.url_base() + "/")
        marcar_apertura(sesion=gestionado)
        c.log("Web abierta en el navegador al iniciar sesión." if ok else "No se pudo abrir el navegador.")
        return ok
    finally:
        cerrojo.soltar()


def _esperar_apertura_en_curso() -> None:
    """Deja terminar una apertura que esté a medias (p. ej. antes de reiniciar el gestor o de pararlo)."""
    cerrojo = _esperar_cerrojo(c.CERROJO_APERTURA, 15)
    if cerrojo is not None:
        cerrojo.soltar()


# =================================================================================================================
# Actualizaciones desde GitHub
# =================================================================================================================
def _rama_actual() -> str:
    r = c.git("symbolic-ref", "--short", "-q", "HEAD", timeout=20)
    return r.stdout.strip() if r.returncode == 0 else ""


def consultar_github(rama: str) -> dict:
    """Descarga (sin aplicarla) la última versión de la rama y dice si se puede instalar sin perder nada.
    estado: «al_dia», «nueva», «bloqueada» (hay trabajo local que se perdería) o «sin_conexion»."""
    actual = _rama_actual()
    if actual != rama:
        return {"estado": "bloqueada", "motivo": (
            f"La carpeta de la app está en la rama «{actual or 'ninguna'}» y las actualizaciones son de «{rama}»: "
            "no la toco para no perder ese trabajo.")}
    corta = c.git("rev-parse", "--is-shallow-repository", timeout=20).stdout.strip() == "true"
    # Una copia «corta» (--depth) se completa: sin historia no se puede saber si hay trabajo propio
    orden = ["fetch", "--quiet", *(["--unshallow"] if corta else []), "origin", rama]
    try:
        r = c.git(*orden, timeout=600)               # el repositorio es público: sin token (uno caducado daría error)
        if r.returncode != 0 and c.leer_token_github():
            r = c.git(*orden, autenticado=True, timeout=600)     # copia privada del repositorio
    except (OSError, subprocess.SubprocessError) as exc:
        r = subprocess.CompletedProcess([], 1, "", str(exc))
    if r.returncode != 0:
        msg = (r.stderr or "").strip().splitlines()[-1:] or ["sin conexión"]
        return {"estado": "sin_conexion", "motivo": "No se pudo consultar GitHub: " + msg[0]}
    local = c.git("rev-parse", "HEAD").stdout.strip()
    remota = c.git("rev-parse", "FETCH_HEAD").stdout.strip()
    out = {"local": local, "remota": remota}
    if local == remota:
        return {**out, "estado": "al_dia"}
    if c.git("merge-base", "--is-ancestor", local, remota).returncode != 0:
        return {**out, "estado": "bloqueada", "motivo": (
            "Esta copia tiene cambios guardados (commits) que no están en GitHub: no la actualizo para no perderlos.")}
    if c.git("status", "--porcelain", "--untracked-files=no").stdout.strip():
        return {**out, "estado": "bloqueada",
                "motivo": "Hay cambios hechos a mano en el código: no actualizo para no perderlos."}
    return {**out, "estado": "nueva"}


def actualizar(solo_comprobar: bool = False, antes_de_instalar=None) -> dict:
    """Compara la versión instalada con la de GitHub y, si hay una nueva, la instala de forma segura:
    copia de la base de datos → código nuevo → dependencias (si han cambiado) → migraciones. Si algo falla,
    vuelve al código anterior y la web sigue funcionando con él. Nunca pisa trabajo local: solo avanza si la
    versión instalada es un antecedente de la de GitHub, en la rama configurada y sin cambios a mano.
    ``antes_de_instalar``: se llama antes de tocar las dependencias (el gestor para la web en Windows, que no deja
    sustituir ficheros en uso)."""
    cfg = c.leer_config()
    rama = cfg.get("rama") or "main"
    res: dict = {"comprobado": c.ahora(), "rama": rama}
    if not (c.APP_DIR / ".git").exists():
        res.update(ok=False, error="Esta carpeta no es un repositorio git: no se puede actualizar sola.")
        return res
    with c.Cerrojo(c.CERROJO_ACTUALIZACION) as lock:
        if lock is None:
            return {**res, "ok": False, "error": "Ya hay una actualización en curso."}
        try:
            return _actualizar(res, rama, solo_comprobar, antes_de_instalar)
        except Exception as exc:  # noqa: BLE001 — el gestor no puede caerse por una actualización
            res.update(ok=False, actualizada=False, error=f"Error inesperado al actualizar: {exc}")
            c.log(res["error"])
            c.guardar_estado({"ultima_comprobacion": res["comprobado"], "ultimo_error": res["error"]})
            return res


def _actualizar(res: dict, rama: str, solo_comprobar: bool, antes_de_instalar) -> dict:
    info = consultar_github(rama)
    if info["estado"] in {"sin_conexion", "bloqueada"} and "local" not in info:
        res.update(ok=False, actualizada=False, error=info["motivo"])
        c.guardar_estado({"ultima_comprobacion": res["comprobado"], "ultimo_error": res["error"]})
        return res
    local, remota = info["local"], info["remota"]
    res.update(version_instalada=local[:7], version_github=remota[:7])
    if info["estado"] == "al_dia":
        res.update(ok=True, actualizada=False, hay_actualizacion=False, mensaje="Ya tienes la última versión.")
        c.guardar_estado({"ultima_comprobacion": res["comprobado"], "version": local[:7],
                          "actualizacion_disponible": False, "ultimo_error": ""})
        return res
    res["hay_actualizacion"] = True
    if info["estado"] == "bloqueada":
        res.update(ok=False, actualizada=False, error=info["motivo"])
        c.guardar_estado({"ultima_comprobacion": res["comprobado"], "ultimo_error": res["error"],
                          "actualizacion_disponible": True})
        return res
    if solo_comprobar:
        res.update(ok=True, actualizada=False, mensaje=f"Hay una versión nueva ({remota[:7]}).")
        c.guardar_estado({"ultima_comprobacion": res["comprobado"], "actualizacion_disponible": True})
        return res

    c.log(f"Actualizando {local[:7]} → {remota[:7]}")
    try:
        copia = _flask("db-backup", timeout=300)
        if copia.returncode != 0:
            c.log("Aviso: no se pudo hacer la copia previa: " + (copia.stderr or copia.stdout).strip()[-300:])
    except (OSError, subprocess.SubprocessError) as exc:
        c.log(f"Aviso: no se pudo hacer la copia previa: {exc}")
    req_antes = _hash(c.APP_DIR / "requirements.txt")
    req_cambiado = False
    paso = "código"
    try:
        r = _avanzar(remota)
        if r.returncode != 0:
            paso = "código (no se ha cambiado nada)"
            raise RuntimeError(_motivo_avance(r))
        req_cambiado = _hash(c.APP_DIR / "requirements.txt") != req_antes
        if antes_de_instalar is not None:
            antes_de_instalar()
        paso = "dependencias"
        if req_cambiado:
            pip = _pip_install()
            if pip.returncode != 0:
                raise RuntimeError(pip.stderr.strip()[-500:])
        paso = "base de datos"
        up = _flask("db", "upgrade")
        if up.returncode != 0:
            raise RuntimeError((up.stderr or up.stdout).strip()[-500:])
    except Exception as exc:  # noqa: BLE001
        try:
            c.git("reset", "--hard", "--quiet", local)       # vuelta a la versión que funcionaba
            if req_cambiado:
                _pip_install()                                # las dependencias de la versión anterior
        except (OSError, subprocess.SubprocessError) as exc2:
            c.log(f"No se pudo volver del todo a la versión anterior: {exc2}")
        res.update(ok=False, actualizada=False, error=f"Falló la actualización ({paso}); sigues con la "
                   f"versión anterior. Detalle: {exc}" + (
                       " En Windows, si un fichero estaba en uso, se reintenta sola al reiniciar el ordenador (o "
                       "cierra Claude Desktop y vuelve a pedirla)." if c.ES_WINDOWS and paso == "dependencias" else ""))
        c.log(res["error"])
        c.guardar_estado({"ultima_comprobacion": res["comprobado"], "ultimo_error": res["error"]})
        return res
    res.update(ok=True, actualizada=True, mensaje=f"Actualizada de {local[:7]} a {remota[:7]}.")
    c.guardar_estado({"ultima_comprobacion": res["comprobado"], "ultima_actualizacion": res["comprobado"],
                      "version": remota[:7], "actualizacion_disponible": False, "ultimo_error": ""})
    (c.ga_home() / FLAG_REINICIO).write_text(c.ahora(), encoding="utf-8")   # el gestor reinicia la web
    c.log(res["mensaje"])
    return res


def _avanzar(remota: str) -> subprocess.CompletedProcess:
    """Avance rápido (fast-forward) a la versión nueva. A diferencia de «reset --hard», git se niega si sobrescribiría
    un fichero tuyo que no está en el repositorio (y entonces no cambia nada)."""
    return c.git("merge", "--ff-only", "--quiet", remota)


def _motivo_avance(r: subprocess.CompletedProcess) -> str:
    texto = (r.stderr or r.stdout or "").strip()
    if "untracked" in texto or "overwritten" in texto or "sobrescrit" in texto:
        return ("la versión nueva trae ficheros que ya existen en tu carpeta y no son del repositorio; no los piso. "
                "Muévelos a otro sitio y vuelve a intentarlo. Detalle: " + texto[-300:])
    return texto[-300:]


def _esperar_cerrojo(nombre: str, segundos: float):
    cerrojo = c.Cerrojo(nombre)
    fin = time.time() + segundos
    while not cerrojo.adquirir():
        if time.time() > fin:
            return None
        time.sleep(1)
    return cerrojo


def descargar() -> int:
    """Para los instaladores, al repetir la instalación: trae la última versión del código si se puede sin perder
    nada (lo demás, dependencias y base de datos, lo hace el instalador). Solo biblioteca estándar."""
    c.sincronizar_token_github()          # el que trae el instalador pasa a ser el guardado
    rama = os.environ.get("GA_RAMA") or c.leer_config().get("rama") or "main"
    lock = _esperar_cerrojo(c.CERROJO_ACTUALIZACION, 900)   # si el gestor está actualizando, se espera a que acabe
    if lock is None:
        print("Hay una actualización en curso desde hace mucho: sigo con la versión que hay.")
        return 0
    try:
        info = consultar_github(rama)
        if info["estado"] == "nueva":
            r = _avanzar(info["remota"])
            if r.returncode != 0:
                print("No se pudo poner la versión nueva: " + _motivo_avance(r))
                return 1
            print(f"Actualizada a la última versión ({info['remota'][:7]}).")
        elif info["estado"] == "al_dia":
            print(f"Ya tenías la última versión ({info['local'][:7]}).")
        else:
            print(info["motivo"] + " Sigo con la versión que hay.")
    finally:
        lock.soltar()
    return 0


# =================================================================================================================
# Avisos de plazos (los calcula la app; aquí solo se lanzan y se notifican)
# =================================================================================================================
def avisos(notificar: bool = False) -> dict:
    kw = {"creationflags": 0x08000000} if c.ES_WINDOWS else {}
    args = [c.python_app(), str(c.APP_DIR / "local" / "avisos.py"), "--json"] + (["--notificar"] if notificar else [])
    try:
        r = subprocess.run(args, cwd=str(c.APP_DIR), capture_output=True, text=True, timeout=300, **kw)  # noqa: S603
    except (OSError, subprocess.SubprocessError) as exc:
        return {"ok": False, "error": str(exc)}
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
    """PID del gestor en marcha (otro proceso), -1 si lo hay pero no se sabe su PID, 0 si no lo hay. Lo que cuenta es
    el cerrojo del sistema, no el fichero: un PID antiguo puede ser hoy de otro programa."""
    if not c.gestor_en_marcha():
        return 0
    try:
        pid = int(_pidfile().read_text().strip())
    except (OSError, ValueError):
        return -1
    return pid if pid != os.getpid() else 0


def arrancar(gestionado: bool = False, tras_reinicio: bool = False, al_iniciar: bool = False) -> int:
    """Proceso que se lanza al iniciar sesión. Se queda en marcha y:
    1. busca actualizaciones en GitHub (si están activadas) antes de arrancar la web;
    2. arranca la web local (waitress en 127.0.0.1) y la vuelve a levantar si se cae;
    3. una vez al día, a la hora elegida (o al encender si ya ha pasado), lanza los avisos de plazos;
    4. cada 24 h vuelve a buscar actualizaciones; tras instalar una, se reinicia con el código nuevo;
    5. con «--al-iniciar-sesion» (solo desde los ficheros de arranque), abre la web en el navegador una vez.
    Solo puede haber uno: el que tiene el cerrojo del sistema «gestor.lock» (se suelta solo si el proceso muere)."""
    # Si hay otro, se espera un poco: puede ser el anterior que aún está parando su web (tras reiniciarse, o cuando
    # launchd o systemd lo relanzan justo después de pararlo).
    cerrojo = _esperar_cerrojo(c.CERROJO_GESTOR, ESPERA_OTRO_GESTOR + (20 if tras_reinicio else 0))
    if cerrojo is None:
        c.log("El gestor ya está en marcha.")
        if al_iniciar and debe_abrir_al_iniciar(False):     # lo arrancó antes Claude: se abre igualmente
            abrir_al_iniciar(espera=600)
        return 0
    try:
        (c.ga_home() / "logs").mkdir(parents=True, exist_ok=True)
        _pidfile().write_text(str(os.getpid()))
        return _supervisar(gestionado, al_iniciar)
    finally:
        try:
            if _pidfile().read_text().strip() == str(os.getpid()):
                _pidfile().unlink()
        except OSError:
            pass
        cerrojo.soltar()


def _supervisar(gestionado: bool, al_iniciar: bool = False) -> int:
    parar = {"si": False}

    def _senal(*_):
        parar["si"] = True

    signal.signal(signal.SIGTERM, _senal)
    signal.signal(signal.SIGINT, _senal)

    # Al encender el ordenador: abre la web en cuanto responda (antes puede haber una actualización). Si el gestor se
    # reinicia antes de abrirla, el nuevo hereda el encargo.
    apertura = {"pendiente": False}
    try:
        apertura["pendiente"] = al_iniciar and debe_abrir_al_iniciar(gestionado)
    except Exception as exc:  # noqa: BLE001
        c.log(f"No se pudo decidir si abrir la web: {exc!r}")
    if apertura["pendiente"]:
        def _abrir():
            try:
                abrir_al_iniciar(gestionado=gestionado, cancelar=lambda: parar["si"] or not apertura["pendiente"])
            finally:
                apertura["pendiente"] = False
        threading.Thread(target=_abrir, name="abrir-web", daemon=True).start()
    try:
        hechos = refrescar_autoarranque()
        if hechos:
            c.log("Arranque automático actualizado: " + ", ".join(hechos))
    except Exception as exc:  # noqa: BLE001
        c.log(f"No se pudo revisar el arranque automático: {exc!r}")

    def _reinicio() -> int:
        pendiente, apertura["pendiente"] = apertura["pendiente"], False
        if pendiente:
            _esperar_apertura_en_curso()   # si ya la estaba abriendo, el nuevo lo verá hecho y no repite
        return _reiniciarse(gestionado, abrir=pendiente)

    cfg = c.leer_config()
    if (c.APP_DIR / ".env").exists():
        try:      # la dirección de la web sigue al puerto configurado aunque se haya cambiado a mano
            escribir_env(int(cfg["puerto"]))
        except (OSError, ValueError) as exc:
            c.log(f"No se pudo revisar .env: {exc}")
    if cfg.get("actualizacion_automatica", True):
        res = actualizar()
        c.log("Actualización al arrancar: " + (res.get("mensaje") or res.get("error") or ""))
        if res.get("actualizada"):
            (c.ga_home() / FLAG_REINICIO).unlink(missing_ok=True)
            return _reinicio()
    (c.ga_home() / FLAG_REINICIO).unlink(missing_ok=True)   # este proceso ya arranca con el código del disco
    hijo = None
    ajena = False
    fallos = 0
    proxima_actualizacion = time.time() + 24 * 3600
    proxima_revision_claude = 0.0
    inicio = time.time()

    def _parar_web():
        _parar_hijo(hijo)

    try:
        while not parar["si"]:
            try:
                if hijo is None or hijo.poll() is not None:
                    if hijo is None and c.servidor_activo():
                        # Una web que no es de este gestor (p. ej. la de uno anterior que se cerró de golpe): se usa
                        # y se arranca la nuestra cuando deje de responder.
                        if not ajena:
                            c.log("Ya hay una web local respondiendo en " + c.url_base() + ": la vigilo.")
                        ajena = True
                    else:
                        if hijo is not None:
                            fallos += 1
                            c.log(f"La web local se ha parado (código {hijo.returncode}); la vuelvo a arrancar.")
                            time.sleep(min(60, 5 * fallos))
                        puerto = int(c.leer_config()["puerto"])
                        if c.puerto_ocupado(puerto) and not c.servidor_activo():
                            c.log(f"El puerto {puerto} lo usa otra aplicación. Cambia «puerto» en "
                                  f"{c.ga_home() / 'config.json'} (o díselo a Claude) y reinicia el ordenador.")
                        log = open(c.ga_home() / "logs" / "servidor.log", "a", encoding="utf-8")  # noqa: SIM115
                        kw = {"creationflags": 0x08000000} if c.ES_WINDOWS else {}
                        hijo = subprocess.Popen(_orden_servidor(), cwd=str(c.APP_DIR), stdout=log,  # noqa: S603
                                                stderr=log, stdin=subprocess.DEVNULL, **kw)
                        log.close()
                        ajena = False
                        c.log(f"Web local en {c.url_base()} (pid {hijo.pid}).")
                if (c.ga_home() / FLAG_REINICIO).exists():
                    (c.ga_home() / FLAG_REINICIO).unlink(missing_ok=True)
                    c.log("Versión nueva instalada: reinicio para usarla.")
                    _parar_hijo(hijo)
                    return _reinicio()
                # avisos: una vez al día, a partir de la hora elegida (o 1 minuto después de arrancar si ya pasó)
                cfg = c.leer_config()
                av = cfg.get("avisos") or {}
                hoy = date.today().isoformat()
                if av.get("activados", True) and c.leer_estado().get("avisos_ultimo_dia") != hoy and \
                        datetime.now().hour >= int(av.get("hora", 9)) and time.time() - inicio > 60:
                    c.guardar_estado({"avisos_ultimo_dia": hoy})
                    res = avisos(notificar=True)
                    c.log(f"Avisos del día: {len(res.get('avisos', []))} ({res.get('notificados', 0)} notificados)"
                          + (f" · error: {res['error']}" if res.get("error") else "."))
                if time.time() > proxima_revision_claude:
                    proxima_revision_claude = time.time() + 3600
                    hechos = c.reparar_claude_desktop()
                    if hechos:
                        c.log("Conexión con Claude Desktop repuesta: " + ", ".join(hechos))
                if cfg.get("actualizacion_automatica", True) and time.time() > proxima_actualizacion:
                    proxima_actualizacion = time.time() + 24 * 3600
                    res = actualizar(antes_de_instalar=_parar_web if c.ES_WINDOWS else None)
                    c.log("Actualización diaria: " + (res.get("mensaje") or res.get("error") or ""))
            except Exception as exc:  # noqa: BLE001 — un fallo puntual no puede dejar sin web al usuario
                c.log(f"Error en el gestor (sigo en marcha): {exc!r}")
            for _ in range(30):                                   # revisa cada 30 s; responde rápido a «parar»
                if parar["si"]:
                    break
                time.sleep(1)
    finally:
        if parar["si"]:
            # Cierre normal (fin de sesión, «parar»): en el próximo inicio de sesión se vuelve a abrir la web.
            apertura["pendiente"] = False
            try:
                _esperar_apertura_en_curso()
                c.guardar_estado({"web_abierta_en_sesion": 0})
            except OSError:
                pass
        _parar_hijo(hijo)
    return 0


def _parar_hijo(hijo) -> None:
    if hijo is not None and hijo.poll() is None:
        hijo.terminate()
        try:
            hijo.wait(15)
        except subprocess.TimeoutExpired:
            hijo.kill()


def _reiniciarse(gestionado: bool, abrir: bool = False) -> int:
    args = [str(c.venv_python(ventana=False) if c.ES_WINDOWS else c.python_app()),
            str(c.APP_DIR / "local" / "gestor.py"), "arrancar", "--tras-reinicio"] + \
        (["--gestionado"] if gestionado else []) + ([AL_INICIAR] if abrir else [])
    if c.ES_WINDOWS:
        c.lanzar_en_segundo_plano(args)     # el nuevo espera a que este suelte el cerrojo
        return 0
    os.execv(args[0], args)   # mismo proceso (systemd y launchd lo siguen viendo), código nuevo; el cerrojo se suelta
    return 0                  # al hacer exec (los ficheros de Python no se heredan) y lo coge el nuevo


def parar() -> dict:
    if not c.ES_MAC and not c.ES_WINDOWS and autoarranque_instalado().endswith(".service"):
        subprocess.run(["systemctl", "--user", "stop", f"{SERVICIO}.service"], capture_output=True)
    pid = _otro_gestor()
    if pid > 0:
        try:
            if c.ES_WINDOWS:
                subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True,
                               creationflags=0x08000000)
            else:
                os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
        for _ in range(40):
            if not c.gestor_en_marcha():
                break
            time.sleep(0.5)
    return {"parado": not c.servidor_activo(), "gestor_en_marcha": c.gestor_en_marcha()}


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
        "token_github": "guardado" if c.leer_token_github() else "no hace falta (repositorio público)",
        "carpeta_documentos": str(c.carpeta_documentos()), **c.info_equipo(),
    }


def _conectar_claude_desktop(reiniciar: bool) -> None:
    """Pone el MCP en Claude Desktop. Si está abierto, lo cierra antes (con permiso) y lo abre después: lee la
    configuración al arrancar y, si se cambia con él abierto, puede pisarla al cerrarse."""
    cerrado = reiniciar and bool(c.pids_claude_desktop()) and c.cerrar_claude_desktop()
    hechos = c.configurar_claude_desktop()
    c.guardar_config({"claude_desktop": True})
    print("· Claude Desktop: " + (", ".join(hechos) or "no encontrado"))
    if not c.claude_desktop_instalado():
        print("  Claude Desktop no está instalado: descárgalo de https://claude.com/download y tendrá la app conectada.")
    elif cerrado and c.abrir_claude_desktop():
        print("  Claude Desktop reiniciado, con la app ya conectada.")
    else:
        print("  Para que cargue la app: cierra Claude Desktop del todo (si está abierto) y ábrelo.")


def instalar(claude_desktop: bool = True, autoarranque: bool = True, abrir: bool = True,
             reiniciar_claude: bool = False) -> int:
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
        if any((c.APP_DIR / "instance").glob("*.db")):      # reinstalación: copia antes de migrar
            try:
                _flask("db-backup", timeout=300)
            except (OSError, subprocess.SubprocessError):
                pass
        lock = _esperar_cerrojo(c.CERROJO_ACTUALIZACION, 900)   # no migrar a la vez que una actualización
        try:
            up = _flask("db", "upgrade")
        finally:
            if lock is not None:
                lock.soltar()
        if up.returncode != 0:
            raise RuntimeError("No se pudo crear la base de datos:\n" + (up.stderr or up.stdout)[-1500:])
        print("· Base de datos lista.")
        if c.gestor_en_marcha():
            # Reinstalación con la app en marcha: el gestor se reinicia con el código nuevo (si launchd o systemd lo
            # relanzan, el nuevo borra el aviso al arrancar).
            (c.ga_home() / FLAG_REINICIO).write_text(c.ahora(), encoding="utf-8")
        v = c.version_actual()
        c.guardar_estado({"version": v, "instalada": c.ahora()})

        c.progreso_instalacion("Arranque automático", paso=6, total=total + 3)
        # launchd/systemd arrancan el gestor ya: que no abra otra pestaña además de la del instalador, ni más tarde en
        # esta sesión si launchd lo relanza (se marca otra vez después: al pararlo con «bootout» se borra la marca).
        marcar_apertura(sesion=True)
        if autoarranque:
            print("· Arranque al iniciar sesión: " + instalar_autoarranque())
            marcar_apertura(sesion=True)
        if claude_desktop:
            _conectar_claude_desktop(reiniciar_claude)

        c.progreso_instalacion("Arrancando la web local", paso=7, total=total + 3)
        for _ in range(10):                  # systemd o launchd la acaban de lanzar: dales unos segundos
            if c.gestor_en_marcha() or c.servidor_activo() or not autoarranque:
                break
            time.sleep(1)
        ok = c.asegurar_servidor(espera=60)
        print(f"· Web local: {c.url_base()} ({'en marcha' if ok else 'no responde todavía: mira los logs'})")
        if abrir and ok:
            c.abrir_url(c.url_base() + (_ruta_alta() if _sin_cuenta() else "/"))
        c.progreso_instalacion("Terminada", estado="ok", paso=total + 3, total=total + 3, mensaje=(
            f"Gestión Autónomos instalada en {c.APP_DIR} (versión {v}). Web: {c.url_base()}"))
        return 0
    except Exception as exc:  # noqa: BLE001
        c.progreso_instalacion("Error", estado="error", mensaje=str(exc))
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


def _ruta_alta() -> str:
    """Alta de la cuenta con el nombre y el e-mail ya escritos si Claude se los ha pedido antes de instalar."""
    from urllib.parse import urlencode

    datos = {k: os.environ.get(v, "").strip() for k, v in (("nombre", "GA_NOMBRE"), ("email", "GA_EMAIL"))}
    datos = {k: v for k, v in datos.items() if v}
    return "/setup" + ("?" + urlencode(datos) if datos else "")


def _sin_cuenta() -> bool:
    kw = {"creationflags": 0x08000000} if c.ES_WINDOWS else {}
    code = "from app import create_app\nfrom app.models import User\napp=create_app()\n" \
           "with app.app_context(): print(User.query.count())"
    out = subprocess.run([c.python_app(), "-c", code], cwd=str(c.APP_DIR), capture_output=True, text=True,
                         timeout=60, **kw)  # noqa: S603
    return out.stdout.strip().splitlines()[-1:] == ["0"]


def desinstalar() -> dict:
    parar()
    c.guardar_config({"claude_desktop": False})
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
    s.add_argument("--reiniciar-claude", action="store_true", help="si Claude Desktop está abierto, lo reinicia")
    s = sub.add_parser("arrancar")
    s.add_argument("--gestionado", action="store_true", help="lo lanza systemd o launchd")
    s.add_argument("--tras-reinicio", action="store_true", help=argparse.SUPPRESS)
    s.add_argument(AL_INICIAR, dest="al_iniciar", action="store_true", help="abre la web (desde el arranque automático)")
    sub.add_parser("servidor")
    sub.add_parser("parar")
    s = sub.add_parser("actualizar")
    s.add_argument("--comprobar", action="store_true")
    sub.add_parser("descargar")
    s = sub.add_parser("avisos")
    s.add_argument("--notificar", action="store_true")
    sub.add_parser("estado")
    s = sub.add_parser("abrir")
    s.add_argument("ruta", nargs="?", default="/")
    s.add_argument(AL_INICIAR, dest="al_iniciar", action="store_true", help="solo una vez por sesión, si está activado")
    s = sub.add_parser("claude-desktop")
    s.add_argument("--quitar", action="store_true")
    s.add_argument("--esta-abierto", action="store_true", help="solo dice si Claude Desktop está abierto (si/no)")
    s = sub.add_parser("autoarranque")
    s.add_argument("--quitar", action="store_true")
    sub.add_parser("desinstalar")
    a, desconocidos = p.parse_known_args(argv)
    if desconocidos:
        # Los ficheros de arranque pueden llevar opciones de una versión más nueva (p. ej. si se vuelve a una
        # anterior): mejor arrancar sin ellas que no arrancar.
        if a.orden not in ("arrancar", "abrir"):
            p.error("opciones desconocidas: " + " ".join(desconocidos))
        c.log("Opciones desconocidas (se ignoran): " + " ".join(desconocidos))

    if a.orden == "instalar":
        return instalar(not a.sin_claude_desktop, not a.sin_autoarranque, not a.no_abrir, a.reiniciar_claude)
    if a.orden == "arrancar":
        return arrancar(a.gestionado, a.tras_reinicio, a.al_iniciar)
    if a.orden == "descargar":
        return descargar()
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
    elif a.orden == "abrir" and a.al_iniciar:
        # Entrada del escritorio en Linux con systemd: espera a la web que arranca el servicio y la abre.
        if debe_abrir_al_iniciar(False):
            abrir_al_iniciar(espera=900, lanzar_si_no_responde=True)
    elif a.orden == "abrir":
        ok = c.asegurar_servidor()
        ruta = a.ruta if a.ruta.startswith("/") else "/" + a.ruta
        print(c.url_base() + ruta if ok and c.abrir_url(c.url_base() + ruta) else "No se pudo abrir la web local.")
    elif a.orden == "claude-desktop" and a.esta_abierto:
        print("si" if c.pids_claude_desktop() else "no")
    elif a.orden == "claude-desktop":
        c.guardar_config({"claude_desktop": not a.quitar})
        print("\n".join(c.configurar_claude_desktop(quitar=a.quitar)) or "Nada que cambiar.")
    elif a.orden == "autoarranque":
        print("\n".join(quitar_autoarranque()) if a.quitar else instalar_autoarranque())
    elif a.orden == "desinstalar":
        _salida(desinstalar(), True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
