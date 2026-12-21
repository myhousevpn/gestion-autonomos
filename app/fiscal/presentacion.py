"""Presentar un modelo en la Sede de la AEAT paso a paso (persona o asistente de IA con navegador).

``guide`` reúne todo lo que hace falta para presentar un modelo: resultado y casillas que hay que comprobar, plazo,
forma de pago, el fichero oficial (enlace temporal de descarga), la página de la Sede, los pasos con los nombres de
los botones de la AEAT, los puntos en los que hay que parar y pedir permiso al usuario, y cómo devolver el
justificante a la app (enlace temporal de subida o herramienta ``marcar_modelo_presentado``).

Reglas que nunca se saltan (se devuelven en ``reglas``):
* El usuario se identifica él mismo (Cl@ve, certificado o DNIe). El asistente no escribe contraseñas ni PIN ni elige
  el certificado.
* Antes de «Firmar y enviar», el asistente enseña el resumen y espera un «sí» explícito del usuario. La app lo
  registra con ``autorizar_envio_aeat``.
* El asistente no paga ni elige la forma de pago sin preguntar.

Botones y pantallas según la ayuda técnica de la Sede (presentación de declaraciones; declaraciones informativas,
TGVI online): «Importar», «Validar declaración», «Firmar y enviar», casilla «Conforme», hoja de respuesta con el
Código Seguro de Verificación (CSV) y el número de justificante.
"""
from __future__ import annotations

from datetime import date

from flask import current_app
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from ..models import TaxFiling, TaxProfile
from .calculators import _saved_inputs, calculate
from .catalog import MODELS
from .calendar import deadlines_for_fiscal_year
from ..utils import period_label

AYUDA = "https://sede.agenciatributaria.gob.es/Sede/ayuda/consultas-informaticas/"
HELP = {
    "303": AYUDA + "presentacion-declaraciones-ayuda-tecnica/modelo-303.html",
    "390": AYUDA + "presentacion-declaraciones-ayuda-tecnica.html",
    "130": AYUDA + "presentacion-declaraciones-ayuda-tecnica/modelo-130.html",
    "131": AYUDA + "presentacion-declaraciones-ayuda-tecnica/modelo-131.html",
    "111": AYUDA + "presentacion-declaraciones-ayuda-tecnica/modelo-111.html",
    "115": AYUDA + "presentacion-declaraciones-ayuda-tecnica/modelo-115/presentacion-electronica-modelo-115.html",
    "123": AYUDA + "presentacion-declaraciones-ayuda-tecnica/modelo-123.html",
    "036": AYUDA + "presentacion-declaraciones-ayuda-tecnica/modelo-036.html",
    "190": AYUDA + "declaraciones-informativas-ayuda-tecnica/modelos-190-198/modelo-190-fichero.html",
    "347": AYUDA + "declaraciones-informativas-ayuda-tecnica/modelos-291-347/modelo-347-fichero.html",
    "349": AYUDA + "declaraciones-informativas-ayuda-tecnica/modelos-349-720/modelo-349-presentacion-mediante-fichero.html",
    "180": AYUDA + "declaraciones-informativas-ayuda-tecnica/formas-presentacion-declaraciones-informativas.html",
    "100": AYUDA + "renta-ayuda-tecnica/presentar-declaracion-mediante-fichero-generado-externo.html",
}

# Vía de presentación de cada modelo
IMPORT_FORM = {"303", "390", "130", "131", "111", "115"}   # formulario web + «Importar» del fichero BOE
TGVI = {"190", "180", "347", "349"}                         # «Presentación mediante fichero» (TGVI online)
MANUAL_FORM = {"036", "202", "123", "193", "232", "184"}    # formulario web rellenando casillas
KEY_BOXES = {
    "303": ["27", "45", "46", "69", "71"], "130": ["01", "02", "03", "04", "07", "19"],
    "131": ["01", "03", "05", "07"], "111": ["01", "02", "03", "28", "30"], "115": ["01", "02", "03", "05"],
    "390": [], "202": ["01", "03", "BASE", "IMP", "RES"], "123": ["DIV", "INT", "RET"],
    "200": ["RC", "BI", "CI", "CL", "RET", "PF", "RES"], "193": ["01", "02"], "184": ["AN", "IN", "RET", "N"],
}

