"""Escenarios del servidor MCP (asistente de IA): conexión, permisos y todas las herramientas, agrupadas por área.

Cada llamada se fotografía como evidencia (petición y respuesta). Al final se comprueba que no queda ninguna
herramienta sin probar."""
from __future__ import annotations

import base64
import re

from .env import PASSWORDS, YEAR, b64, make_pdf, make_png
from .framework import CheckFailed, expect_flash, fill, see

ANA, BRUNO = "ana@uat.es", "bruno@uat.es"


def _short(obj):
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if isinstance(v, str) and ("base64" in k or len(v) > 600):
                out[k] = f"<{len(v)} caracteres{' en base64' if 'base64' in k else ''}>"
            else:
                out[k] = _short(v)
        return out
    if isinstance(obj, list):
        return [_short(x) for x in obj[:8]] + ([f"… y {len(obj) - 8} más"] if len(obj) > 8 else [])
    return obj


def _err_text(res) -> str:
    try:
        return res["content"][0]["text"]
    except Exception:  # noqa: BLE001
        return str(res)[:300]


class MCP:
    """Paso de UAT que llama a una herramienta MCP y fotografía la petición y la respuesta."""

    def __init__(self, u, env, token, who):
        self.u, self.env, self.token, self.who = u, env, token, who
        self.last = {}

    def __call__(self, action, expected, tool, args=None, *, error=None, verify=None, note=""):
        u, env = self.u, self.env

        def f():
            a = args() if callable(args) else (args or {})
            try:
                tok = self.token() if callable(self.token) else self.token
                res = env.mcp(u, tok, tool, check=error is None, **a)
            except Exception as exc:
                u.evidence(f"MCP · {tool} — {self.who}", {"herramienta": tool, "argumentos": _short(a)},
                           f"ERROR: {exc}", note)
                raise
            self.last = res
            shown = _short(res)
            if error is not None:
                if not (isinstance(res, dict) and res.get("isError")):
                    u.evidence(f"MCP · {tool} — {self.who}", {"herramienta": tool, "argumentos": _short(a)}, shown,
                               note)
                    raise CheckFailed("Se esperaba un error y la herramienta lo aceptó")
                txt = _err_text(res)
                u.evidence(f"MCP · {tool} — {self.who}", {"herramienta": tool, "argumentos": _short(a)},
                           {"isError": True, "mensaje": txt}, note or "Error controlado (esperado).")
                if error and error.lower() not in txt.lower():
                    raise CheckFailed(f"Mensaje inesperado: {txt}")
                return f"Rechazado con el mensaje: «{txt[:220]}»"
            u.evidence(f"MCP · {tool} — {self.who}", {"herramienta": tool, "argumentos": _short(a)}, shown, note)
            msg = verify(res) if verify else None
            return msg or _summary(res)
        u.step(action, expected, f, u.evidence_page, actor=f"Asistente de IA de {self.who}")
        return self.last


def _summary(res) -> str:
    if not isinstance(res, dict):
        return "Respuesta correcta."
    keys = [k for k in res.keys()][:8]
    bits = []
    for k in keys:
        v = res[k]
        if isinstance(v, (int, float, bool)) or (isinstance(v, str) and len(v) < 60 and "base64" not in k):
            bits.append(f"{k}={v}")
        elif isinstance(v, list):
            bits.append(f"{k}: {len(v)} elementos")
        elif isinstance(v, dict):
            bits.append(f"{k}: {{…}}")
    return "Respuesta: " + "; ".join(bits)[:300]


def need(cond, msg):
    if not cond:
        raise CheckFailed(msg)


def _token(env, page, name, write) -> str:
    env.go(page, "/ajustes/?tab=mcp")
    f = page.locator("form[action$='/mcp/tokens']")
    f.locator("[name='name']").fill(name)
    f.locator("[name='can_write']").set_checked(write)
    f.locator("button").click()
    page.wait_for_load_state("networkidle")
    return page.locator("#newTok").input_value()


