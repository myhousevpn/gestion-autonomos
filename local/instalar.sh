#!/usr/bin/env bash
# =============================================================================
#  Gestión Autónomos · Instalación LOCAL (macOS y Linux)
# =============================================================================
#
#  Instala la aplicación en tu ordenador, para ti solo:
#    1. Comprueba git y Python 3.10+ (si falta Python, instala uno propio con «uv», sin permisos de administrador;
#       si falta git en macOS, abre la ventana de Apple para instalar las herramientas: solo hay que aceptar).
#    2. Descarga la aplicación desde GitHub (o la actualiza si ya estaba).
#    3. Crea el entorno de Python e instala las dependencias.
#    4. Configura la web local (http://127.0.0.1:8710), la base de datos, el arranque automático al iniciar sesión
#       (busca actualizaciones, arranca la web y lanza los avisos de plazos) y el MCP en Claude Desktop.
#    5. Abre el navegador para que crees tu cuenta. Después, en Claude Desktop: «Empieza con Gestión Autónomos».
#
#  CÓMO SE USA: copia y pega esta línea en la Terminal
#    curl -fsSL https://raw.githubusercontent.com/myhousevpn/gestion-autonomos/main/local/instalar.sh -o /tmp/instalar-ga.sh && bash /tmp/instalar-ga.sh
#  Desde una copia del repositorio: bash local/instalar.sh
#  o lo lanza la extensión de Claude Desktop (local/claude-extension), sin preguntas.
#
#  VARIABLES (opcionales)
#    GA_DIR              carpeta de la aplicación (por defecto ~/gestion-autonomos)
#    GA_REPO_URL         otro repositorio (por ejemplo, tu «fork»)
#    GA_GITHUB_TOKEN     solo si ese repositorio es privado: token de GitHub de solo lectura. Se guarda con permisos
#                        600 en ~/.gestion-autonomos/credenciales.json para las actualizaciones automáticas.
#    GA_RAMA             rama de GitHub (main)          GA_PUERTO      puerto de la web local (8710)
#    GA_DIAS_AVISO       días de antelación de los avisos (2)
#    GA_DESDE_EXTENSION  1 = lo lanza la extensión de Claude Desktop (no toca claude_desktop_config.json)
#    GA_NO_INTERACTIVO   1 = no preguntar nada
#    GA_NO_ABRIR         1 = no abrir el navegador al terminar
#    GA_NOMBRE, GA_EMAIL nombre y e-mail para dejar el alta de la cuenta ya rellena
#
#  Se puede volver a ejecutar: actualiza y repara sin tocar tus datos (instance/ y .env).
#  Software libre «tal cual», sin garantías (LICENSE). Lee el descargo de responsabilidad del README.
# =============================================================================
set -Eeuo pipefail

REPO_URL="${GA_REPO_URL:-https://github.com/myhousevpn/gestion-autonomos.git}"
RAMA="${GA_RAMA:-main}"
GA_HOME="${GA_HOME:-$HOME/.gestion-autonomos}"
# (vacío si se ejecuta con «curl … | bash»: no hay fichero)
SCRIPT_DIR=""
if [[ -f "${BASH_SOURCE[0]:-}" ]]; then SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"; fi
# Si el instalador está dentro de una copia del repositorio, se instala ahí.
if [[ -z "${GA_DIR:-}" && -n "$SCRIPT_DIR" && -d "$SCRIPT_DIR/../.git" && -f "$SCRIPT_DIR/../wsgi.py" ]]; then
  GA_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
fi
GA_DIR="${GA_DIR:-$HOME/gestion-autonomos}"
export GA_HOME GA_DIR
# Claude Desktop lanza los programas con un PATH mínimo: añado donde suelen estar Python y git
export PATH="$PATH:/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin"
mkdir -p "$GA_HOME/logs" "$GA_HOME/bin"
LOG="$GA_HOME/logs/instalacion.log"
TOTAL=8
INTERACTIVO=0
if [[ -t 0 && -z "${GA_NO_INTERACTIVO:-}" ]]; then INTERACTIVO=1; fi

exec > >(tee -a "$LOG") 2>&1
echo "=== Instalación $(date '+%Y-%m-%d %H:%M:%S') en $GA_DIR ==="
echo "Úsala bajo tu responsabilidad: se ofrece «tal cual», sin garantías, y no sustituye a un asesor fiscal."
echo "Descargo completo: https://github.com/myhousevpn/gestion-autonomos#descargo-de-responsabilidad"