RULES = [
    "Pide permiso al usuario antes de abrir la web de la Agencia Tributaria y explícale qué vas a hacer.",
    "El usuario se identifica él mismo (Cl@ve, certificado electrónico o DNIe). Nunca escribas contraseñas, PIN, "
    "claves de Cl@ve ni elijas el certificado por él: para, avísale y espera a que te diga que ya ha entrado.",
    "Comprueba que el NIF, el ejercicio y el periodo de la pantalla son los de la guía. Si algo no coincide, para.",
    "Si la validación de la AEAT da errores, o las casillas no coinciden con las de la guía, para y cuéntaselo al "
    "usuario. No cambies importes por tu cuenta.",
    "No elijas la forma de pago ni pagues: pregunta (domiciliación, NRC, reconocimiento de deuda…).",
    "Antes de pulsar «Firmar y enviar», enseña al usuario el resumen (modelo, periodo, resultado, forma de pago) y "
    "espera un «sí» explícito. Después llama a autorizar_envio_aeat; solo entonces marca «Conforme» y envía.",
    "Al terminar, guarda el justificante (CSV y número de justificante) en la app con marcar_modelo_presentado o con "
    "el enlace de subida.",
]


def _serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt="aeat-presentacion")


def _mcp_token():
    """Token del asistente de IA con el que se está pidiendo la guía (None si se pide desde la web)."""
    from flask import g, has_request_context

    return getattr(g, "mcp_token", None) if has_request_context() else None


def make_token(user_id: int, action: str, code: str, year: int, period: str) -> str:
    data = {"u": user_id, "a": action, "m": code, "y": year, "p": period}
    tok = _mcp_token()
    if tok is not None:
        data["t"] = tok.id  # el enlace deja de valer si se revoca el token que lo generó
    return _serializer().dumps(data)


def read_token(token: str, max_age: int) -> dict | None:
    try:
        data = _serializer().loads(token, max_age=max_age)
    except (BadSignature, SignatureExpired):
        return None
    return data if isinstance(data, dict) and {"u", "a", "m", "y", "p"} <= set(data) else None


DOWNLOAD_MAX_AGE = 30 * 60
UPLOAD_MAX_AGE = 3 * 60 * 60


def _eur(v) -> str:
    from ..utils import fmt_eur

    return fmt_eur(v)


def _mask(iban: str | None) -> str | None:
    if not iban:
        return None
    s = iban.replace(" ", "")
    return s[:4] + " **** **** " + s[-4:] if len(s) > 8 else s


