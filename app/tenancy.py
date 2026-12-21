"""Titulares: varias sociedades, comunidades de bienes y la propia persona en una misma cuenta.

Una **cuenta** es la persona que inicia sesión (fila de ``users`` sin ``owner_id``). Un **titular** es aquel a cuyo
nombre van los datos: la propia persona o cada una de sus entidades (filas de ``users`` con ``owner_id`` = la cuenta).
Todas las tablas de negocio cuelgan de ``user_id``; con ese diseño cada titular tiene, sin compartir nada, su NIF, sus
series de facturas, su cadena Verifactu o TicketBAI, sus modelos, su contabilidad, sus inmuebles y su personal.

* En la web, ``current_holder`` es el titular con el que se trabaja (se elige en el menú). Los datos de la cuenta
  (contraseña, 2FA, tokens, condiciones, exportación, administración) siguen usando ``current_user``.
* En el MCP, el titular se indica con ``titular_id`` en cada llamada (app/mcp/routes.py).

El titular se comprueba contra la cuenta en cada petición: nunca basta con lo que diga la sesión o el formulario.
"""
from __future__ import annotations

import secrets

from flask import abort, has_request_context, request, session
from flask_login import current_user
from werkzeug.local import LocalProxy

from .extensions import db
from .models import EntityMember, TaxProfile, User

SESSION_KEY = "holder_id"
FORM_KEY = "_titular"      # campo oculto que app.js añade a cada formulario: el titular con el que se pintó la página
QUERY_KEY = "titular"      # ?titular=ID en los enlaces que da el asistente de IA
MAX_ENTITIES = 100
ENTITY_EMAIL_DOMAIN = "entidad.invalid"   # RFC 2606: nunca es un buzón real


class HolderError(ValueError):
    """Error que se enseña tal cual al usuario."""


# ---------------------------------------------------------------------------
# Consulta
# ---------------------------------------------------------------------------
def entities_of(account_id: int, include_archived: bool = False) -> list[User]:
    q = User.query.filter_by(owner_id=account_id)
    if not include_archived:
        q = q.filter(User.is_active_flag.is_(True))
    return q.order_by(User.name, User.id).all()


def holders_of(account: User, include_archived: bool = False) -> list[User]:
    """La propia persona y sus entidades."""
    return [account, *entities_of(account.id, include_archived)]


def account_user_ids(account_id: int) -> list[int]:
    """Identificadores de todos los titulares de la cuenta, archivados incluidos."""
    return [account_id] + [i for (i,) in db.session.query(User.id).filter_by(owner_id=account_id).order_by(User.id)]


def get_holder(account: User, holder_id, include_archived: bool = False) -> User | None:
    """El titular ``holder_id`` si es de esa cuenta; ``None`` si no lo es (o está archivado)."""
    try:
        holder_id = int(holder_id)
    except (TypeError, ValueError):
        return None
    if holder_id == account.id:
        return account
    h = db.session.get(User, holder_id)
    if h is None or h.owner_id != account.id or not (h.is_active or include_archived):
        return None
    return h


def holder_name(holder: User) -> str:
    """Nombre para mostrar: la denominación fiscal si la hay; si no, el nombre del titular."""
    if not holder.is_entity:
        return holder.name
    p = holder.profile
    return (p.nombre_fiscal if p and p.nombre_fiscal else holder.name) or holder.name


# ---------------------------------------------------------------------------
# Titular activo en la web
# ---------------------------------------------------------------------------
def _active_holder() -> User:
    account = current_user._get_current_object()
    if not account.is_authenticated:
        return account
    if not has_request_context():
        return account
    return get_holder(account, session.get(SESSION_KEY)) or account


current_holder: User = LocalProxy(_active_holder)  # type: ignore[assignment]


def set_active_holder(holder: User) -> None:
    if holder.is_entity:
        session[SESSION_KEY] = holder.id
    else:
        session.pop(SESSION_KEY, None)


def register_holder_guard(app) -> None:
    """Evita guardar datos en el titular equivocado cuando hay varias pestañas abiertas.

    Un formulario pintado para un titular se aplica a ese titular aunque en otra pestaña se haya cambiado: el campo
    oculto ``_titular`` manda sobre la sesión. ``?titular=ID`` hace lo mismo al abrir un enlace del asistente de IA.
    Siempre se comprueba que el titular pertenece a la cuenta."""

    @app.before_request
    def _match_holder():
        if request.endpoint in (None, "static", "mcp.endpoint", "mcp.info") or not current_user.is_authenticated:
            return None
        raw = request.form.get(FORM_KEY) if request.method == "POST" else request.args.get(QUERY_KEY)
        if not raw:
            return None
        account = current_user._get_current_object()
        holder = get_holder(account, raw)
        if holder is None:
            abort(400 if request.method == "POST" else 404)
        if holder.id != current_holder.id:
            set_active_holder(holder)
        return None