json_esc() { local s=${1//\\/\\\\}; s=${s//\"/\\\"}; s=${s//$'\n'/ }; printf '%s' "$s"; }
progreso() {  # fase estado paso mensaje
  printf '{"fase": "%s", "estado": "%s", "paso": %s, "total": %s, "mensaje": "%s", "actualizado": "%s"}\n' \
    "$(json_esc "$1")" "$2" "$3" "$TOTAL" "$(json_esc "${4:-}")" "$(date '+%Y-%m-%dT%H:%M:%S')" \
    > "$GA_HOME/instalacion.json"
}
paso() { echo; echo "==> [$2/$TOTAL] $1"; progreso "$1" en_curso "$2" "${3:-}"; }
ok() { echo "    ✔ $*"; }
info() { echo "    · $*"; }
fallo() {
  echo; echo "    ✘ $*"; echo "    (registro completo: $LOG)"
  progreso "Error" error 0 "$*"
  exit 1
}
trap 'fallo "Error inesperado en la línea $LINENO."' ERR

SISTEMA="$(uname -s)"
case "$SISTEMA" in
  Darwin|Linux) ;;
  *) fallo "Este instalador es para macOS y Linux. En Windows usa instalar.ps1." ;;
esac

# =============================================================================
paso "Comprobando el equipo" 1
# =============================================================================
info "Sistema: $SISTEMA $(uname -r)"

git_ok() { command -v git >/dev/null 2>&1 && git --version >/dev/null 2>&1; }
if ! git_ok; then
  if [[ "$SISTEMA" == "Darwin" ]]; then
    info "Falta git. Se abre la ventana de Apple «Herramientas de línea de comandos»: pulsa «Instalar» y acepta."
    progreso "Esperando a las herramientas de Apple" en_curso 1 \
      "Acepta la ventana de macOS para instalar las herramientas de línea de comandos (git). Tarda unos minutos."
    xcode-select --install >/dev/null 2>&1 || true
    for _ in $(seq 1 180); do git_ok && break; sleep 10; done
    git_ok || fallo "git sigue sin estar instalado. Acepta la ventana de Apple y vuelve a lanzar la instalación."
  else
    fallo "Falta git. Instálalo (Ubuntu/Debian: sudo apt install git · Fedora: sudo dnf install git) y repite."
  fi
fi
ok "git $(git --version | awk '{print $3}')"

python_valido() {  # el ejecutable es Python ≥ 3.10 y puede crear entornos virtuales
  "$1" - <<'PY' >/dev/null 2>&1
import sys, venv, ensurepip  # noqa
sys.exit(0 if sys.version_info >= (3, 10) else 1)
PY
}
PY=""
for cand in python3.13 python3.12 python3.11 python3.10 python3; do
  if command -v "$cand" >/dev/null 2>&1 && python_valido "$(command -v "$cand")"; then PY="$(command -v "$cand")"; break; fi
done
if [[ -z "$PY" ]]; then
  info "No hay Python 3.10 o posterior utilizable: instalo uno propio con «uv» (sin permisos de administrador)."
  progreso "Instalando Python" en_curso 1 "Descargando Python 3.12 (unos 30 MB)."
  if [[ ! -x "$GA_HOME/bin/uv" ]]; then
    curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR="$GA_HOME/bin" UV_NO_MODIFY_PATH=1 sh \
      || fallo "No se pudo descargar uv. Instala Python 3.12 desde https://www.python.org y repite."
  fi
  "$GA_HOME/bin/uv" python install 3.12 || fallo "No se pudo instalar Python 3.12 con uv."
  PY="$("$GA_HOME/bin/uv" python find 3.12)"
  python_valido "$PY" || fallo "El Python instalado no puede crear entornos virtuales."
fi
ok "Python $("$PY" -c 'import platform; print(platform.python_version())') ($PY)"

# =============================================================================
paso "Descargando la aplicación" 2
# =============================================================================
TOKEN="${GA_GITHUB_TOKEN:-}"
if [[ -z "$TOKEN" && -f "$GA_HOME/credenciales.json" ]]; then
  TOKEN="$("$PY" -c 'import json,sys; print(json.load(open(sys.argv[1])).get("github_token",""))' \
    "$GA_HOME/credenciales.json" 2>/dev/null || true)"
fi
export GIT_TERMINAL_PROMPT=0
if [[ -d "$GA_DIR/.git" ]]; then
  # Ya instalada: trae la versión nueva solo si se puede sin perder nada (rama configurada, sin commits propios ni
  # cambios a mano). Lo hace el gestor de la app (solo necesita Python, no el entorno virtual).
  # (la rama: la de GA_RAMA si la has puesto; si no, la que ya tiene la instalación en config.json)
  GA_GITHUB_TOKEN="$TOKEN" "$PY" "$GA_DIR/local/gestor.py" descargar | sed 's/^/    · /' \
    || info "No se pudo comprobar si hay una versión nueva: sigo con la que hay."
elif [[ -e "$GA_DIR" && -n "$(ls -A "$GA_DIR" 2>/dev/null)" ]]; then
  fallo "$GA_DIR ya existe y no es una instalación de la app. Elige otra carpeta (GA_DIR) o vacíala."