def guide(user_id: int, code: str, year: int, period: str, url_builder, extra_inputs: dict | None = None,
          include_iban: bool = True) -> dict:
    model = MODELS[code]
    profile = TaxProfile.query.filter_by(user_id=user_id).first()
    inputs = {**_saved_inputs(user_id, code, year, period), **(extra_inputs or {})}
    res = calculate(code, user_id, year, period, inputs)
    filing = TaxFiling.query.filter_by(user_id=user_id, model=code, year=year, period=period).first()
    dl = next((d for d in deadlines_for_fiscal_year(year, [code]) if d.period == period), None)
    today = date.today()
    nif = profile.nif if profile else None
    boxes = {b.code: b for b in res.boxes}
    keys = KEY_BOXES.get(code) or [b.code for b in res.boxes][:8]
    check = [{"casilla": k, "concepto": boxes[k].label, "valor": float(boxes[k].value)
              if not isinstance(boxes[k].value, str) else boxes[k].value} for k in keys if k in boxes]
    via = ("importar_fichero" if code in IMPORT_FORM else "fichero_tgvi" if code in TGVI else
           "renta_web" if code == "100" else "sociedades_web" if code == "200" else "formulario")
    file_link = None
    if via in {"importar_fichero", "fichero_tgvi"}:
        file_link = url_builder("presentacion.download", token=make_token(user_id, "boe", code, year, period))
    if code == "100":
        file_link = url_builder("presentacion.download", token=make_token(user_id, "libros", code, year, period))
    # El enlace de subida marca el modelo como presentado: un token de solo lectura no lo recibe.
    tok = _mcp_token()
    upload_link = (url_builder("presentacion.upload", token=make_token(user_id, "justificante", code, year, period))
                   if tok is None or tok.can_write else None)

    pay = None
    if res.result_type == "ingresar" and model.autoliquidacion:
        dom_end = dl.domiciliation_end if dl else None
        pay = {"a_ingresar": float(res.result),
               "domiciliacion_posible_hasta": dom_end.isoformat() if dom_end else None,
               "domiciliacion_aun_posible": bool(dom_end and today <= dom_end),
               "iban_del_perfil": (profile.iban if include_iban else _mask(profile.iban)) if profile else None,
               "opciones_aeat": ["Domiciliación bancaria (indicar IBAN)", "Pago con NRC obtenido en el banco o en la "
                                 "pasarela de la AEAT", "Reconocimiento de deuda y pago por transferencia",
                                 "Reconocimiento de deuda con solicitud de aplazamiento o fraccionamiento"]
               if model.org == "AEAT" else ["Las formas de pago que ofrezca la sede de " + model.org_name +
                                            " (domiciliación, entidad colaboradora…): pregunta al usuario."],
               "pregunta_al_usuario": "¿Cómo quieres pagar? Con domiciliación se carga el último día del plazo."}
    elif res.result_type == "devolver":
        pay = {"a_devolver": float(abs(res.result)), "iban_del_perfil": (profile.iban if include_iban
                                                                          else _mask(profile.iban)) if profile else None,
               "pregunta_al_usuario": "¿En qué cuenta quieres la devolución?"}

    steps = []
    n = 0

    def step(text, stop=False, who="asistente"):
        nonlocal n
        n += 1
        steps.append({"paso": n, "quien": who, "accion": text, "parar_y_preguntar": stop})

    page = model.url
    if code == "IPSI" and profile is not None:
        from .indirectos import CITIES

        page = CITIES.get(profile.comunidad_autonoma, {}).get("web", page)
    if model.steps:
        # Modelos fuera de la AEAT (IGIC, IPSI) o de formulario web sin fichero (369, 720, 721)
        via = "formulario"
        file_link = None
        step(f"Pide permiso al usuario para abrir la web de {model.org_name} y presentar el modelo {code} "
             f"({period_label(period)} {year}). Enséñale el resultado: {_eur(res.result)} ({res.result_type}).",
             stop=True)
        step(f"Abre la página oficial del modelo: {page}")
        rest = model.steps[1:] if model.steps[0].startswith("Abre") else model.steps
        for text in rest:
            stop = any(w in text for w in ("Identifícate", "identifícate", "Preséntal", "envía", "Valida", "paga"))
            step(text if "Identifícate" not in text else
                 "El usuario se identifica (Cl@ve, certificado electrónico o DNIe). No escribas tú ninguna clave: "
                 "espera a que te diga que ya ha entrado.", stop=stop, who="usuario" if "Identifícate" in text
                 else "asistente")
        step("Antes de enviar, enséñale al usuario el resumen final y pregúntale «¿Lo presento?». Solo con un sí "
             "explícito, llama a autorizar_envio_aeat (sirve como registro de su autorización).", stop=True,
             who="usuario")
        step("Guarda el justificante en la app: llama a marcar_modelo_presentado con el número de justificante, la "
             "fecha y el importe (y el PDF en Base64 si lo tienes).")
        return _guide_dict(model, code, year, period, nif, filing, res, check, dl, today, pay, via, page, None,
                           upload_link, steps)
    step(f"Pide permiso al usuario para abrir la Sede de la AEAT y presentar el modelo {code} "
         f"({period_label(period)} {year}). Enséñale el resultado: "
         f"{_eur(res.result)} ({res.result_type}).", stop=True)
    if file_link:
        step("Descarga el fichero oficial desde el enlace de descarga (válido 30 minutos) y guárdalo en el ordenador "
             "del usuario con el nombre que indica «fichero.nombre».")
    if via == "renta_web":
        step(f"Abre Renta WEB: {MODELS['100'].url}")
    elif via == "sociedades_web":
        step(f"Abre la página del modelo 200 en la Sede: {model.url} y entra en «Sociedades WEB».")
    else:
        step(f"Abre la página del modelo en la Sede: {model.url}. Pulsa el enlace de presentación del ejercicio "
             f"{year}" + (" dentro de «Presentación mediante fichero»" if via == "fichero_tgvi" else "") + ".")
    step("El usuario se identifica con Cl@ve, certificado electrónico o DNIe. No escribas tú ninguna clave: espera a "
         "que te diga que ya ha entrado.", stop=True, who="usuario")
    if via == "importar_fichero":
        step(f"En los datos iniciales comprueba NIF {nif or '(el del perfil)'}, ejercicio {year} y periodo {period}; "
             "confirma. En el 303, en la ventana del censo de IVA, elige «Continuar con la presentación del modelo "
             "303».")
        step("Pulsa «Importar» y selecciona el fichero descargado. Si la AEAT avisa de que se perderán datos ya "
             "escritos, acepta solo si el usuario está de acuerdo.")
        if code == "130":
            step("Si el formulario ofrece importar libros registro (Pre130), pulsa «Cerrar»: ya importas el fichero "
                 "completo del modelo.")
        step("Pulsa «Validar declaración». Si hay errores, para y explícaselos al usuario. Los avisos no impiden "
             "presentar, pero cuéntaselos.", stop=False)
    elif via == "fichero_tgvi":
        step(f"Indica el NIF del declarante ({nif or 'el del perfil'}), ejercicio {year} y periodo {period}. Pulsa "
             "«Leer fichero» → «Seleccione el fichero a validar» y elige el fichero descargado.")
        step("Espera el resumen de la validación. Si hay registros erróneos, para y cuéntaselo al usuario (se pueden "
             "presentar los correctos y corregir el resto con una complementaria, pero lo decide él).", stop=True)
        step("Nota: el formulario web y el fichero son vías excluyentes para un mismo modelo y ejercicio; si ya se "
             "presentó antes por formulario, usa el formulario web con «Importar».")
    elif via == "renta_web":
        step("En Renta WEB, en el apartado de actividades económicas en estimación directa, usa «Importar Libros "
             "Registro» con el fichero de libros descargado. Revisa el borrador completo con el usuario: la Renta "
             "incluye datos que la app no conoce (familia, vivienda, otros ingresos).", stop=True)
    elif via == "sociedades_web":
        step("Sociedades WEB pide el balance y la cuenta de pérdidas y ganancias: cópialos de «casillas_a_comprobar» "
             "y de la app (Contabilidad → Balance y Pérdidas y ganancias, que muestran el número de casilla).",
             stop=True)
    else:
        step("Rellena las casillas del formulario con los valores de «casillas_a_comprobar» (son los de la app). Si "
             "una casilla no existe o pide algo que no está en la guía, para y pregunta al usuario.", stop=True)
    step("Comprueba que las casillas de la pantalla coinciden con «casillas_a_comprobar». Si no, para.", stop=True)
    if pay and "a_ingresar" in pay:
        step(f"Forma de pago: pregunta al usuario. A ingresar {_eur(pay['a_ingresar'])}. "
             + ("La domiciliación aún es posible (hasta el " + pay["domiciliacion_posible_hasta"] + "). "
                if pay["domiciliacion_aun_posible"] else "Ya no se puede domiciliar: hará falta NRC o "
                                                         "reconocimiento de deuda. ")
             + "No pagues ni elijas por él.", stop=True)
    elif pay:
        step(f"Devolución de {_eur(pay['a_devolver'])}: confirma con el usuario el IBAN.", stop=True)
    step("Enséñale al usuario el resumen final (modelo, periodo, NIF, resultado, forma de pago) y pregúntale: "
         "«¿Lo envío a Hacienda?». Solo con un sí explícito, llama a autorizar_envio_aeat.", stop=True, who="usuario")
    step("Pulsa «Firmar y enviar», marca la casilla «Conforme» y pulsa «Firmar y enviar» otra vez. Si la AEAT pide "
         "firmar con el certificado o confirmar en Cl@ve, lo hace el usuario.")
    step("En la hoja de respuesta («Su presentación ha sido realizada con éxito») apunta el Código Seguro de "
         "Verificación (CSV) y el número de justificante, y descarga el PDF.")
    step("Guarda el justificante en la app: llama a marcar_modelo_presentado con csv, numero_justificante, fecha e "
         "importe (y el PDF en Base64 si lo tienes), o abre el enlace de subida y adjunta el PDF.")

    return _guide_dict(model, code, year, period, nif, filing, res, check, dl, today, pay, via, model.url, file_link,
                       upload_link, steps)


