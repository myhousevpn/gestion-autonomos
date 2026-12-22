"""Database models.

Every business table carries ``user_id``: the *titular* (holder) of the data. A titular is a
row of ``users``: either the account itself (the person who logs in) or one of the entities
that person manages (sociedades, comunidades de bienes…), which are rows without login linked
to the account by ``owner_id``. So every titular has its own NIF, invoice series, Verifactu
chain, tax models and accounting, fully isolated from the others (see ``app/tenancy.py``).
Monetary amounts use ``Numeric(12, 2)`` and are handled as ``Decimal`` in Python — never floats.
"""
from __future__ import annotations

import hashlib
import secrets
from datetime import date, datetime, timezone
from decimal import ROUND_HALF_UP, Decimal

from flask_login import UserMixin
from sqlalchemy import event
from sqlalchemy.orm import Session

from .crypto_fields import EncryptedText
from .extensions import db

# Textos que pueden pasar de 64 KB (XML de registros, respuesta de la AEAT, casillas de un 347 o un 190 con cientos
# de perceptores): en MySQL, TEXT se queda corto y en modo estricto daría error. En SQLite no cambia nada.
from sqlalchemy.dialects import mysql as _mysql  # noqa: E402

LongText = db.Text().with_variant(_mysql.MEDIUMTEXT(), "mysql")

TWO = Decimal("0.01")


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def money(value) -> Decimal:
    """Round any number to 2 decimals using commercial rounding (half up)."""
    if value is None:
        return Decimal("0.00")
    return Decimal(str(value)).quantize(TWO, rounding=ROUND_HALF_UP)


# ---------------------------------------------------------------------------
# Users & security
# ---------------------------------------------------------------------------
class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(255), unique=True, nullable=False, index=True)
    name = db.Column(db.String(150), nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="user")  # admin | user
    is_active_flag = db.Column("is_active", db.Boolean, nullable=False, default=True)

    # 2FA (TOTP). The secret is stored encrypted (see security.encrypt_secret).
    totp_secret_enc = db.Column(db.Text)
    totp_confirmed = db.Column(db.Boolean, nullable=False, default=False)
    totp_last_counter = db.Column(db.Integer)  # anti-replay: last accepted time-step

    # Brute-force protection
    failed_logins = db.Column(db.Integer, nullable=False, default=0)
    locked_until = db.Column(db.DateTime)
    must_change_password = db.Column(db.Boolean, nullable=False, default=False)

    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    last_login_at = db.Column(db.DateTime)

    # Aceptación de las condiciones de uso y la política de privacidad (versión: legal.operator.LEGAL_VERSION)
    terms_version = db.Column(db.String(20))
    terms_accepted_at = db.Column(db.DateTime)

    # El administrador autoriza a cada usuario a remitir a la administración tributaria con el certificado de la
    # instalación (Verifactu en producción, TicketBAI): exige su apoderamiento o colaboración social.
    can_use_certificate = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    # Baja solicitada por el propio usuario (art. 17 RGPD): el administrador la ve en «Usuarios»
    deletion_requested_at = db.Column(db.DateTime)

    # Las sesiones son cookies firmadas, sin estado en el servidor: este valor va dentro de cada una y, al
    # cambiarlo (cerrar sesión, cambiar la contraseña, restablecer el 2FA…), todas las anteriores dejan de valer.
    session_nonce = db.Column(db.String(32))

    # Titulares adicionales (sociedades, comunidades de bienes…): filas sin acceso propio que pertenecen a una cuenta.
    # NULL = es una cuenta (persona que inicia sesión). Una entidad nunca inicia sesión: su e-mail es un marcador y su
    # contraseña no es un resumen válido. Se llevan todas desde la cuenta propietaria (app/tenancy.py).
    owner_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE", name="fk_users_owner"), index=True)

    profile = db.relationship("TaxProfile", uselist=False, back_populates="user", cascade="all, delete-orphan")
    settings = db.relationship("UserSettings", uselist=False, back_populates="user", cascade="all, delete-orphan")
    recovery_codes = db.relationship("RecoveryCode", back_populates="user", cascade="all, delete-orphan")

    @property
    def is_entity(self) -> bool:
        """Titular adicional (sociedad, comunidad de bienes…) que se lleva desde otra cuenta; no inicia sesión."""
        return self.owner_id is not None

    @property
    def account_id(self) -> int:
        """Cuenta (persona que inicia sesión) a la que pertenece este titular."""
        return self.owner_id or self.id

    @property
    def is_active(self) -> bool:  # used by Flask-Login
        return bool(self.is_active_flag)

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"

    def is_locked(self) -> bool:
        return bool(self.locked_until and self.locked_until > utcnow())

    def get_id(self) -> str:  # lo que Flask-Login guarda en la cookie de sesión
        return f"{self.id}.{self.session_nonce or ''}"

    def revoke_sessions(self) -> None:
        """Invalida todas las sesiones abiertas de este usuario, en cualquier dispositivo."""
        import secrets

        self.session_nonce = secrets.token_hex(8)


class RecoveryCode(db.Model):
    """One-time backup codes in case the user loses the authenticator app."""

    __tablename__ = "recovery_codes"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    code_hash = db.Column(db.String(255), nullable=False)
    used_at = db.Column(db.DateTime)
    user = db.relationship("User", back_populates="recovery_codes")


class ApiToken(db.Model):
    """Personal access tokens for the MCP server (Claude, ChatGPT…)."""

    __tablename__ = "api_tokens"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name = db.Column(db.String(100), nullable=False)
    prefix = db.Column(db.String(16), nullable=False)
    token_hash = db.Column(db.String(64), nullable=False, unique=True, index=True)
    can_write = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    last_used_at = db.Column(db.DateTime)
    revoked_at = db.Column(db.DateTime)
    expires_at = db.Column(db.DateTime)  # None = sin caducidad

    user = db.relationship("User")

    @property
    def expired(self) -> bool:
        return bool(self.expires_at and self.expires_at <= utcnow())

    @property
    def usable(self) -> bool:
        return self.revoked_at is None and not self.expired

    @staticmethod
    def hash_token(raw: str) -> str:
        return hashlib.sha256(raw.encode()).hexdigest()

    @classmethod
    def generate(cls, user_id: int, name: str, can_write: bool = True,
                 days: int | None = None) -> tuple["ApiToken", str]:
        """Crea un token. ``days`` = días de validez (None, sin caducidad)."""
        from datetime import timedelta

        raw = "ga_" + secrets.token_urlsafe(32)
        token = cls(user_id=user_id, name=name, prefix=raw[:10], token_hash=cls.hash_token(raw), can_write=can_write,
                    expires_at=(utcnow() + timedelta(days=days)) if days else None)
        return token, raw


class AuditLog(db.Model):
    """Security & business audit trail (logins, 2FA, Verifactu activation…)."""

    __tablename__ = "audit_log"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), index=True)
    action = db.Column(db.String(80), nullable=False)
    detail = db.Column(db.Text)
    ip = db.Column(db.String(64))
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)