# ---------------------------------------------------------------------------
# Alta, edición y baja
# ---------------------------------------------------------------------------
def kind_of(forma: str | None) -> str:
    """Situación fiscal que corresponde a una forma jurídica: «empresa» (Impuesto sobre Sociedades) o «atribucion»."""
    from .fiscal.sociedades import FORMAS_ATRIBUCION

    return "atribucion" if forma in FORMAS_ATRIBUCION else "empresa"


def check_nif(nif: str | None) -> str | None:
    """Normaliza el NIF; lanza ``HolderError`` si no es válido."""
    from .contacts.routes import validate_spanish_nif

    nif = (nif or "").strip().upper().replace(" ", "").replace("-", "").replace(".", "") or None
    if nif and not validate_spanish_nif(nif):
        raise HolderError("El NIF no es válido: revisa la letra de control.")
    return nif


def _check_duplicate_nif(account_id: int, nif: str | None, except_id: int | None = None) -> None:
    if not nif:
        return
    ids = [i for i in account_user_ids(account_id) if i != except_id]
    other = TaxProfile.query.filter(TaxProfile.user_id.in_(ids), TaxProfile.nif == nif).first()
    if other:
        raise HolderError(f"Ya llevas un titular con el NIF {nif}: {holder_name(db.session.get(User, other.user_id))}.")


def create_entity(account: User, name: str, forma: str, nif: str | None = None, comunidad: str | None = None,
                  fecha_constitucion=None) -> User:
    """Da de alta una sociedad o comunidad de bienes en la cuenta (no hace commit)."""
    from .auth.routes import ensure_user_rows
    from .fiscal.ccaa import CCAA
    from .fiscal.sociedades import FORMAS

    if account.is_entity:
        raise HolderError("Las entidades se crean desde la cuenta de la persona.")
    name = (name or "").strip()[:150]
    if not name:
        raise HolderError("Indica el nombre o razón social.")
    if forma not in FORMAS:
        raise HolderError("Forma jurídica no válida. Opciones: " + ", ".join(FORMAS) + ".")
    if comunidad and comunidad not in CCAA:
        raise HolderError("Comunidad autónoma no válida.")
    nif = check_nif(nif)
    _check_duplicate_nif(account.id, nif)
    if len(entities_of(account.id, include_archived=True)) >= MAX_ENTITIES:
        raise HolderError(f"Has llegado al máximo de {MAX_ENTITIES} entidades por cuenta.")
    entity = User(owner_id=account.id, name=name, role="user", password_hash="!",
                  email=f"titular-{secrets.token_hex(12)}@{ENTITY_EMAIL_DOMAIN}")
    db.session.add(entity)
    db.session.flush()
    ensure_user_rows(entity)
    db.session.flush()
    p = TaxProfile.query.filter_by(user_id=entity.id).first()
    own = account.profile
    p.situacion = kind_of(forma)
    p.forma_juridica = forma
    p.nombre_fiscal = name
    p.nif = nif
    p.fecha_constitucion = fecha_constitucion
    p.comunidad_autonoma = comunidad or (own.comunidad_autonoma if own and own.comunidad_autonoma else "MD")
    p.irpf_default_rate = 0      # una entidad no soporta la retención de IRPF de los profesionales
    p.obligado_130 = False
    p.tipo_actividad = "empresarial"
    db.session.refresh(entity)
    return entity


def update_entity(entity: User, *, name: str | None = None, nif=..., forma: str | None = None) -> None:
    from .fiscal.sociedades import FORMAS

    if not entity.is_entity:
        raise HolderError("Los datos de la propia persona se cambian en Ajustes y en Mi perfil.")
    p = entity.profile
    if name is not None:
        name = name.strip()[:150]
        if not name:
            raise HolderError("Indica el nombre o razón social.")
        entity.name = name
        p.nombre_fiscal = name
    if nif is not ...:
        nif = check_nif(nif)
        _check_duplicate_nif(entity.owner_id, nif, except_id=entity.id)
        p.nif = nif
    if forma is not None:
        if forma not in FORMAS:
            raise HolderError("Forma jurídica no válida. Opciones: " + ", ".join(FORMAS) + ".")
        p.forma_juridica = forma
        p.situacion = kind_of(forma)


def archive_entity(entity: User, archived: bool = True) -> None:
    """Archivar conserva todos los datos (la ley obliga a guardarlos) y quita la entidad de los menús."""
    if not entity.is_entity:
        raise HolderError("La propia persona no se puede archivar.")
    entity.is_active_flag = not archived