def _guide_dict(model, code, year, period, nif, filing, res, check, dl, today, pay, via, page, file_link, upload_link,
                steps) -> dict:
    return {
        "modelo": code, "nombre": model.name, "ejercicio": year, "periodo": period, "nif_declarante": nif,
        "organismo": model.org_name,
        "estado_en_la_app": filing.status if filing else "pendiente",
        "ya_presentado": bool(filing and filing.status == "presentado"),
        "resultado": {"importe": float(res.result), "tipo": res.result_type, "resumen": res.summary},
        "casillas_a_comprobar": check,
        "avisos_de_la_app": res.warnings,
        "plazo": {"desde": dl.start.isoformat(), "hasta": dl.end.isoformat(),
                  "domiciliacion_hasta": dl.domiciliation_end.isoformat() if dl.domiciliation_end else None,
                  "fuera_de_plazo": today > dl.end} if dl else None,
        "pago_o_devolucion": pay,
        "via": via,
        "pagina_oficial": page, "ayuda_tecnica_aeat": HELP.get(code, AYUDA + "presentacion-declaraciones-"
                                                                       "ayuda-tecnica.html") if model.org == "AEAT"
        else None,
        "fichero": ({"enlace_descarga": file_link, "caduca_en_minutos": DOWNLOAD_MAX_AGE // 60,
                     "nombre": f"{nif or 'NIF'}_{code}_{year}_{period}." + ("xlsx" if code == "100" else "txt"),
                     "formato": "Libros registro (formato común AEAT)" if code == "100" else
                     "Fichero BOE (diseño de registro oficial)"} if file_link else None),
        "enlace_subida_justificante": upload_link,
        "pasos": steps,
        "reglas": RULES,
    }