def run(u, env, P):
    A, B, X = P["A"], P["B"], P["X"]
    S: dict = {}

    # ------------------------------------------------------------------ UAT-38
    with u.scenario("UAT-38", "Conectar el asistente de IA (MCP): tokens y permisos", "Asistente IA (MCP)",
                    "Comprobar que el usuario crea tokens de solo lectura y de lectura/escritura, que el servidor MCP "
                    "se identifica, lista sus herramientas y respeta los permisos, y que un token revocado deja de "
                    "funcionar.", "Ana García", ["Sesión web iniciada."],
                    ["Token «Claude (solo lectura)»", "Token «Claude Desktop» con escritura"],
                    [("Inicio", "Ajustes → Integración IA"), ("Ajustes → Integración IA", "Crear token"),
                     ("Crear token", "Configurar el asistente"), ("Configurar el asistente", "initialize"),
                     ("initialize", "tools/list"), ("tools/list", "¿Token de escritura?"),
                     ("¿Token de escritura?", "Todas las herramientas", "Sí"),
                     ("¿Token de escritura?", "Solo lectura (escritura rechazada)", "No"),
                     ("Todas las herramientas", "Revocar cuando ya no se use"),
                     ("Solo lectura (escritura rechazada)", "Revocar cuando ya no se use"),
                     ("Revocar cuando ya no se use", "Fin")]):
        def mk(name, write, key):
            def f():
                S[key] = _token(env, A, name, write)
                need(S[key] and len(S[key]) > 20, "No se muestra el token")
                return f"Token creado y mostrado una sola vez ({S[key][:6]}…)"
            return f
        u.step("Crear un token de solo lectura", "Se muestra el token una vez.", mk("Claude (solo lectura)", False, "ro"),
               A, focus="#newTok")
        u.step("Crear un token con permiso de escritura", "Se muestra el token una vez.",
               mk("Claude Desktop", True, "rw"), A, focus="#newTok")

        def info():
            import requests
            g = requests.get(env.base + "/mcp", timeout=10)
            d = requests.delete(env.base + "/mcp", timeout=10)
            u.hit(env.base + "/mcp", "GET")
            u.hit(env.base + "/mcp", "DELETE")
            u.evidence("GET y DELETE /mcp (transporte Streamable HTTP sin SSE)", "GET /mcp · DELETE /mcp",
                       {"GET": {"status": g.status_code, "Allow": g.headers.get("Allow"), "texto": g.text},
                        "DELETE": {"status": d.status_code, "Allow": d.headers.get("Allow")}})
            need(g.status_code == 405 and d.status_code == 405 and g.headers.get("Allow") == "POST",
                 "El servidor no responde según la especificación")
            return "GET y DELETE responden 405 con «Allow: POST» (servidor sin sesiones ni SSE, según la especificación)"
        u.step("Comprobar el transporte (GET y DELETE /mcp)", "405 con «Allow: POST»: solo peticiones POST.", info,
               u.evidence_page)

        def init():
            r = env.rpc(S["rw"], "initialize", {"protocolVersion": "2025-06-18"})
            u.hit(env.base + "/mcp", "POST")
            res = r.json()["result"]
            u.evidence("MCP · initialize", {"method": "initialize"}, {**res, "instructions": res["instructions"][:900]})
            need(res["serverInfo"] and "AEAT" in res["instructions"], "Sin instrucciones")
            return f"Protocolo {res['protocolVersion']} · {res['serverInfo']['name']} · instrucciones para el asistente"
        u.step("Iniciar la conexión MCP (initialize)", "Devuelve versión, capacidades e instrucciones.", init,
               u.evidence_page)

        def tl(key, expect_all):
            def f():
                r = env.rpc(S[key], "tools/list")
                u.hit(env.base + "/mcp", "POST")
                tools = r.json()["result"]["tools"]
                names = [t["name"] for t in tools]
                S[f"tools_{key}"] = names
                ro = sum(1 for t in tools if t["annotations"]["readOnlyHint"])
                u.evidence(f"MCP · tools/list ({'escritura' if expect_all else 'solo lectura'})", {"method": "tools/list"},
                           {"total": len(tools), "solo_lectura": ro, "herramientas": names})
                if expect_all:
                    from app.mcp.tools import TOOLS

                    need(len(tools) == len(TOOLS) and {t["name"] for t in tools} == set(TOOLS),
                         f"Se esperaban {len(TOOLS)} herramientas y hay {len(tools)}")
                else:
                    need(len(tools) == ro, "El token de lectura ve herramientas de escritura")
                return f"{len(tools)} herramientas ({ro} de lectura)"
            return f
        u.step("Listar herramientas con el token de escritura", "Todas las herramientas registradas, con su descripción y permisos.",
               tl("rw", True), u.evidence_page)
        u.step("Listar herramientas con el token de solo lectura", "Solo las de lectura.", tl("ro", False),
               u.evidence_page)
        ro = MCP(u, env, lambda: S.get("ro"), "Ana (token de solo lectura)")
        ro("Intentar escribir con el token de solo lectura", "Rechazado: el token es de solo lectura.",
           "registrar_gasto", {"importe": 10, "concepto": "Prueba"}, error="solo lectura")

        def no_token():
            r = env.rpc(None, "tools/list")
            u.evidence("MCP sin token", {"method": "tools/list", "Authorization": "(ninguno)"},
                       {"status": r.status_code, "body": r.text[:300]})
            need(r.status_code == 401, f"Se esperaba 401 y se recibió {r.status_code}")
            return "401 No autorizado"
        u.step("Llamar al MCP sin token", "401 No autorizado.", no_token, u.evidence_page)

        def revoke():
            env.go(A, "/ajustes/?tab=mcp")
            A.locator("tr:has-text('Claude (solo lectura)') form[action*='/revocar'] button").first.click()
            A.wait_for_load_state("networkidle")
            r = env.rpc(S["ro"], "tools/list")
            need(r.status_code == 401, f"El token revocado sigue funcionando ({r.status_code})")
            return expect_flash(A, "revocad") + " · el token devuelve 401"
        u.step("Revocar el token de solo lectura", "Token revocado; deja de funcionar.", revoke, A)

    ana = MCP(u, env, lambda: S.get("rw"), "Ana")

    # ------------------------------------------------------------------ UAT-39
    with u.scenario("UAT-39", "Asistente IA: contactos y facturas", "Asistente IA (MCP)",
                    "Comprobar que el asistente gestiona contactos y facturas con las mismas reglas que la web "
                    "(NIF validado, emitidas no editables, rectificativas, anulación, cobro y PDF).",
                    "Ana García (a través de su asistente)", ["UAT-38: token de escritura."],
                    ["Cliente «Estudio Norte SL» · B84444447", "Factura 1.200 € + IVA − 15 %",
                     "Gasto de hosting 30 € a «Hosting Rápido SL» · B87654323"],
                    [("Inicio", "Petición en lenguaje natural"), ("Petición en lenguaje natural", "Herramienta MCP"),
                     ("Herramienta MCP", "¿Reglas de negocio OK?"), ("¿Reglas de negocio OK?", "Error explicado", "No"),
                     ("¿Reglas de negocio OK?", "Cambio guardado en la app", "Sí"),
                     ("Error explicado", "Fin"), ("Cambio guardado en la app", "Fin")]):
        ana("Resumen del panel de inicio", "Datos del trimestre y avisos.", "panel_inicio")
        ana("Listar contactos", "Lista de clientes y proveedores.", "listar_contactos", {"limite": 20},
            verify=lambda r: (need(r["contactos"], "Sin contactos"), f"{len(r['contactos'])} contactos")[1])
        ana("Crear un contacto con NIF erróneo", "Rechazado: NIF no válido.", "guardar_contacto",
            {"nombre": "Estudio Norte SL", "nif": "B84444440", "tipo": "cliente"}, error="NIF")
        c = ana("Crear el cliente con NIF correcto", "Contacto creado.", "guardar_contacto",
                {"nombre": "Estudio Norte SL", "nif": "B84444447", "tipo": "cliente", "direccion": "Calle Real 5",
                 "codigo_postal": "15001", "ciudad": "A Coruña", "provincia": "A Coruña"})
        S["c"] = (c.get("contacto") or {}).get("id")
        ana("Ver la ficha del contacto", "Datos y totales.", "obtener_contacto", lambda: {"id": S["c"]})
        inv = ana("Crear una factura en borrador", "Factura en borrador con su total.", "crear_factura",
                  lambda: {"tipo": "emitida", "contacto_id": S["c"], "fecha": f"{YEAR}-12-16",
                           "lineas": [{"descripcion": "Auditoría de seguridad", "cantidad": 1, "precio": 1200,
                                       "iva_pct": 21}], "retencion_irpf_pct": 15})
        S["inv"] = (inv.get("factura") or {}).get("id")
        ana("Editar el borrador (añadir notas)", "Borrador actualizado.", "editar_factura",
            lambda: {"id": S["inv"], "notas": "Pago por transferencia a 30 días"})
        ana("Emitir la factura", "Factura emitida con número.", "emitir_factura", lambda: {"id": S["inv"]},
            verify=lambda r: (need(r["factura"]["estado"] == "emitida", "No emitida"),
                              f"Emitida {r['factura']['numero']} · total {r['factura'].get('total')}")[1])
        ana("Intentar editar la factura emitida", "Rechazado: las emitidas no se editan.", "editar_factura",
            lambda: {"id": S["inv"], "notas": "x"}, error="")
        ana("Ver la factura", "Detalle completo.", "obtener_factura", lambda: {"id": S["inv"]})
        ana("Listar las facturas emitidas pendientes de cobro", "Incluye la nueva.", "listar_facturas",
            {"tipo": "emitida", "cobro": "pendiente"})
        ana("Marcarla como cobrada", "Estado pagada.", "marcar_factura_pagada", lambda: {"id": S["inv"], "pagada": True},
            verify=lambda r: (need(r["factura"]["estado"] == "pagada", "No cobrada"), "Cobrada")[1])
        ana("Descargar el PDF", "PDF de la factura.", "descargar_factura_pdf", lambda: {"id": S["inv"]},
            verify=lambda r: (need(base64.b64decode(r["contenido_base64"])[:4] == b"%PDF", "No es PDF"),
                              f"PDF {r.get('nombre_fichero', '')}")[1])
        d = ana("Duplicar la factura", "Borrador copia.", "duplicar_factura", lambda: {"id": S["inv"]})
        S["dup"] = (d.get("factura") or {}).get("id")
        ana("Eliminar el borrador duplicado", "Eliminado.", "eliminar_factura", lambda: {"id": S["dup"]})
        rc = ana("Rectificar la factura", "Rectificativa en borrador por el importe negativo.", "rectificar_factura",
                 lambda: {"id": S["inv"], "motivo": "Descuento acordado"})
        S["rect"] = (rc.get("rectificativa") or {}).get("id")
        ana("Ajustar y emitir la rectificativa (−100 €)", "Rectificativa emitida.", "editar_factura",
            lambda: {"id": S["rect"], "lineas": [{"descripcion": "Descuento", "cantidad": -1, "precio": 100,
                                                  "iva_pct": 21}]})
        ana("Emitir la rectificativa", "Emitida.", "emitir_factura", lambda: {"id": S["rect"]})
        em = ana("Crear y emitir otra factura de prueba", "Emitida.", "crear_factura",
                 lambda: {"tipo": "emitida", "contacto_id": S["c"], "emitir": True,
                          "lineas": [{"descripcion": "Prueba", "cantidad": 1, "precio": 10, "iva_pct": 21}]})
        S["anular"] = (em.get("factura") or {}).get("id")
        ana("Anular la factura de prueba", "Estado anulada.", "anular_factura", lambda: {"id": S["anular"]})
        rec = ana("Registrar una factura recibida con todos los datos", "Gasto registrado.", "crear_factura",
                  {"tipo": "recibida", "numero": "HR-2026-12", "contacto": {"nombre": "Hosting Rápido SL",
                                                                           "nif": "B87654323"},
                   "categoria": "software", "fecha": f"{YEAR}-12-16",
                   "lineas": [{"descripcion": "Hosting diciembre", "precio": 30, "iva_pct": 21}]})
        S["rec"] = (rec.get("factura") or {}).get("id")
        ana("Registro rápido de una factura recibida (por foto o correo)", "Factura recibida creada.",
            "registrar_factura_recibida", {"proveedor_nombre": "Hosting Rápido SL", "proveedor_nif": "B87654323",
                                           "numero": "HR-2026-13", "fecha": f"{YEAR}-12-16",
                                           "concepto": "Dominio anual", "base_imponible": "12", "tipo_iva": "21"})
        ana("Registro rápido con NIF erróneo", "Rechazado: NIF no válido.", "registrar_factura_recibida",
            {"proveedor_nombre": "Otra SL", "proveedor_nif": "B22222222", "numero": "Z-1", "base_imponible": "5"},
            error="NIF")
        ana("Intentar eliminar un contacto con facturas", "Rechazado: tiene facturas.", "eliminar_contacto",
            lambda: {"id": S["c"]}, error="facturas")
        t = ana("Crear y eliminar un contacto sin facturas", "Contacto creado.", "guardar_contacto",
                {"nombre": "Contacto temporal", "tipo": "cliente"})
        S["tmp"] = (t.get("contacto") or {}).get("id")
        ana("Eliminar el contacto temporal", "Eliminado.", "eliminar_contacto", lambda: {"id": S["tmp"]})
        ana("Resumen de ingresos y gastos por mes", "Totales agrupados.", "resumen_ingresos_gastos",
            {"desde": f"{YEAR}-01-01", "hasta": f"{YEAR}-12-31", "agrupar": "mes"})

    # ------------------------------------------------------------------ UAT-40
    with u.scenario("UAT-40", "Asistente IA: presupuestos", "Asistente IA (MCP)",
                    "Comprobar el ciclo completo del presupuesto desde el asistente: crear, enviar, PDF, duplicar, "
                    "rechazar, reabrir, aceptar, facturar y eliminar.", "Ana García (asistente)", ["Token de escritura."],
                    ["Presupuesto «Migración a la nube» 2.400 € para Estudio Norte SL"],
                    [("Inicio", "Crear presupuesto"), ("Crear presupuesto", "Enviar y PDF"), ("Enviar y PDF", "¿Respuesta?"),
                     ("¿Respuesta?", "Rechazar → reabrir", "No"), ("Rechazar → reabrir", "¿Respuesta?"),
                     ("¿Respuesta?", "Aceptar", "Sí"), ("Aceptar", "Facturar"), ("Facturar", "Fin")]):
        q = ana("Crear el presupuesto", "Borrador con número.", "guardar_presupuesto",
                lambda: {"contacto_id": S["c"], "concepto": "Migración a la nube", "lineas": [
                    {"descripcion": "Migración de servidores", "cantidad": 1, "precio": 2400, "iva_pct": 21}]})
        S["q"] = (q.get("presupuesto") or {}).get("id")
        ana("Cambiar las condiciones", "Presupuesto actualizado sin perder líneas.", "guardar_presupuesto",
            lambda: {"id": S["q"], "condiciones": "50 % al aceptar, 50 % a la entrega"})
        ana("Ver el presupuesto", "Detalle.", "obtener_presupuesto", lambda: {"id": S["q"]})
        ana("Marcarlo como enviado", "Estado enviado.", "marcar_presupuesto_enviado", lambda: {"id": S["q"]})
        ana("Descargar el PDF del presupuesto", "PDF.", "descargar_presupuesto_pdf", lambda: {"id": S["q"]},
            verify=lambda r: (need(base64.b64decode(r["contenido_base64"])[:4] == b"%PDF", "No es PDF"), "PDF")[1])
        dq = ana("Duplicarlo", "Copia en borrador.", "duplicar_presupuesto", lambda: {"id": S["q"]})
        S["qdup"] = (dq.get("presupuesto") or {}).get("id")
        ana("Eliminar la copia", "Eliminada.", "eliminar_presupuesto", lambda: {"id": S["qdup"]})
        ana("Rechazar el presupuesto", "Estado rechazado.", "rechazar_presupuesto",
            lambda: {"id": S["q"], "motivo": "Precio alto"})
        ana("Reabrirlo para negociar", "Vuelve a borrador.", "reabrir_presupuesto", lambda: {"id": S["q"]})
        ana("Aceptarlo sin generar factura", "Estado aceptado.", "aceptar_presupuesto",
            lambda: {"id": S["q"], "generar_factura": False})
        ana("Facturar el presupuesto aceptado", "Factura en borrador enlazada.", "facturar_presupuesto",
            lambda: {"id": S["q"]})
        ana("Intentar eliminar un presupuesto facturado", "Rechazado.", "eliminar_presupuesto", lambda: {"id": S["q"]},
            error="")
        ana("Listar los presupuestos facturados", "Aparece el presupuesto.", "listar_presupuestos",
            {"estado": "facturado"})

    # ------------------------------------------------------------------ UAT-41
    with u.scenario("UAT-41", "Asistente IA: documentos y justificantes", "Asistente IA (MCP)",
                    "Comprobar que el asistente sube un justificante, lo lista, lo descarga, lo vincula a una factura "
                    "y lo elimina.", "Ana García (asistente)", ["Factura recibida de UAT-39."],
                    ["Ticket de hosting (PDF)"],
                    [("Inicio", "Subir"), ("Subir", "Listar"), ("Listar", "Vincular a factura"),
                     ("Vincular a factura", "Descargar"), ("Descargar", "Eliminar"), ("Eliminar", "Fin")]):
        d = ana("Subir un justificante", "Documento guardado.", "subir_documento",
                {"nombre_fichero": "ticket_hosting.pdf", "contenido_base64": b64(make_pdf("Ticket hosting"))})
        S["doc"] = d.get("documento_id")
        ana("Listar documentos sin vincular", "Aparece el ticket.", "listar_documentos", {"sin_vincular": True})
        ana("Vincular el ticket a la factura de hosting", "Vinculado.", "vincular_documento",
            lambda: {"id": S["doc"], "factura_id": S["rec"]})
        ana("Descargar el documento", "Contenido original.", "descargar_documento", lambda: {"id": S["doc"]},
            verify=lambda r: (need(base64.b64decode(r["contenido_base64"])[:4] == b"%PDF", "No es PDF"),
                              "PDF descargado")[1])
        ana("Eliminar el documento", "Eliminado.", "eliminar_documento", lambda: {"id": S["doc"]})

    # ------------------------------------------------------------------ UAT-42
    with u.scenario("UAT-42", "Asistente IA: modelos, calendario, perfil, ajustes y Verifactu", "Asistente IA (MCP)",
                    "Comprobar que el asistente calcula y descarga los modelos, guarda borradores, marca y desmarca "
                    "presentaciones, consulta el calendario y la ayuda, y gestiona perfil, ajustes, series, apariencia y "
                    "Verifactu.", "Ana García (asistente)", ["Datos de la autónoma (UAT-03 a UAT-24)."],
                    ["Modelo 130 · 3T 2026", "Serie «M» (asistente)"],
                    [("Inicio", "Perfil y obligaciones"), ("Perfil y obligaciones", "Calcular modelo"),
                     ("Calcular modelo", "Borrador / fichero"), ("Borrador / fichero", "Marcar presentado"),
                     ("Marcar presentado", "Calendario y ayuda"), ("Calendario y ayuda", "Ajustes y Verifactu"),
                     ("Ajustes y Verifactu", "Fin")]):
        ana("Leer el perfil fiscal y las obligaciones", "Situación y modelos.", "perfil_fiscal")
        ana("Guardar el perfil fiscal (sin cambios de situación)", "Perfil guardado.", "guardar_perfil_fiscal",
            {"situacion": "autonomo", "bio": "Consultora informática independiente."})
        ana("Guardar un perfil con situación inválida", "Rechazado.", "guardar_perfil_fiscal", {"situacion": "jubilado"},
            error="")
        ana("Información del modelo 130", "Qué es, plazos y casillas.", "info_modelo", {"modelo": "130"})
        ana("Calcular el 130 del 3T", "Casillas y resultado.", "calcular_modelo",
            {"modelo": "130", "ejercicio": YEAR, "periodo": "3T"})
        ana("Guardar el borrador del 130 3T", "Borrador guardado.", "guardar_borrador_modelo",
            {"modelo": "130", "ejercicio": YEAR, "periodo": "3T", "datos_adicionales": {"amortizaciones": 75}})
        ana("Descargar el fichero BOE del 130 3T", "Fichero oficial.", "descargar_fichero_modelo",
            {"modelo": "130", "ejercicio": YEAR, "periodo": "3T", "formato": "boe"},
            verify=lambda r: (need(b"130" in base64.b64decode(r["contenido_base64"])[:20], "No es un 130"),
                              f"Fichero {r['nombre_fichero']}")[1])
        ana("Pedir un periodo que no existe", "Rechazado.", "descargar_fichero_modelo",
            {"modelo": "303", "ejercicio": YEAR, "periodo": "0A"}, error="")
        ana("Marcar el 130 3T como presentado con su justificante", "Presentado.", "marcar_modelo_presentado",
            {"modelo": "130", "ejercicio": YEAR, "periodo": "3T", "csv": "MCP130CSV0001",
             "fecha_presentacion": f"{YEAR}-10-20", "nombre_fichero": "justificante_130.pdf",
             "contenido_base64": b64(make_pdf("Justificante 130"))})
        ana("Ver el estado de las presentaciones del año", "Lista de presentados y pendientes.",
            "estado_presentaciones", {"ejercicio": YEAR})
        ana("Desmarcar el 130 3T", "Vuelve a pendiente.", "desmarcar_modelo_presentado",
            {"modelo": "130", "ejercicio": YEAR, "periodo": "3T"})
        ana("Próximos modelos (60 días)", "Plazos con importe estimado.", "proximos_modelos", {"dias": 60})
        ana("Calendario fiscal del año", "Eventos de modelos y cuotas.", "calendario_fiscal",
            {"desde": f"{YEAR}-01-01", "hasta": f"{YEAR}-12-31"})
        ana("Descargar los libros registro", "Excel en formato AEAT.", "descargar_libros_registro", {"ejercicio": YEAR},
            verify=lambda r: (need(base64.b64decode(r["contenido_base64"])[:2] == b"PK", "No es Excel"),
                              r["nombre_fichero"])[1])
        ana("Ayuda de Canarias", "Explica el IGIC.", "ayuda_comunidad_autonoma", {"ccaa": "CN"})
        ana("Trámites con sus enlaces", "Lista sencilla con enlaces oficiales.", "tramites")
        ana("Leer los ajustes", "Datos fiscales, series y apariencia.", "obtener_ajustes")
        ana("Guardar datos fiscales (teléfono)", "Guardados.", "guardar_datos_fiscales", {"telefono": "612345679"})
        sr = ana("Crear la serie «M»", "Serie creada.", "guardar_serie",
                 {"codigo": "M", "descripcion": "Asistente", "formato": "{serie}{year}-{num:04d}"})
        S["serie"] = (sr.get("serie") or {}).get("id")
        ana("Crear una serie con código repetido", "Rechazado.", "guardar_serie", {"codigo": "M"}, error="")
        ana("Cambiar el color y el logo", "Apariencia guardada.", "guardar_apariencia",
            {"color_principal": "#1f3a5f", "nombre_fichero": "logo.png", "contenido_base64": b64(make_png())})
        ana("Color no válido", "Rechazado.", "guardar_apariencia", {"color_principal": "rojo"}, error="")
        vf = ana("Estado de Verifactu", "Activo en pruebas, cadena íntegra.", "estado_verifactu",
                 verify=lambda r: (need(r["activo"], "No activo"),
                                   f"Activo ({r['entorno']}); {len(r['registros'])} registros; cadena: "
                                   f"{r['cadena'] if not isinstance(r['cadena'], dict) else r['cadena'].get('ok')}")[1])
        S["vf"] = (vf.get("registros") or [{}])[0].get("id")
        ana("Ver un registro Verifactu", "Huella, QR y XML.", "obtener_registro_verifactu", lambda: {"id": S["vf"]})
        ana("Activar Verifactu sin la palabra de confirmación", "Rechazado.", "activar_verifactu",
            {"confirmacion": "si"}, error="")
        ana("Activar Verifactu con «ACTIVAR»", "Confirma que está activo.", "activar_verifactu",
            {"entorno": "pruebas", "confirmacion": "ACTIVAR"})
        ana("Enviar registros sin certificado", "Aviso: falta el certificado.", "enviar_verifactu", error="certificado")

    # ------------------------------------------------------------------ UAT-43
    with u.scenario("UAT-43", "Asistente IA: gastos personales y Seguridad Social", "Asistente IA (MCP)",
                    "Comprobar que el asistente apunta y clasifica gastos (uno o varios a la vez), los edita y borra, "
                    "da el resumen y gestiona la cuota de autónomos.", "Ana García (asistente)", ["Token de escritura."],
                    ["Café con cliente 8,50 €", "Lote: farmacia 12 €, gasolina 55 €", "Cuota RETA de diciembre"],
                    [("Inicio", "Apuntar gastos"), ("Apuntar gastos", "Clasificar"), ("Clasificar", "Resumen"),
                     ("Resumen", "Cuotas RETA"), ("Cuotas RETA", "Pagos y correcciones"),
                     ("Pagos y correcciones", "Fin")]):
        g = ana("Apuntar un gasto", "Gasto guardado.", "registrar_gasto",
                {"importe": 8.5, "concepto": "Café con cliente", "categoria": "restauracion", "fecha": f"{YEAR}-12-15"})
        S["g"] = (g.get("gasto") or {}).get("id")
        ana("Apuntar varios gastos de una vez (tickets)", "Gastos guardados.", "registrar_gastos",
            {"asistente": "Claude", "gastos": [
                {"importe": 12, "concepto": "Farmacia", "categoria": "salud", "fecha": f"{YEAR}-12-14"},
                {"importe": 55, "concepto": "Gasolina", "categoria": "vehiculo", "fecha": f"{YEAR}-12-13"}]})
        ana("Clasificar el café como gasto de la actividad (100 %)", "Clasificado.", "clasificar_gasto",
            lambda: {"id": S["g"], "clasificacion": "no_deducible", "motivo": "Sin factura completa"})
        ana("Editar el importe", "Actualizado.", "editar_gasto", lambda: {"id": S["g"], "importe": 9})
        ana("Listar los gastos de diciembre", "Lista.", "listar_gastos",
            {"desde": f"{YEAR}-12-01", "hasta": f"{YEAR}-12-31"})
        ana("Resumen de finanzas", "Totales por categoría.", "resumen_finanzas",
            {"desde": f"{YEAR}-01-01", "hasta": f"{YEAR}-12-31"})
        ana("Guía de deducibilidad", "Qué es deducible.", "guia_deducibilidad")
        ana("Importar las facturas recibidas a los gastos", "Importadas.", "importar_facturas_a_gastos")
        ana("Eliminar el gasto del café", "Eliminado.", "eliminar_gasto", lambda: {"id": S["g"]})
        ana("Ver la Seguridad Social del año", "Cuotas, pagadas y pendientes.", "seguridad_social",
            {"ejercicio": YEAR})
        ana("Actualizar los datos del RETA", "Guardados.", "guardar_datos_reta",
            {"alta": "2024-03-01", "rendimientos_previstos_mes": 2600})
        ana("Recalcular las cuotas previstas", "Cuotas actualizadas.", "generar_cuotas_ss", {"ejercicio": YEAR})
        ss = env.q(lambda db: __import__("app.models", fromlist=["SocialSecurityPayment"]).SocialSecurityPayment
                   .query.filter_by(user_id=env.user_id(ANA), year=YEAR, month=12, kind="cuota").first())
        S["ss12"] = ss.id if ss else None
        ana("Registrar el pago de la cuota de diciembre", "Pagada.", "registrar_pago_seguridad_social",
            {"anio": YEAR, "mes": 12, "fecha_pago": f"{YEAR}-12-01"})
        ana("Corregir la descripción del pago", "Actualizado.", "editar_pago_ss",
            lambda: {"id": S["ss12"], "descripcion": "Cuota diciembre (domiciliada)"})
        ana("Deshacer el pago", "Vuelve a prevista.", "deshacer_pago_ss", lambda: {"id": S["ss12"]})
        ana("Marcar las cuotas vencidas como pagadas", "Pagadas.", "pagar_cuotas_vencidas_ss")
        rg = ana("Registrar un recargo de 30 €", "Recargo registrado.", "registrar_pago_seguridad_social",
                 {"anio": YEAR, "mes": 11, "tipo": "recargo", "importe": 30})
        S["rg"] = rg.get("pago_id")
        ana("Eliminar el recargo", "Eliminado.", "eliminar_pago_ss", lambda: {"id": S["rg"]})

    # ------------------------------------------------------------------ UAT-44
    with u.scenario("UAT-44", "Asistente IA: inmuebles en alquiler", "Asistente IA (MCP)",
                    "Comprobar el alta de un inmueble, su contrato, la generación de rentas, ingresos, gastos, "
                    "pendientes, el rendimiento para la Renta y los borrados, todo desde el asistente.",
                    "Ana García (asistente)", ["Token de escritura."],
                    ["Estudio C/ Sol 8 (Valencia) · contrato 650 €/mes desde 01/02/2026"],
                    [("Inicio", "Alta de inmueble"), ("Alta de inmueble", "Contrato y rentas"),
                     ("Contrato y rentas", "Ingresos y gastos"), ("Ingresos y gastos", "Rendimiento"),
                     ("Rendimiento", "Borrar"), ("Borrar", "Fin")]):
        ana("Listar inmuebles", "Incluye el piso de UAT-23.", "listar_inmuebles", {"ejercicio": YEAR})
        p = ana("Dar de alta el estudio", "Inmueble creado.", "guardar_inmueble",
                {"nombre": "Estudio C/ Sol 8", "uso": "vivienda", "referencia_catastral": "9872023VH5797S0001WX",
                 "direccion": "Calle Sol 8", "codigo_postal": "46001", "municipio": "Valencia", "provincia": "Valencia",
                 "valor_catastral": 60000, "valor_catastral_construccion": 36000, "precio_adquisicion": 110000,
                 "fecha_adquisicion": "2020-06-01"})
        S["p"] = p.get("inmueble_id")
        lz = ana("Crear el contrato de vivienda", "Contrato creado.", "guardar_contrato_alquiler",
                 lambda: {"inmueble_id": S["p"], "arrendatario": "Marta Gil", "nif_arrendatario": "00000000T",
                          "tipo": "vivienda", "fecha_contrato": f"{YEAR}-01-20", "fecha_inicio": f"{YEAR}-02-01",
                          "renta_mensual": 650})
        S["lz"] = (lz.get("contrato") or {}).get("id")
        ana("Generar las rentas del año", "11 mensualidades.", "generar_rentas_alquiler",
            lambda: {"contrato_id": S["lz"], "ejercicio": YEAR})
        i = ana("Registrar un ingreso extra", "Ingreso guardado.", "registrar_ingreso_inmueble",
                lambda: {"inmueble_id": S["p"], "importe": 40, "concepto": "repercutidos", "fecha": f"{YEAR}-12-10"})
        S["i"] = i.get("ingreso_id")
        ana("Editar el ingreso", "Actualizado.", "editar_ingreso_inmueble", lambda: {"id": S["i"], "importe": 45})
        gx = ana("Registrar el IBI", "Gasto guardado.", "registrar_gasto_inmueble",
                 lambda: {"inmueble_id": S["p"], "categoria": "tributos", "importe": 260, "fecha": f"{YEAR}-09-30"})
        S["gx"] = gx.get("gasto_id")
        ana("Editar el gasto", "Actualizado.", "editar_gasto_inmueble", lambda: {"id": S["gx"], "importe": 265})
        ana("Anotar un pendiente de 2025", "Pendiente guardado.", "guardar_pendiente_inmueble",
            lambda: {"inmueble_id": S["p"], "ejercicio_origen": YEAR - 1, "importe": 120})
        ana("Ver la ficha del inmueble", "Ingresos, gastos y contratos.", "obtener_inmueble",
            lambda: {"id": S["p"], "ejercicio": YEAR})
        ana("Calcular el rendimiento para la Renta", "Rendimiento neto y reducción.", "calcular_rendimiento_alquiler",
            lambda: {"inmueble_id": S["p"], "ejercicio": YEAR})
        ana("Guía de gastos del alquiler", "Qué se deduce.", "guia_gastos_alquiler")
        ana("Eliminar el gasto", "Eliminado.", "eliminar_elemento_inmueble", lambda: {"tipo": "gasto", "id": S["gx"]})
        ana("Eliminar el ingreso", "Eliminado.", "eliminar_elemento_inmueble", lambda: {"tipo": "ingreso", "id": S["i"]})
        ana("Eliminar el contrato", "Eliminado (los ingresos se conservan).", "eliminar_elemento_inmueble",
            lambda: {"tipo": "contrato", "id": S["lz"]})
        ana("Eliminar el inmueble", "Eliminado con sus datos.", "eliminar_elemento_inmueble",
            lambda: {"tipo": "inmueble", "id": S["p"]})

    # ------------------------------------------------------------------ UAT-45
    bt = {}

    def bruno_token():
        env.go(B, "/inicio")
        if "/login" in B.url:
            env.login(B, BRUNO)
        bt["t"] = _token(env, B, "Claude de Bruno", True)
        return "Token de escritura de Bruno creado"
    bruno = MCP(u, env, lambda: bt.get("t"), "Bruno")
    with u.scenario("UAT-45", "Asistente IA: contabilidad de la empresa", "Asistente IA (MCP)",
                    "Comprobar que el asistente lleva la contabilidad del PGC de pymes: plan, asientos libres y con "
                    "plantilla, subcuentas, libros, cuadre, IVA, amortización, Impuesto sobre Sociedades, cierre y "
                    "reapertura.", "Bruno Martín (asistente)", ["Contabilidad de UAT-31 a UAT-36."],
                    ["Asiento libre: comisión 20 € (626 a 572)", "Subcuenta 5720002 «Banco 2»"],
                    [("Inicio", "Resumen contable"), ("Resumen contable", "Asientos"), ("Asientos", "Libros e informes"),
                     ("Libros e informes", "Cuadre"), ("Cuadre", "IVA, amortización e IS"),
                     ("IVA, amortización e IS", "Cerrar / reabrir"), ("Cerrar / reabrir", "Fin")]):
        u.step("Crear el token de Bruno en Ajustes", "Token de escritura.", bruno_token, B, focus="#newTok")
        bruno("Resumen contable del año", "Resultado, tesorería y avisos.", "contabilidad_resumen", {"ejercicio": YEAR})
        bruno("Plan de cuentas: grupo 62", "Cuentas de servicios exteriores.", "plan_de_cuentas", {"grupo": "62"})
        bruno("Plantillas disponibles", "Lista de plantillas.", "plantillas_asiento")
        bruno("Asiento libre descuadrado", "Rechazado: no cuadra.", "crear_asiento",
              {"fecha": f"{YEAR}-08-01", "concepto": "Comisión", "apuntes": [
                  {"cuenta": "626", "debe": 20}, {"cuenta": "572", "haber": 19}]}, error="no cuadra")
        a = bruno("Asiento libre correcto", "Asiento creado.", "crear_asiento",
                  {"fecha": f"{YEAR}-08-01", "concepto": "Comisión transferencia", "documento": "BAN-08",
                   "apuntes": [{"cuenta": "626", "debe": 20}, {"cuenta": "572", "haber": 20}]})
        S["a"] = (a.get("asiento") or {}).get("id")
        bruno("Editar el concepto", "Actualizado.", "editar_asiento",
              lambda: {"id": S["a"], "concepto": "Comisión transferencia internacional"})
        bruno("Ver el asiento", "Apuntes con nombres de cuenta.", "obtener_asiento", lambda: {"id": S["a"]})
        bruno("Listar asientos de agosto", "Incluye el nuevo.", "listar_asientos",
              {"ejercicio": YEAR, "desde": f"{YEAR}-08-01", "hasta": f"{YEAR}-08-31"})
        bruno("Usar la plantilla «Pago las nóminas»", "Asiento creado.", "usar_plantilla",
              {"plantilla": "pago_nomina", "fecha": f"{YEAR}-06-30", "datos": {"importe": 1570}})
        bruno("Crear la subcuenta 5720002", "Creada.", "guardar_subcuenta", {"cuenta": "5720002", "nombre": "Banco 2"})
        bruno("Borrar la subcuenta 5720002", "Borrada.", "eliminar_subcuenta", {"cuenta": "5720002"})
        bruno("Libro mayor del banco", "Movimientos y saldo.", "libro_mayor", {"cuenta": "572", "ejercicio": YEAR})
        bruno("Sumas y saldos (nivel 3)", "Cuadra.", "balance_sumas_y_saldos", {"ejercicio": YEAR, "nivel": 3},
              verify=lambda r: (need(r["cuadra"], "No cuadra"), "Sumas iguales")[1])
        bruno("Balance de situación", "Cuadra.", "balance_de_situacion", {"ejercicio": YEAR},
              verify=lambda r: (need(r["cuadra"], "No cuadra"), "Activo = PN + Pasivo")[1])
        bruno("Pérdidas y ganancias", "Resultado del ejercicio.", "cuenta_perdidas_ganancias", {"ejercicio": YEAR})
        bruno("Cuadre con la AEAT", "Comprobaciones.", "cuadre_contable", {"ejercicio": YEAR})
        bruno("Descargar el diario en PDF", "PDF.", "descargar_libro_contable",
              {"libro": "diario", "formato": "pdf", "ejercicio": YEAR},
              verify=lambda r: (need(base64.b64decode(r["contenido_base64"])[:4] == b"%PDF", "No es PDF"), "PDF")[1])
        bruno("Actualizar los asientos automáticos", "Al día.", "actualizar_asientos_automaticos", {"ejercicio": YEAR})
        bruno("Liquidar el IVA del 4.º trimestre", "Hecho.", "liquidar_iva_trimestre", {"ejercicio": YEAR, "trimestre": 4})
        bruno("Ver y contabilizar la amortización", "Bienes y dotación.", "amortizaciones",
              {"ejercicio": YEAR, "contabilizar": True})
        bruno("Contabilizar el Impuesto sobre Sociedades", "Asiento del impuesto.", "contabilizar_impuesto_sociedades",
              {"ejercicio": YEAR})
        bruno("Cerrar el ejercicio", "Cerrado con su resultado.", "cerrar_ejercicio", {"ejercicio": YEAR})
        bruno("Intentar borrar un asiento del año cerrado", "Rechazado: ejercicio cerrado.", "eliminar_asiento",
              lambda: {"id": S["a"]}, error="cerrado")
        bruno("Reabrir el ejercicio", "Reabierto.", "reabrir_ejercicio", {"ejercicio": YEAR})
        bruno("Borrar el asiento libre", "Eliminado.", "eliminar_asiento", lambda: {"id": S["a"]})

    # ------------------------------------------------------------------ UAT-46
    with u.scenario("UAT-46", "Presentar un modelo en la AEAT con el asistente de IA", "Presentación AEAT",
                    "Comprobar el flujo en directo: el asistente pide la guía, descarga el fichero con un enlace "
                    "temporal, no puede enviar sin el «sí» del usuario, registra la autorización y el usuario sube el "
                    "justificante con un enlace temporal; el modelo queda presentado.",
                    "Ana García + su asistente", ["Modelo 303 del 3T sin presentar (UAT-19)."],
                    ["Modelo 303 · 3T 2026", "Confirmación del usuario: «Sí, envíalo»",
                     "Justificante PDF · CSV MCP303CSV0003"],
                    [("Inicio", "Usuario: «preséntame el 303»"), ("Usuario: «preséntame el 303»", "guia_presentacion_aeat"),
                     ("guia_presentacion_aeat", "Abrir la Sede en el navegador"),
                     ("Abrir la Sede en el navegador", "Usuario se identifica"),
                     ("Usuario se identifica", "Importar fichero y validar"),
                     ("Importar fichero y validar", "¿Usuario confirma?"),
                     ("¿Usuario confirma?", "No se envía", "No"), ("¿Usuario confirma?", "autorizar_envio_aeat", "Sí"),
                     ("autorizar_envio_aeat", "Firmar y enviar"), ("Firmar y enviar", "Subir justificante"),
                     ("Subir justificante", "Presentado en la app"), ("Presentado en la app", "Fin"),
                     ("No se envía", "Fin")]):
        g = ana("Pedir la guía de presentación con el fichero", "Pasos, reglas, enlaces y fichero.",
                "guia_presentacion_aeat", {"modelo": "303", "ejercicio": YEAR, "periodo": "3T",
                                           "incluir_fichero": True},
                verify=lambda r: (need(any(p.get("parar_y_preguntar") for p in r["pasos"]), "Sin paradas"),
                                  need(r["fichero"]["enlace_descarga"], "Sin enlace"),
                                  f"{len(r['pasos'])} pasos; paradas para preguntar al usuario; "
                                  f"{len(r['reglas'])} reglas (no guardar contraseñas, no enviar sin permiso)")[2])
        S["guide"] = g

        def dl():
            link = S["guide"]["fichero"]["enlace_descarga"]
            path = link.split("localhost:5099", 1)[-1] if "localhost" in link else link
            r = X.request.get(env.base + path)
            u.hit(env.base + path, "GET")
            u.evidence("Descarga del fichero con el enlace temporal (sin sesión)", {"GET": path},
                       {"status": r.status, "bytes": len(r.body()), "cabecera": r.body()[:40].decode("latin-1")})
            need(r.ok and r.body().startswith(b"<T303"), "No descarga el fichero")
            return f"Fichero descargado sin iniciar sesión ({len(r.body())} bytes)"
        u.step("El asistente descarga el fichero con el enlace temporal", "Descarga sin sesión; caduca en 30 min.",
               dl, u.evidence_page, actor="Asistente de IA de Ana")
        ana("Intentar autorizar el envío sin la confirmación del usuario", "Rechazado: hace falta el «sí».",
            "autorizar_envio_aeat", {"modelo": "303", "ejercicio": YEAR, "periodo": "3T",
                                     "usuario_ha_confirmado": False, "resumen_confirmado": "303 3T"}, error="")
        ana("Autorizar el envío tras el «sí» del usuario", "Referencia de autorización y auditoría.",
            "autorizar_envio_aeat", {"modelo": "303", "ejercicio": YEAR, "periodo": "3T",
                                     "usuario_ha_confirmado": True,
                                     "resumen_confirmado": "303 3T 2026 — el usuario dijo: «Sí, envíalo»"},
            verify=lambda r: f"Autorización {r['referencia_autorizacion']}")

        def upload():
            link = S["guide"]["enlace_subida_justificante"]
            path = link.split("localhost:5099", 1)[-1]
            env.go(X, path)
            see(X, "Justificante del modelo 303")
            fill(X, {"csv_code": "MCP303CSV0003", "receipt_number": "3030999999999", "presented_at": f"{YEAR}-10-20"})
            X.locator("[name='receipt']").set_input_files(env.file("justificante_303_3T.pdf",
                                                                   make_pdf("Justificante 303 3T")))
            X.locator("form button").first.click()
            X.wait_for_load_state("networkidle")
            return see(X, "Hecho")
        u.step("Subir el justificante con el enlace temporal (sin sesión)", "Página «Hecho»: queda guardado.", upload,
               X)
        ana("Comprobar que el 303 3T queda presentado", "Estado presentado con CSV.", "guia_presentacion_aeat",
            {"modelo": "303", "ejercicio": YEAR, "periodo": "3T"},
            verify=lambda r: (need(r["ya_presentado"], "No consta presentado"), "Presentado; la guía avisa")[1])
        u.step("Ver el modelo presentado en la web", "Estado «Presentado» y justificante.",
               lambda: (env.go(A, f"/modelos/303?ejercicio={YEAR}&periodo=3T"), see(A, "MCP303CSV0003"))[1], A)

        def audit():
            env.go(A, "/admin/auditoria")
            return see(A, "aeat_envio_autorizado")
        u.step("La autorización consta en la auditoría", "Evento aeat_envio_autorizado.", audit, A)

    # ------------------------------------------------------------------ personal, foral y fuentes (UAT-51 a UAT-56)
    from . import sc_labor

    sc_labor.run(u, env, P, S["rw"])
    from . import sc_territorial

    sc_territorial.run(u, env, P, S["rw"])
    from . import sc_holders

    sc_holders.run(u, env, P, S["rw"])

    # ------------------------------------------------------------------ cobertura total
    with u.scenario("UAT-47", "Cobertura total de herramientas MCP", "Asistente IA (MCP)",
                    "Comprobar que cada una de las herramientas que ofrece el servidor MCP se ha probado al menos una "
                    "vez en la UAT.", "Equipo de pruebas", ["UAT-38 a UAT-46 y UAT-51 a UAT-61 ejecutados."], ["Lista de tools/list"],
                    [("Inicio", "tools/list"), ("tools/list", "Comparar con las llamadas hechas"),
                     ("Comparar con las llamadas hechas", "¿Falta alguna?"), ("¿Falta alguna?", "Error", "Sí"),
                     ("¿Falta alguna?", "Fin", "No")], kind="Cobertura"):
        def cover():
            from app.mcp.tools import TOOLS

            done = set(u.tool_hits)
            missing = sorted(set(TOOLS) - done)
            u.evidence("Cobertura de herramientas MCP", None,
                       {"herramientas": len(TOOLS), "probadas": len(set(TOOLS) & done), "sin_probar": missing})
            need(not missing, f"Sin probar: {missing}")
            return f"{len(TOOLS)} de {len(TOOLS)} herramientas probadas"
        u.step("Comparar las herramientas con las probadas", "Ninguna sin probar.", cover, u.evidence_page)
