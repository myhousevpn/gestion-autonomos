"""Application configuration.

All settings are read from environment variables (optionally loaded from a
``.env`` file) so the same code runs locally, in tests and on PythonAnywhere.
"""
from __future__ import annotations

import os
import time
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
INSTANCE_DIR = BASE_DIR / "instance"

# El .env se carga AQUÍ, antes de definir las clases de configuración: sus atributos
# se leen del entorno al importar este módulo. Si se cargara después (en create_app),
# un servidor WSGI como el de PythonAnywhere arrancaría sin SECRET_KEY ni DATABASE_URL.
# (El comando «flask» no lo notaba porque carga el .env por su cuenta.) Las variables
# que ya existen en el entorno tienen prioridad sobre el fichero.
load_dotenv(BASE_DIR / ".env")

# Los plazos, la fecha de las facturas y el trimestre en curso son los de España. Los servidores suelen ir en UTC:
# sin esto, entre la medianoche española y la de UTC (1 o 2 horas cada día) la app trabajaría con la fecha de ayer,
# y en Nochevieja numeraría en el año anterior las facturas emitidas ya en el nuevo.
os.environ.setdefault("TZ", "Europe/Madrid")
if hasattr(time, "tzset"):
    time.tzset()


def _int(name: str, default: int) -> int:
    """Entero de una variable de entorno; vacía o mal escrita = valor por defecto (no impide arrancar)."""
    try:
        return int((os.environ.get(name) or "").strip() or default)
    except ValueError:
        return default


def _bool(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    if value is None or value == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "on", "si", "sí"}


