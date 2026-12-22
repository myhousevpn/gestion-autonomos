"""Varias sociedades en el MCP: elección del titular en cada llamada y herramientas para llevarlas.

El token es de la cuenta (la persona). Cada herramienta de negocio admite ``titular_id``: dice a nombre de quién se
lee o se escribe. Sin él, las consultas son de la propia persona; las escrituras lo exigen si la cuenta lleva más de un
titular, para que una factura o un inquilino no acabe nunca en la sociedad equivocada.
"""
from __future__ import annotations

from .. import tenancy
from ..extensions import db
from ..fiscal import sociedades as soc
from ..fiscal.ccaa import CCAA
from ..models import EntityMember, User
from ..security import audit
from ..tenancy import HolderError
from ..utils import parse_date
from .tools import _DATE, Tool, ToolError, _abs_url, _f, _reg

PARAM = "titular_id"
PARAM_SCHEMA = {"type": "integer", "description": "A nombre de quién: la persona o una de sus sociedades o comunidades "
                                                  "de bienes (id de listar_titulares). Obligatorio para escribir si hay "
                                                  "más de un titular; sin él, las consultas son de la persona"}


def with_param(schema: dict) -> dict:
    """El esquema de una herramienta con ``titular_id`` añadido."""
    return {**schema, "properties": {**schema.get("properties", {}), PARAM: dict(PARAM_SCHEMA)}}


def inject(tools: dict) -> None:
    for t in tools.values():
        if not t.account:
            t.schema = with_param(t.schema)


def brief(h: User) -> dict:
    return {"id": h.id, "nombre": tenancy.holder_name(h)}


def options(account: User) -> str:
    return "; ".join(f"{h.id} = {tenancy.holder_name(h)}" for h in tenancy.holders_of(account))


def resolve(account: User, tool: Tool, args: dict) -> tuple[User, dict, bool]:
    """(titular, argumentos sin titular_id, ¿hay varios titulares?). Lanza ``ToolError`` si falta o no es suyo."""
    args = dict(args)
    several = len(tenancy.holders_of(account)) > 1
    if tool.account:
        return account, args, False
    raw = args.pop(PARAM, None)
    if raw in (None, ""):
        if several and tool.write:
            raise ToolError("Este usuario lleva varios titulares: indica 'titular_id' para saber a nombre de quién se "
                            f"guarda ({options(account)}). Si no está claro, pregúntaselo.")
        return account, args, several
    holder = tenancy.get_holder(account, raw)
    if holder is None:
        raise ToolError(f"No hay ningún titular activo con id {raw}. Titulares: {options(account)}.")
    return holder, args, several


# ---------------------------------------------------------------------------
def _entity(user: User, hid) -> User:
    h = tenancy.get_holder(user, hid, include_archived=True)
    if h is None:
        raise ToolError(f"No hay ningún titular con ese id. Titulares: {options(user)}.")
    if not h.is_entity:
        raise ToolError("Ese id es el de la propia persona: sus datos se cambian con guardar_perfil_fiscal y "
                        "guardar_datos_fiscales.")
    return h


def _member_info(m: EntityMember) -> dict:
    return {"id": m.id, "nombre": m.name, "nif": m.nif, "porcentaje": _f(m.pct), "representante": m.is_manager,
            "desde": m.start_date.isoformat() if m.start_date else None,
            "hasta": m.end_date.isoformat() if m.end_date else None, "provincia": m.province, "email": m.email,
            "telefono": m.phone, "notas": m.notes}


def _info(h: User) -> dict:
    p = h.profile
    out = {**brief(h), "nif": p.nif if p else None, "archivado": not h.is_active,
           "tipo": "persona" if not h.is_entity else "comunidad_o_atribucion" if p.is_atribucion else "sociedad",
           "url": _abs_url("main.index", titular=h.id) if h.is_active else None}
    if h.is_entity:
        members = tenancy.members_of(h.id)
        out.update({"forma_juridica": p.forma_juridica, "forma_juridica_nombre": soc.FORMAS.get(p.forma_juridica),
                    "fecha_constitucion": p.fecha_constitucion.isoformat() if p.fecha_constitucion else None,
                    "como_tributa": "Reparte su renta entre los comuneros (modelo 184); presenta con su NIF el IVA y las "
                                    "retenciones." if p.is_atribucion else
                                    "Impuesto sobre Sociedades (modelos 200 y 202).",
                    "miembros": [_member_info(m) for m in members],
                    "avisos": tenancy.member_warnings(members) if p.is_atribucion else [],
                    "perfil_completo": bool(p.perfil_revisado_at)})
    return out


