#!/usr/bin/env bash
# =============================================================================
#  Gestión Autónomos · Instalador (y actualizador) para PythonAnywhere
# =============================================================================
#
#  QUÉ HACE, DE PRINCIPIO A FIN
#    1. Comprueba que estás en PythonAnywhere y elige la versión de Python.
#    2. Descarga la aplicación desde GitHub (repositorio privado) o la actualiza.
#    3. Crea el entorno virtual e instala las dependencias.
#    4. Crea el fichero de configuración .env con una clave secreta aleatoria.
#    5. Crea o actualiza la base de datos (SQLite) y el primer administrador.
#    6. Crea la web app con la API de PythonAnywhere: virtualenv, fichero WSGI,
#       ficheros estáticos y HTTPS obligatorio. Después la recarga.
#    7. Programa una tarea diaria de copia de seguridad (si tu cuenta la permite).
#    8. Comprueba que la web responde y te dice qué hacer después.
#
#  CÓMO SE USA
#    Abre una consola «Bash» en PythonAnywhere (pestaña Consoles → Bash) y pega
#    el bloque de deploy/PEGAR_EN_PYTHONANYWHERE.txt. Te pedirá:
#      - Un token de GitHub de solo lectura (para descargar el repositorio privado).
#      - Tu token de la API de PythonAnywhere (Account → API token), si no está creado.
#      - El e-mail, nombre y contraseña del administrador.
#      - Opcional: el responsable del tratamiento de datos (RGPD).
#
#  SE PUEDE VOLVER A EJECUTAR
#    Ejecutarlo otra vez actualiza la app: descarga la última versión, instala
#    dependencias nuevas, aplica las migraciones de la base de datos y recarga la
#    web. No toca tu .env (la clave secreta NO se regenera: si cambiara, todos los
#    usuarios tendrían que volver a configurar su 2FA) ni tus datos.
#      bash ~/gestion-autonomos/deploy/instalar_pythonanywhere.sh
#
#  CUENTA GRATUITA (Beginner)
#    - 512 MB de disco: el instalador no guarda caché de pip y clona sin historial.
#    - 100 segundos de CPU al día en consolas: instalar dependencias gasta parte;
#      si se agotan, PythonAnywhere ralentiza la consola, pero termina.
#    - La web app caduca al mes si no la renuevas: pestaña Web → botón
#      «Run until 1 month from today» (PythonAnywhere avisa por e-mail).
#    - Las cuentas gratuitas creadas desde enero de 2026 no tienen tareas
#      programadas: el instalador lo detecta y te explica cómo hacer la copia a mano.
#    - Internet saliente limitado a una lista blanca: el envío de correos y la
#      remisión a la AEAT (Verifactu) necesitan un plan de pago. El resto funciona igual.
#
#  VARIABLES OPCIONALES (para instalaciones sin preguntas)
#    GITHUB_TOKEN, API_TOKEN, ADMIN_EMAIL, ADMIN_NAME, ADMIN_PASSWORD,
#    PRIVACIDAD_RESPONSABLE, PRIVACIDAD_CONTACTO, REPO_URL, REPO_BRANCH, APP_DIR.
#
#  NOTA: este fichero no usa tabuladores ni el signo de exclamación a propósito,
#  para que se pueda pegar tal cual en una consola sin que Bash lo altere.
# =============================================================================

set -Eeuo pipefail

# -----------------------------------------------------------------------------
# Configuración (se puede cambiar con variables de entorno)
# -----------------------------------------------------------------------------
REPO_URL="${REPO_URL:-https://github.com/myhousevpn/gestion-autonomos.git}"
REPO_BRANCH="${REPO_BRANCH:-main}"
APP_DIR="${APP_DIR:-$HOME/gestion-autonomos}"
VENV_DIR="${VENV_DIR:-$HOME/.virtualenvs/gestion}"
LOG_FILE="${LOG_FILE:-$HOME/instalacion-gestion-autonomos.log}"

