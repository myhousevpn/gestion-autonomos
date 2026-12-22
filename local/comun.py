"""Piezas comunes de la instalación local. Solo biblioteca estándar: el actualizador y el arranque tienen que
funcionar aunque la aplicación (o sus dependencias) estén rotas a mitad de una actualización.

Dónde está cada cosa
    APP_DIR                  el código (repositorio clonado). Los datos de la app siguen en APP_DIR/instance
                             (base de datos, documentos y copias) y la configuración en APP_DIR/.env.
    GA_HOME (~/.gestion-autonomos)
        config.json          puerto, rama, actualización automática, avisos, carpeta de documentos
        credenciales.json    solo con una copia privada del repositorio: token de GitHub de solo lectura (permisos 600)
        estado.json          versión, última comprobación, avisos ya notificados…
        instalacion.json     progreso de la instalación (lo lee la extensión de Claude Desktop)
        logs/                gestor.log, servidor.log, instalacion.log, salida.log (errores imprevistos)
"""
from __future__ import annotations

import base64
import json
import os
import platform
import re
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from datetime import datetime
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
REPO_URL = "https://github.com/myhousevpn/gestion-autonomos.git"
PUERTO_POR_DEFECTO = 8710          # 5000 lo ocupa AirPlay en macOS
NOMBRE_MCP = "gestion-autonomos"
SISTEMA = platform.system()        # Darwin | Linux | Windows
ES_WINDOWS = SISTEMA == "Windows"
ES_MAC = SISTEMA == "Darwin"

CONFIG_POR_DEFECTO = {
    "puerto": PUERTO_POR_DEFECTO,
    "repo": REPO_URL,
    "rama": "main",
    "actualizacion_automatica": True,
    "abrir_al_iniciar": True,       # abrir la web en el navegador al encender el ordenador (iniciar sesión)
    "avisos": {"activados": True, "dias_antes": 2, "hora": 9},
    "carpeta_documentos": "",       # vacío = <Documentos>/Gestión Autónomos
    "usuario_email": "",            # vacío = el primer administrador
    "claude_desktop": False,        # True = el MCP lo pone el instalador en Claude Desktop (no la extensión)
}


def ga_home() -> Path:
    return Path(os.environ.get("GA_HOME") or Path.home() / ".gestion-autonomos").expanduser()


def ga_home_personalizado() -> bool:
    """¿Se usa una carpeta de configuración distinta de ~/.gestion-autonomos? (hay que pasarla a quien arranque)."""
    return ga_home().resolve() != (Path.home() / ".gestion-autonomos").resolve()


def _leer_json(path: Path, defecto):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return defecto


_ESCRITURA = threading.RLock()   # el gestor escribe estado.json desde dos hilos (avisos y abrir la web)