def listar_titulares(user: User, args: dict) -> dict:
    return {"titulares": [_info(h) for h in tenancy.holders_of(user, bool(args.get("incluir_archivados")))],
            "nota": "Usa el id como 'titular_id' en las demás herramientas."}


def _date(value):
    d = parse_date(value)
    if value and d is None:
        raise ToolError("Fecha no válida (usa AAAA-MM-DD).")
    return d


def crear_titular(user: User, args: dict) -> dict:
    h = tenancy.create_entity(user, args.get("nombre"), args.get("forma_juridica"), args.get("nif"),
                              args.get("comunidad_autonoma"), _date(args.get("fecha_constitucion")))
    for m in args.get("miembros") or []:
        if not isinstance(m, dict):
            raise ToolError("Cada miembro es un objeto {nombre, nif, porcentaje, desde}.")
        tenancy.save_member(h, None, _member_data(m))
        db.session.flush()
    audit("holder_created", f"{h.name} ({h.profile.forma_juridica})", user_id=user.id)
    return {"ok": True, "titular": _info(h),
            "siguiente": f"Completa su perfil con guardar_perfil_fiscal (titular_id={h.id}) para saber qué debe presentar."}


def editar_titular(user: User, args: dict) -> dict:
    h = _entity(user, args.get(PARAM))
    kw = {}
    if "nombre" in args:
        kw["name"] = args["nombre"] or ""
    if "nif" in args:
        kw["nif"] = args["nif"]
    if args.get("forma_juridica"):
        kw["forma"] = args["forma_juridica"]
    tenancy.update_entity(h, **kw)
    if "fecha_constitucion" in args:
        h.profile.fecha_constitucion = _date(args["fecha_constitucion"])
    if "archivado" in args:
        tenancy.archive_entity(h, bool(args["archivado"]))
    db.session.flush()
    audit("holder_edit", h.name, user_id=h.id)
    return {"ok": True, "titular": _info(h)}


def eliminar_titular(user: User, args: dict) -> dict:
    h = _entity(user, args.get(PARAM))
    name = tenancy.holder_name(h)
    folder = tenancy.delete_entity(h)
    audit("holder_deleted", name, user_id=user.id)
    db.session.commit()
    tenancy.remove_upload_folder(folder)
    return {"ok": True, "mensaje": f"{name} eliminada con todos sus datos."}


_MEMBER_MAP = {"nombre": "name", "nif": "nif", "porcentaje": "pct", "desde": "start_date", "hasta": "end_date",
               "representante": "is_manager", "provincia": "province", "email": "email", "telefono": "phone",
               "notas": "notes"}


def _member_data(args: dict) -> dict:
    return {dst: args[src] for src, dst in _MEMBER_MAP.items() if src in args}


def guardar_miembro_titular(user: User, args: dict) -> dict:
    h = _entity(user, args.get(PARAM))
    member = None
    if args.get("id"):
        member = EntityMember.query.filter_by(id=int(args["id"]), user_id=h.id).first()
        if member is None:
            raise ToolError("Ese miembro no es de esta entidad (ver listar_titulares).")
    member = tenancy.save_member(h, member, _member_data(args))
    db.session.flush()
    audit("member_save", member.name, user_id=h.id)
    members = tenancy.members_of(h.id)
    return {"ok": True, "miembro": _member_info(member), "avisos": tenancy.member_warnings(members)}


def eliminar_miembro_titular(user: User, args: dict) -> dict:
    h = _entity(user, args.get(PARAM))
    member = EntityMember.query.filter_by(id=int(args.get("id") or 0), user_id=h.id).first()
    if member is None:
        raise ToolError("Ese miembro no es de esta entidad (ver listar_titulares).")
    audit("member_delete", member.name, user_id=h.id)
    db.session.delete(member)
    db.session.flush()
    return {"ok": True, "avisos": tenancy.member_warnings(tenancy.members_of(h.id))}


__all__ = ["HolderError", "PARAM", "inject", "resolve", "with_param"]

