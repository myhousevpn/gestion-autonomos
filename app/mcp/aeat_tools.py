"""Presentar modelos en la Sede de la AEAT con el navegador del asistente, siempre con permiso del usuario.

La app no se conecta a la AEAT (no guarda certificados ni claves del usuario). Lo que hace es dar al asistente de
IA, por MCP, todo lo que necesita para hacerlo en directo en el navegador del usuario: el fichero oficial, la
página exacta, los pasos con los nombres de los botones, las casillas que hay que comprobar, la forma de pago y los
puntos en los que debe parar y pedir permiso. El OK del usuario queda registrado (``autorizar_envio_aeat``) y el
justificante vuelve a la app (``marcar_modelo_presentado`` o enlace de subida).
"""
from __future__ import annotations

from ..fiscal import presentacion as pres
from ..fiscal.catalog import MODELS
from ..fiscal.routes import export_model, periods_for
from ..models import TaxFiling, User
from .billing_tools import _b64, _r, _s, _w
from .tools import ToolError, _abs_url


def _check(args) -> tuple[str, int, str]:
    code = str(args.get("modelo", ""))
    if code not in MODELS:
        raise ToolError("Modelo no soportado.")
    try:
        year = int(args.get("ejercicio"))
    except (TypeError, ValueError):
        raise ToolError("Indica el ejercicio (año).")
    period = str(args.get("periodo", ""))
    if period not in dict(periods_for(code)):
        raise ToolError(f"Periodo no válido para el modelo {code}: {', '.join(dict(periods_for(code)))}.")
    return code, year, period


def guia_presentacion_aeat(user: User, args: dict) -> dict:
    code, year, period = _check(args)
    extra = {k: _s(v) for k, v in (args.get("datos_adicionales") or {}).items()}
    g = pres.guide(user.id, code, year, period, _abs_url, extra)
    if args.get("incluir_fichero") and g["fichero"]:
        if code == "100":
            from ..fiscal.libros import build_workbook

            out = build_workbook(user.id, year)
            g["fichero"]["base64"] = _b64(out.content, out.filename,
                                          "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        else:
            from ..fiscal.calculators import _saved_inputs

            out = export_model(user.id, code, year, period, "boe", {**_saved_inputs(user.id, code, year, period),
                                                                   **extra})
            g["fichero"]["base64"] = _b64(out.content, out.filename, out.mimetype)
    g["url_en_la_app"] = _abs_url("fiscal.model_detail", code=code, ejercicio=year, periodo=period)
    if g["ya_presentado"]:
        g["atencion"] = ("Este modelo ya consta como presentado en la app. Volver a presentarlo sería una "
                         "declaración complementaria o sustitutiva: pregunta al usuario antes de seguir.")
    return g


def autorizar_envio_aeat(user: User, args: dict) -> dict:
    code, year, period = _check(args)
    if not args.get("usuario_ha_confirmado"):
        raise ToolError("Primero enseña el resumen al usuario y pregúntale si lo envías. Llama a esta herramienta "
                        "solo con usuario_ha_confirmado=true después de su «sí».")
    summary = (args.get("resumen_confirmado") or "").strip()
    if len(summary) < 10:
        raise ToolError("Incluye en resumen_confirmado lo que el usuario ha aprobado (resultado, forma de pago…).")
    f = TaxFiling.query.filter_by(user_id=user.id, model=code, year=year, period=period).first()
    out = pres.authorize(user.id, code, year, period, summary)
    if f and f.status == "presentado":
        out["atencion"] = "Ya constaba como presentado: esto será una complementaria o sustitutiva."
    return out


_MP = {"modelo": {"type": "string", "enum": list(MODELS)},
       "ejercicio": {"type": "integer"},
       "periodo": {"type": "string", "description": "1T-4T, 0A (anual), 1P-3P (202), AL/MO/BA (036)"}}

_r("guia_presentacion_aeat", "Guía para presentar un modelo en la AEAT (en directo, con navegador)",
   "Todo lo necesario para que el asistente presente el modelo en la Sede electrónica de la AEAT con el navegador "
   "del usuario: resultado y casillas que hay que comprobar en pantalla, plazo, forma de pago (IBAN del perfil), "
   "enlace temporal para descargar el fichero oficial que se importa (o el fichero en Base64 con "
   "incluir_fichero=true), página oficial y ayuda técnica, pasos con los nombres de los botones de la AEAT "
   "(«Importar», «Validar declaración», «Firmar y enviar», «Conforme»), los puntos en los que hay que parar y "
   "preguntar, y el enlace para devolver el justificante. Sigue las «reglas» siempre: el usuario se identifica él "
   "mismo y da el OK antes de enviar.",
   {**_MP, "incluir_fichero": {"type": "boolean"},
    "datos_adicionales": {"type": "object", "description": "Mismos datos adicionales que calcular_modelo"}},
   guia_presentacion_aeat, ["modelo", "ejercicio", "periodo"])
_w("autorizar_envio_aeat", "Registrar el OK del usuario para enviar a la AEAT",
   "Llámala justo antes de pulsar «Firmar y enviar», cuando el usuario haya visto el resumen y haya dicho que sí. "
   "Deja constancia en el registro de auditoría de la app (qué aprobó y cuándo). Sin el «sí» del usuario no se "
   "envía nada.",
   {**_MP, "usuario_ha_confirmado": {"type": "boolean"},
    "resumen_confirmado": {"type": "string", "description": "Lo que el usuario ha aprobado: modelo, periodo, "
                                                            "resultado, forma de pago"}},
   autorizar_envio_aeat, ["modelo", "ejercicio", "periodo", "usuario_ha_confirmado", "resumen_confirmado"],
   destructive=True)