# ---------------------------------------------------------------------------
# Fiscal profile & settings
# ---------------------------------------------------------------------------
class TaxProfile(db.Model):
    """Datos fiscales del autónomo (aparecen en facturas y en los modelos)."""

    __tablename__ = "tax_profiles"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)

    nif = db.Column(db.String(20))
    nombre_fiscal = db.Column(db.String(200))
    nombre_comercial = db.Column(db.String(200))
    # La AEAT exige "APELLIDO1 APELLIDO2 NOMBRE" (personas físicas) en sus ficheros.
    apellidos = db.Column(db.String(120))
    nombre_pila = db.Column(db.String(80))
    direccion = db.Column(db.String(255))
    codigo_postal = db.Column(db.String(10))
    municipio = db.Column(db.String(120))
    provincia = db.Column(db.String(120))
    comunidad_autonoma = db.Column(db.String(40), default="MD")  # see fiscal/ccaa.py
    telefono = db.Column(db.String(30))
    email_facturacion = db.Column(db.String(255))
    iban = db.Column(db.String(40))
    epigrafe_iae = db.Column(db.String(20))
    actividad = db.Column(db.String(255))
    clave_actividad = db.Column(db.String(3), default="A05")  # clave de actividad del 303 (4T) / 390
    fecha_alta = db.Column(db.Date)

    # Regímenes
    regimen_irpf = db.Column(db.String(30), nullable=False, default="directa_simplificada")
    # directa_simplificada | directa_normal | modulos
    regimen_iva = db.Column(db.String(30), nullable=False, default="general")
    # general | simplificado | recargo_equivalencia | exento
    irpf_default_rate = db.Column(db.Numeric(5, 2), nullable=False, default=Decimal("15.00"))
    nuevo_autonomo = db.Column(db.Boolean, nullable=False, default=False)  # retención 7% primeros años
    rendimiento_neto_anterior = db.Column(db.Numeric(12, 2))  # para minoración casilla 13 del 130

    # Obligaciones que aplican (activan/desactivan modelos en el calendario)
    obligado_130 = db.Column(db.Boolean, nullable=False, default=True)
    obligado_111 = db.Column(db.Boolean, nullable=False, default=False)
    obligado_115 = db.Column(db.Boolean, nullable=False, default=False)
    obligado_349 = db.Column(db.Boolean, nullable=False, default=False)
    obligado_347 = db.Column(db.Boolean, nullable=False, default=True)

    # Bio fiscal: quién es el usuario y a qué se dedica (deriva los modelos que debe presentar)
    situacion = db.Column(db.String(20), nullable=False, default="autonomo")
    # autonomo | empresa | atribucion (comunidad de bienes, sociedad civil sin objeto mercantil, herencia yacente) |
    # societario | comunero (autónomo solo a través de una entidad en atribución de rentas) | no_autonomo
    situacion_laboral = db.Column(db.String(20))  # asalariado | pensionista | desempleado | estudiante | otro
    bio = db.Column(db.Text)
    tipo_actividad = db.Column(db.String(20), nullable=False, default="profesional")
    # profesional | empresarial | comercio_minorista | agraria
    clientes = db.Column(db.String(15), nullable=False, default="empresas")  # empresas | particulares | mixto
    retenciones_70 = db.Column(db.Boolean, nullable=False, default=False)
    tiene_empleados = db.Column(db.Boolean, nullable=False, default=False)
    paga_profesionales = db.Column(db.Boolean, nullable=False, default=False)
    alquila_local = db.Column(db.Boolean, nullable=False, default=False)
    operaciones_ue = db.Column(db.Boolean, nullable=False, default=False)
    operaciones_fuera_ue = db.Column(db.Boolean, nullable=False, default=False)
    operaciones_347 = db.Column(db.Boolean, nullable=False, default=True)
    actividad_exenta = db.Column(db.Boolean, nullable=False, default=False)
    trabaja_por_cuenta_ajena = db.Column(db.Boolean, nullable=False, default=False)
    perfil_revisado_at = db.Column(db.DateTime)

    # Cifra de negocios del último ejercicio cerrado: tipos del Impuesto sobre Sociedades (empresa) y,
    # desde 2027, porcentaje y exención del modelo 130 (autónomos, RDL 43/2026)
    cifra_negocios_anterior = db.Column(db.Numeric(14, 2))
    renta_anterior_a_devolver = db.Column(db.Boolean, nullable=False, default=False)  # 130: art. 109.2 RIRPF (2027)

    # Empresa (situacion = "empresa"): datos de la sociedad
    # sl | sa | cooperativa | sociedad_civil | otra · atribución: comunidad_bienes | sociedad_civil_simple |
    # herencia_yacente | otra_atribucion
    forma_juridica = db.Column(db.String(25))
    fecha_constitucion = db.Column(db.Date)
    ejercicio_no_natural = db.Column(db.Boolean, nullable=False, default=False)
    activo_total = db.Column(db.Numeric(14, 2))
    plantilla_media = db.Column(db.Numeric(8, 2))
    entidad_patrimonial = db.Column(db.Boolean, nullable=False, default=False)
    primer_ejercicio_positivo = db.Column(db.Integer)  # nueva creación: tipo del 15 % ese año y el siguiente
    modalidad_202 = db.Column(db.String(5), nullable=False, default="cuota")  # cuota (40.2) | base (40.3)
    cuota_200_positiva = db.Column(db.Boolean, nullable=False, default=True)
    paga_administrador = db.Column(db.Boolean, nullable=False, default=False)
    reparte_dividendos = db.Column(db.Boolean, nullable=False, default=False)  # o paga intereses a socios: 123/193
    operaciones_vinculadas = db.Column(db.Boolean, nullable=False, default=False)  # modelo 232

    # Territorio fiscal: común (AEAT) o foral (Haciendas Forales del País Vasco y Navarra)
    territorio = db.Column(db.String(10), nullable=False, default="comun")  # comun | araba | bizkaia | gipuzkoa | navarra
    rendimiento_penultimo = db.Column(db.Numeric(12, 2))  # País Vasco: pago fraccionado = 5 % del penúltimo año
    # Canarias: régimen del IGIC (general | repep = pequeño empresario o profesional, arts. 89-91 DL 1/2025)
    igic_regimen = db.Column(db.String(10), nullable=False, default="general")
    # Ventanilla única de la UE (régimen de la Unión, modelo 369): alta con el formulario 035
    oss_registrado = db.Column(db.Boolean, nullable=False, default=False)
    oss_desde = db.Column(db.Date)
    # Ventas a particulares de otros países de la UE del año anterior que no están en la app (umbral de 10.000 €)
    ventas_ue_particulares_anterior = db.Column(db.Numeric(12, 2))
    # Empleador: código de cuenta de cotización (CCC) de la Seguridad Social
    ccc = db.Column(db.String(20))
    convenio_colectivo = db.Column(db.String(200))

    user = db.relationship("User", back_populates="profile")

    @property
    def is_autonomo(self) -> bool:
        return (self.situacion or "autonomo") == "autonomo"

    @property
    def is_empresa(self) -> bool:
        return self.situacion == "empresa"

    @property
    def is_atribucion(self) -> bool:
        """Entidad en régimen de atribución de rentas (arts. 86-90 LIRPF): comunidad de bienes, sociedad civil sin
        objeto mercantil, herencia yacente… Lleva IVA y retenciones con su NIF, pero la renta tributa en sus miembros."""
        return self.situacion == "atribucion"

    @property
    def is_entidad(self) -> bool:
        """No es una persona física: empresa o entidad en atribución de rentas."""
        return self.is_empresa or self.is_atribucion

    @property
    def has_activity(self) -> bool:
        """Presenta modelos de actividad (IVA, retenciones…) con su propio NIF: autónomo, empresa o comunidad de
        bienes."""
        return self.is_autonomo or self.is_entidad

    @property
    def is_modulos(self) -> bool:
        return self.regimen_irpf == "modulos"

    @property
    def complete(self) -> bool:
        return all([self.nif, self.nombre_fiscal, self.direccion, self.codigo_postal, self.municipio])


class EntityMember(db.Model):
    """Comunero, socio o partícipe de una entidad (``user_id`` = la entidad).

    En una comunidad de bienes, el porcentaje reparte la renta entre los comuneros (modelo 184 y atribución al 130 y a
    la Renta de cada uno). En una sociedad es la participación en el capital."""

    __tablename__ = "entity_members"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name = db.Column(db.String(200), nullable=False)
    nif = db.Column(db.String(20))
    pct = db.Column(db.Numeric(7, 4), nullable=False)   # 33,3333 %
    is_manager = db.Column(db.Boolean, nullable=False, default=False)  # administrador o representante
    start_date = db.Column(db.Date)   # NULL = desde siempre
    end_date = db.Column(db.Date)     # último día en la entidad; NULL = sigue
    province = db.Column(db.String(120))
    email = db.Column(db.String(255))
    phone = db.Column(db.String(30))
    notes = db.Column(db.Text)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    def active_on(self, day: date) -> bool:
        return (self.start_date is None or self.start_date <= day) and (self.end_date is None or self.end_date >= day)


class UserSettings(db.Model):
    """Personalización y modos especiales (Verifactu)."""

    __tablename__ = "user_settings"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)

    # Apariencia
    logo_filename = db.Column(db.String(255))
    primary_color = db.Column(db.String(9), nullable=False, default="#2563eb")
    secondary_color = db.Column(db.String(9), nullable=False, default="#0f172a")
    accent_color = db.Column(db.String(9), nullable=False, default="#10b981")
    invoice_footer = db.Column(db.Text)

    # Verifactu: un solo interruptor. Una vez activado no se puede desactivar
    # en el mismo ejercicio (exigencia del Reglamento: RD 1007/2023).
    verifactu_enabled = db.Column(db.Boolean, nullable=False, default=False)
    verifactu_enabled_at = db.Column(db.DateTime)
    verifactu_environment = db.Column(db.String(20), nullable=False, default="pruebas")  # pruebas | produccion

    # TicketBAI (País Vasco): licencia del software inscrito en el registro de la Hacienda Foral
    ticketbai_license = db.Column(db.String(40))
    ticketbai_developer_nif = db.Column(db.String(20))
    ticketbai_environment = db.Column(db.String(20), nullable=False, default="pruebas")

    # Avisos
    reminder_days_before = db.Column(db.Integer, nullable=False, default=7)
    email_reminders = db.Column(db.Boolean, nullable=False, default=False)

    user = db.relationship("User", back_populates="settings")


# ---------------------------------------------------------------------------
# Contacts (clientes y proveedores)
# ---------------------------------------------------------------------------
class Contact(db.Model):
    __tablename__ = "contacts"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    kind = db.Column(db.String(20), nullable=False, default="cliente")  # cliente | proveedor | ambos
    name = db.Column(db.String(200), nullable=False)
    nif = db.Column(db.String(30))
    country = db.Column(db.String(2), nullable=False, default="ES")
    is_eu_operator = db.Column(db.Boolean, nullable=False, default=False)  # alta en ROI/VIES
    address = db.Column(db.String(255))
    postal_code = db.Column(db.String(10))
    city = db.Column(db.String(120))
    province = db.Column(db.String(120))
    email = db.Column(db.String(255))
    phone = db.Column(db.String(30))
    catastral_ref = db.Column(db.String(30))  # para modelo 180 (arrendadores)
    property_address = db.Column(db.String(255))  # dirección del inmueble alquilado (modelo 180)
    property_city = db.Column(db.String(120))
    property_postal_code = db.Column(db.String(10))
    notes = db.Column(db.Text)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    __table_args__ = (db.Index("ix_contact_user_name", "user_id", "name"),)

    @property
    def is_foreign_eu(self) -> bool:
        return self.country != "ES" and self.is_eu_operator


# ---------------------------------------------------------------------------
# Invoicing
# ---------------------------------------------------------------------------
class InvoiceSeries(db.Model):
    """Serie de facturación con numeración correlativa (art. 6 RD 1619/2012)."""

    __tablename__ = "invoice_series"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    code = db.Column(db.String(10), nullable=False)          # p. ej. "A", "R", "S"
    description = db.Column(db.String(150))
    number_format = db.Column(db.String(60), nullable=False, default="{serie}{year}-{num:04d}")
    reset_yearly = db.Column(db.Boolean, nullable=False, default=True)
    is_rectificative = db.Column(db.Boolean, nullable=False, default=False)
    is_simplified = db.Column(db.Boolean, nullable=False, default=False)  # tickets / F2
    is_default = db.Column(db.Boolean, nullable=False, default=False)
    active = db.Column(db.Boolean, nullable=False, default=True)

    __table_args__ = (db.UniqueConstraint("user_id", "code", name="uq_series_user_code"),)