PA_USER="$(whoami)"
# PythonAnywhere define PYTHONANYWHERE_DOMAIN en sus consolas: «pythonanywhere.com»
# en el servidor de EE. UU. o «eu.pythonanywhere.com» en el europeo.
PA_DOMAIN_BASE="${PYTHONANYWHERE_DOMAIN:-pythonanywhere.com}"
PA_SITE="${PYTHONANYWHERE_SITE:-www.$PA_DOMAIN_BASE}"
PA_API_BASE="${PA_API_BASE:-https://$PA_SITE}"
WEB_DOMAIN="${WEB_DOMAIN:-$PA_USER.$PA_DOMAIN_BASE}"
PUBLIC_URL="https://$WEB_DOMAIN"
# Carpeta donde PythonAnywhere guarda el fichero WSGI de cada web app.
PA_WSGI_DIR="${PA_WSGI_DIR:-/var/www}"

# Tarea diaria: copia de seguridad en caliente de la base de datos (se conservan 7)
# y recordatorios por e-mail (no hacen nada si no hay servidor de correo).
# La hora es UTC, a una hora tranquila.
TASK_COMMAND="cd $APP_DIR && $VENV_DIR/bin/flask --app wsgi db-backup --keep 7 --uploads; $VENV_DIR/bin/flask --app wsgi purge-audit; $VENV_DIR/bin/flask --app wsgi send-reminders"
TASK_HOUR=3
TASK_MINUTE=17

# Valores que se pueden traer del entorno; si están vacíos, se preguntan.
GITHUB_TOKEN="${GITHUB_TOKEN:-}"
API_TOKEN="${API_TOKEN:-}"
ADMIN_EMAIL="${ADMIN_EMAIL:-}"
ADMIN_NAME="${ADMIN_NAME:-}"
ADMIN_PASSWORD="${ADMIN_PASSWORD:-}"
PRIVACIDAD_RESPONSABLE="${PRIVACIDAD_RESPONSABLE:-}"
PRIVACIDAD_CONTACTO="${PRIVACIDAD_CONTACTO:-}"

# -----------------------------------------------------------------------------
# Utilidades de presentación
# -----------------------------------------------------------------------------
if [[ -t 1 ]]; then
  C_OK=$'\e[32m'; C_WARN=$'\e[33m'; C_ERR=$'\e[31m'; C_STEP=$'\e[1;36m'; C_DIM=$'\e[2m'; C_END=$'\e[0m'
else
  C_OK=""; C_WARN=""; C_ERR=""; C_STEP=""; C_DIM=""; C_END=""
fi
PASO=0
paso()  { PASO=$((PASO + 1)); printf '\n%s[%d/8] %s%s\n' "$C_STEP" "$PASO" "$1" "$C_END"; }
ok()    { printf '  %s✔%s %s\n' "$C_OK" "$C_END" "$1"; }
info()  { printf '  %s%s%s\n' "$C_DIM" "$1" "$C_END"; }
aviso() { printf '  %s⚠ %s%s\n' "$C_WARN" "$1" "$C_END"; }
fallo() { printf '\n%s✖ %s%s\n' "$C_ERR" "$1" "$C_END" >&2; exit 1; }

# Si algo falla, se indica la línea y dónde está el registro completo.
# (Solo en el proceso principal, para no repetir el aviso desde subprocesos.)
trap '[[ "$BASH_SUBSHELL" == 0 ]] && printf "\n%s✖ El instalador se ha detenido en la línea %s. Registro completo: %s%s\n" \
      "$C_ERR" "$LINENO" "$LOG_FILE" "$C_END" >&2' ERR

# Todo lo que se muestra se guarda también en el registro (sin secretos: nunca se imprimen).
exec > >(tee -a "$LOG_FILE") 2>&1
printf '\n===== %s · instalación de Gestión Autónomos =====\n' "$(date '+%Y-%m-%d %H:%M:%S')" >>"$LOG_FILE"

# Las preguntas se leen del teclado (/dev/tty), no de la entrada estándar.
TTY_OK=0
if { : </dev/tty; } 2>/dev/null; then TTY_OK=1; fi

# preguntar VARIABLE "Texto" "valor por defecto"
preguntar() {
  local -n __ref="$1"
  local __texto="$2" __defecto="${3:-}" __resp=""
  if [[ -n "$__ref" ]]; then return 0; fi                  # ya viene en el entorno
  if [[ "$TTY_OK" == 1 ]]; then
    if [[ -n "$__defecto" ]]; then
      read -r -p "  $__texto [$__defecto]: " __resp </dev/tty || true
    else
      read -r -p "  $__texto: " __resp </dev/tty || true
    fi
  fi
  __ref="${__resp:-$__defecto}"
}