def authorize(user_id: int, code: str, year: int, period: str, summary: str) -> dict:
    """Deja constancia de que el usuario ha dado el OK para enviar (registro de auditoría)."""
    import secrets

    from ..extensions import db
    from ..security import audit

    ref = secrets.token_hex(4).upper()
    audit("aeat_envio_autorizado", f"{code} {year} {period} · ref {ref} · {summary[:500]}", user_id=user_id)
    db.session.commit()
    return {"ok": True, "referencia_autorizacion": ref,
            "siguiente": "Ya puedes pulsar «Firmar y enviar», marcar «Conforme» y enviar. Luego guarda el justificante "
                         "con marcar_modelo_presentado."}


def mark_presented(user_id: int, code: str, year: int, period: str, *, csv: str | None = None,
                   receipt: str | None = None, when: date | None = None, amount=None, result_type: str | None = None,
                   notes: str | None = None, file: tuple[bytes, str] | None = None):
    """Marca un modelo como presentado con su justificante (misma lógica para la web, el MCP y el enlace)."""
    import json
    from datetime import datetime

    from ..documents.storage import save_bytes
    from ..extensions import db

    res = calculate(code, user_id, year, period, _saved_inputs(user_id, code, year, period))
    f = TaxFiling.query.filter_by(user_id=user_id, model=code, year=year, period=period).first()
    if not f:
        f = TaxFiling(user_id=user_id, model=code, year=year, period=period)
        db.session.add(f)
    f.status = "presentado"
    f.presented_at = datetime.combine(when or date.today(), datetime.min.time())
    f.csv_code = (csv or "").strip()[:64] or f.csv_code
    f.receipt_number = (receipt or "").strip()[:64] or f.receipt_number
    f.result_amount = amount if amount is not None else res.result
    rtype = result_type or res.result_type
    f.result_type = rtype if rtype in {"ingresar", "devolver", "compensar", "cero", "negativa", "informativa"} \
        else res.result_type
    if notes:
        f.notes = notes.strip()
    f.data_json = json.dumps(res.to_dict(), ensure_ascii=False)
    db.session.flush()
    doc = save_bytes(user_id, file[0], file[1], filing_id=f.id, kind="justificante") if file else None
    return f, doc


