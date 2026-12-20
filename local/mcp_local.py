#!/usr/bin/env python3
"""Servidor MCP local (stdio) de Gestión Autónomos para Claude Desktop: acceso completo y personal.

Diferencias con el MCP de la nube (POST /mcp con token):
* Corre en el ordenador del usuario, dentro de la propia app (sin HTTP ni token que copiar) y actúa como el usuario
  de esta instalación (el primer administrador o el de ``config.json``).
* Además de las ~150 herramientas de la app, tiene las del ordenador: estado e instalación, abrir la web local,
  crear la cuenta, buscar y leer facturas en Descargas o en cualquier carpeta, subir ficheros por su ruta
  (``ruta_archivo`` en todas las herramientas que admiten un fichero), guardar en disco lo que se descarga, preparar
  la presentación en la Sede de la AEAT (fichero guardado y Sede abierta en el navegador), avisos de plazos,
  actualizaciones desde GitHub, copias de seguridad, exportación completa y restablecer el 2FA.
* Prompts listos para usar desde Claude Desktop: «empezar», «revisar_avisos», «presentar_modelo», «subir_gastos».

Configuración de Claude Desktop (la escribe el instalador):
    {"mcpServers": {"gestion-autonomos": {"command": "<app>/.venv/bin/python", "args": ["<app>/local/mcp_local.py"]}}}
"""
from __future__ import annotations

import base64
import json
import os
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("LOCAL_MODE", "true")

from local import comun as c  # noqa: E402

PROTOCOLOS = ["2025-06-18", "2025-03-26", "2024-11-05"]
NOMBRE_TOKEN = "Claude Desktop (este ordenador)"
EXT_FICHEROS = {".pdf", ".png", ".jpg", ".jpeg", ".webp", ".heic", ".gif", ".tif", ".tiff", ".xml", ".csv", ".txt",
                ".xlsx", ".xls", ".doc", ".docx", ".zip"}
EXT_SUBIBLES = {".pdf", ".png", ".jpg", ".jpeg", ".webp"}

INSTRUCCIONES_LOCALES = """

MODO LOCAL (instalación personal en el ordenador del usuario). Tienes acceso a todo: la app, sus ficheros y las
carpetas del usuario. Úsalo para que el usuario haga lo mínimo posible, pero pide su «sí» antes de enviar nada a un
organismo, borrar o anular.
A. AL EMPEZAR CADA CONVERSACIÓN llama a 'avisos_pendientes'. Si hay avisos, díselos en una frase y ofrece hacerlo tú.
   Ejemplo: «El 303 del 4T vence en 2 días. ¿Quieres que busque en Descargas las facturas de gastos que falten, las
   suba y te prepare el modelo para presentarlo?». Si no hay cuenta o el perfil está sin completar, ofrece empezar.
B. CUENTA NUEVA ('estado_instalacion' → cuenta.existe = false): pregunta nombre y e-mail y llama a
   'abrir_aplicacion' con pantalla='crear_cuenta': se abre la web local con esos datos; el usuario escribe su
   contraseña allí (nunca en el chat), pulsa «Crear» y configura el 2FA escaneando el QR con el móvil. Luego haz la
   ENTREVISTA DEL PERFIL (prompt 'empezar'): pregunta todo lo que pide 'guardar_perfil_fiscal' en lenguaje
   sencillo y en bloques cortos, y pregunta también «¿qué modelos crees que tienes que presentar?». Guarda con
   'guardar_perfil_fiscal', contrasta con 'comparar_modelos' y explícale qué le toca, qué no y por qué, y qué tiene
   que hacer ahora ('panel_inicio').
C. FICHEROS: 'buscar_archivos' (Descargas, Escritorio, Documentos o cualquier carpeta) y 'leer_archivo' (texto de
   un PDF o la imagen de un ticket) para sacar los datos de una factura. Para adjuntarla, pasa 'ruta_archivo' en
   lugar de 'contenido_base64' (vale en todas las herramientas que admiten fichero). Lo que descargues (PDF,
   ficheros de la AEAT, nóminas) se guarda solo en la carpeta de Gestión Autónomos y te devuelvo 'ruta_local'.
D. AEAT: 'preparar_presentacion_aeat' guarda el fichero oficial en el ordenador y te da la guía. Dos formas, a
   elección del usuario: (1) guiada: con su permiso abres la Sede en su navegador (abrir_sede=true) y le dices
   en cada paso dónde hacer clic y qué fichero elegir; (2) si tienes un navegador que controlas (Claude in Chrome),
   lo haces tú en su navegador cuando él haya iniciado sesión con Cl@ve o su certificado. Nunca escribes claves.
   Antes de «Firmar y enviar»: resumen, su «sí» y 'autorizar_envio_aeat'; al acabar, 'marcar_modelo_presentado'
   con el justificante ('ruta_archivo' si lo ha descargado).
E. VERIFACTU: para remitir los registros a la AEAT hace falta el certificado electrónico del usuario.
   'certificado_verifactu' dice si está, de quién es y cuándo caduca; con accion='configurar' abre la página de la
   web local donde el usuario elige su .pfx/.p12 y escribe la contraseña él mismo (nunca en el chat; no la pidas).
   Los ficheros con secretos (.env, credenciales, certificado, base de datos) no se pueden leer con 'leer_archivo'.
   Con certificado, cada registro se envía solo al emitir o anular (y cada minuto lo que quede pendiente).
   'estado_verifactu' muestra los rechazados con el código y el motivo de la AEAT: si el error era del programa o
   del envío, 'subsanar_verifactu' (con su confirmación); si está en los datos de la factura, una rectificativa.
F. MANTENIMIENTO: 'actualizar_aplicacion', 'configurar_avisos', 'copia_de_seguridad', 'exportar_todos_mis_datos'.
La cuenta también se gestiona aquí: 'restablecer_2fa' si el usuario ha perdido el móvil (con su confirmación)."""