class Config:
    # --- Core -------------------------------------------------------------
    SECRET_KEY = os.environ.get("SECRET_KEY") or ""
    # Instalación local y personal (local/instalar.sh o .ps1): la web solo escucha en 127.0.0.1, el usuario es a la
    # vez el titular (no hay un tercero que trate sus datos, así que no hay condiciones que aceptar) y Claude Desktop
    # se conecta por el MCP local (local/mcp_local.py) con acceso completo.
    LOCAL_MODE = _bool("LOCAL_MODE", False)
    ENV_NAME = os.environ.get("FLASK_ENV", "production")
    DEBUG = False
    TESTING = False

    # --- Database ---------------------------------------------------------
    SQLALCHEMY_DATABASE_URI = os.environ.get("DATABASE_URL") or f"sqlite:///{INSTANCE_DIR / 'app.db'}"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    # PythonAnywhere closes idle MySQL connections after 300s: recycle before that.
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_recycle": 280, "pool_pre_ping": True}
    # SQLite: auto (WAL en disco local, diario clásico en disco de red) | wal | delete | truncate
    SQLITE_JOURNAL_MODE = os.environ.get("SQLITE_JOURNAL_MODE", "auto")
    SQLITE_BUSY_TIMEOUT_MS = _int("SQLITE_BUSY_TIMEOUT_MS", 30000)

    # --- Uploads ----------------------------------------------------------
    UPLOAD_FOLDER = os.environ.get("UPLOAD_FOLDER") or str(INSTANCE_DIR / "uploads")
    MAX_CONTENT_LENGTH = _int("MAX_UPLOAD_MB", 15) * 1024 * 1024
    MAX_FORM_PARTS = 5000  # una factura con muchas líneas son seis campos por línea (el límite por defecto es 1.000)
    ALLOWED_UPLOAD_EXTENSIONS = {"pdf", "png", "jpg", "jpeg", "webp"}
    LOGO_MAX_BYTES = 2 * 1024 * 1024

    # --- Sessions & cookies -----------------------------------------------
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = _bool("SESSION_COOKIE_SECURE", True)
    REMEMBER_COOKIE_HTTPONLY = True
    REMEMBER_COOKIE_SECURE = SESSION_COOKIE_SECURE
    REMEMBER_COOKIE_DURATION = timedelta(days=0)  # "remember me" disabled on purpose
    PERMANENT_SESSION_LIFETIME = timedelta(hours=8)

    # --- CSRF -------------------------------------------------------------
    WTF_CSRF_TIME_LIMIT = 8 * 3600

    # --- Rate limiting ----------------------------------------------------
    RATELIMIT_STORAGE_URI = os.environ.get("RATELIMIT_STORAGE_URI", "memory://")
    RATELIMIT_HEADERS_ENABLED = True
    # Cabecera con la IP real que pone el proxy inverso (PythonAnywhere y nginx: X-Real-IP).
    # Vacía = usar la IP de la conexión (solo si la app se expone directamente, sin proxy).
    CLIENT_IP_HEADER = os.environ.get("CLIENT_IP_HEADER", "X-Real-IP").strip()
    # Alta del primer administrador desde la web (/setup) mientras no haya usuarios. Ponlo a 0 si creas el
    # administrador por consola (lo hace el instalador): así nadie puede adelantarse en una instalación recién subida.
    ALLOW_WEB_SETUP = _bool("ALLOW_WEB_SETUP", True)
    LOGIN_MAX_FAILED = 8               # failed attempts before lockout
    LOGIN_LOCKOUT_MINUTES = 15

    # --- Registro de actividad (auditoría): limitación del plazo de conservación (art. 5.1.e RGPD) ----
    AUDIT_IP_RETENTION_DAYS = _int("AUDIT_IP_RETENTION_DAYS", 365)   # después, sin IP
    AUDIT_RETENTION_DAYS = _int("AUDIT_RETENTION_DAYS", 1825)       # después, se borra

    # --- 2FA --------------------------------------------------------------
    TOTP_ISSUER = os.environ.get("TOTP_ISSUER", "Gestión Autónomos")
    TOTP_VALID_WINDOW = 1              # accept ±30 s of clock drift

    # --- Public URL (MCP links, ICS) --------------------------------------
    PUBLIC_BASE_URL = (os.environ.get("PUBLIC_BASE_URL") or "").rstrip("/")

    # --- Fiscal defaults --------------------------------------------------
    # Gastos de difícil justificación en estimación directa simplificada.
    DIFICIL_JUSTIFICACION_PCT = 5
    DIFICIL_JUSTIFICACION_MAX = 2000

    # --- Verifactu --------------------------------------------------------
    VERIFACTU_CERT_PEM = os.environ.get("VERIFACTU_CERT_PEM", "")
    VERIFACTU_KEY_PEM = os.environ.get("VERIFACTU_KEY_PEM", "")
    # TicketBAI (País Vasco): certificado del servidor para firmar y enviar; si falta, se usa el de Verifactu
    TICKETBAI_CERT_PEM = os.environ.get("TICKETBAI_CERT_PEM", "")
    TICKETBAI_KEY_PEM = os.environ.get("TICKETBAI_KEY_PEM", "")
    VERIFACTU_SOFTWARE_NAME = "GestionAutonomosFlask"
    VERIFACTU_SOFTWARE_ID = "GA"
    VERIFACTU_SOFTWARE_VERSION = "1.0.0"
    # Identificador de esta instalación (NumeroInstalacion = <id>-<usuario>). Vacío: se genera uno al azar la
    # primera vez y se guarda en instance/verifactu_instalacion.txt.
    VERIFACTU_INSTALLATION_ID = os.environ.get("VERIFACTU_INSTALLATION_ID", "")
    # Remitir cada registro en cuanto se genera (en segundo plano), si hay certificado configurado.
    VERIFACTU_AUTO_SEND = os.environ.get("VERIFACTU_AUTO_SEND", "1").lower() not in {"0", "false", "no"}
    # Productor del sistema informático de facturación (declaración responsable, art. 13 RD 1007/2023).
    # Si lo dejas vacío, se considera desarrollo propio de cada usuario (productor = el propio autónomo).
    VERIFACTU_PRODUCER_NAME = os.environ.get("VERIFACTU_PRODUCER_NAME", "")
    VERIFACTU_PRODUCER_NIF = os.environ.get("VERIFACTU_PRODUCER_NIF", "")
    VERIFACTU_PRODUCER_ADDRESS = os.environ.get("VERIFACTU_PRODUCER_ADDRESS", "")
    # Fecha y lugar en que el productor suscribe la declaración responsable (art. 15 Orden HAC/1177/2024)
    VERIFACTU_DECLARATION_DATE = os.environ.get("VERIFACTU_DECLARATION_DATE", "")
    VERIFACTU_DECLARATION_PLACE = os.environ.get("VERIFACTU_DECLARATION_PLACE", "")

    # Ficheros AEAT: versión del programa (4 caracteres) y NIF de la entidad desarrolladora
    AEAT_SOFTWARE_VERSION = os.environ.get("AEAT_SOFTWARE_VERSION", "GA10")[:4]
    AEAT_DEVELOPER_NIF = os.environ.get("AEAT_DEVELOPER_NIF", "")

    # Titular del servicio: prestador (art. 10 LSSI, aviso legal) y responsable del tratamiento (art. 13 RGPD).
    # PRIVACY_CONTROLLER y PRIVACY_CONTACT son los nombres antiguos de OPERATOR_NAME y OPERATOR_EMAIL.
    OPERATOR_NAME = os.environ.get("OPERATOR_NAME") or os.environ.get("PRIVACY_CONTROLLER", "")
    OPERATOR_NIF = os.environ.get("OPERATOR_NIF", "")
    OPERATOR_ADDRESS = os.environ.get("OPERATOR_ADDRESS", "")
    OPERATOR_EMAIL = os.environ.get("OPERATOR_EMAIL") or os.environ.get("PRIVACY_CONTACT", "")
    OPERATOR_REGISTRY = os.environ.get("OPERATOR_REGISTRY", "")   # datos registrales (solo sociedades)
    DPO_CONTACT = os.environ.get("DPO_CONTACT", "")               # delegado de protección de datos, si lo hay
    HOSTING_PROVIDER = os.environ.get("HOSTING_PROVIDER", "")     # p. ej. «PythonAnywhere (Anaconda, Inc.)»
    HOSTING_LOCATION = os.environ.get("HOSTING_LOCATION", "")     # p. ej. «Unión Europea (Fráncfort)» o «EE. UU.»
    HOSTING_TRANSFERS = os.environ.get("HOSTING_TRANSFERS", "")   # frase sobre transferencias internacionales (art. 13.1.f)
    OPERATOR_PROFESSIONAL = os.environ.get("OPERATOR_PROFESSIONAL", "")  # colegio y título, si es profesión regulada
    OPERATOR_PRICING = os.environ.get("OPERATOR_PRICING", "")     # frase sobre el precio del servicio (art. 10.1.f LSSI)
    PRIVACY_CONTROLLER = OPERATOR_NAME
    PRIVACY_CONTACT = OPERATOR_EMAIL

    # --- Mail (optional, for reminders) -----------------------------------
    MAIL_SERVER = os.environ.get("MAIL_SERVER", "")
    MAIL_PORT = _int("MAIL_PORT", 587)
    MAIL_USERNAME = os.environ.get("MAIL_USERNAME", "")
    MAIL_PASSWORD = os.environ.get("MAIL_PASSWORD", "")
    MAIL_USE_TLS = _bool("MAIL_USE_TLS", True)
    MAIL_FROM = os.environ.get("MAIL_FROM", "")


class DevelopmentConfig(Config):
    DEBUG = True
    SESSION_COOKIE_SECURE = False
    REMEMBER_COOKIE_SECURE = False


class TestingConfig(Config):
    TESTING = True
    SECRET_KEY = "test-secret-key-not-for-production-0123456789"
    SQLALCHEMY_DATABASE_URI = "sqlite://"
    SQLALCHEMY_ENGINE_OPTIONS = {}
    WTF_CSRF_ENABLED = False
    SESSION_COOKIE_SECURE = False
    RATELIMIT_ENABLED = False
    VERIFACTU_INSTALLATION_ID = "PRUEBAS"
    VERIFACTU_AUTO_SEND = False  # los tests nunca llaman a la AEAT


def get_config(name: str | None = None):
    # «testing» solo se usa cuando el código lo pide expresamente (create_app("testing"), los tests): si llegara
    # por la variable FLASK_ENV se arrancaría en producción con clave fija, sin CSRF y sin límite de intentos.
    env = (os.environ.get("FLASK_ENV") or "production").lower()
    name = (name or ("production" if env == "testing" else env)).lower()
    return {
        "development": DevelopmentConfig,
        "testing": TestingConfig,
    }.get(name, Config)
