"""Piezas comunes de la instalación local. Solo biblioteca estándar: el actualizador y el arranque tienen que
funcionar aunque la aplicación (o sus dependencias) estén rotas a mitad de una actualización.

Dónde está cada cosa
    APP_DIR                  el código (repositorio clonado). Los datos de la app siguen en APP_DIR/instance
                             (base de datos, documentos y copias) y la configuración en APP_DIR/.env.
    GA_HOME (~/.gestion-autonomos)
        config.json          puerto, rama, actualización automática, avisos, carpeta de documentos
        credenciales.json    token de GitHub de solo lectura (permisos 600) para descargar actualizaciones
        estado.json          versión, última comprobación, avisos ya notificados…
        instalacion.json     progreso de la instalación (lo lee la extensión de Claude Desktop)
        logs/                gestor.log, servidor.log, instalacion.log
"""
from __future__ import annotations

import base64
import json
import os
import platform
import shutil
import socket
import subprocess
import sys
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
    "avisos": {"activados": True, "dias_antes": 2, "hora": 9},
    "carpeta_documentos": "",       # vacío = <Documentos>/Gestión Autónomos
    "usuario_email": "",            # vacío = el primer administrador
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


def _escribir_json(path: Path, data, privado: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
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
    cfg = _mezclar(leer_config(), cambios)
    _escribir_json(ga_home() / "config.json", cfg)
    return cfg


def leer_token_github() -> str:
    return (os.environ.get("GA_GITHUB_TOKEN") or _leer_json(ga_home() / "credenciales.json", {}).get("github_token")
            or "").strip()


def guardar_token_github(token: str) -> None:
    data = _leer_json(ga_home() / "credenciales.json", {})
    data["github_token"] = token.strip()
    _escribir_json(ga_home() / "credenciales.json", data, privado=True)


def leer_estado() -> dict:
    return _leer_json(ga_home() / "estado.json", {})


def guardar_estado(cambios: dict) -> dict:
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


def servidor_activo(timeout: float = 1.5) -> bool:
    """¿Responde la web local? (una conexión TCP no basta: otra aplicación podría usar el puerto)."""
    try:
        with urllib.request.urlopen(url_base() + "/favicon.ico", timeout=timeout) as r:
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


def lanzar_en_segundo_plano(args: list[str], log_name: str = "gestor.log") -> None:
    """Arranca un proceso que sobrevive a quien lo lanza (Claude Desktop, la terminal del instalador…)."""
    carpeta = ga_home() / "logs"
    carpeta.mkdir(parents=True, exist_ok=True)
    out = open(carpeta / log_name, "a", encoding="utf-8")  # noqa: SIM115 — lo hereda el proceso hijo
    kw: dict = {"stdin": subprocess.DEVNULL, "stdout": out, "stderr": out, "cwd": str(APP_DIR)}
    if ES_WINDOWS:
        kw["creationflags"] = 0x00000008 | 0x00000200 | 0x08000000   # DETACHED, NEW_GROUP, NO_WINDOW
    else:
        kw["start_new_session"] = True
    subprocess.Popen(args, **kw)  # noqa: S603


def gestor_en_marcha() -> bool:
    try:
        return pid_vivo(int((ga_home() / "gestor.pid").read_text().strip()))
    except (OSError, ValueError):
        return False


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


def notificar(titulo: str, texto: str) -> bool:
    """Notificación del sistema (centro de notificaciones de macOS, Windows o el escritorio de Linux)."""
    try:
        if ES_MAC:
            esc = lambda s: s.replace("\\", "\\\\").replace('"', '\\"')  # noqa: E731
            subprocess.run(["osascript", "-e", f'display notification "{esc(texto)}" with title "{esc(titulo)}" '
                            f'sound name "Glass"'], timeout=15, check=True, capture_output=True)
            return True
        if ES_WINDOWS:
            script = (
                "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, "
                "ContentType = WindowsRuntime] > $null;"
                "$t = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent("
                "[Windows.UI.Notifications.ToastTemplateType]::ToastText02);"
                "$x = $t.GetElementsByTagName('text');"
                f"$x.Item(0).AppendChild($t.CreateTextNode({_ps_texto(titulo)})) > $null;"
                f"$x.Item(1).AppendChild($t.CreateTextNode({_ps_texto(texto)})) > $null;"
                "$app = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe';"
                "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($app).Show("
                "[Windows.UI.Notifications.ToastNotification]::new($t))")
            r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                               timeout=30, capture_output=True, creationflags=0x08000000)
            if r.returncode == 0:
                return True
            subprocess.Popen(["mshta.exe", "javascript:alert(" + json.dumps(titulo + "\n\n" + texto) + ");close()"])  # noqa: S603,S607
            return True
        if shutil.which("notify-send"):
            subprocess.run(["notify-send", "-a", "Gestión Autónomos", "-i", str(APP_DIR / "app" / "static" / "img"
                                                                                  / "icon-192.png"), titulo, texto],
                           timeout=15, check=True, capture_output=True)
            return True
    except (OSError, subprocess.SubprocessError):
        pass
    return False


# --- Git (actualizaciones) ----------------------------------------------------------------------------------------
def git_args_autenticacion() -> list[str]:
    """Cabecera temporal con el token de GitHub (no queda en .git/config)."""
    token = leer_token_github()
    if not token:
        return []
    basic = base64.b64encode(f"x-access-token:{token}".encode()).decode()
    return ["-c", f"http.https://github.com/.extraheader=AUTHORIZATION: basic {basic}"]


def git(*args: str, autenticado: bool = False, timeout: int = 180) -> subprocess.CompletedProcess:
    cmd = ["git", *(git_args_autenticacion() if autenticado else []), "-C", str(APP_DIR), *args]
    kw = {"creationflags": 0x08000000} if ES_WINDOWS else {}
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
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


def configurar_claude_desktop(quitar: bool = False) -> list[str]:
    """Añade (o quita) el servidor MCP local en la configuración de Claude Desktop. Guarda copia (.bak)."""
    hechos = []
    rutas = rutas_config_claude_desktop()
    for i, path in enumerate(rutas):
        if not path.parent.exists() and (quitar or i > 0):
            continue    # la de la Store solo si existe; al quitar, solo donde haya algo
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