# =================================================================================================================
# Prompts (Claude Desktop los muestra en el botón «+» → Gestión Autónomos)
# =================================================================================================================
PROMPTS = {
    "empezar": {
        "title": "Empezar: crear mi cuenta y configurar mi perfil fiscal",
        "description": "Crea la cuenta en la web local, te hace la entrevista fiscal y te dice qué modelos te tocan.",
        "arguments": [],
        "texto": (
            "Quiero empezar a usar Gestión Autónomos en este ordenador. Guíame paso a paso:\n"
            "1. Llama a 'estado_instalacion'. Si la web local no está en marcha o hay una actualización, resuélvelo.\n"
            "2. Si no hay cuenta: pregúntame mi nombre y mi e-mail y abre 'abrir_aplicacion' con "
            "pantalla='crear_cuenta'. Explícame que escribo la contraseña en la web (no en el chat), que pulso "
            "«Crear mi cuenta», inicio sesión y escaneo el QR del 2FA con Google Authenticator o similar. Espera a "
            "que te diga que ya estoy dentro.\n"
            "3. Entrevista fiscal: pregúntame, en bloques cortos y en lenguaje sencillo, todo lo necesario para "
            "'guardar_perfil_fiscal': si soy autónomo, empresa (SL…), autónomo societario o no autónomo; a qué me "
            "dedico y desde cuándo (epígrafe IAE si lo sé); comunidad autónoma; si facturo a empresas o a "
            "particulares; si me retienen IRPF en las facturas (y si es más del 70 % de mis ingresos); régimen de "
            "IRPF; si mi actividad está exenta de IVA; si tengo trabajadores, pago a profesionales o alquilo un "
            "local; si compro o vendo en la UE o fuera de ella; si tengo clientes o proveedores de más de 3.005 € al "
            "año; si soy nuevo autónomo. Si soy empresa: forma jurídica, fecha de constitución, cifra de negocios, "
            "activo y plantilla.\n"
            "4. Pregúntame qué modelos creo que tengo que presentar. Guarda el perfil y usa 'comparar_modelos' con mi "
            "respuesta. Explícame qué me toca, qué no y por qué, y qué fechas son las próximas.\n"
            "5. Dime qué tengo que hacer ahora ('panel_inicio'), configura los avisos ('configurar_avisos', por "
            "defecto 2 días antes) y ofréceme registrar ya mis facturas y gastos desde mis carpetas."),
    },
    "revisar_avisos": {
        "title": "Revisar mis avisos y plazos",
        "description": "Lo que vence en los próximos días y te propone hacerlo por ti.",
        "arguments": [],
        "texto": ("Revisa mis avisos con 'avisos_pendientes' y 'panel_inicio'. Para cada uno dime qué es, hasta "
                  "cuándo tengo y qué propones. Si es un modelo, ofréceme buscar en mis carpetas los gastos y "
                  "facturas que falten, registrarlos y preparar la presentación. No hagas nada irreversible sin "
                  "preguntarme."),
    },
    "presentar_modelo": {
        "title": "Presentar un modelo en la AEAT",
        "description": "Prepara el modelo, guarda el fichero oficial y te acompaña en la Sede electrónica.",
        "arguments": [{"name": "modelo", "description": "Por ejemplo 303 o 130 (vacío = el próximo que vence)",
                       "required": False},
                      {"name": "periodo", "description": "1T, 2T, 3T, 4T o 0A (vacío = el que toca)", "required": False}],
        "texto": ("Quiero presentar el modelo {modelo} del periodo {periodo}. Si no está claro cuál, usa "
                  "'avisos_pendientes' o 'proximos_modelos'. Antes, comprueba conmigo que estén todas las facturas y "
                  "gastos del periodo. Después usa 'preparar_presentacion_aeat', enséñame el resultado y pregúntame "
                  "si lo hacemos de forma guiada (tú me dices dónde hacer clic) o si lo haces tú en mi navegador "
                  "cuando yo haya entrado con mi Cl@ve o certificado. Sigue las reglas de la guía."),
    },
    "subir_gastos": {
        "title": "Subir mis facturas de gastos desde una carpeta",
        "description": "Busca PDF y fotos de facturas, saca los datos y los registra con su fichero.",
        "arguments": [{"name": "carpeta", "description": "Descargas (por defecto), Escritorio, Documentos o una ruta",
                       "required": False}],
        "texto": ("Busca facturas de gastos en {carpeta} con 'buscar_archivos' (las del trimestre en curso primero). "
                  "Lee cada una con 'leer_archivo', comprueba con 'listar_facturas' que no esté ya registrada y "
                  "enséñame una tabla con proveedor, fecha, base, IVA y categoría propuesta. Cuando te diga que sí, "
                  "regístralas con 'registrar_factura_recibida' pasando 'ruta_archivo'."),
    },
}


