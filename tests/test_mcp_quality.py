"""Calidad del MCP para una IA: todo explicado, nombres coherentes, confirmaciones y errores accionables."""
import re

from app.mcp.glossary import IRREVERSIBLE
from app.mcp.routes import INSTRUCTIONS
from app.mcp.tools import TOOLS
from tests.test_mcp_parity import mcp  # noqa: F401


def test_every_tool_and_parameter_is_explained(app):
    for name, t in TOOLS.items():
        assert re.fullmatch(r"[a-z0-9_]+", name), name
        assert t.title and len(t.description) >= 40, name
        for key, prop in t.schema.get("properties", {}).items():
            if prop.get("type") == "boolean" or "enum" in prop:
                continue
            assert prop.get("description"), f"{name}.{key} sin descripción"


def test_irreversible_actions_ask_for_confirmation(app):
    for name, t in TOOLS.items():
        if name.startswith(("eliminar_", "anular_")) or name in IRREVERSIBLE:
            assert t.destructive and t.write, name


def test_no_ambiguous_names(app):
    assert "guardar_contrato" not in TOOLS  # alquiler y trabajo tienen nombres distintos
    assert {"guardar_contrato_alquiler", "guardar_contrato_laboral"} <= set(TOOLS)
    assert "panel_inicio" in INSTRUCTIONS and "EMPIEZA AQUÍ" in TOOLS["panel_inicio"].description


def test_wrong_or_missing_arguments_give_clear_errors(mcp):  # noqa: F811
    r = mcp("listar_nominas", check=False, anyo=2026)
    assert r["isError"] and "anyo" in r["content"][0]["text"] and "anio" in r["content"][0]["text"]
    r = mcp("obtener_nomina", check=False)
    assert r["isError"] and "Faltan datos obligatorios" in r["content"][0]["text"]


def test_panel_inicio_lists_what_to_do(mcp):  # noqa: F811
    from app.extensions import db
    from app.labor import service

    e = service.save_employee(mcp.user.id, {"first_name": "Ana", "last_names": "Sol", "nif": "00000000T"})
    service.save_contract(mcp.user.id, e, {"tipo": "indefinido", "inicio": "2026-01-01",
                                           "salario_bruto_anual": 20000, "convenio": "X"})
    db.session.commit()
    todo = mcp("panel_inicio")["lo_que_te_toca"]
    textos = " ".join(t["texto"] for t in todo)
    assert "alta en la Seguridad Social" in textos and "SEPE" in textos
    assert all(t["herramienta"] in TOOLS for t in todo if t["herramienta"])