EXPENSE_CATEGORIES = {
    "compras": "Compras de mercaderías / materias primas",
    "servicios_profesionales": "Servicios profesionales (gestoría, abogados…)",
    "alquiler": "Alquiler de local u oficina",
    "suministros": "Suministros (luz, agua, internet, teléfono)",
    "seguridad_social": "Cuota de autónomos (RETA)",
    "seguros": "Seguros",
    "material_oficina": "Material de oficina",
    "software": "Software y suscripciones",
    "formacion": "Formación",
    "publicidad": "Publicidad y marketing",
    "vehiculo": "Vehículo y transporte",
    "dietas": "Dietas y desplazamientos",
    "reparaciones": "Reparaciones y conservación",
    "bancarios": "Gastos bancarios",
    "inversion": "Bienes de inversión (amortizables)",
    "otros": "Otros gastos",
}

INCOME_CATEGORIES = {
    "ventas": "Ventas de bienes",
    "servicios": "Prestación de servicios",
    "servicios_electronicos": "Servicios electrónicos, de telecomunicaciones o de radiodifusión (descargas, SaaS, "
                              "streaming…)",
    "subvenciones": "Subvenciones",
    "otros_ingresos": "Otros ingresos",
}

# Tipo de operación: determina en qué casillas / modelos se declara.
OPERATION_KINDS = {
    "nacional": "Operación interior (IVA español)",
    "intracomunitaria": "Intracomunitaria (UE, con NIF-IVA)",
    "oss": "Venta a un particular de otro país de la UE con el IVA de ese país (ventanilla única, OSS)",
    "exportacion": "Exportación / importación (fuera de la UE)",
    "isp": "Inversión del sujeto pasivo (ISP)",
    "exenta": "Exenta de IVA (art. 20 LIVA)",
    "no_sujeta": "No sujeta a IVA",
}

# Impuesto indirecto de la factura: IVA (península y Baleares), IGIC (Canarias) o IPSI (Ceuta y Melilla)
TAX_KINDS = {"IVA": "IVA", "IGIC": "IGIC (Canarias)", "IPSI": "IPSI (Ceuta y Melilla)"}


def operation_kinds_for(tax: str) -> dict:
    """Tipos de operación con el nombre del impuesto que corresponde (IGIC o IPSI fuera del territorio del IVA)."""
    if tax == "IVA":
        return dict(OPERATION_KINDS)
    return {"nacional": f"Operación interior ({tax})", "exportacion": "Exportación / importación (fuera de "
            + ("Canarias)" if tax == "IGIC" else "Ceuta y Melilla)"), "isp": f"Inversión del sujeto pasivo ({tax})",
            "exenta": f"Exenta de {tax}", "no_sujeta": f"No sujeta a {tax}"}

def operation_label(kind: str, tax: str | None = "IVA") -> str:
    """Nombre del tipo de operación con el impuesto de la factura (p. ej. «Operación interior (IGIC)»)."""
    labels = operation_kinds_for(tax or "IVA")
    return labels.get(kind) or OPERATION_KINDS.get(kind, kind or "")


# Claves Verifactu de tipo de factura (TipoFactura).
VERIFACTU_INVOICE_TYPES = {
    "F1": "Factura completa (art. 6, 7.2 y 7.3 RD 1619/2012)",
    "F2": "Factura simplificada (ticket)",
    "F3": "Factura emitida en sustitución de simplificadas",
    "R1": "Rectificativa (art. 80.1, 80.2 y error fundado en derecho)",
    "R2": "Rectificativa (art. 80.3 — concurso)",
    "R3": "Rectificativa (art. 80.4 — créditos incobrables)",
    "R4": "Rectificativa (resto de causas)",
    "R5": "Rectificativa de factura simplificada",
}


class Invoice(db.Model):
    """Factura emitida o recibida.

    Una factura emitida en estado distinto de ``borrador`` es inmutable: para
    corregirla hay que emitir una rectificativa (exigencia legal y Verifactu).
    """

    __tablename__ = "invoices"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    direction = db.Column(db.String(10), nullable=False)  # emitida | recibida
    status = db.Column(db.String(15), nullable=False, default="borrador")
    # emitida: borrador | emitida | pagada | anulada ; recibida: registrada | pagada

    series_id = db.Column(db.Integer, db.ForeignKey("invoice_series.id"))
    seq = db.Column(db.Integer)  # número correlativo dentro de la serie/año
    number = db.Column(db.String(60), index=True)  # número completo (o del proveedor)
    year = db.Column(db.Integer, index=True)
    invoice_type = db.Column(db.String(3), nullable=False, default="F1")
    rectified_invoice_id = db.Column(db.Integer, db.ForeignKey("invoices.id"))
    rectification_reason = db.Column(db.Text)

    issue_date = db.Column(db.Date, nullable=False, default=date.today, index=True)
    operation_date = db.Column(db.Date)
    due_date = db.Column(db.Date)
    paid_date = db.Column(db.Date)

    contact_id = db.Column(db.Integer, db.ForeignKey("contacts.id"))
    # Snapshot de los datos del contacto en el momento de emitir (inalterable).
    contact_name = db.Column(db.String(200))
    contact_nif = db.Column(db.String(30))
    contact_address = db.Column(db.String(400))
    contact_country = db.Column(db.String(2), default="ES")

    category = db.Column(db.String(40))
    operation_kind = db.Column(db.String(20), nullable=False, default="nacional")
    tax_kind = db.Column(db.String(5), nullable=False, default="IVA")  # IVA | IGIC (Canarias) | IPSI (Ceuta, Melilla)
    oss_country = db.Column(db.String(2))  # ventanilla única: Estado miembro de consumo
    intracom_key = db.Column(db.String(1))  # 349: E, A, S, I…
    aeat_concept = db.Column(db.String(3))  # libros registro: concepto de ingreso (I01…) o gasto (G01…); vacío = por categoría
    accounting_account = db.Column(db.String(12))  # cuenta del PGC (p. ej. 629 o 217); vacía = según la categoría
    deductible = db.Column(db.Boolean, nullable=False, default=True)
    deductible_pct = db.Column(db.Numeric(5, 2), nullable=False, default=Decimal("100"))
    is_investment_good = db.Column(db.Boolean, nullable=False, default=False)

    irpf_rate = db.Column(db.Numeric(5, 2), nullable=False, default=Decimal("0"))
    base_total = db.Column(db.Numeric(12, 2), nullable=False, default=Decimal("0"))
    vat_total = db.Column(db.Numeric(12, 2), nullable=False, default=Decimal("0"))
    surcharge_total = db.Column(db.Numeric(12, 2), nullable=False, default=Decimal("0"))
    irpf_total = db.Column(db.Numeric(12, 2), nullable=False, default=Decimal("0"))
    total = db.Column(db.Numeric(12, 2), nullable=False, default=Decimal("0"))

    concept = db.Column(db.String(255))
    notes = db.Column(db.Text)
    legal_mention = db.Column(db.String(255))  # p. ej. "Operación exenta art. 20.Uno.9º LIVA"
    payment_method = db.Column(db.String(60))

    issued_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    series = db.relationship("InvoiceSeries")
    contact = db.relationship("Contact")
    # selectin: las líneas de todas las facturas de una consulta se cargan de una vez (antes, una consulta por
    # factura: los modelos y los libros registro hacían cientos). Los documentos solo hacen falta en los listados:
    # allí se piden con selectinload (invoices.index, dashboards).
    lines = db.relationship("InvoiceLine", back_populates="invoice", cascade="all, delete-orphan",
                            order_by="InvoiceLine.position", lazy="selectin")
    documents = db.relationship("Document", back_populates="invoice")
    rectified_invoice = db.relationship("Invoice", remote_side=[id])
    verifactu_records = db.relationship("VerifactuRecord", back_populates="invoice",
                                        order_by="VerifactuRecord.id")

    __table_args__ = (
        db.Index("ix_invoice_user_dir_date", "user_id", "direction", "issue_date"),
        db.UniqueConstraint("user_id", "series_id", "year", "seq", name="uq_invoice_series_seq"),
    )

    @property
    def is_locked(self) -> bool:
        return self.direction == "emitida" and self.status != "borrador"

    @property
    def display_number(self) -> str:
        return self.number or f"Borrador #{self.id}"

    @property
    def quarter(self) -> int:
        return (self.issue_date.month - 1) // 3 + 1

    @property
    def tax_label(self) -> str:
        """Nombre del impuesto en la factura: IVA, IGIC, IPSI o «IVA de Alemania» (ventanilla única)."""
        if self.operation_kind == "oss":
            from .fiscal.indirectos import country_name

            return f"IVA de {country_name(self.oss_country or self.contact_country)}"
        return self.tax_kind or "IVA"

    @property
    def deductible_vat(self) -> Decimal:
        if self.direction != "recibida" or not self.deductible:
            return Decimal("0.00")
        return money(Decimal(self.vat_total) * Decimal(self.deductible_pct) / 100)

    @property
    def deductible_base(self) -> Decimal:
        if self.direction != "recibida" or not self.deductible:
            return Decimal("0.00")
        return money(Decimal(self.base_total) * Decimal(self.deductible_pct) / 100)

    def vat_breakdown(self) -> list[dict]:
        """Agrupa bases y cuotas por tipo de IVA (necesario en factura y 303)."""
        groups: dict[Decimal, dict] = {}
        for line in self.lines:
            rate = Decimal(line.vat_rate)
            g = groups.setdefault(rate, {"rate": rate, "base": Decimal("0"), "vat": Decimal("0"),
                                         "surcharge_rate": Decimal(line.surcharge_rate or 0),
                                         "surcharge": Decimal("0")})
            g["base"] += Decimal(line.base)
            g["vat"] += Decimal(line.vat_amount)
            g["surcharge"] += Decimal(line.surcharge_amount or 0)
        return [
            {**g, "base": money(g["base"]), "vat": money(g["vat"]), "surcharge": money(g["surcharge"])}
            for _, g in sorted(groups.items(), key=lambda kv: kv[0], reverse=True)
        ]

    def recompute_totals(self) -> None:
        base = vat = surcharge = Decimal("0")
        for line in self.lines:
            line.recompute()
            base += Decimal(line.base)
            vat += Decimal(line.vat_amount)
            surcharge += Decimal(line.surcharge_amount or 0)
        self.base_total = money(base)
        self.vat_total = money(vat)
        self.surcharge_total = money(surcharge)
        self.irpf_total = money(base * Decimal(self.irpf_rate or 0) / 100)
        if self.is_self_assessed:
            # ISP / adquisición intracomunitaria: el IVA lo autorrepercute el
            # destinatario (casillas 10-13 y 36-37 del 303); no se paga al proveedor.
            self.total = money(self.base_total - self.irpf_total)
        else:
            self.total = money(self.base_total + self.vat_total + self.surcharge_total - self.irpf_total)

    @property
    def is_self_assessed(self) -> bool:
        """ISP / adquisición intracomunitaria / servicio de fuera de la UE (art. 84.Uno.2º LIVA)."""
        if self.direction != "recibida":
            return False
        if self.operation_kind in {"intracomunitaria", "isp"}:
            return True
        return self.operation_kind == "exportacion" and self.is_service

    @property
    def is_dua(self) -> bool:
        """Documento único administrativo de importación (formato AAPP00RRRRAAAAAAAD, 18 posiciones)."""
        import re as _re

        return bool(_re.fullmatch(r"\d{2}[A-Z]{2}\d{13}[0-9A-Z]", (self.number or "").replace(" ", "").upper()))

    @property
    def is_service(self) -> bool:
        services = {"servicios", "servicios_profesionales", "software", "publicidad", "formacion"}
        if self.intracom_key:
            return self.intracom_key in {"S", "I"}
        return self.category in services or self.category is None