# =================================================================================================================
# Servidor
# =================================================================================================================
class ServidorLocal:
    def __init__(self, app=None):
        if app is None:
            from app import create_app

            app = create_app()
        self.app = app
        self.app.config["LOCAL_MODE"] = True
        self.version_cargada = c.version_actual()
        self._ultima_revision = time.time()
        self.reiniciar_tras_responder = False
        from app.mcp.tools import TOOLS
        from local.herramientas_locales import LOCALES

        self.tools_app = TOOLS
        self.locales = LOCALES

    # --- contexto ---------------------------------------------------------------------------------------------
    def usuario(self):
        from local.avisos import usuario_local

        return usuario_local(self.app)

    def token(self, user):
        from app.extensions import db
        from app.models import ApiToken

        t = ApiToken.query.filter_by(user_id=user.id, name=NOMBRE_TOKEN, revoked_at=None).first()
        if t is None:
            t, _raw = ApiToken.generate(user.id, NOMBRE_TOKEN, can_write=True)   # el secreto no se usa: no hay HTTP
            db.session.add(t)
            db.session.commit()
        return t

    def contexto(self):
        base = self.app.config.get("PUBLIC_BASE_URL") or c.url_base()
        return self.app.test_request_context("/mcp", base_url=base)

    def _contextos(self):
        """Contexto de la app (si no lo hay ya: en los tests se comparte la sesión) y de petición (url_for)."""
        from contextlib import ExitStack

        from flask import current_app, has_app_context

        pila = ExitStack()
        if not (has_app_context() and current_app._get_current_object() is self.app):
            pila.enter_context(self.app.app_context())
        pila.enter_context(self.contexto())
        return pila

    # --- protocolo ----------------------------------------------------------------------------------------------
    def atender(self, msg):
        if isinstance(msg, list):
            out = [r for r in (self.atender(m) for m in msg) if r is not None]
            return out or None
        if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or "method" not in msg:
            return _error(msg.get("id") if isinstance(msg, dict) else None, -32600, "Invalid Request")
        metodo, id_, params = msg["method"], msg.get("id"), msg.get("params") or {}
        if metodo.startswith("notifications/"):
            return None
        try:
            with self._contextos():
                if metodo == "initialize":
                    return _ok(id_, self.initialize(params))
                if metodo == "ping":
                    return _ok(id_, {})
                if metodo == "tools/list":
                    return _ok(id_, {"tools": self.lista_herramientas()})
                if metodo == "tools/call":
                    return _ok(id_, self.llamar(params.get("name"), params.get("arguments") or {}, id_))
                if metodo == "prompts/list":
                    return _ok(id_, {"prompts": [{"name": k, "title": v["title"], "description": v["description"],
                                                  "arguments": v["arguments"]} for k, v in PROMPTS.items()]})
                if metodo == "prompts/get":
                    return self.prompt(id_, params)
                if metodo == "resources/list":
                    return _ok(id_, {"resources": []})
                if metodo == "resources/templates/list":
                    return _ok(id_, {"resourceTemplates": []})
                return _error(id_, -32601, f"Método no soportado: {metodo}")
        except Exception:  # noqa: BLE001
            print(traceback.format_exc(), file=sys.stderr)
            return _error(id_, -32603, "Error interno del servidor local.")

    def initialize(self, params: dict) -> dict:
        from app.mcp.routes import INSTRUCTIONS, SERVER_INFO

        pedido = params.get("protocolVersion")
        base = INSTRUCTIONS.split("La cuenta (contraseña")[0].rstrip()
        return {"protocolVersion": pedido if pedido in PROTOCOLOS else PROTOCOLOS[0],
                "capabilities": {"tools": {"listChanged": True}, "prompts": {"listChanged": False}},
                "serverInfo": {**SERVER_INFO, "title": "Gestión Autónomos (en este ordenador)"},
                "instructions": base + INSTRUCCIONES_LOCALES}

    def lista_herramientas(self) -> list[dict]:
        out = []
        for t in list(self.locales.values()) + list(self.tools_app.values()):
            schema = t.schema
            props = schema.get("properties", {})
            desc = t.description
            if "contenido_base64" in props:
                schema = json.loads(json.dumps(schema))
                schema["properties"]["ruta_archivo"] = {
                    "type": "string", "description": "Ruta de un fichero de este ordenador (PDF o imagen). Úsala en "
                                                     "lugar de contenido_base64: lo leo yo del disco."}
                schema["required"] = [r for r in schema.get("required", []) if r not in ("contenido_base64",
                                                                                        "nombre_fichero")] or None
                if schema["required"] is None:
                    schema.pop("required")
                desc += " En este ordenador puedes pasar 'ruta_archivo' en lugar del Base64."
            if t.name.startswith("descargar_"):
                desc += " En este ordenador el fichero se guarda en la carpeta de Gestión Autónomos ('ruta_local')."
            out.append({"name": t.name, "title": t.title, "description": desc, "inputSchema": schema,
                        "annotations": {"readOnlyHint": not t.write, "destructiveHint": t.destructive,
                                        "openWorldHint": bool(getattr(t, "open_world", False))}})
        return out

    def llamar(self, nombre, args: dict, id_) -> dict:
        from app.extensions import db
        from app.mcp import routes

        if not isinstance(args, dict):
            return _texto_error("Los argumentos deben ser un objeto JSON.")
        aviso_version = self._revisar_version()
        user = self.usuario()
        if nombre in self.locales:
            tool = self.locales[nombre]
            problema = routes._check_args(tool, args)
            if problema:
                return _texto_error(problema)
            try:
                data = tool.fn(user, args)
                db.session.commit()
            except Exception as exc:  # noqa: BLE001
                db.session.rollback()
                from app.mcp.tools import ToolError

                if isinstance(exc, (ToolError, ValueError, KeyError, OSError)):
                    return _texto_error(str(exc))
                print(traceback.format_exc(), file=sys.stderr)
                return _texto_error("Error interno al ejecutar la herramienta.")
            if isinstance(data, dict) and data.pop("_reiniciar_servidor_mcp", False):
                self.reiniciar_tras_responder = True
            return _resultado(data, aviso_version)
        if nombre not in self.tools_app:
            return _texto_error(f"Herramienta desconocida: {nombre}")
        if user is None:
            return _texto_error("Todavía no hay ninguna cuenta en esta instalación. Pregunta al usuario su nombre y "
                                "e-mail y llama a 'abrir_aplicacion' con pantalla='crear_cuenta'.")
        args = dict(args)
        ruta = args.pop("ruta_archivo", None)
        if ruta:
            if "contenido_base64" not in self.tools_app[nombre].schema.get("properties", {}):
                return _texto_error(f"«{nombre}» no admite ficheros.")
            try:
                contenido, nombre_fichero = leer_para_subir(ruta)
            except (OSError, ValueError) as exc:
                return _texto_error(str(exc))
            args["contenido_base64"] = contenido
            args.setdefault("nombre_fichero", nombre_fichero)
        resp = routes._handle({"jsonrpc": "2.0", "id": id_, "method": "tools/call",
                               "params": {"name": nombre, "arguments": args}}, user, self.token(user))
        db.session.commit()
        if "error" in resp:
            return _texto_error(resp["error"].get("message", "Error"))
        result = resp["result"]
        if not result.get("isError") and isinstance(result.get("structuredContent"), (dict, list)):
            data = guardar_ficheros(result["structuredContent"])
            return _resultado(data, aviso_version)
        return result

    def prompt(self, id_, params: dict):
        p = PROMPTS.get(params.get("name"))
        if not p:
            return _error(id_, -32602, "Prompt desconocido.")
        a = params.get("arguments") or {}
        valores = {"modelo": a.get("modelo") or "que toca ahora", "periodo": a.get("periodo") or "que corresponda",
                   "carpeta": a.get("carpeta") or "Descargas"}
        return _ok(id_, {"description": p["description"], "messages": [
            {"role": "user", "content": {"type": "text", "text": p["texto"].format(**valores)}}]})

    def _revisar_version(self) -> str:
        """Si el gestor ha instalado una versión nueva mientras Claude estaba abierto, el código cargado ya no es el
        del disco: en macOS y Linux el servidor se reinicia solo al terminar esta respuesta."""
        if time.time() - self._ultima_revision < 60:
            return ""
        self._ultima_revision = time.time()
        actual = c.version_actual()
        if actual and self.version_cargada and actual != self.version_cargada:
            if os.name != "nt":
                self.reiniciar_tras_responder = True
                return ""
            return ("Se ha instalado una versión nueva de Gestión Autónomos: pide al usuario que cierre y vuelva a "
                    "abrir Claude Desktop para cargarla.")
        return ""