# preguntar_secreto VARIABLE "Texto"  (no se muestra en pantalla ni se guarda en el registro)
preguntar_secreto() {
  local -n __ref="$1"
  local __texto="$2" __resp=""
  if [[ -n "$__ref" ]]; then return 0; fi
  [[ "$TTY_OK" == 1 ]] || fallo "Falta $1 y no hay teclado para preguntarlo."
  read -r -s -p "  $__texto: " __resp </dev/tty || true
  printf '\n'
  __ref="$__resp"
}

flask_app() { (cd "$APP_DIR" && "$VENV_DIR/bin/flask" --app wsgi "$@"); }

# =============================================================================
paso "Comprobaciones previas"
# =============================================================================
if [[ -d "$PA_WSGI_DIR" && -n "${PYTHONANYWHERE_DOMAIN:-}" ]]; then
  ok "Estás en PythonAnywhere ($PA_DOMAIN_BASE) con el usuario $PA_USER."
else
  aviso "No parece una consola de PythonAnywhere (falta PYTHONANYWHERE_DOMAIN o $PA_WSGI_DIR)."
  aviso "Sigo igualmente; la creación de la web app fallará si no es PythonAnywhere."
fi
info "Tu web será: $PUBLIC_URL"

for herramienta in git curl base64; do
  command -v "$herramienta" >/dev/null || fallo "Falta la herramienta «$herramienta»."
done

# La app necesita Python 3.10 o superior. Se elige la más moderna disponible.
PY_BIN=""
for v in 3.13 3.12 3.11 3.10; do
  if command -v "python$v" >/dev/null 2>&1; then PY_BIN="python$v"; PY_VER="$v"; break; fi
done
[[ -n "$PY_BIN" ]] || fallo "No encuentro Python 3.10 o superior. Cambia la imagen del sistema en Account → System image."
PY_API="python${PY_VER/./}"        # formato de la API de PythonAnywhere: python313
ok "Python $PY_VER ($(command -v "$PY_BIN"))."

# Espacio en disco: las cuentas gratuitas tienen 512 MB en total.
USADO_MB=$( (du -sm "$HOME" 2>/dev/null || true) | cut -f1)
USADO_MB="${USADO_MB:-0}"
if (( USADO_MB > 350 )); then
  aviso "Ya usas ${USADO_MB} MB de tu disco. Las cuentas gratuitas tienen 512 MB y la instalación ocupa unos 120 MB."
else
  ok "Disco usado: ${USADO_MB} MB (la instalación añade unos 120 MB)."
fi

