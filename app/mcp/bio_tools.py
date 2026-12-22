"""Herramientas MCP de la bio fiscal: el asistente puede leerla (para dar contexto a sus respuestas y
clasificar mejor los gastos) y completarla a partir de lo que le cuente el usuario."""
from __future__ import annotations

from ..bio.routes import BOOL_FIELDS, apply_bio, get_profile
from ..extensions import db
from ..fiscal import obligations as ob
from ..fiscal import sociedades as soc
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
          "Bio del titular (autónomo, empresa/sociedad, comunidad de bienes, autónomo societario, comunero o no autónomo; a qué se dedica, a quién "
          "factura, regímenes, tamaño de la sociedad y tipo del Impuesto sobre Sociedades) y la lista de modelos y "
          "obligaciones (AEAT, Seguridad Social, Registro Mercantil) con el motivo. Léela al empezar.",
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
              "cifra_negocios_anterior": {"type": "number", "minimum": 0,
                                          "description": "Cifra de negocios (ventas sin IVA) del último ejercicio cerrado"},
              "forma_juridica": {"type": "string", "enum": list(soc.FORMAS),
                                 "description": "Solo empresa (sl, sa…) o atribución de rentas (comunidad_bienes…)"},
              "fecha_constitucion": _DATE,
              "activo_total": {"type": "number", "minimum": 0, "description": "Empresa: activo total al cierre"},
              "plantilla_media": {"type": "number", "minimum": 0, "description": "Empresa: plantilla media"},
              "primer_ejercicio_positivo": {"type": "integer",
                                            "description": "Empresa de nueva creación: primer año con base imponible "
                                                           "positiva (tipo del 15 % ese año y el siguiente)"},
              "modalidad_202": {"type": "string", "enum": list(soc.MODALIDADES_202)},
              "igic_regimen": {"type": "string", "enum": ["general", "repep"],
                               "description": "Canarias: general (repercute IGIC, 420) o pequeño empresario (sin IGIC)"},
              "oss_desde": _DATE,
              "ventas_ue_particulares_anterior": {"type": "number", "minimum": 0,
                                                  "description": "Ventas a distancia y servicios electrónicos a "
                                                                 "particulares de la UE del año pasado que no están en "
                                                                 "la app (umbral de 10.000 €)"},
              **{f: {"type": "boolean"} for f in BOOL_FIELDS}},
           "additionalProperties": False}, guardar_perfil_fiscal, write=True))