# =================================================================================================================
# Ficheros
# =================================================================================================================
def resolver_ruta(ruta: str) -> Path:
    alias = c.carpetas_de_usuario()
    clave = (ruta or "").strip().lower().replace(" ", "_")
    if clave in alias:
        return alias[clave]
    return Path(os.path.expandvars(ruta.strip())).expanduser()


def leer_para_subir(ruta: str) -> tuple[str, str]:
    path = resolver_ruta(ruta)
    if not path.is_file():
        raise ValueError(f"No encuentro el fichero {path}.")
    if path.suffix.lower() not in EXT_SUBIBLES:
        raise ValueError("Solo se pueden adjuntar PDF o imágenes (png, jpg, webp).")
    if path.stat().st_size > 15 * 1024 * 1024:
        raise ValueError("El fichero pasa de 15 MB.")
    return base64.b64encode(path.read_bytes()).decode(), path.name


def _nombre_libre(carpeta: Path, nombre: str) -> Path:
    nombre = "".join(ch for ch in nombre if ch not in '<>:"/\\|?*').strip() or "fichero"
    path = carpeta / nombre
    n = 2
    while path.exists():
        path = carpeta / f"{Path(nombre).stem} ({n}){Path(nombre).suffix}"
        n += 1
    return path


def guardar_bytes(data: bytes, nombre: str, subcarpeta: str = "Descargas") -> Path:
    carpeta = c.carpeta_documentos() / subcarpeta
    carpeta.mkdir(parents=True, exist_ok=True)
    path = _nombre_libre(carpeta, nombre)
    path.write_bytes(data)
    return path


