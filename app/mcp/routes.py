"""MCP server — Model Context Protocol over "Streamable HTTP" (stateless).

Why stateless JSON (no SSE)?  PythonAnywhere runs WSGI workers without
long-lived connections or background daemons. The MCP spec allows a server to
answer every POST with a single ``application/json`` response, which is exactly
what we do. Clients: Claude (Desktop, Code, claude.ai custom connectors via the
bridge), ChatGPT developer mode, Cursor, etc.

Endpoint:  POST /mcp   (JSON-RPC 2.0, single message or batch)
Auth:      Authorization: Bearer ga_xxxxxxxx   (tokens created in Ajustes → MCP)
"""
from __future__ import annotations

import json
import traceback

from flask import Blueprint, Response, current_app, jsonify, request

from ..security import audit
from ..extensions import db, limiter
from ..models import ApiToken, User, utcnow
from .tools import TOOLS, ToolError

bp = Blueprint("mcp", __name__)

SUPPORTED_VERSIONS = ["2025-06-18", "2025-03-26", "2024-11-05"]
SERVER_INFO = {"name": "gestion-autonomos", "title": "Gestión Autónomos (España)", "version": "1.0.0"}
INSTRUCTIONS = (
    "Servidor de la app de gestión fiscal de un autónomo en España. Con estas herramientas se puede hacer todo lo "
    "que permite la web, sin abrirla: contactos, presupuestos (crear, enviar, aceptar → factura, rechazar), "
    "facturas emitidas y recibidas (crear, emitir, cobrada/no cobrada, rectificar, anular, PDF), documentos, "
    "modelos AEAT (cálculo, fichero oficial BOE para importar en la Sede, presentado), libros registro, calendario, "
    "Mis gastos, inmuebles en alquiler, Seguridad Social, perfil fiscal, ajustes y Verifactu. "
    "Empieza por 'perfil_fiscal' y 'panel_inicio' para situarte. Las ediciones son parciales: envía solo lo que "
    "cambia. Antes de acciones irreversibles (emitir, anular, eliminar, activar Verifactu) confirma con el usuario. "
    "Importes en euros. Para presentar un modelo en la AEAT en directo, usa 'guia_presentacion_aeat' y un "
    "navegador: pide permiso, deja que el usuario se identifique él mismo (nunca escribas sus claves), comprueba las "
    "casillas, pregunta la forma de pago, enseña el resumen y, con su «sí», llama a 'autorizar_envio_aeat' antes de "
    "«Firmar y enviar»; después guarda el justificante con 'marcar_modelo_presentado'. También hay contabilidad "
    "(PGC de pymes) y 'tramites' con los enlaces oficiales. "
    "Personal: trabajadores, contratos, nóminas (algoritmo oficial de retenciones), seguros sociales, jornada y "
    "finiquitos ('personal_resumen' para empezar; 'contrato_extinguir' simula por defecto). Territorio foral "
    "(País Vasco con TicketBAI, Navarra): 'foral_resumen'; 'ticketbai_enviar' solo con el «sí» del usuario. "
    "Cita la norma de cada regla con 'fuentes_oficiales'. "
    "Por seguridad, la cuenta (contraseña, 2FA, tokens, usuarios, exportación completa) solo se gestiona en la web."
)


def _rpc_error(id_, code, message, data=None):
    err = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    return {"jsonrpc": "2.0", "id": id_, "error": err}


def _rpc_result(id_, result):
    return {"jsonrpc": "2.0", "id": id_, "result": result}


def _authenticate() -> tuple[User | None, ApiToken | None]:
    header = request.headers.get("Authorization", "")
    if not header.lower().startswith("bearer "):
        return None, None
    raw = header[7:].strip()
    token = ApiToken.query.filter_by(token_hash=ApiToken.hash_token(raw), revoked_at=None).first()
    if not token or not token.user or not token.user.is_active:
        return None, None
    token.last_used_at = utcnow()
    return token.user, token


def _unauthorized():
    resp = jsonify(_rpc_error(None, -32001, "No autorizado: falta o no es válido el token Bearer."))
    resp.status_code = 401
    resp.headers["WWW-Authenticate"] = 'Bearer realm="gestion-autonomos-mcp"'
    return resp