elif git clone --quiet --branch "$RAMA" "$REPO_URL" "$GA_DIR"; then     # repositorio público: sin token
  ok "Descargada en $GA_DIR ($(git -C "$GA_DIR" rev-parse --short HEAD))."
elif [[ -z "$TOKEN" ]]; then
  fallo "No se pudo descargar la aplicación de $REPO_URL. Revisa tu conexión a Internet y vuelve a intentarlo."
else
  info "Reintento con el token de GitHub (repositorio privado)."
  GIT_AUTH=()
  if [[ -n "$TOKEN" && "$REPO_URL" == https://github.com/* ]]; then
    BASIC=$(printf 'x-access-token:%s' "$TOKEN" | base64 | tr -d '\n')
    read -r GV1 GV2 _ <<<"$(git --version | sed -E 's/[^0-9]*([0-9]+)\.([0-9]+).*/\1 \2/')"
    if (( GV1 > 2 || (GV1 == 2 && GV2 >= 31) )); then
      # En variables de entorno (no en la línea de órdenes): otros usuarios del equipo no lo ven con «ps»
      export GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0="http.https://github.com/.extraheader" \
             GIT_CONFIG_VALUE_0="AUTHORIZATION: basic $BASIC"
    else
      GIT_AUTH=(-c "http.https://github.com/.extraheader=AUTHORIZATION: basic $BASIC")
    fi
  fi
  git ${GIT_AUTH[@]+"${GIT_AUTH[@]}"} clone --quiet --branch "$RAMA" "$REPO_URL" "$GA_DIR" \
    || fallo "No se pudo descargar $REPO_URL: revisa la conexión y que GA_GITHUB_TOKEN tenga acceso de lectura."
  unset GIT_CONFIG_COUNT GIT_CONFIG_KEY_0 GIT_CONFIG_VALUE_0 BASIC GIT_AUTH
  ok "Descargada en $GA_DIR ($(git -C "$GA_DIR" rev-parse --short HEAD))."
fi

# =============================================================================
paso "Entorno de Python y dependencias" 3 "Instalando dependencias (2-4 minutos la primera vez)."
# =============================================================================
cd "$GA_DIR"
if [[ ! -x .venv/bin/python ]] || ! python_valido .venv/bin/python; then
  rm -rf .venv
  "$PY" -m venv .venv || fallo "No se pudo crear el entorno virtual."
fi
.venv/bin/python -m pip install --disable-pip-version-check -q --upgrade pip >/dev/null 2>&1 || true
.venv/bin/python -m pip install --disable-pip-version-check -q -r requirements.txt \
  || fallo "No se pudieron instalar las dependencias (revisa la conexión a Internet)."
ok "Dependencias instaladas."

# =============================================================================
#  Pasos 4 a 8: configuración, base de datos, arranque automático, Claude Desktop y web local
# =============================================================================
ARGS=(instalar)
if [[ -n "${GA_DESDE_EXTENSION:-}" ]]; then ARGS+=(--sin-claude-desktop); fi
if [[ -n "${GA_NO_ABRIR:-}" ]]; then ARGS+=(--no-abrir); fi
if [[ $INTERACTIVO -eq 1 && -z "${GA_DESDE_EXTENSION:-}" ]] \
    && [[ "$(.venv/bin/python local/gestor.py claude-desktop --esta-abierto 2>/dev/null || true)" == "si" ]]; then
  echo
  info "Claude Desktop está abierto y tiene que reiniciarse para cargar la aplicación."
  RESP=""
  read -r -p "    ¿Lo reinicio yo ahora? Se cortará lo que esté haciendo. [S/n]: " RESP || true
  case "$RESP" in [nN]*) info "De acuerdo: ciérralo del todo y ábrelo tú al terminar." ;; *) ARGS+=(--reiniciar-claude) ;; esac
fi
GA_GITHUB_TOKEN="$TOKEN" .venv/bin/python local/gestor.py "${ARGS[@]}" || fallo "La configuración final ha fallado."
unset TOKEN
trap - ERR

PUERTO="$(.venv/bin/python -c 'from local import comun; print(comun.leer_config().get("puerto", 8710))' || echo 8710)"
cat <<FIN

  ✅ Gestión Autónomos está instalada en tu ordenador.

     Web local:      http://127.0.0.1:$PUERTO   (se abre sola al iniciar sesión)
     Aplicación:     $GA_DIR
     Configuración:  $GA_HOME/config.json   (avisos, actualizaciones)
     Registros:      $GA_HOME/logs/

  SIGUIENTE PASO
     1. Crea tu cuenta en la página que se ha abierto (o en http://127.0.0.1:$PUERTO/setup).
     2. En Claude Desktop (si no se ha reiniciado solo, ciérralo del todo y ábrelo) escribe:
        «Empieza con Gestión Autónomos».
        Claude te hará unas preguntas sobre tu situación fiscal y te dirá qué modelos te tocan.

FIN