def _escribir_json(path: Path, data, privado: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f".{os.getpid()}.{threading.get_ident()}.tmp")
    modo = 0o600 if privado else 0o644
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, modo)   # privado: 600 desde el primer byte
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(data, ensure_ascii=False, indent=2))
    if privado and not ES_WINDOWS:
        os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def _mezclar(base: dict, extra: dict) -> dict:
    out = dict(base)
    for k, v in (extra or {}).items():
        out[k] = _mezclar(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


# --- Configuración, credenciales y estado ------------------------------------------------------------------------
def leer_config() -> dict:
    return _mezclar(CONFIG_POR_DEFECTO, _leer_json(ga_home() / "config.json", {}))


def guardar_config(cambios: dict) -> dict:
    with _ESCRITURA:
        cfg = _mezclar(leer_config(), cambios)
        _escribir_json(ga_home() / "config.json", cfg)
    return cfg


def token_github_guardado() -> str:
    return (_leer_json(ga_home() / "credenciales.json", {}).get("github_token") or "").strip()


def _token_en_entorno() -> str:
    t = (os.environ.get("GA_GITHUB_TOKEN") or "").strip()
    return "" if "${" in t else t          # Claude Desktop puede dejar el marcador sin sustituir


def leer_token_github() -> str:
    """Manda el guardado (credenciales.json): lo actualizan el instalador y el MCP local con el de la extensión, así
    que es el más reciente. El de la variable de entorno solo sirve si no hay ninguno guardado (un proceso puede
    haber heredado uno antiguo)."""
    return token_github_guardado() or _token_en_entorno()


def guardar_token_github(token: str) -> None:
    data = _leer_json(ga_home() / "credenciales.json", {})
    data["github_token"] = token.strip()
    _escribir_json(ga_home() / "credenciales.json", data, privado=True)


def sincronizar_token_github() -> bool:
    """La extensión de Claude Desktop pasa el token de sus ajustes en GA_GITHUB_TOKEN. Si el usuario lo ha cambiado
    allí, se guarda para que las actualizaciones automáticas (que no pasan por Claude) usen el nuevo."""
    nuevo = _token_en_entorno()
    if not nuevo or nuevo == token_github_guardado():
        return False
    guardar_token_github(nuevo)
    return True


def leer_estado() -> dict:
    return _leer_json(ga_home() / "estado.json", {})


def guardar_estado(cambios: dict) -> dict:
    with _ESCRITURA:
        est = _mezclar(leer_estado(), cambios)
        _escribir_json(ga_home() / "estado.json", est)
    return est


def progreso_instalacion(fase: str, estado: str = "en_curso", mensaje: str = "", paso: int = 0,
                         total: int = 0) -> None:
    """Lo lee la extensión de Claude Desktop para contar al usuario cómo va la instalación."""
    _escribir_json(ga_home() / "instalacion.json", {
        "fase": fase, "estado": estado, "mensaje": mensaje, "paso": paso, "total": total,
        "actualizado": ahora()})


def ahora() -> str:
    return datetime.now().isoformat(timespec="seconds")


def log(mensaje: str, fichero: str = "gestor.log") -> None:
    linea = f"[{ahora()}] {mensaje}"
    print(linea, file=sys.stderr, flush=True)
    try:
        carpeta = ga_home() / "logs"
        carpeta.mkdir(parents=True, exist_ok=True)
        path = carpeta / fichero
        if path.exists() and path.stat().st_size > 2_000_000:      # rota a partir de 2 MB
            os.replace(path, path.with_suffix(".log.1"))
        with path.open("a", encoding="utf-8") as fh:
            fh.write(linea + "\n")
    except OSError:
        pass


# --- Rutas --------------------------------------------------------------------------------------------------------
def venv_python(ventana: bool = True) -> Path:
    """Python del entorno virtual de la app (pythonw en Windows si no debe abrir ventana)."""
    if ES_WINDOWS:
        return APP_DIR / ".venv" / "Scripts" / ("python.exe" if ventana else "pythonw.exe")
    return APP_DIR / ".venv" / "bin" / "python"


def python_app() -> str:
    py = venv_python()
    return str(py) if py.exists() else sys.executable


def carpeta_documentos() -> Path:
    """Donde se guardan los ficheros que el asistente descarga (modelos para la AEAT, PDF, copias…)."""
    elegida = (leer_config().get("carpeta_documentos") or "").strip()
    if elegida:
        return Path(elegida).expanduser()
    docs = Path.home() / "Documents"
    if SISTEMA == "Linux" and shutil.which("xdg-user-dir"):
        try:
            out = subprocess.run(["xdg-user-dir", "DOCUMENTS"], capture_output=True, text=True, timeout=5).stdout
            if out.strip() and Path(out.strip()) != Path.home():
                docs = Path(out.strip())
        except (OSError, subprocess.SubprocessError):
            pass
    return docs / "Gestión Autónomos"


def carpetas_de_usuario() -> dict[str, Path]:
    home = Path.home()
    out = {"descargas": home / "Downloads", "escritorio": home / "Desktop", "documentos": home / "Documents",
           "gestion_autonomos": carpeta_documentos()}
    if SISTEMA == "Linux" and shutil.which("xdg-user-dir"):
        for clave, xdg in (("descargas", "DOWNLOAD"), ("escritorio", "DESKTOP"), ("documentos", "DOCUMENTS")):
            try:
                p = subprocess.run(["xdg-user-dir", xdg], capture_output=True, text=True, timeout=5).stdout.strip()
                if p and Path(p) != home:
                    out[clave] = Path(p)
            except (OSError, subprocess.SubprocessError):
                pass
    return out


# --- Servidor -----------------------------------------------------------------------------------------------------
def url_base() -> str:
    return f"http://127.0.0.1:{int(leer_config()['puerto'])}"


_SIN_PROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # 127.0.0.1 nunca va por un proxy


def servidor_activo(timeout: float = 1.5) -> bool:
    """¿Responde la web local? (una conexión TCP no basta: otra aplicación podría usar el puerto)."""
    try:
        with _SIN_PROXY.open(url_base() + "/favicon.ico", timeout=timeout) as r:
            return r.status < 500
    except Exception:  # noqa: BLE001
        return False


def puerto_ocupado(puerto: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", puerto)) == 0


def pid_vivo(pid: int) -> bool:
    if pid <= 0:
        return False
    if ES_WINDOWS:
        try:
            out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True,
                                 timeout=10, creationflags=0x08000000).stdout
            return str(pid) in out
        except (OSError, subprocess.SubprocessError):
            return False
    try:
        os.kill(pid, 0)
        return True
    except PermissionError:
        return True
    except OSError:
        return False


class Cerrojo:
    """Cerrojo del sistema operativo sobre un fichero de GA_HOME (flock en macOS y Linux, msvcrt en Windows).
    Lo suelta el sistema si el proceso muere: nunca queda «abandonado» ni se confunde con otro proceso que haya
    heredado un PID antiguo. Como contexto: ``with Cerrojo("x.lock") as c`` da None si lo tiene otro proceso."""

    def __init__(self, nombre: str):
        self.path = ga_home() / nombre
        self._fh = None

    def adquirir(self) -> bool:
        if self._fh is not None:
            return True
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fh = open(self.path, "a+b")  # noqa: SIM115
        try:
            if ES_WINDOWS:
                import msvcrt

                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            fh.close()
            return False
        self._fh = fh
        return True

    def soltar(self) -> None:
        fh, self._fh = self._fh, None
        if fh is None:
            return
        try:
            if ES_WINDOWS:
                import msvcrt

                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        finally:
            fh.close()

    def __enter__(self):
        return self if self.adquirir() else None

    def __exit__(self, *exc):
        self.soltar()


def cerrojo_ocupado(nombre: str) -> bool:
    """¿Tiene otro proceso ese cerrojo?"""
    prueba = Cerrojo(nombre)
    if prueba.adquirir():
        prueba.soltar()
        return False
    return True


CERROJO_GESTOR = "gestor.lock"            # lo tiene el gestor (arrancar) mientras está en marcha
CERROJO_ACTUALIZACION = "actualizando.lock"
CERROJO_APERTURA = "abriendo.lock"         # abrir la web al iniciar sesión: una sola pestaña aunque lo intenten dos


def lanzar_en_segundo_plano(args: list[str], log_name: str = "salida.log") -> None:
    """Arranca un proceso que sobrevive a quien lo lanza (Claude Desktop, la terminal del instalador…). Su salida va a
    logs/salida.log (los mensajes del gestor ya los escribe log() en gestor.log: así no salen dos veces)."""
    carpeta = ga_home() / "logs"
    carpeta.mkdir(parents=True, exist_ok=True)
    out = open(carpeta / log_name, "a", encoding="utf-8")  # noqa: SIM115 — lo hereda el proceso hijo
    env = {k: v for k, v in os.environ.items() if k != "GA_GITHUB_TOKEN"}   # el token se lee de credenciales.json
    kw: dict = {"stdin": subprocess.DEVNULL, "stdout": out, "stderr": out, "cwd": str(APP_DIR), "env": env}
    if ES_WINDOWS:
        kw["creationflags"] = 0x00000008 | 0x00000200 | 0x08000000   # DETACHED, NEW_GROUP, NO_WINDOW
    else:
        kw["start_new_session"] = True
    subprocess.Popen(args, **kw)  # noqa: S603


def gestor_en_marcha() -> bool:
    return cerrojo_ocupado(CERROJO_GESTOR)


def arranque_del_sistema() -> float | None:
    """Momento (epoch) en que se encendió el ordenador, o None si no se sabe."""
    try:
        if ES_WINDOWS:
            import ctypes

            tick = ctypes.windll.kernel32.GetTickCount64  # type: ignore[attr-defined]
            tick.restype = ctypes.c_uint64                # sin esto ctypes lo corta a 32 bits (≈ 25 días)
            return time.time() - tick() / 1000
        if ES_MAC:
            out = subprocess.run(["sysctl", "-n", "kern.boottime"], capture_output=True, text=True, timeout=10).stdout
            m = re.search(r"sec\s*=\s*(\d+)", out)
            return float(m.group(1)) if m else None
        for ln in Path("/proc/stat").read_text().splitlines():
            if ln.startswith("btime "):
                return float(ln.split()[1])
    except (OSError, ValueError, AttributeError, subprocess.SubprocessError):
        pass
    return None


def asegurar_servidor(espera: float = 40) -> bool:
    """Si la web local no responde, arranca el gestor (servidor + actualizaciones + avisos) y espera a que responda.
    Si el gestor ya está en marcha (lo acaba de lanzar systemd o launchd), solo espera."""
    if servidor_activo():
        return True
    if not gestor_en_marcha():
        lanzar_en_segundo_plano([str(venv_python(ventana=False) if venv_python(False).exists() else python_app()),
                                 str(APP_DIR / "local" / "gestor.py"), "arrancar"])
    fin = time.time() + espera
    while time.time() < fin:
        time.sleep(1)
        if servidor_activo():
            return True
    return False


# --- Escritorio: navegador, carpetas y notificaciones --------------------------------------------------------------
def abrir_url(url: str) -> bool:
    import webbrowser

    try:
        return bool(webbrowser.open(url, new=2))
    except Exception:  # noqa: BLE001
        return False


def abrir_carpeta(path: Path) -> bool:
    path = Path(path)
    try:
        if ES_WINDOWS:
            os.startfile(str(path))  # type: ignore[attr-defined]  # noqa: S606
        elif ES_MAC:
            subprocess.Popen(["open", str(path)])  # noqa: S603,S607
        else:
            subprocess.Popen(["xdg-open", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)  # noqa: S603,S607
        return True
    except OSError:
        return False


def _ps_texto(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def toast_windows_xml(titulo: str, texto: str, url: str | None = None) -> str:
    """Notificación de Windows. Con url, al pulsarla Windows abre ese enlace en el navegador (activación por
    protocolo: funciona sin que la app esté empaquetada)."""
    from xml.sax.saxutils import escape

    def e(t: str) -> str:   # sin comillas dobles: Windows PowerShell 5.1 las estropea al recibir el script
        return escape(t, {'"': "&quot;", "'": "&apos;", "\n": "&#10;"})   # ni saltos de línea en la orden

    activacion = f" activationType='protocol' launch='{e(url)}'" if url else ""
    return (f"<toast{activacion}><visual><binding template='ToastGeneric'><text>{e(titulo)}</text>"
            f"<text>{e(texto)}</text></binding></visual></toast>")


def _notificar_windows(titulo: str, texto: str, url: str | None) -> bool:
    script = (
        "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, "
        "ContentType = WindowsRuntime] > $null;"
        "[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] > $null;"
        "$x = New-Object Windows.Data.Xml.Dom.XmlDocument;"
        f"$x.LoadXml({_ps_texto(toast_windows_xml(titulo, texto, url))});"
        "$app = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe';"
        "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($app).Show("
        "[Windows.UI.Notifications.ToastNotification]::new($x))")
    r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                       timeout=30, capture_output=True, creationflags=0x08000000)
    if r.returncode == 0:
        return True
    # Sin notificaciones modernas: ventana de aviso; «Aceptar» abre la app
    js = (f"javascript:if(confirm({json.dumps(titulo + chr(10) + chr(10) + texto)}))"
          + (f"new ActiveXObject('WScript.Shell').Run({json.dumps(url)});" if url else "") + "close()")
    subprocess.Popen(["mshta.exe", js])  # noqa: S603,S607
    return True


def aviso_mac_con_boton(titulo: str, texto: str) -> bool:
    """macOS no deja que la notificación de un script abra un enlace (al pulsarla se abre el Editor de Scripts), así
    que el aviso es una ventanita con el botón «Abrir la app». Devuelve True si el usuario lo pulsa. Bloquea hasta
    que contesta (o 30 minutos): se llama desde un proceso aparte."""
    esc = lambda t: t.replace("\\", "\\\\").replace('"', '\\"')  # noqa: E731
    script = (f'display alert "{esc(titulo)}" message "{esc(texto)}" buttons {{"Más tarde", "Abrir la app"}} '
              f'default button "Abrir la app" giving up after 1800')
    r = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=1900)
    return "button returned:Abrir la app" in (r.stdout or "") and "gave up:true" not in (r.stdout or "")


def _icono() -> str:
    return str(APP_DIR / "app" / "static" / "img" / "icon-192.png")


def notify_send_admite_acciones() -> bool:
    try:
        ayuda = subprocess.run(["notify-send", "--help"], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return "--action" in ayuda and "--wait" in ayuda


def aviso_linux_con_accion(titulo: str, texto: str) -> bool:
    """Notificación de escritorio que, al pulsarla (o su botón «Abrir la app»), devuelve True. Bloquea hasta que
    se pulsa o se cierra: se llama desde un proceso aparte. Sin soporte de acciones, notificación normal."""
    base = ["notify-send", "-a", "Gestión Autónomos", "-i", _icono()]
    if not notify_send_admite_acciones():
        subprocess.run([*base, titulo, texto], timeout=15, check=False, capture_output=True)
        return False
    r = subprocess.run([*base, "--action=default=Abrir la app", "--action=abrir=Abrir la app", "--wait",
                        titulo, texto], capture_output=True, text=True, timeout=12 * 3600)
    return (r.stdout or "").strip() in {"default", "abrir"}


def notificar(titulo: str, texto: str, url: str | None = None) -> bool:
    """Aviso del sistema (Windows, macOS o el escritorio de Linux). Con url, al pulsarlo se abre ese enlace (la web
    local). En macOS y Linux eso exige esperar al clic: lo hace un proceso aparte (local/aviso_clic.py) para no
    bloquear a quien avisa."""
    try:
        if ES_WINDOWS:
            return _notificar_windows(titulo, texto, url)
        if not ES_MAC and not shutil.which("notify-send"):
            return False
        if url:
            lanzar_en_segundo_plano([sys.executable, str(APP_DIR / "local" / "aviso_clic.py"), titulo, texto, url])
            return True
        if ES_MAC:
            esc = lambda t: t.replace("\\", "\\\\").replace('"', '\\"')  # noqa: E731
            subprocess.run(["osascript", "-e", f'display notification "{esc(texto)}" with title "{esc(titulo)}" '
                            f'sound name "Glass"'], timeout=15, check=True, capture_output=True)
            return True
        subprocess.run(["notify-send", "-a", "Gestión Autónomos", "-i", _icono(), titulo, texto],
                       timeout=15, check=True, capture_output=True)
        return True
    except (OSError, subprocess.SubprocessError):
        return False


# --- Git (actualizaciones) ----------------------------------------------------------------------------------------
def git_env_autenticacion() -> dict[str, str]:
    """El repositorio es público y no hace falta token: solo lo usa quien instala desde una copia privada.
    Cabecera con el token de GitHub para una sola orden de git. Va en variables de entorno (git 2.31+), no en la
    línea de órdenes, para que otros usuarios del equipo no la vean con «ps»; tampoco queda en .git/config."""
    token = leer_token_github()
    if not token:
        return {}
    basic = base64.b64encode(f"x-access-token:{token}".encode()).decode()
    return {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "http.https://github.com/.extraheader",
            "GIT_CONFIG_VALUE_0": f"AUTHORIZATION: basic {basic}"}


_GIT_VERSION: list[tuple[int, int]] = []


def _git_admite_config_en_entorno() -> bool:
    """GIT_CONFIG_COUNT existe desde git 2.31 (2021). Con uno más antiguo la cabecera va con «-c»."""
    if not _GIT_VERSION:
        try:
            out = subprocess.run(["git", "--version"], capture_output=True, text=True, timeout=20,
                                 **({"creationflags": 0x08000000} if ES_WINDOWS else {})).stdout
            m = re.search(r"(\d+)\.(\d+)", out)
            _GIT_VERSION.append((int(m.group(1)), int(m.group(2))) if m else (0, 0))
        except (OSError, subprocess.SubprocessError):
            _GIT_VERSION.append((0, 0))
    return _GIT_VERSION[0] >= (2, 31)


def git(*args: str, autenticado: bool = False, timeout: int = 180) -> subprocess.CompletedProcess:
    extra_env: dict[str, str] = {}
    extra_args: list[str] = []
    if autenticado:
        extra_env = git_env_autenticacion()
        if extra_env and not _git_admite_config_en_entorno():
            extra_args = ["-c", f"{extra_env['GIT_CONFIG_KEY_0']}={extra_env['GIT_CONFIG_VALUE_0']}"]
            extra_env = {}
    cmd = ["git", *extra_args, "-C", str(APP_DIR), *args]
    kw = {"creationflags": 0x08000000} if ES_WINDOWS else {}
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", **extra_env)
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env, **kw)  # noqa: S603


def version_actual() -> str:
    try:
        r = git("rev-parse", "--short", "HEAD", timeout=20)
        return r.stdout.strip() if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


# --- Claude Desktop -----------------------------------------------------------------------------------------------
def rutas_config_claude_desktop() -> list[Path]:
    """claude_desktop_config.json de cada instalación de Claude Desktop que haya en el equipo."""
    home = Path.home()
    if ES_MAC:
        return [home / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json"]
    if ES_WINDOWS:
        rutas = [Path(os.environ.get("APPDATA") or home / "AppData" / "Roaming") / "Claude"
                 / "claude_desktop_config.json"]
        # Claude Desktop instalado desde la Microsoft Store (MSIX) guarda su AppData virtualizado aquí:
        paquetes = Path(os.environ.get("LOCALAPPDATA") or home / "AppData" / "Local") / "Packages"
        if paquetes.is_dir():
            for p in paquetes.glob("Claude_*"):
                rutas.append(p / "LocalCache" / "Roaming" / "Claude" / "claude_desktop_config.json")
        return rutas
    return [Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config") / "Claude" / "claude_desktop_config.json"]


def entrada_mcp() -> dict:
    entry = {"command": str(venv_python()), "args": [str(APP_DIR / "local" / "mcp_local.py")]}
    if ga_home_personalizado():
        entry["env"] = {"GA_HOME": str(ga_home())}
    return entry


def claude_desktop_instalado() -> bool:
    """¿Está Claude Desktop en este equipo? (no vale mirar su carpeta de configuración: la puede crear el instalador)."""
    home = Path.home()
    if ES_MAC:
        return any((base / "Claude.app").exists() for base in (Path("/Applications"), home / "Applications"))
    if ES_WINDOWS:
        base = Path(os.environ.get("LOCALAPPDATA") or home / "AppData" / "Local")
        return (base / "AnthropicClaude").is_dir() or any((base / "Packages").glob("Claude_*"))
    return bool(shutil.which("claude-desktop"))


# La aplicación de escritorio y Claude Code comparten nombre de proceso («claude»): se distinguen por la ruta. En
# Windows, Claude Desktop vive en WindowsApps\Claude_… (instalador actual y Store) o en AnthropicClaude (el antiguo).
_PS_CLAUDE = ("Get-Process -Name claude -ErrorAction SilentlyContinue | Where-Object { $_.Path -like "
              "'*\\WindowsApps\\Claude_*' -or $_.Path -like '*\\AnthropicClaude\\*' }")


def _powershell(orden: str, timeout: int = 40) -> str:
    try:
        return subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", orden],
                              capture_output=True, text=True, timeout=timeout, creationflags=0x08000000).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def pids_claude_desktop() -> list[int]:
    """Procesos de la aplicación Claude Desktop abiertos ahora (en Linux no se mira: se pide reiniciarla a mano)."""
    if ES_WINDOWS:
        out = _powershell(_PS_CLAUDE + " | ForEach-Object { $_.Id }")
        return [int(x) for x in out.split() if x.isdigit()]
    if ES_MAC:
        try:
            out = subprocess.run(["ps", "-axo", "pid=,comm="], capture_output=True, text=True, timeout=10).stdout
        except (OSError, subprocess.SubprocessError):
            return []
        filas = (ln.strip().split(None, 1) for ln in out.splitlines() if ln.strip())
        return [int(f[0]) for f in filas if len(f) == 2 and f[1].endswith("/Claude.app/Contents/MacOS/Claude")]
    return []


def cerrar_claude_desktop(espera: float = 20) -> bool:
    """Cierra Claude Desktop del todo (cerrar su ventana no basta: sigue en la bandeja o en el Dock). Devuelve True si
    ya no está abierto. Solo con el permiso del usuario: lo pregunta el instalador."""
    if ES_WINDOWS:
        _powershell(_PS_CLAUDE + " | Stop-Process -Force -ErrorAction SilentlyContinue")
    else:
        for pid in pids_claude_desktop():
            try:
                os.kill(pid, signal.SIGTERM)       # cierre ordenado, como «Salir»
            except OSError:
                pass
    fin = time.time() + espera
    while pids_claude_desktop():
        if time.time() > fin:
            return False
        time.sleep(0.5)
    return True


def abrir_claude_desktop() -> bool:
    try:
        if ES_MAC:
            return subprocess.run(["open", "-a", "Claude"], capture_output=True, timeout=20).returncode == 0
        if ES_WINDOWS:
            return "abierto" in _powershell(
                "$a = Get-StartApps | Where-Object { $_.Name -eq 'Claude' } | Select-Object -First 1; "
                "if ($a) { Start-Process ('shell:AppsFolder\\' + $a.AppID); 'abierto' }")
    except (OSError, subprocess.SubprocessError):
        pass
    return False


def reparar_claude_desktop() -> list[str]:
    """Vuelve a poner el MCP si la configuración de Claude Desktop se ha quedado sin la sección «mcpServers»: pasa si
    Claude Desktop se instala después que la app, o si reescribe el fichero sin ella. Si la sección está y el
    servidor no, es que el usuario lo ha quitado: se respeta. Solo si lo puso el instalador (no la extensión)."""
    if not leer_config().get("claude_desktop"):
        return []
    faltan = []
    for path in rutas_config_claude_desktop():
        if path.parent.exists():
            data = _leer_json(path, {}) if path.exists() else {}
            if isinstance(data, dict) and "mcpServers" not in data:
                faltan.append(path)
    return configurar_claude_desktop(rutas=faltan) if faltan else []


def configurar_claude_desktop(quitar: bool = False, rutas: list[Path] | None = None) -> list[str]:
    """Añade (o quita) el servidor MCP local en la configuración de Claude Desktop. Guarda copia (.bak)."""
    hechos = []
    rutas = rutas_config_claude_desktop() if rutas is None else rutas
    for i, path in enumerate(rutas):
        if not path.parent.exists() and (quitar or i > 0 or (SISTEMA == "Linux" and not claude_desktop_instalado())):
            continue    # la de la Store solo si existe; en Linux, solo si hay Claude Desktop; al quitar, donde haya
        data = {}
        if path.exists():
            raw = path.read_text(encoding="utf-8-sig").strip()
            try:
                data = json.loads(raw) if raw else {}
            except ValueError:
                hechos.append(f"{path}: no es un JSON válido; no lo toco (añade la entrada a mano).")
                continue
            shutil.copy2(path, path.with_suffix(".json.bak"))
        servers = data.setdefault("mcpServers", {})
        if quitar:
            if servers.pop(NOMBRE_MCP, None) is None:
                continue
        else:
            servers[NOMBRE_MCP] = entrada_mcp()
        _escribir_json(path, data)
        hechos.append(str(path))
    return hechos


def info_equipo() -> dict:
    return {"sistema": SISTEMA, "version_sistema": platform.release(), "python": platform.python_version(),
            "carpeta_app": str(APP_DIR), "carpeta_config": str(ga_home())}