_TID = {"type": "integer", "description": "Sociedad o comunidad de bienes (id de listar_titulares)"}
_FORMA = {"type": "string", "enum": list(soc.FORMAS), "description": "; ".join(f"{k}: {v}" for k, v in soc.FORMAS.items())}
_MEMBER_PROPS = {
    "nombre": {"type": "string", "description": "Nombre y apellidos o razón social"},
    "nif": {"type": "string", "description": "NIF del comunero o socio (lo exige el modelo 184)"},
    "porcentaje": {"type": "number", "exclusiveMinimum": 0, "maximum": 100, "description": "Participación en %"},
    "desde": {"type": "string", "description": "Fecha de entrada AAAA-MM-DD (vacío = desde el principio)"},
    "hasta": {"type": "string", "description": "Fecha de salida AAAA-MM-DD (vacío = sigue)"},
    "representante": {"type": "boolean", "description": "Administrador o representante ante Hacienda"},
    "provincia": {"type": "string", "description": "Provincia de residencia (la pide el modelo 184)"},
    "email": {"type": "string", "description": "Correo electrónico"},
    "telefono": {"type": "string", "description": "Teléfono"},
    "notas": {"type": "string", "description": "Notas libres"}}


def _add(name, title, desc, props, fn, required=(), write=True, destructive=False):
    schema = {"type": "object", "properties": props, "additionalProperties": False}
    if required:
        schema["required"] = list(required)
    _reg(Tool(name, title, desc, schema, fn, write=write, destructive=destructive, account=True))


_add("listar_titulares", "Listar mis sociedades y comunidades de bienes",
     "La persona y todas las sociedades (SL, SA…) y comunidades de bienes que lleva en su cuenta, con su NIF, cómo "
     "tributan y sus socios o comuneros. Su id es el 'titular_id' que piden las demás herramientas.",
     {"incluir_archivados": {"type": "boolean", "description": "Incluye también las archivadas"}}, listar_titulares,
     write=False)
_add("crear_titular", "Añadir una sociedad o comunidad de bienes",
     "Da de alta una sociedad o una comunidad de bienes en la misma cuenta, con sus facturas, modelos, inmuebles, "
     "personal y contabilidad separados. Admite sus socios o comuneros. No constituye la entidad ante ningún organismo.",
     {"nombre": {"type": "string", "description": "Nombre o razón social, p. ej. «Hermanos Ruiz, C.B.»"},
      "forma_juridica": _FORMA, "nif": {"type": "string", "description": "NIF de la entidad (se puede añadir después)"},
      "comunidad_autonoma": {"type": "string", "enum": list(CCAA),
                             "description": "Comunidad autónoma del domicilio fiscal (por defecto, la de la persona)"},
      "fecha_constitucion": _DATE,
      "miembros": {"type": "array", "description": "Socios o comuneros: [{nombre, nif, porcentaje, desde}]",
                   "items": {"type": "object", "properties": _MEMBER_PROPS, "required": ["nombre", "porcentaje"]}}},
     crear_titular, ["nombre", "forma_juridica"])
_add("editar_titular", "Modificar o archivar una sociedad o comunidad",
     "Cambia el nombre, el NIF, la forma jurídica o la fecha de constitución de una entidad, o la archiva "
     "(archivado=true: conserva sus datos y la quita de los menús).",
     {PARAM: _TID, "nombre": {"type": "string", "description": "Nombre o razón social"},
      "nif": {"type": "string", "description": "NIF de la entidad"}, "forma_juridica": _FORMA,
      "fecha_constitucion": _DATE,
      "archivado": {"type": "boolean", "description": "true la archiva; false la recupera"}}, editar_titular, [PARAM])
_add("eliminar_titular", "Eliminar una sociedad o comunidad de la cuenta",
     "Borra una entidad con todos sus datos. No se permite si tiene facturas, nóminas o registros que la ley obligue a "
     "conservar: en ese caso archívala con editar_titular. Irreversible: pide confirmación al usuario antes.",
     {PARAM: _TID}, eliminar_titular, [PARAM], destructive=True)
_add("guardar_miembro_titular", "Añadir o modificar un socio o comunero",
     "Registra un comunero, partícipe o socio con su porcentaje y sus fechas (o lo modifica con id). Si cambia el "
     "porcentaje a mitad de año, pon fecha 'hasta' en el actual y crea otro con el nuevo: el 184 reparte por días.",
     {PARAM: _TID, "id": {"type": "integer", "description": "Solo para modificar: id del miembro"}, **_MEMBER_PROPS},
     guardar_miembro_titular, [PARAM])
_add("eliminar_miembro_titular", "Eliminar un socio o comunero registrado por error",
     "Borra un miembro de la entidad. Si ha dejado la entidad, no lo borres: ponle fecha 'hasta' con "
     "guardar_miembro_titular, porque su parte del año sigue contando.",
     {PARAM: _TID, "id": {"type": "integer", "description": "Id del miembro (ver listar_titulares)"}},
     eliminar_miembro_titular, [PARAM, "id"], destructive=True)