class InvoiceLine(db.Model):
    __tablename__ = "invoice_lines"

    id = db.Column(db.Integer, primary_key=True)
    invoice_id = db.Column(db.Integer, db.ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False, index=True)
    position = db.Column(db.Integer, nullable=False, default=0)
    description = db.Column(db.String(500), nullable=False)
    quantity = db.Column(db.Numeric(12, 3), nullable=False, default=Decimal("1"))
    unit_price = db.Column(db.Numeric(12, 4), nullable=False, default=Decimal("0"))
    discount_pct = db.Column(db.Numeric(5, 2), nullable=False, default=Decimal("0"))
    vat_rate = db.Column(db.Numeric(5, 2), nullable=False, default=Decimal("21"))
    surcharge_rate = db.Column(db.Numeric(5, 2), nullable=False, default=Decimal("0"))
    base = db.Column(db.Numeric(12, 2), nullable=False, default=Decimal("0"))
    vat_amount = db.Column(db.Numeric(12, 2), nullable=False, default=Decimal("0"))
    surcharge_amount = db.Column(db.Numeric(12, 2), nullable=False, default=Decimal("0"))

    invoice = db.relationship("Invoice", back_populates="lines")

    def recompute(self) -> None:
        gross = Decimal(self.quantity) * Decimal(self.unit_price)
        net = gross * (Decimal(100) - Decimal(self.discount_pct or 0)) / Decimal(100)
        self.base = money(net)
        self.vat_amount = money(Decimal(self.base) * Decimal(self.vat_rate) / 100)
        self.surcharge_amount = money(Decimal(self.base) * Decimal(self.surcharge_rate or 0) / 100)


# ---------------------------------------------------------------------------
# Documents (ficheros físicos: PDF / imagen)
# ---------------------------------------------------------------------------
class Document(db.Model):
    __tablename__ = "documents"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    invoice_id = db.Column(db.Integer, db.ForeignKey("invoices.id", ondelete="SET NULL"), index=True)
    filing_id = db.Column(db.Integer, db.ForeignKey("tax_filings.id", ondelete="SET NULL"), index=True)
    kind = db.Column(db.String(20), nullable=False, default="factura")  # factura | justificante | otro
    original_name = db.Column(db.String(255), nullable=False)
    stored_name = db.Column(db.String(255), nullable=False, unique=True)
    mime_type = db.Column(db.String(100), nullable=False)
    size_bytes = db.Column(db.Integer, nullable=False)
    sha256 = db.Column(db.String(64), nullable=False)
    generated = db.Column(db.Boolean, nullable=False, default=False)  # PDF generado por la app
    uploaded_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    invoice = db.relationship("Invoice", back_populates="documents")
    filing = db.relationship("TaxFiling", back_populates="documents")

    @property
    def is_pdf(self) -> bool:
        return self.mime_type == "application/pdf"

    @property
    def is_image(self) -> bool:
        return self.mime_type.startswith("image/")


# ---------------------------------------------------------------------------
# Verifactu (registros de facturación encadenados)
# ---------------------------------------------------------------------------
class VerifactuRecord(db.Model):
    """Registro de facturación (alta o anulación) — Orden HAC/1177/2024.

    Los registros son **inalterables**: un listener de SQLAlchemy impide
    cualquier UPDATE de los campos que forman la huella y cualquier DELETE.
    Solo el estado de remisión a la AEAT puede actualizarse.
    """

    __tablename__ = "verifactu_records"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    invoice_id = db.Column(db.Integer, db.ForeignKey("invoices.id", ondelete="RESTRICT"), index=True)
    record_type = db.Column(db.String(10), nullable=False)  # alta | anulacion
    chain_seq = db.Column(db.Integer, nullable=False)

    nif_emisor = db.Column(db.String(20), nullable=False)
    num_serie = db.Column(db.String(60), nullable=False)
    fecha_expedicion = db.Column(db.String(10), nullable=False)  # dd-mm-aaaa
    tipo_factura = db.Column(db.String(3))
    cuota_total = db.Column(db.String(20))
    importe_total = db.Column(db.String(20))
    prev_hash = db.Column(db.String(64), nullable=False, default="")
    fecha_hora_huso = db.Column(db.String(40), nullable=False)
    hash = db.Column(db.String(64), nullable=False, unique=True)
    hash_input = db.Column(db.Text, nullable=False)
    xml_payload = db.Column(LongText)
    qr_url = db.Column(db.String(500))
    environment = db.Column(db.String(20), nullable=False, default="pruebas")

    # Campos de remisión (sí pueden actualizarse)
    submission_status = db.Column(db.String(20), nullable=False, default="pendiente")
    # pendiente | enviado | aceptado | aceptado_errores | rechazado
    submission_response = db.Column(LongText)
    submitted_at = db.Column(db.DateTime)
    csv_aeat = db.Column(db.String(64))

    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    invoice = db.relationship("Invoice", back_populates="verifactu_records")

    __table_args__ = (db.UniqueConstraint("user_id", "chain_seq", name="uq_verifactu_chain"),)

    IMMUTABLE_FIELDS = (
        "user_id", "invoice_id", "record_type", "chain_seq", "nif_emisor", "num_serie",
        "fecha_expedicion", "tipo_factura", "cuota_total", "importe_total", "prev_hash",
        "fecha_hora_huso", "hash", "hash_input", "xml_payload", "qr_url", "environment",
    )


class VerifactuImmutableError(RuntimeError):
    pass


@event.listens_for(Session, "before_flush")
def _protect_verifactu_records(session, flush_context, instances):  # pragma: no cover - trivial guard
    for obj in session.deleted:
        if isinstance(obj, VerifactuRecord):
            raise VerifactuImmutableError("Los registros Verifactu no pueden borrarse.")
    for obj in session.dirty:
        if isinstance(obj, VerifactuRecord):
            state = db.inspect(obj)
            for field in VerifactuRecord.IMMUTABLE_FIELDS:
                if state.attrs[field].history.has_changes():
                    raise VerifactuImmutableError(f"El campo '{field}' de un registro Verifactu es inalterable.")


# ---------------------------------------------------------------------------
# Tax filings (presentaciones de modelos AEAT)
# ---------------------------------------------------------------------------
class TaxFiling(db.Model):
    __tablename__ = "tax_filings"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    model = db.Column(db.String(5), nullable=False)       # "303", "130"…
    year = db.Column(db.Integer, nullable=False)
    period = db.Column(db.String(3), nullable=False)      # 1T..4T, 0A (anual), 01..12, AL (alta), MO, BA
    status = db.Column(db.String(15), nullable=False, default="pendiente")  # pendiente | borrador | presentado
    result_amount = db.Column(db.Numeric(12, 2))
    result_type = db.Column(db.String(20))  # ingresar | devolver | compensar | cero | negativa | informativa
    data_json = db.Column(LongText)         # snapshot de casillas al generar el borrador
    presented_at = db.Column(db.DateTime)
    csv_code = db.Column(db.String(64))     # Código Seguro de Verificación del justificante
    receipt_number = db.Column(db.String(64))
    notes = db.Column(db.Text)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    documents = db.relationship("Document", back_populates="filing")

    __table_args__ = (db.UniqueConstraint("user_id", "model", "year", "period", name="uq_filing"),)