def guardar_ficheros(data, subcarpeta: str = "Descargas"):
    """Sustituye cada fichero en Base64 de un resultado por el fichero guardado en disco (y su ruta)."""
    if isinstance(data, list):
        return [guardar_ficheros(x, subcarpeta) for x in data]
    if not isinstance(data, dict):
        return data
    out = {}
    for k, v in data.items():
        out[k] = guardar_ficheros(v, subcarpeta)
    if isinstance(out.get("contenido_base64"), str) and out.get("nombre_fichero"):
        try:
            path = guardar_bytes(base64.b64decode(out["contenido_base64"]), out["nombre_fichero"], subcarpeta)
            out.pop("contenido_base64")
            out["ruta_local"] = str(path)
        except (ValueError, OSError) as exc:
            out["aviso_guardado"] = f"No se pudo guardar en disco: {exc}"
    return out


# =================================================================================================================
# JSON-RPC
# =================================================================================================================
def _ok(id_, result):
    return {"jsonrpc": "2.0", "id": id_, "result": result}


def _error(id_, code, message):
    return {"jsonrpc": "2.0", "id": id_, "error": {"code": code, "message": message}}


def _texto_error(texto: str) -> dict:
    return {"isError": True, "content": [{"type": "text", "text": texto}]}


def _resultado(data, aviso: str = "") -> dict:
    if isinstance(data, dict) and "_contenido" in data:          # p. ej. la imagen de un ticket
        contenido = data.pop("_contenido")
        return {"content": contenido + [{"type": "text", "text": json.dumps(data, ensure_ascii=False, default=str)}],
                "isError": False}
    if aviso and isinstance(data, dict):
        data = {**data, "aviso_servidor": aviso}
    text = json.dumps(data, ensure_ascii=False, default=str)
    out = {"content": [{"type": "text", "text": text}], "isError": False}
    if isinstance(data, dict):
        out["structuredContent"] = json.loads(text)
    return out