def human_steps(g: dict) -> list[str]:
    """Los mismos pasos, contados para una persona que lo hace ella misma."""
    via, code = g["via"], g["modelo"]
    if MODELS[code].steps:
        return list(MODELS[code].steps)
    out = []
    if g["fichero"]:
        out.append("Descarga el fichero oficial con el botón «Descargar fichero».")
    out.append("Abre la página oficial del modelo (botón «Ir a la Sede de la AEAT») y entra en la presentación del "
               f"ejercicio {g['ejercicio']}.")
    out.append("Identifícate con Cl@ve, tu certificado electrónico o el DNI electrónico.")
    if via == "importar_fichero":
        out.append("Comprueba tu NIF, el ejercicio y el periodo y confirma"
                   + (" (en el 303, elige «Continuar con la presentación del modelo 303»)" if code == "303" else "")
                   + ". Pulsa «Importar» y elige el fichero descargado.")
        out.append("Pulsa «Validar declaración». Si sale algún error, no envíes y revisa los datos en la app.")
    elif via == "fichero_tgvi":
        out.append("En «Presentación mediante fichero», escribe tu NIF, el ejercicio y el periodo, pulsa «Leer "
                   "fichero» y elige el fichero descargado. Espera a que lo valide.")
    elif via == "renta_web":
        out.append("En Renta WEB, en tu actividad, usa «Importar Libros Registro» con el fichero descargado y revisa "
                   "todo el borrador.")
    elif via == "sociedades_web":
        out.append("En Sociedades WEB copia el balance y la cuenta de pérdidas y ganancias (Contabilidad te da las "
                   "casillas) y comprueba la liquidación.")
    else:
        out.append("Rellena las casillas del formulario con las cifras de esta página.")
    out.append("Comprueba que las casillas de la AEAT coinciden con las del borrador de esta página.")
    if g["pago_o_devolucion"]:
        out.append("Elige cómo pagar (domiciliación, NRC o reconocimiento de deuda) o la cuenta para la devolución.")
    out.append("Pulsa «Firmar y enviar», marca «Conforme» y vuelve a pulsar «Firmar y enviar».")
    out.append("Guarda el justificante: copia el CSV y el número de justificante y márcalo como presentado aquí.")
    return out