# ---------------------------------------------------------------------------
# Inmuebles arrendados (rendimientos del capital inmobiliario — IRPF)
# ---------------------------------------------------------------------------
class Property(db.Model):
    """Inmueble del contribuyente que se alquila (o se ha alquilado) a terceros.

    Los importes de ingresos y gastos se registran por el TOTAL del inmueble; el
    cálculo aplica después el porcentaje de titularidad del usuario.
    """
    __tablename__ = "properties"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    alias = db.Column(db.String(120), nullable=False)
    use = db.Column(db.String(15), nullable=False, default="vivienda")   # vivienda | local | garaje | otro
    urban = db.Column(db.Boolean, nullable=False, default=True)          # urbano / rústico
    catastral_ref = db.Column(db.String(20))
    address = db.Column(db.String(255))
    postal_code = db.Column(db.String(10))
    city = db.Column(db.String(120))
    province = db.Column(db.String(120))
    ownership_pct = db.Column(db.Numeric(5, 2), nullable=False, default=Decimal("100"))
    acquisition_kind = db.Column(db.String(10), nullable=False, default="onerosa")  # onerosa | lucrativa
    acquisition_date = db.Column(db.Date)
    acquisition_price = db.Column(db.Numeric(12, 2), nullable=False, default=0)    # precio o valor ISD
    acquisition_costs = db.Column(db.Numeric(12, 2), nullable=False, default=0)    # notaría, registro, ITP…
    cadastral_value = db.Column(db.Numeric(12, 2), nullable=False, default=0)      # valor catastral total
    cadastral_building_value = db.Column(db.Numeric(12, 2), nullable=False, default=0)  # construcción
    cadastral_revised = db.Column(db.Boolean, nullable=False, default=True)  # revisado desde 2012 → 1,1 %
    depreciation_pct = db.Column(db.Numeric(4, 2), nullable=False, default=Decimal("3"))
    prior_depreciation = db.Column(db.Numeric(12, 2), nullable=False, default=0)   # amortización de años anteriores a la app
    sale_date = db.Column(db.Date)
    notes = db.Column(db.Text)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    leases = db.relationship("Lease", back_populates="property", cascade="all, delete-orphan",
                             order_by="Lease.start_date")
    incomes = db.relationship("RentalIncome", back_populates="property", cascade="all, delete-orphan")
    expenses = db.relationship("RentalExpense", back_populates="property", cascade="all, delete-orphan")
    carryovers = db.relationship("RentalCarryover", back_populates="property", cascade="all, delete-orphan")

    @property
    def situacion(self) -> str:
        """Clave de situación AEAT: 1 España (salvo PV/Navarra) con ref. catastral, 2 País Vasco,
        3 Navarra, 4 sin referencia catastral."""
        if not self.catastral_ref:
            return "4"
        cp = (self.postal_code or "")[:2]
        if cp in {"01", "20", "48"}:
            return "2"
        if cp == "31":
            return "3"
        return "1"


class Tenant(db.Model):
    """Inquilino: su ficha es una sola aunque tenga varios contratos o varios inmuebles a lo largo del tiempo."""
    __tablename__ = "tenants"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name = db.Column(db.String(200), nullable=False)
    nif = db.Column(db.String(30))
    email = db.Column(db.String(255))
    phone = db.Column(db.String(30))
    birth_date = db.Column(db.Date)
    address = db.Column(db.String(255))   # domicilio a efectos de notificaciones, si no es el inmueble alquilado
    iban = db.Column(db.String(40))       # cuenta desde la que paga o a la que se devuelve la fianza
    notes = db.Column(db.Text)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    leases = db.relationship("Lease", back_populates="tenant", order_by="Lease.start_date")


class Lease(db.Model):
    """Contrato de arrendamiento (determina la reducción del art. 23.2 LIRPF)."""
    __tablename__ = "leases"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    property_id = db.Column(db.Integer, db.ForeignKey("properties.id", ondelete="CASCADE"), nullable=False, index=True)
    tenant_id = db.Column(db.Integer, db.ForeignKey("tenants.id", ondelete="SET NULL", name="fk_leases_tenant"),
                          index=True)
    tenant_name = db.Column(db.String(200), nullable=False)  # como figura en el contrato
    tenant_nif = db.Column(db.String(30))
    kind = db.Column(db.String(15), nullable=False, default="vivienda")  # vivienda | temporada | turistico | local | otro
    contract_date = db.Column(db.Date, nullable=False)
    start_date = db.Column(db.Date, nullable=False)
    end_date = db.Column(db.Date)
    # Renta INICIAL del contrato (la que cuenta para la reducción del 90 % y los límites). Las actualizaciones
    # posteriores están en ``rents``: la renta vigente en una fecha la da ``rent_on``.
    monthly_rent = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    deposit = db.Column(db.Numeric(12, 2))             # fianza legal (art. 36 LAU)
    extra_guarantee = db.Column(db.Numeric(12, 2))     # garantías adicionales (depósito, aval)
    deposit_returned_on = db.Column(db.Date)
    vat_rate = db.Column(db.Numeric(5, 2), nullable=False, default=0)        # 21 en locales sujetos a IVA
    withholding_rate = db.Column(db.Numeric(5, 2), nullable=False, default=0)  # 19 si el inquilino retiene (115)
    related_party = db.Column(db.Boolean, nullable=False, default=False)  # cónyuge o pariente hasta 3.er grado
    # Datos para la reducción por arrendamiento de vivienda
    tense_zone = db.Column(db.Boolean, nullable=False, default=False)
    young_tenant = db.Column(db.Boolean, nullable=False, default=False)   # 18 a 35 años
    first_rental = db.Column(db.Boolean, nullable=False, default=False)
    previous_rent = db.Column(db.Numeric(12, 2))                          # última renta del contrato anterior (actualizada)
    social_rental = db.Column(db.Boolean, nullable=False, default=False)  # Administración/ESAL o programa público
    rehabilitated = db.Column(db.Boolean, nullable=False, default=False)  # obras art. 41.1 RIRPF en los 2 años previos
    large_holder = db.Column(db.Boolean, nullable=False, default=False)   # gran tenedor (Ley 12/2023)
    # Renta inicial frente al límite del sistema estatal de índices de precios de referencia:
    # debajo | igual_superior | sin_limite (no hay límite aplicable o no se conoce)
    price_limit = db.Column(db.String(15), nullable=False, default="sin_limite")
    renewal_same_tenant = db.Column(db.Boolean, nullable=False, default=False)  # nuevo contrato con el mismo inquilino tras 5 años/prórroga
    tacit_extension_from = db.Column(db.Date)   # inicio de la prórroga tácita (art. 10.1 LAU)
    reduction_override = db.Column(db.Numeric(5, 2))  # % fijado manualmente (prevalece sobre el sugerido)
    notes = db.Column(db.Text)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    def rent_on(self, day: date) -> Decimal:
        """Renta mensual vigente un día: la última actualización con efectos en esa fecha o antes, o la inicial."""
        current = Decimal(self.monthly_rent or 0)
        for r in sorted(self.rents, key=lambda x: x.effective_date):
            if r.effective_date > day:
                break
            current = Decimal(r.monthly_rent)
        return current

    @property
    def current_rent(self) -> Decimal:
        """Renta vigente hoy (o la última que tuvo, si el contrato ya terminó)."""
        day = date.today()
        if self.end_date and self.end_date < day:
            day = self.end_date
        return self.rent_on(max(day, self.start_date))

    # Al final: «property» tapa el decorador del mismo nombre dentro de la clase
    property = db.relationship("Property", back_populates="leases")
    tenant = db.relationship("Tenant", back_populates="leases")
    rents = db.relationship("LeaseRent", back_populates="lease", cascade="all, delete-orphan",
                            order_by="LeaseRent.effective_date")


class LeaseRent(db.Model):
    """Cambio de la renta de un contrato (IPC, índice de referencia, acuerdo…): forma el histórico de precios."""
    __tablename__ = "lease_rents"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    lease_id = db.Column(db.Integer, db.ForeignKey("leases.id", ondelete="CASCADE"), nullable=False, index=True)
    effective_date = db.Column(db.Date, nullable=False)
    monthly_rent = db.Column(db.Numeric(12, 2), nullable=False)
    reason = db.Column(db.String(15), nullable=False, default="acuerdo")
    # ipc | irav | acuerdo | mejoras | rebaja | otro
    notes = db.Column(db.String(255))
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    lease = db.relationship("Lease", back_populates="rents")

    __table_args__ = (db.UniqueConstraint("lease_id", "effective_date", name="uq_lease_rent_date"),)


class RentalIncome(db.Model):
    """Ingreso íntegro del alquiler (todo lo que paga el inquilino, sin IVA)."""
    __tablename__ = "rental_incomes"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    property_id = db.Column(db.Integer, db.ForeignKey("properties.id", ondelete="CASCADE"), nullable=False, index=True)
    lease_id = db.Column(db.Integer, db.ForeignKey("leases.id", ondelete="SET NULL"), index=True)
    date = db.Column(db.Date, nullable=False)          # fecha de exigibilidad (devengo)
    concept = db.Column(db.String(15), nullable=False, default="renta")  # renta | repercutidos | otros
    amount = db.Column(db.Numeric(12, 2), nullable=False)   # sin IVA
    withholding = db.Column(db.Numeric(12, 2), nullable=False, default=0)  # retención soportada
    collected = db.Column(db.Boolean, nullable=False, default=True)
    description = db.Column(db.String(255))
    document_id = db.Column(db.Integer, db.ForeignKey("documents.id", ondelete="SET NULL"))
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    property = db.relationship("Property", back_populates="incomes")
    lease = db.relationship("Lease")
    document = db.relationship("Document")


class RentalExpense(db.Model):
    """Gasto del inmueble, clasificado según el art. 13 del Reglamento del IRPF."""
    __tablename__ = "rental_expenses"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    property_id = db.Column(db.Integer, db.ForeignKey("properties.id", ondelete="CASCADE"), nullable=False, index=True)
    date = db.Column(db.Date, nullable=False)
    category = db.Column(db.String(20), nullable=False)
    amount = db.Column(db.Numeric(12, 2), nullable=False)   # incluido el IVA no deducible
    # anual: cubre todo el año → solo la parte de los días alquilados; fecha: deducible si la fecha cae en
    # un día alquilado (recibos mensuales); integro: gasto hecho para el alquiler, deducible entero.
    allocation = db.Column(db.String(10), nullable=False, default="anual")
    description = db.Column(db.String(255))
    provider_name = db.Column(db.String(200))
    provider_nif = db.Column(db.String(30))
    document_id = db.Column(db.Integer, db.ForeignKey("documents.id", ondelete="SET NULL"))
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    property = db.relationship("Property", back_populates="expenses")
    document = db.relationship("Document")