# =============================================================================
paso "Código de la aplicación"
# =============================================================================
# El repositorio es privado: hace falta un token de GitHub de solo lectura.
# Se usa solo para esta descarga y NO se guarda en el disco (va en una cabecera
# temporal, no en la configuración de git).
GIT_AUTH=()
if [[ "$REPO_URL" == https://github.com/* ]]; then
  if [[ -z "${GITHUB_TOKEN:-}" ]]; then
    info "Necesito un token de GitHub de solo lectura para descargar el repositorio privado."
    info "Créalo en GitHub → Settings → Developer settings → Fine-grained tokens:"
    info "  Repository access: solo «gestion-autonomos» · Permissions → Contents: Read-only."
  fi
  preguntar_secreto GITHUB_TOKEN "Token de GitHub (no se verá al escribir)"
  [[ -n "$GITHUB_TOKEN" ]] || fallo "Sin token de GitHub no puedo descargar el repositorio privado."
  BASIC=$(printf 'x-access-token:%s' "$GITHUB_TOKEN" | base64 | tr -d '\n')
  GIT_AUTH=(-c "http.https://github.com/.extraheader=AUTHORIZATION: basic $BASIC")
fi

if [[ -d "$APP_DIR/.git" ]]; then
  # Ya instalada: se actualiza sin tocar .env, la base de datos ni los documentos
  # (están en instance/ y .env, que git ignora).
  if [[ -n "$(git -C "$APP_DIR" status --porcelain --untracked-files=no)" ]]; then
    fallo "Hay cambios hechos a mano en $APP_DIR. Guárdalos o descártalos (git -C $APP_DIR stash) y vuelve a ejecutarme."
  fi
  ANTES=$(git -C "$APP_DIR" rev-parse --short HEAD)
  git "${GIT_AUTH[@]}" -C "$APP_DIR" fetch --quiet --depth 1 origin "$REPO_BRANCH" \
    || fallo "No se pudo descargar la actualización. Revisa el token de GitHub."
  git -C "$APP_DIR" reset --hard --quiet FETCH_HEAD
  DESPUES=$(git -C "$APP_DIR" rev-parse --short HEAD)
  if [[ "$ANTES" == "$DESPUES" ]]; then ok "Ya tenías la última versión ($DESPUES)."; else ok "Actualizada de $ANTES a $DESPUES."; fi
elif [[ -e "$APP_DIR" ]]; then
  fallo "$APP_DIR ya existe y no es una instalación de la app. Renómbrala o bórrala y vuelve a ejecutarme."
else
  # --depth 1: solo la última versión, sin historial (ahorra disco).
  git "${GIT_AUTH[@]}" clone --quiet --depth 1 --branch "$REPO_BRANCH" "$REPO_URL" "$APP_DIR" \
    || fallo "No se pudo descargar el repositorio. Comprueba que el token tiene acceso de lectura a «gestion-autonomos»."
  ok "Descargada en $APP_DIR ($(git -C "$APP_DIR" rev-parse --short HEAD))."
fi
unset GITHUB_TOKEN BASIC GIT_AUTH

# =============================================================================
paso "Entorno virtual y dependencias"
# =============================================================================
# Si el entorno existe pero es de otra versión de Python, se recrea (la web app y
# el entorno deben usar la misma versión).
if [[ -x "$VENV_DIR/bin/python" ]]; then
  VENV_VER=$("$VENV_DIR/bin/python" -c 'import sys; print("%d.%d" % sys.version_info[:2])')
  if [[ "$VENV_VER" != "$PY_VER" ]]; then
    aviso "El entorno virtual es de Python $VENV_VER; lo recreo con Python $PY_VER."
    rm -rf "$VENV_DIR"
  fi
fi
if [[ -x "$VENV_DIR/bin/python" ]]; then
  ok "Entorno virtual existente: $VENV_DIR"
else
  mkdir -p "$(dirname "$VENV_DIR")"
  "$PY_BIN" -m venv "$VENV_DIR"
  ok "Entorno virtual creado: $VENV_DIR"
fi

# Se instalan las dependencias de producción (sin las de tests) y sin caché de pip
# para no gastar disco. Tarda 1-3 minutos la primera vez.
info "Instalando dependencias (1-3 minutos la primera vez)…"
REQS_PROD="$(mktemp)"
grep -v -i -E '^[[:space:]]*pytest' "$APP_DIR/requirements.txt" >"$REQS_PROD"
"$VENV_DIR/bin/pip" install --quiet --no-cache-dir --disable-pip-version-check -r "$REQS_PROD" \
  || fallo "pip no pudo instalar las dependencias. Vuelve a ejecutar el instalador (si se cortó, continúa donde lo dejó)."
rm -f "$REQS_PROD"
ok "Dependencias instaladas ($( (du -sm "$VENV_DIR" 2>/dev/null || true) | cut -f1) MB)."

# =============================================================================
paso "Configuración (.env)"
# =============================================================================
ENV_FILE="$APP_DIR/.env"
DB_PATH="$APP_DIR/instance/app.db"
if [[ -f "$ENV_FILE" ]]; then
  ok "Ya existe $ENV_FILE: se conserva tal cual (con su clave secreta)."
else
  info "Datos del titular del servicio: salen en el aviso legal (art. 10 LSSI) y en la política de privacidad (RGPD)."
  info "Son obligatorios para abrir la web al público; si ahora no los tienes, déjalos en blanco y rellénalos luego en .env."
  preguntar TITULAR_NOMBRE "Nombre y apellidos o razón social del titular" "${PRIVACIDAD_RESPONSABLE:-}"
  preguntar TITULAR_NIF "NIF del titular" ""
  preguntar TITULAR_DOMICILIO "Domicilio del titular (calle, código postal, municipio)" ""
  preguntar TITULAR_EMAIL "E-mail de contacto (aviso legal y protección de datos)" "${PRIVACIDAD_CONTACTO:-}"
  # El .env se genera a partir de .env.example: se rellenan los valores de
  # producción y se deja el resto comentado tal cual, con sus explicaciones.
  ENV_FILE="$ENV_FILE" DB_PATH="$DB_PATH" PUBLIC_URL="$PUBLIC_URL" \
  OP_NAME="${TITULAR_NOMBRE:-}" OP_NIF="${TITULAR_NIF:-}" OP_ADDR="${TITULAR_DOMICILIO:-}" OP_MAIL="${TITULAR_EMAIL:-}" \
  "$VENV_DIR/bin/python" - "$APP_DIR/.env.example" <<'PY'
import os, re, secrets, sys

def q(value: str) -> str:
    """Entre comillas dobles, para que python-dotenv lea bien espacios y símbolos."""
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'

values = {
    "SECRET_KEY": secrets.token_urlsafe(64),          # clave aleatoria única de esta instalación
    "FLASK_ENV": "production",
    "DATABASE_URL": "sqlite:///" + os.environ["DB_PATH"],
    "SQLITE_JOURNAL_MODE": "auto",                    # detecta el disco de red de PythonAnywhere
    "PUBLIC_BASE_URL": os.environ["PUBLIC_URL"],
    "RATELIMIT_STORAGE_URI": "memory://",
    "OPERATOR_NAME": os.environ.get("OP_NAME", ""),
    "OPERATOR_NIF": os.environ.get("OP_NIF", ""),
    "OPERATOR_ADDRESS": os.environ.get("OP_ADDR", ""),
    "OPERATOR_EMAIL": os.environ.get("OP_MAIL", ""),
    "HOSTING_PROVIDER": "PythonAnywhere (PythonAnywhere LLP, Reino Unido; grupo Anaconda, Inc., EE. UU.)",
    "HOSTING_LOCATION": ("Unión Europea (Fráncfort, Alemania)" if "eu.pythonanywhere.com" in os.environ["PUBLIC_URL"]
                         else "Estados Unidos"),
    "ALLOW_WEB_SETUP": "0",                           # el administrador se crea aquí, por consola
}
out = []
for line in open(sys.argv[1], encoding="utf-8").read().splitlines():
    m = re.match(r"^([A-Z_][A-Z0-9_]*)=", line)
    if m and m.group(1) in values:
        line = f"{m.group(1)}={q(values.pop(m.group(1)))}"
    out.append(line)
out += [f"{k}={q(v)}" for k, v in values.items()]       # por si faltara alguna en la plantilla
with open(os.environ["ENV_FILE"], "w", encoding="utf-8") as fh:
    fh.write("\n".join(out) + "\n")
PY
  chmod 600 "$ENV_FILE"
  ok "Creado $ENV_FILE con una clave secreta aleatoria (solo tu usuario puede leerlo)."
  aviso "Guarda una copia de .env fuera de PythonAnywhere: sin su SECRET_KEY no se pueden leer los 2FA."
fi
# instance/ guarda la base de datos, las facturas subidas y las copias: solo tu usuario.
mkdir -p "$APP_DIR/instance/uploads" "$APP_DIR/instance/backups"
chmod 700 "$APP_DIR/instance"

# =============================================================================
paso "Base de datos y administrador"
# =============================================================================
# Crea las tablas la primera vez y aplica las migraciones nuevas al actualizar.
if [[ -f "$DB_PATH" ]]; then
  flask_app db-backup --keep 7 >/dev/null \
    || fallo "No se pudo hacer la copia de seguridad previa: no se toca la base de datos (motivo arriba)."
  info "Copia de seguridad previa creada en instance/backups/."
fi
if SALIDA=$(flask_app db upgrade 2>&1); then
  printf '%s\n' "$SALIDA" | grep -E 'Running upgrade' | sed 's/^.*Running upgrade/  · migración/' || true
  ok "Base de datos al día: $DB_PATH"
else
  printf '%s\n' "$SALIDA" | tail -n 20
  fallo "No se pudo crear o actualizar la base de datos (arriba está el motivo). Se hizo una copia previa en instance/backups/."
fi
flask_app db-maintenance | sed 's/^/  /'

# ¿Hay ya algún administrador?
ADMINS=$(cd "$APP_DIR" && "$VENV_DIR/bin/python" -c '
from app import create_app
from app.models import User
with create_app().app_context():
    print(User.query.filter_by(role="admin").count())' 2>/dev/null | tail -n 1 || true)
if [[ "${ADMINS:-0}" =~ ^[1-9] ]]; then
  ok "Ya hay $ADMINS administrador(es): no se crea otro."
else
  info "Ahora se crea tu usuario administrador."
  info "Contraseña: mínimo 12 caracteres, con mayúsculas, minúsculas y algún número (mejor una frase)."
  info "El 2FA (Google Authenticator, Authy…) se configura en tu primer acceso a la web."
  if [[ -n "${ADMIN_EMAIL:-}" && -n "${ADMIN_NAME:-}" && -n "${ADMIN_PASSWORD:-}" ]]; then
    flask_app create-admin --email "$ADMIN_EMAIL" --name "$ADMIN_NAME" --password "$ADMIN_PASSWORD" \
      || fallo "No se pudo crear el administrador con ADMIN_EMAIL/ADMIN_NAME/ADMIN_PASSWORD (motivo arriba)."
  else
    [[ "$TTY_OK" == 1 ]] || fallo "Faltan ADMIN_EMAIL, ADMIN_NAME y ADMIN_PASSWORD y no hay teclado."
    # Se repite hasta que la contraseña cumpla los requisitos.
    for intento in 1 2 3 4 5; do
      if flask_app create-admin </dev/tty; then break; fi
      [[ "$intento" == 5 ]] && fallo "No se pudo crear el administrador. Vuelve a ejecutar el instalador."
      aviso "Vamos otra vez."
    done
  fi
  ok "Administrador creado."
fi
unset ADMIN_PASSWORD

# =============================================================================
paso "Web app en PythonAnywhere"
# =============================================================================
# Se usa la API de PythonAnywhere. Su token está en Account → API token; en las
# consolas aparece solo en la variable API_TOKEN si ya lo has creado.
if [[ -z "${API_TOKEN:-}" ]]; then
  info "Necesito tu token de la API de PythonAnywhere:"
  info "  pestaña Account → API token → «Create a new API token» y cópialo."
fi
preguntar_secreto API_TOKEN "Token de la API de PythonAnywhere (no se verá al escribir)"
[[ -n "$API_TOKEN" ]] || fallo "Sin el token de la API no puedo crear la web app."

WEBAPP_OK=1
# shellcheck disable=SC2097,SC2098  # VENV_DIR se pasa al proceso de Python con el mismo valor
PA_API_BASE="$PA_API_BASE" PA_TOKEN="$API_TOKEN" PA_USER="$PA_USER" WEB_DOMAIN="$WEB_DOMAIN" \
PY_API="$PY_API" APP_DIR="$APP_DIR" VENV_DIR="$VENV_DIR" PA_WSGI_DIR="$PA_WSGI_DIR" \
TASK_COMMAND="$TASK_COMMAND" TASK_HOUR="$TASK_HOUR" TASK_MINUTE="$TASK_MINUTE" \
"$VENV_DIR/bin/python" - <<'PY' || WEBAPP_OK=0
"""Configura la web app y la tarea diaria con la API v0 de PythonAnywhere."""
import os
import sys
from pathlib import Path

import requests

E = os.environ
base = E["PA_API_BASE"].rstrip("/")
user, domain = E["PA_USER"], E["WEB_DOMAIN"]
api = requests.Session()
api.headers["Authorization"] = f"Token {E['PA_TOKEN']}"


def call(method, path, **kw):
    return api.request(method, f"{base}/api/v0/user/{user}/{path}", timeout=90, **kw)


def ok(msg):
    print(f"  ✔ {msg}")


def warn(msg):
    print(f"  ⚠ {msg}")


def die(msg, resp=None):
    detail = f" (HTTP {resp.status_code}: {' '.join(resp.text.split())[:300]})" if resp is not None else ""
    print(f"  ✖ {msg}{detail}")
    sys.exit(1)


# 1) El token funciona y ¿existe ya la web app?
r = call("GET", "webapps/")
if r.status_code in (401, 403):
    die("El token de la API no es válido. Créalo de nuevo en Account → API token.", r)
if r.status_code != 200:
    die("No se pudo consultar la API de PythonAnywhere.", r)
existing = {w["domain_name"]: w for w in r.json()}

# 2) Crear la web app («Manual configuration») si no existe.
if domain in existing:
    ok(f"La web app {domain} ya existía: se actualiza su configuración.")
else:
    r = call("POST", "webapps/", data={"domain_name": domain, "python_version": E["PY_API"]})
    if r.status_code not in (200, 201):
        if existing:
            die("Tu cuenta ya tiene otra web app (" + ", ".join(existing) + "); las gratuitas solo admiten una.", r)
        die("No se pudo crear la web app.", r)
    ok(f"Web app creada: {domain} ({E['PY_API']}).")

# 3) Versión de Python, entorno virtual, carpeta del código y HTTPS obligatorio.
r = call("PATCH", f"webapps/{domain}/", data={
    "python_version": E["PY_API"], "virtualenv_path": E["VENV_DIR"],
    "source_directory": E["APP_DIR"], "force_https": "true"})
if r.status_code != 200:
    die("No se pudo configurar la web app (virtualenv / HTTPS).", r)
ok("Virtualenv, carpeta del código y HTTPS obligatorio configurados.")

# 4) Fichero WSGI: PythonAnywhere lo crea con un ejemplo; se sustituye por el de la app.
wsgi = Path(E["PA_WSGI_DIR"]) / (domain.replace(".", "_") + "_wsgi.py")
marker = "# Gestión Autónomos"
content = f'''{marker} · fichero WSGI generado por deploy/instalar_pythonanywhere.sh
# PythonAnywhere ejecuta este fichero para servir la web. La configuración
# (clave secreta, base de datos…) se lee del fichero .env del proyecto.
import sys

PROJECT = "{E["APP_DIR"]}"
if PROJECT not in sys.path:
    sys.path.insert(0, PROJECT)

from wsgi import application  # noqa: E402,F401
'''
if wsgi.exists() and marker not in wsgi.read_text(encoding="utf-8", errors="replace"):
    wsgi.with_suffix(".py.original").write_text(wsgi.read_text(encoding="utf-8", errors="replace"), encoding="utf-8")
wsgi.write_text(content, encoding="utf-8")
ok(f"Fichero WSGI escrito: {wsgi}")

# 5) Ficheros estáticos servidos directamente por PythonAnywhere (más rápido).
static_dir = f"{E['APP_DIR']}/app/static"
r = call("GET", f"webapps/{domain}/static_files/")
mappings = r.json() if r.status_code == 200 else []
current = next((m for m in mappings if m.get("url") == "/static/"), None)
if current is None:
    r = call("POST", f"webapps/{domain}/static_files/", data={"url": "/static/", "path": static_dir})
elif current.get("path") != static_dir:
    r = call("PATCH", f"webapps/{domain}/static_files/{current['id']}/", data={"url": "/static/", "path": static_dir})
if r.status_code not in (200, 201):
    warn(f"No se pudo configurar /static/ (HTTP {r.status_code}); la web funciona igual, algo más lenta.")
else:
    ok("Ficheros estáticos: /static/ → app/static")

# 6) Recargar para aplicar todo.
r = call("POST", f"webapps/{domain}/reload/")
if r.status_code != 200:
    die("La web app está configurada pero no se pudo recargar: pulsa «Reload» en la pestaña Web.", r)
ok("Web app recargada.")

# 7) Tarea diaria (copia de seguridad + recordatorios). Las cuentas gratuitas
#    nuevas no tienen tareas: entonces solo se avisa.
r = call("GET", "schedule/")
if r.status_code == 200:
    if any(t.get("command") == E["TASK_COMMAND"] for t in r.json()):
        ok("La tarea diaria de copia de seguridad ya estaba programada.")
    else:
        task = {"command": E["TASK_COMMAND"], "enabled": "true", "interval": "daily",
                "hour": E["TASK_HOUR"], "minute": E["TASK_MINUTE"],
                "description": "Gestión Autónomos: copia de seguridad y recordatorios"}
        r = call("POST", "schedule/", data=task)
        if r.status_code == 400 and "description" in r.text:
            task.pop("description")
            r = call("POST", "schedule/", data=task)
        if r.status_code in (200, 201):
            ok(f"Tarea diaria programada a las {int(E['TASK_HOUR']):02d}:{int(E['TASK_MINUTE']):02d} UTC: "
               "copia de seguridad (se guardan 7) y recordatorios.")
        else:
            warn("Tu cuenta no permite tareas programadas (las gratuitas creadas desde 2026 no las tienen).")
else:
    warn("No se pudo consultar las tareas programadas de tu cuenta.")
PY

if [[ "$WEBAPP_OK" == 0 ]]; then
  aviso "La web app no se pudo configurar automáticamente. Lo más fácil: corrige el motivo de arriba y"
  aviso "vuelve a ejecutar el instalador (no repite lo que ya está hecho). O hazlo a mano en la pestaña Web:"
  info "  1. Add a new web app → Manual configuration → Python $PY_VER."
  info "  2. Virtualenv: $VENV_DIR"
  info "  3. WSGI configuration file: borra todo y deja estas 5 líneas:"
  info "       import sys"
  info "       PROJECT = \"$APP_DIR\""
  info "       if PROJECT not in sys.path:"
  info "           sys.path.insert(0, PROJECT)"
  info "       from wsgi import application"
  info "  4. Static files: URL /static/ → $APP_DIR/app/static"
  info "  5. Security → Force HTTPS: activado. Después pulsa Reload."
fi
unset API_TOKEN

# =============================================================================
paso "Comprobación final"
# =============================================================================
# PythonAnywhere tarda unos segundos en arrancar la web tras recargarla.
ESTADO="---"
if [[ "$WEBAPP_OK" == 1 && "${SKIP_HTTP_CHECK:-0}" != 1 ]]; then
  for _ in 1 2 3 4 5 6 7 8; do
    ESTADO=$(curl -s -o /dev/null -w '%{http_code}' --max-time 20 "$PUBLIC_URL/login" || echo "---")
    [[ "$ESTADO" == 200 ]] && break
    sleep 5
  done
  if [[ "$ESTADO" == 200 ]]; then
    ok "La web responde: $PUBLIC_URL"
  else
    aviso "La web aún no responde (HTTP $ESTADO). Espera un minuto y ábrela; si da error, mira el"
    aviso "«Error log» en la pestaña Web (suele indicar qué falta)."
  fi
fi
USADO_MB=$( (du -sm "$HOME" 2>/dev/null || true) | cut -f1)
ok "Espacio usado en tu cuenta: ${USADO_MB:-?} MB (las gratuitas tienen 512 MB)."

# =============================================================================
paso "Comprobación antes de abrir al público"
# =============================================================================
# Repasa la configuración, la base de datos y los datos legales. No detiene la instalación:
# lo marcado con ✘ hay que corregirlo en .env antes de dar acceso a otros usuarios.
flask_app check-production 2>&1 | sed 's/^/  /' || true

# =============================================================================
paso "Listo"
# =============================================================================
cat <<FIN

  Tu aplicación:   $PUBLIC_URL
  Servidor MCP:    $PUBLIC_URL/mcp   (token en Ajustes → Integración IA)

  PRIMEROS PASOS
    1. Entra en la web con el e-mail y la contraseña del administrador.
    2. Escanea el código QR con Google Authenticator, Authy o 1Password y guarda
       los códigos de recuperación en un sitio seguro.
    3. Completa «Mi perfil y obligaciones» y Ajustes → Perfil fiscal (NIF, dirección).
    4. Antes de dar acceso a otras personas, revisa la comprobación de arriba (también con
         cd $APP_DIR && $VENV_DIR/bin/flask --app wsgi check-production
       ) y lee «Antes de abrir al público» en el README: datos del titular, contrato de encargo
       con PythonAnywhere y copias de seguridad.

  MANTENIMIENTO
    - Cuenta gratuita: la web caduca al mes. Renuévala en la pestaña Web con el botón
      «Run until 1 month from today» (PythonAnywhere te avisa por e-mail antes).
    - Actualizar la app a la última versión:
        bash $APP_DIR/deploy/instalar_pythonanywhere.sh
    - Copia de seguridad a mano (si tu cuenta no tiene tareas programadas):
        cd $APP_DIR && $VENV_DIR/bin/flask --app wsgi db-backup --keep 7
      y descarga instance/backups/ y instance/uploads/ desde la pestaña Files.
    - Errores de la web: pestaña Web → «Error log».
    - Registro de esta instalación: $LOG_FILE

FIN
