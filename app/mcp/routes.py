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

from flask import Blueprint, Response, current_app, g, jsonify, request

from ..legal.operator import LEGAL_VERSION
from ..security import audit
from ..extensions import db, limiter
from ..models import ApiToken, User, utcnow
from .tools import TOOLS, ToolError
from . import holder_tools  # después de tools: se registra desde allí

bp = Blueprint("mcp", __name__)
MAX_BATCH = 20

SUPPORTED_VERSIONS = ["2025-06-18", "2025-03-26", "2024-11-05"]
SERVER_INFO = {"name": "gestion-autonomos", "title": "Gestión Autónomos (España)", "version": "1.0.0"}
INSTRUCTIONS = (
    "Eres el asistente de la app de gestión de un autónomo o microempresa en España, que puede llevar además varias "
    "sociedades y comunidades de bienes. Puedes hacer todo lo que hace "
    "la web.\n"
    "1. EMPIEZA SIEMPRE con 'panel_inicio': su lista 'lo_que_te_toca' dice qué está pendiente y con qué herramienta "
    "se resuelve. Para dudas de situación personal usa 'perfil_fiscal'.\n"
    "2. Habla claro: el usuario no es experto. Explica en una frase qué vas a hacer y por qué.\n"
    "3. Antes de una acción irreversible o que presenta algo ante un organismo (las marcadas como destructivas: "
    "emitir, anular o eliminar, activar o enviar Verifactu, enviar TicketBAI, cerrar el ejercicio, extinguir un "
    "contrato) resume lo que vas a hacer y espera el «sí» del usuario.\n"
    "4. Presentar en la AEAT: 'guia_presentacion_aeat' y un navegador; el usuario se identifica él mismo (nunca "
    "escribas sus claves); enséñale el resumen y, con su «sí», 'autorizar_envio_aeat'; luego "
    "'marcar_modelo_presentado'.\n"
    "5. Áreas: facturas y presupuestos; gastos ('registrar_gasto'); modelos AEAT ('calcular_modelo'); contabilidad; "
    "inmuebles en alquiler; cuotas de autónomos ('seguridad_social'); trabajadores y nóminas ('resumen_personal'; "
    "'extinguir_contrato_laboral' simula por defecto); País Vasco y Navarra ('resumen_foral'); Canarias (IGIC), Ceuta "
    "y Melilla (IPSI) y ventas a particulares de la UE ('impuesto_indirecto', 'estado_ventanilla_unica'); bienes y "
    "criptomonedas en el extranjero ('listar_bienes_extranjero'); trámites con enlace oficial ('tramites', "
    "'tramites_laborales').\n"
    "6. Cuando expliques una regla, un importe o un plazo, cita la norma con 'fuentes_oficiales'.\n"
    "7. VARIOS TITULARES: la misma cuenta puede llevar a la persona y a sus sociedades y comunidades de bienes "
    "('listar_titulares', 'crear_titular', 'guardar_miembro_titular'), cada una con sus facturas, modelos, inmuebles y "
    "contabilidad. Pasa 'titular_id' en cada llamada; si no está claro a nombre de quién va algo, pregúntalo antes de "
    "guardar. Una comunidad de bienes reparte su renta con el modelo 184.\n"
    "8. ALQUILERES: 'guardar_inmueble' (valor catastral, precio de adquisición…), 'guardar_inquilino', "
    "'guardar_contrato_alquiler' (renta inicial) y, cada vez que cambie el precio, 'actualizar_renta_alquiler': así se "
    "conserva el histórico ('historial_inmueble', 'obtener_inquilino').\n"
    "Las ediciones son parciales (envía solo lo que cambia). Fechas AAAA-MM-DD, importes en euros con punto "
    "decimal. Si una herramienta devuelve un error, léelo: dice qué falta o qué hacer. La cuenta (contraseña, 2FA, "
    "tokens, usuarios, exportación completa) solo se gestiona en la web."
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
    if not token or token.expired or not token.user or not token.user.is_active:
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
    if not isinstance(method, str) or not isinstance(params, dict):
        return _rpc_error(id_, -32602, "Invalid params: «params» debe ser un objeto JSON.")
    g.mcp_token = token  # los enlaces temporales que generen las herramientas quedan ligados a este token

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
        if user.terms_version != LEGAL_VERSION and not current_app.config.get("LOCAL_MODE"):
            return _rpc_result(id_, {"isError": True, "content": [{"type": "text", "text":
                               "El usuario tiene que entrar en la aplicación web y aceptar las condiciones de uso "
                               "vigentes antes de seguir usando el asistente."}]})
        args = params.get("arguments") or {}
        problem = _check_args(tool, args)
        if problem:
            return _rpc_result(id_, {"isError": True, "content": [{"type": "text", "text": problem}]})
        try:
            holder, args, several = holder_tools.resolve(user, tool, args)
            g.mcp_holder_id = holder.id if several else None
            data = tool.fn(holder, args)
            if several and isinstance(data, dict):
                data = {"titular": holder_tools.brief(holder), **data}
            if tool.write:
                audit(f"mcp_{name}", f"token «{token.name}»", user_id=holder.id)
                db.session.commit()
            else:
                _log_read(user, holder, token, name)
            text = json.dumps(data, ensure_ascii=False, default=str)
            return _rpc_result(id_, {"content": [{"type": "text", "text": text}], "structuredContent": data,
                                     "isError": False})
        except (ToolError, *_domain_errors()) as exc:
            db.session.rollback()
            return _rpc_result(id_, {"isError": True, "content": [{"type": "text", "text": str(exc)}]})
        except KeyError as exc:
            db.session.rollback()
            return _rpc_result(id_, {"isError": True, "content": [{"type": "text", "text":
                               f"Falta el dato {exc}. Revisa los parámetros de «{name}» y vuelve a llamarla."}]})
        except (ValueError, TypeError) as exc:
            db.session.rollback()
            return _rpc_result(id_, {"isError": True, "content": [{"type": "text", "text": f"Argumentos no válidos: {exc}"}]})
        except Exception:  # noqa: BLE001
            db.session.rollback()
            current_app.logger.error("MCP tool error: %s", traceback.format_exc())
            return _rpc_error(id_, -32603, "Error interno al ejecutar la herramienta.")
    if is_notification:
        return None
    return _rpc_error(id_, -32601, f"Método no soportado: {method}")


def _log_read(user: User, holder: User, token: ApiToken, tool_name: str) -> None:
    """Deja constancia de las consultas del asistente: una línea por token, titular y día con cuántas y de qué tipo.

    Las consultas pueden incluir datos de terceros (clientes, trabajadores): el usuario debe poder saber qué se ha
    leído con cada token (art. 5.2 RGPD) sin llenar el registro con una fila por llamada.
    """
    from datetime import datetime, time

    from ..models import AuditLog
    from ..tenancy import holder_name

    start = datetime.combine(utcnow().date(), time.min)
    tag = f"token «{token.name}» (#{token.id})"
    # audit() pone delante el nombre de la entidad cuando la consulta es sobre una de ellas
    prefix = f"[{holder_name(holder)}] " if holder.is_entity else ""
    row = (AuditLog.query.filter(AuditLog.user_id == user.id, AuditLog.action == "mcp_consultas",
                                 AuditLog.created_at >= start, AuditLog.detail.startswith(prefix + tag, autoescape=True))
           .order_by(AuditLog.id.desc()).first())
    count, tools = 0, []
    if row is not None:
        try:
            head, _, names = (row.detail or "").partition(" · herramientas: ")
            count = int(head.rsplit(" ", 2)[-2])
            tools = [t for t in names.split(", ") if t]
        except (ValueError, IndexError):
            count, tools = 0, []
    if tool_name not in tools and len(tools) < 40:
        tools.append(tool_name)
    detail = f"{tag}: {count + 1} consultas · herramientas: {', '.join(tools)}"[:2000]
    if row is None:
        audit("mcp_consultas", detail, user_id=holder.id)
    else:
        row.detail = (prefix + detail)[:2000]


def _check_args(tool, args) -> str | None:
    """Errores claros antes de ejecutar: parámetros que no existen (p. ej. mal escritos) u obligatorios que faltan."""
    if not isinstance(args, dict):
        return "Los argumentos deben ser un objeto JSON."
    props = tool.schema.get("properties", {})
    unknown = [k for k in args if k not in props]
    if unknown and tool.schema.get("additionalProperties", True) is False or (unknown and props):
        return (f"«{tool.name}» no tiene el parámetro {', '.join(repr(k) for k in unknown)}. "
                f"Parámetros válidos: {', '.join(props) or 'ninguno'}.")
    missing = [k for k in tool.schema.get("required", []) if args.get(k) in (None, "")]
    if missing:
        return f"Faltan datos obligatorios para «{tool.name}»: {', '.join(missing)}."
    return None


def _domain_errors() -> tuple:
    """Errores de negocio de la app: se devuelven al asistente tal cual (mismo texto que en la web)."""
    from ..documents.storage import UploadError
    from ..finance.services import FinanceError
    from ..fiscal.routes import ExportError
    from ..invoices.services import InvoiceError
    from ..quotes.services import QuoteError
    from ..verifactu.service import VerifactuError

    from ..labor.service import LaborError
    from ..rentals.service import RentalError
    from ..tenancy import HolderError
    from ..ticketbai.service import TicketBaiError

    return (InvoiceError, QuoteError, FinanceError, ExportError, VerifactuError, UploadError, LaborError,
            TicketBaiError, RentalError, HolderError)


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
        if len(payload) > MAX_BATCH:  # un lote cuenta como una sola petición para el límite de frecuencia
            return jsonify(_rpc_error(None, -32600, f"Lote demasiado grande: máximo {MAX_BATCH} mensajes.")), 400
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