def _salida_protocolo():
    """El canal JSON-RPC es el fd 1. En macOS y Linux se aparta a un descriptor propio (que no heredan los procesos
    hijos) y el fd 1 pasa a ser stderr: así nada que escriba un programa lanzado desde aquí (el navegador al abrir una
    URL, git…) puede colarse en el protocolo. Cualquier print de la app también va al registro."""
    sys.stdout.flush()
    if os.name == "nt":
        salida = sys.stdout.buffer
    else:
        salida = open(os.dup(1), "wb")  # noqa: SIM115 — os.dup no es heredable
        os.dup2(2, 1)
    sys.stdout = sys.stderr
    return salida


def _mensajes(fd: int):
    """Líneas de stdin leídas con os.read y un búfer propio: lo que aún no se ha leído se queda en la tubería del
    sistema, que sobrevive a os.execv. Da (línea, quedan_datos_en_el_búfer)."""
    buf = bytearray()
    desde = 0
    while True:
        nl = buf.find(b"\n", desde)
        if nl < 0:
            desde = len(buf)
            trozo = os.read(fd, 1 << 20)
            if trozo:
                buf += trozo
                continue
            if buf.strip():
                yield bytes(buf), False
            return
        linea = bytes(buf[:nl])
        del buf[:nl + 1]
        desde = 0
        yield linea, bool(buf)


def main() -> int:
    salida = _salida_protocolo()
    fd_entrada = sys.stdin.fileno()
    if os.name == "nt":
        import msvcrt

        msvcrt.setmode(fd_entrada, os.O_BINARY)
    try:
        if c.sincronizar_token_github():
            c.log("Token de GitHub actualizado desde los ajustes de la extensión.")
    except OSError:
        pass
    servidor = ServidorLocal()
    if os.environ.get("GA_MCP_REINICIADO"):
        salida.write(b'{"jsonrpc":"2.0","method":"notifications/tools/list_changed"}\n')
        salida.flush()
    for linea, quedan in _mensajes(fd_entrada):
        linea = linea.strip()
        if not linea:
            continue
        try:
            msg = json.loads(linea.decode("utf-8"))
        except ValueError:
            resp = _error(None, -32700, "Parse error")
        else:
            resp = servidor.atender(msg)
        if resp is not None:
            salida.write(json.dumps(resp, ensure_ascii=False, default=str).encode("utf-8") + b"\n")
            salida.flush()
        # Reinicio con el código nuevo solo con el búfer vacío: lo pendiente sigue en la tubería tras os.execv.
        if servidor.reiniciar_tras_responder and os.name != "nt" and not quedan:
            os.environ["GA_MCP_REINICIADO"] = "1"
            salida.flush()
            os.dup2(salida.fileno(), 1)          # el proceso nuevo tiene que heredar el canal del protocolo en el fd 1
            os.execv(sys.executable, [sys.executable, str(Path(__file__).resolve())])
    return 0


if __name__ == "__main__":
    sys.exit(main())