class RentalCarryover(db.Model):
    """Intereses y gastos de reparación pendientes de años anteriores a la app
    (exceso sobre los ingresos, deducible en los 4 años siguientes)."""
    __tablename__ = "rental_carryovers"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    property_id = db.Column(db.Integer, db.ForeignKey("properties.id", ondelete="CASCADE"), nullable=False, index=True)
    origin_year = db.Column(db.Integer, nullable=False)
    amount = db.Column(db.Numeric(12, 2), nullable=False)

    property = db.relationship("Property", back_populates="carryovers")

    __table_args__ = (db.UniqueConstraint("property_id", "origin_year", name="uq_carryover_year"),)


# ---------------------------------------------------------------------------
# Finanzas personales: cualquier gasto, con su clasificación fiscal
# ---------------------------------------------------------------------------
class PersonalExpense(db.Model):
    """Gasto de cualquier tipo (personal o profesional) con su etiqueta fiscal.

    La etiqueta la pone el usuario o un asistente de IA por MCP. Si el gasto es de
    la actividad o de un inmueble alquilado, se enlaza con la factura recibida o
    con el gasto del inmueble que se registra para Hacienda (sin duplicarlo).
    """
    __tablename__ = "personal_expenses"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    date = db.Column(db.Date, nullable=False, index=True)
    amount = db.Column(db.Numeric(12, 2), nullable=False)     # importe pagado, IVA incluido
    concept = db.Column(db.String(255), nullable=False)
    merchant = db.Column(db.String(200))
    merchant_nif = db.Column(db.String(30))
    category = db.Column(db.String(30), nullable=False, default="otros")
    payment_method = db.Column(db.String(20), nullable=False, default="tarjeta")
    # pendiente | actividad | alquiler | renta | no_deducible
    fiscal_status = db.Column(db.String(15), nullable=False, default="pendiente", index=True)
    deductible_pct = db.Column(db.Numeric(5, 2), nullable=False, default=0)
    fiscal_reason = db.Column(db.Text)
    classified_by = db.Column(db.String(60))       # «usuario», «Claude», «Grok»…
    classified_at = db.Column(db.DateTime)
    tags = db.Column(db.String(255))
    notes = db.Column(db.Text)
    invoice_id = db.Column(db.Integer, db.ForeignKey("invoices.id", ondelete="SET NULL"), index=True)
    rental_expense_id = db.Column(db.Integer, db.ForeignKey("rental_expenses.id", ondelete="SET NULL"))
    document_id = db.Column(db.Integer, db.ForeignKey("documents.id", ondelete="SET NULL"))
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    invoice = db.relationship("Invoice")
    rental_expense = db.relationship("RentalExpense")
    document = db.relationship("Document")

    @property
    def tag_list(self) -> list[str]:
        return [t.strip() for t in (self.tags or "").split(",") if t.strip()]

    @property
    def is_deductible(self) -> bool:
        return self.fiscal_status in {"actividad", "alquiler", "renta"} and Decimal(self.deductible_pct or 0) > 0

    @property
    def deductible_amount(self) -> Decimal:
        if self.fiscal_status not in {"actividad", "alquiler", "renta"}:
            return Decimal("0.00")
        return money(Decimal(self.amount) * Decimal(self.deductible_pct or 0) / 100)


# ---------------------------------------------------------------------------
# Seguridad Social (RETA)
# ---------------------------------------------------------------------------
class SocialSecurityProfile(db.Model):
    __tablename__ = "ss_profiles"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)
    affiliation_number = db.Column(db.String(15))    # n.º de afiliación (NUSS)
    start_date = db.Column(db.Date)                  # alta en el RETA
    end_date = db.Column(db.Date)                    # baja
    kind = db.Column(db.String(20), nullable=False, default="persona_fisica")  # persona_fisica | societario | familiar
    expected_monthly_income = db.Column(db.Numeric(12, 2))  # rendimientos netos mensuales comunicados
    chosen_base = db.Column(db.Numeric(12, 2))              # base de cotización elegida
    flat_rate_start = db.Column(db.Date)                    # inicio de la tarifa plana
    flat_rate_months = db.Column(db.Integer, nullable=False, default=0)  # 0 = sin tarifa plana; 12 o 24
    multiple_activity = db.Column(db.Boolean, nullable=False, default=False)  # pluriactividad
    direct_debit = db.Column(db.Boolean, nullable=False, default=True)
    register_as_expense = db.Column(db.Boolean, nullable=False, default=True)  # cuota pagada → gasto de la actividad
    notes = db.Column(db.Text)


class SocialSecurityPayment(db.Model):
    """Cuota mensual (prevista o pagada), regularización o recargo de la TGSS."""
    __tablename__ = "ss_payments"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    year = db.Column(db.Integer, nullable=False)
    month = db.Column(db.Integer, nullable=False)
    kind = db.Column(db.String(15), nullable=False, default="cuota")  # cuota | regularizacion | recargo | devolucion
    base = db.Column(db.Numeric(12, 2))
    rate = db.Column(db.Numeric(5, 2))
    amount = db.Column(db.Numeric(12, 2), nullable=False)
    due_date = db.Column(db.Date, nullable=False)
    status = db.Column(db.String(12), nullable=False, default="prevista")  # prevista | pagada | impagada
    paid_date = db.Column(db.Date)
    description = db.Column(db.String(255))
    document_id = db.Column(db.Integer, db.ForeignKey("documents.id", ondelete="SET NULL"))
    invoice_id = db.Column(db.Integer, db.ForeignKey("invoices.id", ondelete="SET NULL"))
    personal_expense_id = db.Column(db.Integer, db.ForeignKey("personal_expenses.id", ondelete="SET NULL"))
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    document = db.relationship("Document")
    invoice = db.relationship("Invoice")
    personal_expense = db.relationship("PersonalExpense")

    __table_args__ = (db.Index("ix_ss_payment_period", "user_id", "year", "month", "kind"),)


# ---------------------------------------------------------------------------
# Presupuestos
# ---------------------------------------------------------------------------
QUOTE_STATUSES = {
    "borrador": "Borrador", "enviado": "Enviado", "aceptado": "Aceptado", "rechazado": "Rechazado",
    "facturado": "Facturado",
}


class Quote(db.Model):
    """Presupuesto a un cliente. No tiene efectos fiscales: solo la factura que se genera al aceptarlo."""
    __tablename__ = "quotes"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    seq = db.Column(db.Integer, nullable=False)
    year = db.Column(db.Integer, nullable=False)
    number = db.Column(db.String(30), nullable=False)
    status = db.Column(db.String(12), nullable=False, default="borrador")
    issue_date = db.Column(db.Date, nullable=False, default=date.today)
    valid_until = db.Column(db.Date)

    contact_id = db.Column(db.Integer, db.ForeignKey("contacts.id", ondelete="SET NULL"))
    contact_name = db.Column(db.String(200))
    contact_nif = db.Column(db.String(30))
    contact_address = db.Column(db.String(400))
    contact_country = db.Column(db.String(2), default="ES")

    category = db.Column(db.String(40), default="servicios")
    operation_kind = db.Column(db.String(20), nullable=False, default="nacional")
    tax_kind = db.Column(db.String(5), nullable=False, default="IVA")  # IVA | IGIC | IPSI
    oss_country = db.Column(db.String(2))
    irpf_rate = db.Column(db.Numeric(5, 2), nullable=False, default=Decimal("0"))
    base_total = db.Column(db.Numeric(12, 2), nullable=False, default=Decimal("0"))
    vat_total = db.Column(db.Numeric(12, 2), nullable=False, default=Decimal("0"))
    surcharge_total = db.Column(db.Numeric(12, 2), nullable=False, default=Decimal("0"))
    irpf_total = db.Column(db.Numeric(12, 2), nullable=False, default=Decimal("0"))
    total = db.Column(db.Numeric(12, 2), nullable=False, default=Decimal("0"))

    concept = db.Column(db.String(255))
    conditions = db.Column(db.Text)          # condiciones: plazos, forma de pago, garantía…
    notes = db.Column(db.Text)
    payment_method = db.Column(db.String(60))
    legal_mention = db.Column(db.String(255))

    sent_at = db.Column(db.DateTime)
    decided_at = db.Column(db.DateTime)      # aceptado o rechazado
    rejection_reason = db.Column(db.String(255))
    invoice_id = db.Column(db.Integer, db.ForeignKey("invoices.id", ondelete="SET NULL"))
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    contact = db.relationship("Contact")
    invoice = db.relationship("Invoice")
    lines = db.relationship("QuoteLine", back_populates="quote", cascade="all, delete-orphan",
                            order_by="QuoteLine.position")

    __table_args__ = (db.UniqueConstraint("user_id", "year", "seq", name="uq_quote_seq"),)

    # Atributos que usa el generador de PDF (compartido con las facturas)
    is_quote = True
    invoice_type = "PR"
    direction = "emitida"
    intracom_key = None
    verifactu_records: list = []

    @property
    def display_number(self) -> str:
        return self.number

    @property
    def tax_label(self) -> str:
        """IVA, IGIC, IPSI o «IVA de Alemania» (ventanilla única), como en la factura."""
        if self.operation_kind == "oss":
            from .fiscal.indirectos import country_name

            return f"IVA de {country_name(self.oss_country or self.contact_country)}"
        return self.tax_kind or "IVA"

    @property
    def is_expired(self) -> bool:
        return self.status in {"borrador", "enviado"} and bool(self.valid_until) and self.valid_until < date.today()

    @property
    def effective_status(self) -> str:
        return "caducado" if self.is_expired else self.status

    @property
    def is_editable(self) -> bool:
        return self.status in {"borrador", "enviado", "rechazado"}

    @property
    def is_self_assessed(self) -> bool:
        return False

    def vat_breakdown(self) -> list[dict]:
        return Invoice.vat_breakdown(self)  # misma agrupación por tipo que una factura

    def recompute_totals(self) -> None:
        base = vat = surcharge = Decimal("0")
        for line in self.lines:
            line.recompute()
            base += Decimal(line.base)
            vat += Decimal(line.vat_amount)
            surcharge += Decimal(line.surcharge_amount or 0)
        self.base_total, self.vat_total, self.surcharge_total = money(base), money(vat), money(surcharge)
        self.irpf_total = money(base * Decimal(self.irpf_rate or 0) / 100)
        self.total = money(self.base_total + self.vat_total + self.surcharge_total - self.irpf_total)


