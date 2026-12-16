"""Herramienta MCP del repositorio de fuentes oficiales."""
from __future__ import annotations

from ..legal import sources as src
from .tools import Tool, ToolError, _reg


def fuentes_oficiales(user, args):
    if args.get("id"):
        s = src.by_id().get(args["id"])
        if not s:
            raise ToolError(f"No hay ninguna fuente con id «{args['id']}».")
        return {"fuente": src.as_dict(s)}
    area = args.get("tema") or ""
    if area and area not in src.AREAS:
        raise ToolError(f"Tema desconocido. Usa uno de: {', '.join(src.AREAS)}")
    rows = src.search(args.get("buscar", ""), area, args.get("territorio", ""))
    return {"total": len(rows), "temas": {k: v[0] for k, v in src.AREAS.items()},
            "fuentes": [src.as_dict(s) for s in rows[: int(args.get("limite") or 200)]],
            "nota": "Cita siempre la fuente (título y enlace) cuando expliques una regla al usuario."}


_reg(Tool("fuentes_oficiales", "Fuentes oficiales de la app",
          "Repositorio de las normas y documentos oficiales (BOE, boletines forales, AEAT, Seguridad Social, SEPE, "
          "Haciendas Forales) de los que sale cada regla, importe o formato que usa la aplicación, con su enlace y qué "
          "toma la app de cada uno. Úsala para justificar una respuesta o comprobar de dónde sale un cálculo.",
          {"type": "object", "properties": {
              "buscar": {"type": "string", "description": "Palabras a buscar (p. ej. «retención», «TicketBAI», «SMI»)"},
              "tema": {"type": "string", "enum": list(src.AREAS)},
              "territorio": {"type": "string", "description": "Estatal, País Vasco, Álava, Bizkaia, Gipuzkoa, Navarra…"},
              "id": {"type": "string", "description": "Identificador de una fuente concreta"},
              "limite": {"type": "integer", "minimum": 1, "maximum": 500}},
           "additionalProperties": False}, fuentes_oficiales))