def delete_entity(entity: User) -> str:
    """Elimina la entidad y sus datos si ninguna obligación de conservación lo impide. Devuelve la carpeta de sus
    documentos, que se borra después del commit (``remove_upload_folder``)."""
    from .account_data import delete_all, retention_blockers

    if not entity.is_entity:
        raise HolderError("La propia persona no se puede eliminar desde aquí.")
    blockers = retention_blockers(entity.id)
    if blockers:
        raise HolderError("No se puede eliminar todavía: tiene " + "; ".join(blockers) + ". La ley obliga a "
                          "conservarlo. Archívala: deja de aparecer y sus datos se conservan.")
    folder = upload_folder(entity.id)
    delete_all(entity.id)
    db.session.expire_all()
    db.session.delete(entity)
    return folder


def upload_folder(user_id: int) -> str:
    from flask import current_app

    return current_app.config["UPLOAD_FOLDER"] + f"/{int(user_id)}"


def remove_upload_folder(folder: str) -> None:
    import shutil

    shutil.rmtree(folder, ignore_errors=True)


# ---------------------------------------------------------------------------
# Comuneros, socios y partícipes
# ---------------------------------------------------------------------------
def members_of(entity_id: int) -> list[EntityMember]:
    return EntityMember.query.filter_by(user_id=entity_id).order_by(EntityMember.id).all()


def pct_changes(members) -> list:
    """Fechas en las que cambia la composición (entradas y salidas), en orden."""
    from datetime import timedelta

    days = {m.start_date for m in members if m.start_date}
    days |= {m.end_date + timedelta(days=1) for m in members if m.end_date}
    return sorted(days)


def members_total(members, day) -> object:
    from decimal import Decimal

    return sum((Decimal(m.pct or 0) for m in members if m.active_on(day)), Decimal(0))


def member_warnings(members, today=None) -> list[str]:
    """Avisos sobre los porcentajes: hoy deben sumar 100 % (se admite el redondeo de 33,3333 × 3)."""
    from datetime import date
    from decimal import Decimal

    from .utils import fmt_num

    today = today or date.today()
    if not members:
        return ["Todavía no has indicado los comuneros o socios y su porcentaje."]
    total = members_total(members, today)
    out = []
    if abs(total - 100) > Decimal("0.01"):
        out.append(f"Los porcentajes vigentes suman {fmt_num(total)} %: deben sumar 100 %.")
    if any(not m.nif for m in members):
        out.append("Falta el NIF de algún miembro (lo piden el modelo 184 y el Registro Mercantil).")
    return out


def save_member(entity: User, member: EntityMember | None, data: dict) -> EntityMember:
    """Crea o modifica un comunero, socio o partícipe con lo que venga en ``data`` (no hace commit)."""
    from decimal import Decimal

    from .utils import parse_date, parse_decimal

    if not entity.is_entity and not (entity.profile and entity.profile.is_entidad):
        raise HolderError("Los comuneros o socios se registran en una sociedad o comunidad de bienes, no en tu "
                          "actividad como persona.")
    # Se valida todo antes de tocar el objeto: con un error no queda nada a medias en la sesión
    values: dict = {}
    if member is None or "name" in data:
        values["name"] = (str(data.get("name") or "")).strip()[:200]
        if not values["name"]:
            raise HolderError("Indica el nombre del comunero o socio.")
    if "nif" in data:
        values["nif"] = check_nif(data.get("nif"))
    if member is None or "pct" in data:
        pct = parse_decimal(data.get("pct"), None)
        if pct is None or pct <= 0 or pct > 100:
            raise HolderError("El porcentaje debe ser mayor que 0 y como máximo 100.")
        values["pct"] = pct.quantize(Decimal("0.0001"))
    for key in ("start_date", "end_date"):
        if key in data:
            raw = data.get(key)
            values[key] = parse_date(raw)
            if raw and values[key] is None:
                raise HolderError("Fecha no válida (usa AAAA-MM-DD).")
    if "is_manager" in data:
        values["is_manager"] = bool(data["is_manager"])
    for key, size in (("province", 120), ("email", 255), ("phone", 30), ("notes", 2000)):
        if key in data:
            values[key] = (str(data.get(key) or "")).strip()[:size] or None

    def final(key):
        return values[key] if key in values else getattr(member, key, None)

    start, end = final("start_date"), final("end_date")
    if start and end and end < start:
        raise HolderError("La fecha de salida no puede ser anterior a la de entrada.")
    # Nunca más del 100 % en ninguna fecha
    from datetime import date

    probe = EntityMember(pct=final("pct"), start_date=start, end_date=end)
    others = [m for m in members_of(entity.id) if member is None or m.id != member.id]
    everyone = others + [probe]
    for day in {start or date(1900, 1, 1), *pct_changes(everyone)}:
        if probe.active_on(day) and members_total(everyone, day) > Decimal("100.01"):
            raise HolderError("La suma de porcentajes superaría el 100 %. Baja antes el de otro miembro o ponle fecha de "
                              "salida.")
    if member is None:
        member = EntityMember(user_id=entity.id)
        db.session.add(member)
    for key, value in values.items():
        setattr(member, key, value)
    return member