class QuoteLine(db.Model):
    __tablename__ = "quote_lines"

    id = db.Column(db.Integer, primary_key=True)
    quote_id = db.Column(db.Integer, db.ForeignKey("quotes.id", ondelete="CASCADE"), nullable=False, index=True)
    position = db.Column(db.Integer, nullable=False, default=0)
    description = db.Column(db.String(500), nullable=False)
    quantity = db.Column(db.Numeric(12, 3), nullable=False, default=Decimal("1"))
    unit_price = db.Column(db.Numeric(12, 4), nullable=False, default=Decimal("0"))
    discount_pct = db.Column(db.Numeric(5, 2), nullable=False, default=Decimal("0"))
    vat_rate = db.Column(db.Numeric(5, 2), nullable=False, default=Decimal("21"))
    surcharge_rate = db.Column(db.Numeric(5, 2), nullable=False, default=Decimal("0"))
    base = db.Column(db.Numeric(12, 2), nullable=False, default=Decimal("0"))
    vat_amount = db.Column(db.Numeric(12, 2), nullable=False, default=Decimal("0"))
    surcharge_amount = db.Column(db.Numeric(12, 2), nullable=False, default=Decimal("0"))

    quote = db.relationship("Quote", back_populates="lines")

    def recompute(self) -> None:
        InvoiceLine.recompute(self)


# ---------------------------------------------------------------------------
# Contabilidad (Plan General de Contabilidad de pymes)
# ---------------------------------------------------------------------------
class LedgerAccount(db.Model):
    """Subcuenta o cuenta propia del usuario (las del PGC vienen de ``accounting/pgc.py``)."""
    __tablename__ = "ledger_accounts"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    code = db.Column(db.String(12), nullable=False)
    name = db.Column(db.String(120), nullable=False)
    contact_id = db.Column(db.Integer, db.ForeignKey("contacts.id", ondelete="SET NULL"))
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    __table_args__ = (db.UniqueConstraint("user_id", "code", name="uq_ledger_account_code"),)


class JournalEntry(db.Model):
    """Asiento del libro diario. ``source`` identifica los asientos automáticos (factura, cobro, IVA…)."""
    __tablename__ = "journal_entries"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    year = db.Column(db.Integer, nullable=False)
    date = db.Column(db.Date, nullable=False)
    concept = db.Column(db.String(255), nullable=False)
    kind = db.Column(db.String(20), nullable=False, default="manual")
    source = db.Column(db.String(60))
    document_ref = db.Column(db.String(80))
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    lines = db.relationship("JournalLine", back_populates="entry", cascade="all, delete-orphan",
                            order_by="JournalLine.position", lazy="selectin")

    __table_args__ = (db.Index("ix_journal_user_year_date", "user_id", "year", "date"),
                      db.Index("ix_journal_user_source", "user_id", "source"))

    @property
    def total(self) -> Decimal:
        return sum((Decimal(line.debit or 0) for line in self.lines), Decimal("0"))

    @property
    def is_auto(self) -> bool:
        return self.kind != "manual" and self.kind != "plantilla"


class JournalLine(db.Model):
    __tablename__ = "journal_lines"

    id = db.Column(db.Integer, primary_key=True)
    entry_id = db.Column(db.Integer, db.ForeignKey("journal_entries.id", ondelete="CASCADE"), nullable=False,
                         index=True)
    position = db.Column(db.Integer, nullable=False, default=0)
    account = db.Column(db.String(12), nullable=False, index=True)
    debit = db.Column(db.Numeric(14, 2), nullable=False, default=Decimal("0"))
    credit = db.Column(db.Numeric(14, 2), nullable=False, default=Decimal("0"))
    description = db.Column(db.String(255))
    nondeductible = db.Column(db.Boolean, nullable=False, default=False)  # gasto no deducible en el IS

    entry = db.relationship("JournalEntry", back_populates="lines")


class AccountingYear(db.Model):
    __tablename__ = "accounting_years"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    year = db.Column(db.Integer, nullable=False)
    status = db.Column(db.String(10), nullable=False, default="abierto")  # abierto | cerrado
    closed_at = db.Column(db.DateTime)

    __table_args__ = (db.UniqueConstraint("user_id", "year", name="uq_accounting_year"),)


# ---------------------------------------------------------------------------
# TicketBAI (Álava, Bizkaia, Gipuzkoa)
# ---------------------------------------------------------------------------
class TicketBaiRecord(db.Model):
    """Fichero TicketBAI de alta o anulación de una factura. Inalterable, como los registros Verifactu."""

    __tablename__ = "ticketbai_records"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    invoice_id = db.Column(db.Integer, db.ForeignKey("invoices.id", ondelete="RESTRICT"), index=True)
    record_type = db.Column(db.String(10), nullable=False)  # alta | anulacion
    chain_seq = db.Column(db.Integer, nullable=False)
    territorio = db.Column(db.String(10), nullable=False)
    nif_emisor = db.Column(db.String(20), nullable=False)
    serie = db.Column(db.String(20))
    numero = db.Column(db.String(40), nullable=False)
    fecha_expedicion = db.Column(db.String(10), nullable=False)  # dd-mm-aaaa
    hora_expedicion = db.Column(db.String(8), nullable=False)
    importe_total = db.Column(db.String(20))
    prev_signature = db.Column(db.String(100))  # 100 primeros caracteres de la firma del fichero anterior
    signature_value = db.Column(db.Text)
    tbai_id = db.Column(db.String(39), unique=True)
    qr_url = db.Column(db.String(500))
    xml = db.Column(LongText, nullable=False)
    signed = db.Column(db.Boolean, nullable=False, default=False)
    environment = db.Column(db.String(20), nullable=False, default="pruebas")

    submission_status = db.Column(db.String(20), nullable=False, default="pendiente")
    submission_response = db.Column(LongText)
    submitted_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    invoice = db.relationship("Invoice", backref=db.backref("ticketbai_records", lazy="select"))

    __table_args__ = (db.UniqueConstraint("user_id", "chain_seq", name="uq_ticketbai_chain"),)

    IMMUTABLE_FIELDS = ("user_id", "invoice_id", "record_type", "chain_seq", "territorio", "nif_emisor", "serie",
                        "numero", "fecha_expedicion", "hora_expedicion", "importe_total", "prev_signature",
                        "signature_value", "tbai_id", "qr_url", "xml", "signed", "environment")


@event.listens_for(Session, "before_flush")
def _protect_ticketbai_records(session, flush_context, instances):  # pragma: no cover - trivial guard
    for obj in session.deleted:
        if isinstance(obj, TicketBaiRecord):
            raise VerifactuImmutableError("Los ficheros TicketBAI no pueden borrarse.")
    for obj in session.dirty:
        if isinstance(obj, TicketBaiRecord):
            state = db.inspect(obj)
            for f in TicketBaiRecord.IMMUTABLE_FIELDS:
                if state.attrs[f].history.has_changes():
                    raise VerifactuImmutableError(f"El campo '{f}' de un fichero TicketBAI es inalterable.")


# ---------------------------------------------------------------------------
# Personal: trabajadores, contratos, nóminas y registro de jornada
# ---------------------------------------------------------------------------
class Employee(db.Model):
    """Trabajador por cuenta ajena, con los datos del modelo 145 para calcular su retención."""

    __tablename__ = "employees"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    first_name = db.Column(db.String(80), nullable=False)
    last_names = db.Column(db.String(120), nullable=False)
    nif = db.Column(db.String(20), nullable=False)
    # Los datos más sensibles se guardan cifrados en reposo (app/crypto_fields.py): no se puede buscar por ellos.
    naf = db.Column(EncryptedText)  # número de afiliación a la Seguridad Social
    birth_date = db.Column(db.Date)
    email = db.Column(db.String(255))
    phone = db.Column(db.String(30))
    address = db.Column(db.String(255))
    postal_code = db.Column(db.String(10))
    city = db.Column(db.String(120))
    province = db.Column(db.String(120))
    iban = db.Column(EncryptedText)
    # Modelo 145
    situacion_familiar = db.Column(db.Integer, nullable=False, default=3)
    nif_conyuge = db.Column(EncryptedText)
    discapacidad = db.Column(EncryptedText)  # "" | 33 | 33mov | 65 (dato de salud, art. 9 RGPD)
    movilidad_geografica = db.Column(db.Boolean, nullable=False, default=False)
    prestamo_vivienda = db.Column(db.Boolean, nullable=False, default=False)
    pension_compensatoria = db.Column(db.Numeric(12, 2))
    anualidades_alimentos = db.Column(db.Numeric(12, 2))
    descendientes = db.Column(EncryptedText)  # JSON: [{"anio": 2020, "entero": true, "discapacidad": ""}]
    ascendientes = db.Column(EncryptedText)  # JSON: [{"anio": 1950, "convivencia": 1, "discapacidad": ""}]
    irpf_manual_pct = db.Column(db.Numeric(5, 2))  # tipo pedido por el trabajador o tabla foral
    modelo145_fecha = db.Column(db.Date)
    notes = db.Column(EncryptedText)  # pueden contener datos de salud (bajas, adaptaciones del puesto)
    active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    contracts = db.relationship("EmploymentContract", back_populates="employee", cascade="all, delete-orphan",
                                order_by="EmploymentContract.start_date.desc()")

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_names}".strip()

    @property
    def current_contract(self):
        today = date.today()
        for c in self.contracts:
            if c.status == "vigente" and c.start_date <= today and (not c.end_date or c.end_date >= today):
                return c
        return next((c for c in self.contracts if c.status == "vigente"), None)


