"""Herramientas MCP de la bio fiscal: el asistente puede leerla (para dar contexto a sus respuestas y
clasificar mejor los gastos) y completarla a partir de lo que le cuente el usuario."""
from __future__ import annotations

from ..bio.routes import BOOL_FIELDS, apply_bio, get_profile
from ..extensions import db
from ..fiscal import obligations as ob
from ..fiscal.calendar import applicable_models
from ..fiscal.ccaa import CCAA
from ..models import User
from .tools import _DATE, Tool, ToolError, _abs_url, _reg


def perfil_fiscal(user: User, args: dict) -> dict:
    p = get_profile(user.id)
    db.session.commit()
    data = ob.as_dict(p)
    data["completado"] = bool(p.perfil_revisado_at)
    data["modelos_en_calendario"] = applicable_models(p)
    data["url"] = _abs_url("bio.index")
    return data


def guardar_perfil_fiscal(user: User, args: dict) -> dict:
    p = get_profile(user.id)
    before = set(applicable_models(p))
    errors = apply_bio(p, dict(args), bools_present=False)
    if errors:
        db.session.rollback()
        raise ToolError(" ".join(errors))
    db.session.commit()
    after = set(applicable_models(p))
    data = ob.as_dict(p)
    data["modelos_nuevos"] = sorted(after - before)
    data["modelos_retirados"] = sorted(before - after)
    data["url"] = _abs_url("bio.index")
    return data


_reg(Tool("perfil_fiscal", "Mi perfil fiscal y mis obligaciones",
          "Bio del usuario (si es autónomo o no, a qué se dedica, a quién factura, regímenes) y la lista de modelos "
          "y obligaciones que le corresponden con el motivo. Léela al empezar para adaptar tus respuestas.",
          {"type": "object", "properties": {}, "additionalProperties": False}, perfil_fiscal))
_reg(Tool("guardar_perfil_fiscal", "Completar o actualizar mi perfil fiscal",
          "Guarda la bio del usuario a partir de lo que te cuente y recalcula qué modelos debe presentar. Envía solo "
          "los campos que conozcas; pregunta lo que falte antes de suponerlo.",
          {"type": "object", "properties": {
              "situacion": {"type": "string", "enum": list(ob.SITUACIONES)},
              "situacion_laboral": {"type": "string", "enum": list(ob.SITUACIONES_LABORALES),
                                    "description": "Solo si no es autónomo"},
              "bio": {"type": "string", "description": "Unas líneas sobre quién es y qué hace"},
              "actividad": {"type": "string"}, "epigrafe_iae": {"type": "string"}, "fecha_alta": _DATE,
              "tipo_actividad": {"type": "string", "enum": list(ob.TIPOS_ACTIVIDAD)},
              "clientes": {"type": "string", "enum": list(ob.CLIENTES)},
              "regimen_irpf": {"type": "string", "enum": ["directa_simplificada", "directa_normal", "modulos"]},
              "comunidad_autonoma": {"type": "string", "enum": list(CCAA)},
              **{f: {"type": "boolean"} for f in BOOL_FIELDS}},
           "additionalProperties": False}, guardar_perfil_fiscal, write=True))