def _handle(msg: dict, user: User, token: ApiToken):
    if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or "method" not in msg:
        return _rpc_error(msg.get("id") if isinstance(msg, dict) else None, -32600, "Invalid Request")
    method, id_, params = msg["method"], msg.get("id"), msg.get("params") or {}
    is_notification = "id" not in msg

    if method == "initialize":
        requested = params.get("protocolVersion")
        version = requested if requested in SUPPORTED_VERSIONS else SUPPORTED_VERSIONS[0]
        return _rpc_result(id_, {
            "protocolVersion": version,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": SERVER_INFO,
            "instructions": INSTRUCTIONS,
        })
    if method.startswith("notifications/"):
        return None  # e.g. notifications/initialized — no response
    if method == "ping":
        return _rpc_result(id_, {})
    if method == "tools/list":
        tools = []
        for t in TOOLS.values():
            if t.write and not token.can_write:
                continue
            tools.append({"name": t.name, "title": t.title, "description": t.description, "inputSchema": t.schema,
                          "annotations": {"readOnlyHint": not t.write, "destructiveHint": t.destructive,
                                          "openWorldHint": False}})
        return _rpc_result(id_, {"tools": tools})
    if method == "tools/call":
        name = params.get("name")
        tool = TOOLS.get(name)
        if not tool:
            return _rpc_error(id_, -32602, f"Herramienta desconocida: {name}")
        if tool.write and not token.can_write:
            return _rpc_result(id_, {"isError": True, "content": [
                {"type": "text", "text": "Este token es de solo lectura."}]})
        try:
            data = tool.fn(user, params.get("arguments") or {})
            if tool.write:
                audit(f"mcp_{name}", f"token «{token.name}»", user_id=user.id)
                db.session.commit()
            text = json.dumps(data, ensure_ascii=False, default=str)
            return _rpc_result(id_, {"content": [{"type": "text", "text": text}], "structuredContent": data,
                                     "isError": False})
        except (ToolError, *_domain_errors()) as exc:
            db.session.rollback()
            return _rpc_result(id_, {"isError": True, "content": [{"type": "text", "text": str(exc)}]})
        except (KeyError, ValueError, TypeError) as exc:
            db.session.rollback()
            return _rpc_result(id_, {"isError": True, "content": [{"type": "text", "text": f"Argumentos no válidos: {exc}"}]})
        except Exception:  # noqa: BLE001
            db.session.rollback()
            current_app.logger.error("MCP tool error: %s", traceback.format_exc())
            return _rpc_error(id_, -32603, "Error interno al ejecutar la herramienta.")
    if is_notification:
        return None
    return _rpc_error(id_, -32601, f"Método no soportado: {method}")


def _domain_errors() -> tuple:
    """Errores de negocio de la app: se devuelven al asistente tal cual (mismo texto que en la web)."""
    from ..documents.storage import UploadError
    from ..finance.services import FinanceError
    from ..fiscal.routes import ExportError
    from ..invoices.services import InvoiceError
    from ..quotes.services import QuoteError
    from ..verifactu.service import VerifactuError

    return (InvoiceError, QuoteError, FinanceError, ExportError, VerifactuError, UploadError)


@bp.route("/mcp", methods=["POST"])
@limiter.limit("120/minute")
def endpoint():
    user, token = _authenticate()
    if not user:
        return _unauthorized()
    try:
        payload = request.get_json(force=True, silent=False)
    except Exception:  # noqa: BLE001
        return jsonify(_rpc_error(None, -32700, "Parse error")), 400

    if isinstance(payload, list):
        responses = [r for r in (_handle(m, user, token) for m in payload) if r is not None]
        db.session.commit()
        return (jsonify(responses), 200) if responses else Response(status=202)
    response = _handle(payload, user, token)
    db.session.commit()
    if response is None:
        return Response(status=202)
    resp = jsonify(response)
    if isinstance(payload, dict) and payload.get("method") == "initialize":
        resp.headers["Mcp-Session-Id"] = "stateless"
    return resp


@bp.route("/mcp", methods=["GET"])
def info():
    """GET would open an SSE stream; this stateless server doesn't offer one (spec-compliant 405)."""
    return Response("Este servidor MCP usa peticiones POST (Streamable HTTP, sin SSE).", status=405,
                    headers={"Allow": "POST"})


@bp.route("/mcp", methods=["DELETE"])
def delete_session():
    return Response(status=405, headers={"Allow": "POST"})