class EmploymentContract(db.Model):
    __tablename__ = "employment_contracts"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_id = db.Column(db.Integer, db.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    tipo = db.Column(db.String(30), nullable=False, default="indefinido")
    clave = db.Column(db.String(3), nullable=False, default="100")
    causa = db.Column(db.Text)  # temporales: causa concreta (art. 15 ET); sustitución: persona sustituida
    start_date = db.Column(db.Date, nullable=False)
    end_date = db.Column(db.Date)
    trial_days = db.Column(db.Integer)
    jornada = db.Column(db.String(10), nullable=False, default="completa")  # completa | parcial
    horas_semana = db.Column(db.Numeric(5, 2), nullable=False, default=Decimal("40"))
    horario = db.Column(db.String(255))
    centro_trabajo = db.Column(db.String(255))
    puesto = db.Column(db.String(120))
    categoria = db.Column(db.String(120))
    grupo_cotizacion = db.Column(db.Integer, nullable=False, default=7)
    convenio = db.Column(db.String(200))
    salario_bruto_anual = db.Column(db.Numeric(12, 2), nullable=False)
    num_pagas = db.Column(db.Integer, nullable=False, default=14)
    pagas_prorrateadas = db.Column(db.Boolean, nullable=False, default=False)
    complementos_mes = db.Column(db.Numeric(12, 2))
    plus_no_salarial_mes = db.Column(db.Numeric(12, 2))
    vacaciones_dias = db.Column(db.Integer, nullable=False, default=30)
    atep_pct = db.Column(db.Numeric(5, 2), nullable=False, default=Decimal("1.50"))
    status = db.Column(db.String(12), nullable=False, default="vigente")  # vigente | extinguido
    extinction_date = db.Column(db.Date)
    extinction_cause = db.Column(db.String(30))
    finiquito = db.Column(db.Text)  # JSON del cálculo de la liquidación
    communicated_at = db.Column(db.Date)  # comunicado al SEPE (Contrat@)
    ss_alta_at = db.Column(db.Date)  # alta en la Seguridad Social
    notes = db.Column(db.Text)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    employee = db.relationship("Employee", back_populates="contracts")
    payslips = db.relationship("Payslip", back_populates="contract", cascade="all, delete-orphan")


class Payslip(db.Model):
    __tablename__ = "payslips"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_id = db.Column(db.Integer, db.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    contract_id = db.Column(db.Integer, db.ForeignKey("employment_contracts.id", ondelete="CASCADE"), nullable=False)
    year = db.Column(db.Integer, nullable=False)
    month = db.Column(db.Integer, nullable=False)
    kind = db.Column(db.String(12), nullable=False, default="mensual")  # mensual | finiquito
    variables = db.Column(db.Text)
    result = db.Column(LongText, nullable=False)
    gross = db.Column(db.Numeric(12, 2), nullable=False, default=Decimal("0"))
    taxable = db.Column(db.Numeric(12, 2), nullable=False, default=Decimal("0"))
    net = db.Column(db.Numeric(12, 2), nullable=False, default=Decimal("0"))
    irpf_pct = db.Column(db.Numeric(5, 2), nullable=False, default=Decimal("0"))
    irpf_amount = db.Column(db.Numeric(12, 2), nullable=False, default=Decimal("0"))
    ss_worker = db.Column(db.Numeric(12, 2), nullable=False, default=Decimal("0"))
    ss_company = db.Column(db.Numeric(12, 2), nullable=False, default=Decimal("0"))
    indemnizacion = db.Column(db.Numeric(12, 2), nullable=False, default=Decimal("0"))
    bccc = db.Column(db.Numeric(12, 2), nullable=False, default=Decimal("0"))
    bccp = db.Column(db.Numeric(12, 2), nullable=False, default=Decimal("0"))
    status = db.Column(db.String(12), nullable=False, default="borrador")  # borrador | confirmada | pagada
    paid_date = db.Column(db.Date)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    contract = db.relationship("EmploymentContract", back_populates="payslips")
    employee = db.relationship("Employee")

    __table_args__ = (db.UniqueConstraint("contract_id", "year", "month", "kind", name="uq_payslip_month"),)

    @property
    def period_date(self) -> date:
        import calendar as _cal

        return date(self.year, self.month, _cal.monthrange(self.year, self.month)[1])


class PayrollSSPayment(db.Model):
    """Pago mensual de los seguros sociales de los trabajadores (liquidación RLC/RNT)."""

    __tablename__ = "payroll_ss_payments"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    year = db.Column(db.Integer, nullable=False)
    month = db.Column(db.Integer, nullable=False)
    amount = db.Column(db.Numeric(12, 2), nullable=False)
    paid_date = db.Column(db.Date, nullable=False)
    reference = db.Column(db.String(60))
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    __table_args__ = (db.UniqueConstraint("user_id", "year", "month", name="uq_payroll_ss_month"),)


class TimeEntry(db.Model):
    """Registro diario de jornada (art. 34.9 ET): se conserva 4 años."""

    __tablename__ = "time_entries"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_id = db.Column(db.Integer, db.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    day = db.Column(db.Date, nullable=False)
    start = db.Column(db.String(5), nullable=False)  # HH:MM
    end = db.Column(db.String(5))
    break_minutes = db.Column(db.Integer, nullable=False, default=0)
    notes = db.Column(db.String(255))
    # Un fichaje no se borra: se anula con su motivo y la fecha, para que el registro sea fiable (art. 34.9 ET)
    voided_at = db.Column(db.DateTime)
    void_reason = db.Column(db.String(255))
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    employee = db.relationship("Employee")

    @property
    def minutes(self) -> int:
        if not self.end:
            return 0
        h1, m1 = map(int, self.start.split(":"))
        h2, m2 = map(int, self.end.split(":"))
        total = (h2 * 60 + m2) - (h1 * 60 + m1)
        if total < 0:
            total += 24 * 60
        return max(total - int(self.break_minutes or 0), 0)


# ---------------------------------------------------------------------------
# Bienes, derechos y monedas virtuales en el extranjero (modelos 720 y 721)
# ---------------------------------------------------------------------------
class ForeignAsset(db.Model):
    """Un bien o derecho situado en el extranjero (Orden HAP/72/2013, modelo 720) o una moneda virtual custodiada
    por una entidad extranjera (Orden HFP/886/2023, modelo 721). Las valoraciones de cada año van aparte."""

    __tablename__ = "foreign_assets"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    kind = db.Column(db.String(1), nullable=False)  # C cuenta · V valores · I IIC · S seguros y rentas · B inmueble · M moneda virtual
    subkind = db.Column(db.String(1), nullable=False, default="1")  # subclave oficial (720); M: sin subclave
    condition = db.Column(db.String(1), nullable=False, default="1")  # 720: 1-8 · 721: T, A, B, P, R
    description = db.Column(db.String(255), nullable=False)
    country = db.Column(db.String(2), nullable=False)  # país donde está el bien o la entidad (ISO 3166-1)
    entity_name = db.Column(db.String(120))  # banco, gestora, aseguradora o custodio (721)
    entity_id = db.Column(db.String(40))  # NIF/NIF-IVA, BIC o identificación del custodio
    entity_address = db.Column(db.String(255))
    identifier = db.Column(db.String(64))  # IBAN o nº de cuenta, ISIN, referencia del inmueble, siglas de la moneda
    acquired_on = db.Column(db.Date)  # fecha de apertura, adquisición o incorporación
    extinguished_on = db.Column(db.Date)  # fecha de cancelación, venta o fin de la condición
    ownership_pct = db.Column(db.Numeric(5, 2), nullable=False, default=Decimal("100"))
    notes = db.Column(db.Text)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    values = db.relationship("ForeignAssetValue", back_populates="asset", cascade="all, delete-orphan",
                             order_by="ForeignAssetValue.year")

    def value_for(self, year: int) -> "ForeignAssetValue | None":
        return next((v for v in self.values if v.year == year), None)


class ForeignAssetValue(db.Model):
    """Valoración de un bien en el extranjero a 31 de diciembre (o a la fecha de extinción) de un ejercicio."""

    __tablename__ = "foreign_asset_values"

    id = db.Column(db.Integer, primary_key=True)
    asset_id = db.Column(db.Integer, db.ForeignKey("foreign_assets.id", ondelete="CASCADE"), nullable=False, index=True)
    year = db.Column(db.Integer, nullable=False)
    value = db.Column(db.Numeric(14, 2), nullable=False, default=Decimal("0"))  # 720 valoración 1 · 721 saldo en euros
    average_q4 = db.Column(db.Numeric(14, 2))  # cuentas: saldo medio del último trimestre (720 valoración 2)
    units = db.Column(db.Numeric(26, 8))  # 721: número de monedas
    unit_price = db.Column(db.Numeric(24, 10))  # 721: valor de una unidad en euros
    price_source = db.Column(db.String(50))  # 721: plataforma o web de la cotización
    sale_amount = db.Column(db.Numeric(14, 2))  # inmuebles transmitidos: importe de la transmisión

    asset = db.relationship("ForeignAsset", back_populates="values")

    __table_args__ = (db.UniqueConstraint("asset_id", "year", name="uq_foreign_asset_year"),)
