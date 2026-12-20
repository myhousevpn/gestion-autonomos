"""Remisión de registros Verifactu a la AEAT (servicio web RegFactuSistemaFacturacion).

La remisión requiere un **certificado electrónico** (del autónomo o de un colaborador social) en formato PEM: en la
nube, con las variables ``VERIFACTU_CERT_PEM`` y ``VERIFACTU_KEY_PEM``; en la instalación local, el que sube el
usuario desde la web (ver ``certificado.py``).

Cómo se envía (art. 16 de la Orden HAC/1177/2024 y documento «Descripción del servicio web» de la AEAT):

* **Enseguida**: al emitir o anular una factura, en segundo plano (``registrar_envio_automatico``); en la instalación
  local, además, cada minuto mientras la web esté en marcha (``iniciar_envio_periodico``) y, en la nube, con una
  tarea programada que ejecute ``flask verifactu-send``. También a mano desde la pantalla Verifactu.
* **Control de flujo**: tras cada envío hay que esperar los segundos que indica la AEAT en ``TiempoEsperaEnvio``
  (60 al principio) o a tener 1.000 registros pendientes, lo que ocurra antes.
* **Respuesta por registro**: cada ``RespuestaLinea`` dice si el registro es correcto, aceptado con errores o
  incorrecto (con el código y la descripción del error). Un registro duplicado (error 3000) que la AEAT ya tenía
  cuenta como recibido.
* **Fallos**: un ``Fault`` de tipo *Server* o un fallo de conexión se reintenta (y la remisión posterior se marca con
  ``Incidencia=S``); uno de tipo *Client* indica un problema del mensaje o del certificado que hay que corregir.

Sin certificado los registros se generan, encadenan y conservan igualmente (quedan «pendientes»), pero NO llegan a
la AEAT: por eso el entorno de producción —el único en el que la factura lleva la leyenda «VERI*FACTU»— exige tener
el certificado configurado (ver ``service.production_blockers``).
"""
from __future__ import annotations

import logging
import threading
import time
from datetime import timedelta

from sqlalchemy import or_

from ..extensions import db
from ..models import TaxProfile, UserSettings, VerifactuRecord, utcnow
from .service import build_envelope

log = logging.getLogger(__name__)

ENDPOINTS = {
    "pruebas": "https://prewww1.aeat.es/wlpl/TIKE-CONT/ws/SistemaFacturacion/VerifactuSOAP",
    "produccion": "https://www1.agenciatributaria.gob.es/wlpl/TIKE-CONT/ws/SistemaFacturacion/VerifactuSOAP",
}
BATCH = 1000                 # máximo de registros por envío (diseño de registro)
ESPERA_INICIAL = 60          # TiempoEsperaEnvio inicial (segundos)
REINTENTO_MAX = 15 * 60      # tras fallos técnicos seguidos, no esperar más de 15 minutos entre intentos
REINTENTO_CLIENTE = 60 * 60  # un error del mensaje o del certificado no se arregla solo: reintento automático cada hora
LEASE = 120                  # segundos que un envío en curso reserva el turno (evita dos envíos a la vez)
DUPLICADO = 3000             # «Registro de facturación duplicado»
ESTADOS = {"Correcto": "aceptado", "AceptadoConErrores": "aceptado_errores", "Incorrecto": "rechazado"}

_lock = threading.Lock()
_eventos_registrados = False


def certificate_configured() -> bool:
    from .certificado import rutas

    return rutas() is not None


# ---------------------------------------------------------------------------------------------------------------
# Lectura de la respuesta
# ---------------------------------------------------------------------------------------------------------------
def _local(el) -> str:
    tag = el.tag if isinstance(el.tag, str) else ""
    return tag.rsplit("}", 1)[-1]


def _hijo(el, name):
    for ch in el:
        if _local(ch) == name:
            return ch
    return None


def _texto(el, *path) -> str:
    for name in path:
        el = _hijo(el, name) if el is not None else None
    return (el.text or "").strip() if el is not None else ""


def leer_respuesta(content: bytes | str) -> dict:
    """Interpreta la respuesta SOAP de la AEAT.

    Devuelve ``{"fault": (código, texto) | None, "estado": EstadoEnvio, "espera": segundos, "csv": CSV, "lineas":
    [{"nif", "num_serie", "fecha", "operacion", "estado", "codigo", "descripcion", "duplicado"}]}``. Si el contenido
    no es la respuesta esperada, ``estado`` va vacío.
    """
    from lxml import etree

    out = {"fault": None, "estado": "", "espera": None, "csv": "", "lineas": []}
    if isinstance(content, str):
        content = content.encode("utf-8")
    try:
        root = etree.fromstring(content, parser=etree.XMLParser(resolve_entities=False, no_network=True,
                                                                load_dtd=False, huge_tree=False))
    except (etree.XMLSyntaxError, ValueError):
        return out
    for el in root.iter():
        if _local(el) == "Fault":
            out["fault"] = (_texto(el, "faultcode"), _texto(el, "faultstring"))
            return out
    resp = next((el for el in root.iter() if _local(el) == "RespuestaRegFactuSistemaFacturacion"), None)
    if resp is None:
        return out
    out["estado"] = _texto(resp, "EstadoEnvio")
    out["csv"] = _texto(resp, "CSV")
    espera = _texto(resp, "TiempoEsperaEnvio")
    out["espera"] = int(espera) if espera.isdigit() else None
    for linea in resp:
        if _local(linea) != "RespuestaLinea":
            continue
        idf = _hijo(linea, "IDFactura")
        dup = _hijo(linea, "RegistroDuplicado")
        codigo = _texto(linea, "CodigoErrorRegistro")
        out["lineas"].append({
            "nif": _texto(idf, "IDEmisorFactura"), "num_serie": _texto(idf, "NumSerieFactura"),
            "fecha": _texto(idf, "FechaExpedicionFactura"),
            "operacion": _texto(linea, "Operacion", "TipoOperacion"),
            "estado": _texto(linea, "EstadoRegistro"),
            "codigo": int(codigo) if codigo.lstrip("-").isdigit() else None,
            "descripcion": _texto(linea, "DescripcionErrorRegistro"),
            "duplicado": _texto(dup, "EstadoRegistroDuplicado") if dup is not None else "",
        })
    return out


def _aplicar_linea(rec: VerifactuRecord, linea: dict) -> None:
    estado = ESTADOS.get(linea["estado"], "enviado")
    rec.error_code, rec.error_description = linea["codigo"], (linea["descripcion"][:1500] or None)
    if estado == "rechazado" and linea["codigo"] == DUPLICADO and linea["duplicado"]:
        en_aeat = linea["duplicado"]
        if (rec.send_attempts or 0) <= 1 and not rec.incidencia:
            # Primer envío y ya existe: la AEAT tiene otro registro con este NIF, número y fecha que esta aplicación
            # no le envió (otro programa, o un número repetido). No se da por bueno.
            rec.error_description = (
                "La AEAT ya tiene un registro de una factura con este NIF, número y fecha que esta aplicación no le "
                f"había enviado (estado allí: {en_aeat}). Consulta esa factura en la sede de la AEAT: puede venir de "
                "otro programa de facturación o de un número repetido.")[:1500]
        elif en_aeat == "Anulada" and rec.record_type == "alta" and rec.invoice and rec.invoice.status != "anulada":
            # La AEAT la tiene anulada y aquí sigue vigente: hay que reactivarla con una subsanación (anexo 6.1,
            # OK(5) de las validaciones).
            estado = "aceptado_errores"
            rec.error_description = ("La AEAT tiene esta factura como anulada y aquí sigue vigente. Genera un registro "
                                     "de subsanación para volver a darla de alta.")
        else:
            # Reenvío de un registro que ya había llegado (p. ej. se perdió la respuesta): cuenta como recibido.
            estado = "aceptado_errores" if en_aeat == "AceptadaConErrores" else "aceptado"
            rec.error_description = (f"La AEAT ya tenía este registro (duplicado; estado allí: {en_aeat}). "
                                     + (rec.error_description or ""))[:1500]
    rec.submission_status = estado


def _clave(nif: str, num_serie: str, fecha: str, operacion: str) -> tuple:
    """Clave de la factura en la respuesta (la AEAT devuelve los valores recortados)."""
    return ((nif or "").strip().upper(), " ".join((num_serie or "").split()), (fecha or "").strip(),
            (operacion or "").strip().lower())


# ---------------------------------------------------------------------------------------------------------------
# Envío
# ---------------------------------------------------------------------------------------------------------------
def _segundos(hasta, ahora) -> int:
    return max(1, int((hasta - ahora).total_seconds() + 0.999))


def _reservar_turno(user_id: int, ahora, lleno: bool) -> bool:
    """Reserva el turno de envío de forma atómica (también entre procesos: la web y la tarea programada). Solo se
    envía si nadie más está enviando y ha pasado el TiempoEsperaEnvio, o si ya hay 1.000 registros pendientes."""
    q = db.session.query(UserSettings).filter(
        UserSettings.user_id == user_id,
        or_(UserSettings.verifactu_send_lock_until.is_(None), UserSettings.verifactu_send_lock_until <= ahora))
    if not lleno:
        q = q.filter(or_(UserSettings.verifactu_next_send_at.is_(None), UserSettings.verifactu_next_send_at <= ahora))
    ok = q.update({UserSettings.verifactu_send_lock_until: ahora + timedelta(seconds=LEASE)},
                  synchronize_session=False) == 1
    db.session.commit()
    return ok


def _fallo(settings: UserSettings, batch: list[VerifactuRecord], ahora, mensaje: str, tecnico: bool) -> dict:
    intentos = max((r.send_attempts or 1 for r in batch), default=1)
    if tecnico:
        espera = min(ESPERA_INICIAL * 2 ** max(0, intentos - 1), REINTENTO_MAX)
        for r in batch:
            r.incidencia = True  # cuando llegue, la remisión irá marcada con Incidencia=S
    else:
        espera = REINTENTO_CLIENTE
        for r in batch:
            r.error_description = mensaje[:1500]
    settings.verifactu_next_send_at = ahora + timedelta(seconds=ESPERA_INICIAL)
    settings.verifactu_retry_at = ahora + timedelta(seconds=espera)
    settings.verifactu_last_error = mensaje[:2000]
    settings.verifactu_send_lock_until = None
    db.session.commit()
    return {"sent": 0, "error": mensaje, "reintento_en": espera}


def send_pending(user_id: int, manual: bool = False) -> dict:
    """Envía a la AEAT los registros pendientes del usuario, en el orden de la cadena (un envío como máximo).

    ``manual`` (botón «Enviar pendientes»): no espera al reintento automático tras un fallo, pero sí respeta el
    TiempoEsperaEnvio que marca la AEAT entre envíos.
    """
    from .certificado import leer_instalado, rutas

    cert_paths = rutas()
    if not cert_paths:
        return {"sent": 0, "error": "No hay certificado electrónico configurado para remitir a la AEAT."}
    info = leer_instalado() or {}
    if info.get("error") or info.get("caducado"):
        return {"sent": 0, "error": info.get("error") or f"El certificado caducó el {info['valido_hasta']}: "
                                                         "sube uno renovado."}
    settings = UserSettings.query.filter_by(user_id=user_id).first()
    if not settings or not settings.verifactu_enabled:
        return {"sent": 0, "error": None}
    # Solo se envían los registros del entorno en uso: los que quedaran pendientes de las pruebas no deben retrasar
    # (ni bloquear, si la preproducción de la AEAT falla) los de producción.
    env = settings.verifactu_environment
    first = (VerifactuRecord.query.filter_by(user_id=user_id, submission_status="pendiente", environment=env)
             .order_by(VerifactuRecord.chain_seq).first())
    if not first:
        return {"sent": 0, "error": None}
    ahora = utcnow()
    # La cabecera identifica a un único obligado tributario: un envío solo lleva registros del mismo NIF.
    nif = first.nif_emisor
    batch = (VerifactuRecord.query.filter_by(user_id=user_id, submission_status="pendiente", environment=env,
                                             nif_emisor=nif)
             .order_by(VerifactuRecord.chain_seq).limit(BATCH).all())
    lleno = len(batch) >= BATCH
    if not manual and settings.verifactu_retry_at and ahora < settings.verifactu_retry_at:
        return {"sent": 0, "error": None, "esperando": _segundos(settings.verifactu_retry_at, ahora)}
    if not _reservar_turno(user_id, ahora, lleno):
        db.session.refresh(settings)
        hasta = max(t for t in (settings.verifactu_next_send_at, settings.verifactu_send_lock_until, ahora) if t)
        espera = _segundos(hasta, ahora) if hasta > ahora else ESPERA_INICIAL
        return {"sent": 0, "error": None, "esperando": espera,
                "mensaje": f"La AEAT pide esperar entre un envío y el siguiente: se enviarán dentro de {espera} s."}
    import requests  # local import: only needed when sending

    profile = TaxProfile.query.filter_by(user_id=user_id).first()
    envelope = build_envelope(batch, profile, incidencia=any(r.incidencia for r in batch))
    for r in batch:
        r.send_attempts = (r.send_attempts or 0) + 1
    try:
        resp = requests.post(
            ENDPOINTS[env], data=envelope.encode("utf-8"), timeout=60,
            headers={"Content-Type": "text/xml; charset=UTF-8", "SOAPAction": ""},
            cert=cert_paths,
        )
    except requests.RequestException as exc:
        return _fallo(settings, batch, ahora, f"No se pudo conectar con la AEAT ({exc.__class__.__name__}). Se "
                                              "reintentará automáticamente.", tecnico=True)
    except OSError as exc:  # p. ej. el fichero del certificado o de la clave ya no está donde se configuró
        for r in batch:
            r.send_attempts -= 1  # no ha salido nada hacia la AEAT
        return _fallo(settings, batch, ahora, f"No se pudo leer el certificado electrónico ({exc}). Revísalo y "
                                              "vuelve a intentarlo.", tecnico=False)

    data = leer_respuesta(resp.content)
    if data["fault"]:
        code, text = data["fault"]
        if "server" in code.lower():
            return _fallo(settings, batch, ahora, f"La AEAT no pudo procesar el envío ({text or code}). Se "
                                                  "reintentará automáticamente.", tecnico=True)
        return _fallo(settings, batch, ahora, f"La AEAT rechazó el envío: {text or code}", tecnico=False)
    if not data["estado"]:
        return _fallo(settings, batch, ahora, f"Respuesta inesperada de la AEAT (HTTP {resp.status_code}). Se "
                                              "reintentará automáticamente.", tecnico=True)

    if data["estado"] != "Correcto" and not data["lineas"]:
        # Envío rechazado entero sin detalle por registro (p. ej. un error en la cabecera): nada consta en la AEAT.
        return _fallo(settings, batch, ahora, "La AEAT rechazó el envío completo sin indicar el motivo de cada "
                                              "registro. Se reintentará; si se repite, revisa el NIF y el nombre "
                                              "fiscal del perfil.", tecnico=False)

    settings.verifactu_next_send_at = ahora + timedelta(seconds=data["espera"] or ESPERA_INICIAL)
    settings.verifactu_retry_at = None
    settings.verifactu_last_error = None
    settings.verifactu_send_lock_until = None
    por_factura: dict[tuple, list] = {}
    for line in data["lineas"]:
        por_factura.setdefault(_clave(line["nif"], line["num_serie"], line["fecha"], line["operacion"]),
                               []).append(line)
    resumen = {"aceptado": 0, "aceptado_errores": 0, "rechazado": 0, "pendiente": 0}
    for rec in batch:
        key = _clave(rec.nif_emisor, rec.num_serie, rec.fecha_expedicion,
                     "alta" if rec.record_type == "alta" else "anulacion")
        lines = por_factura.get(key)
        if lines:
            _aplicar_linea(rec, lines.pop(0))
        elif data["estado"] == "Correcto":
            rec.submission_status, rec.error_code, rec.error_description = "aceptado", None, None
        else:
            # Sin línea de respuesta para este registro: sigue pendiente y se reenvía. Si ya había llegado, la AEAT
            # contestará «duplicado» y entonces se da por recibido.
            rec.error_description = "La AEAT no devolvió el estado de este registro: se volverá a enviar."
        rec.submission_response = resp.text[:20000]
        rec.submitted_at = ahora
        rec.csv_aeat = data["csv"] or None
        resumen[rec.submission_status] = resumen.get(rec.submission_status, 0) + 1
    db.session.commit()
    estado = {"Correcto": "aceptado", "ParcialmenteCorrecto": "aceptado_errores"}.get(data["estado"], "rechazado")
    return {"sent": len(batch), "status": estado, "http": resp.status_code, "error": None, **resumen}


# ---------------------------------------------------------------------------------------------------------------
# Envío automático
# ---------------------------------------------------------------------------------------------------------------
def _enviar_ahora(app, user_ids) -> None:
    with app.app_context():
        try:
            for uid in user_ids:
                with _lock:
                    send_pending(uid)
        except Exception:
            log.exception("Envío automático de registros Verifactu")
            db.session.rollback()
        finally:
            db.session.remove()


def programar_envio(app, user_ids) -> None:
    """Tras guardar registros nuevos: los envía enseguida, en segundo plano, si hay certificado."""
    if not app.config.get("VERIFACTU_AUTO_SEND") or not user_ids:
        return
    with app.app_context():
        if not certificate_configured():
            return
    threading.Thread(target=_enviar_ahora, args=(app, sorted(user_ids)), daemon=True,
                     name="verifactu-envio").start()


def pendientes_por_usuario() -> list[int]:
    rows = db.session.query(VerifactuRecord.user_id).filter_by(submission_status="pendiente").distinct().all()
    return [r[0] for r in rows]


def iniciar_envio_periodico(app, intervalo: int = ESPERA_INICIAL, primera: int = 30) -> threading.Thread | None:
    """Instalación local: mientras la web esté en marcha, cada minuto envía lo que haya quedado pendiente (por
    ejemplo, facturas emitidas sin conexión o mientras la AEAT no respondía)."""
    if not app.config.get("VERIFACTU_AUTO_SEND") or app.config.get("TESTING"):
        return None

    def _bucle():
        time.sleep(primera)
        while True:
            users = []
            with app.app_context():
                try:
                    users = pendientes_por_usuario() if certificate_configured() else []
                except Exception:
                    log.exception("Envío periódico de registros Verifactu")
                finally:
                    db.session.remove()
            if users:
                _enviar_ahora(app, users)
            time.sleep(intervalo)

    t = threading.Thread(target=_bucle, daemon=True, name="verifactu-envio-periodico")
    t.start()
    return t


def registrar_envio_automatico() -> None:
    """Al confirmar (commit) una transacción que crea registros Verifactu, los envía en segundo plano."""
    global _eventos_registrados
    if _eventos_registrados:
        return
    _eventos_registrados = True
    from sqlalchemy import event
    from sqlalchemy.orm import Session

    @event.listens_for(Session, "after_flush")
    def _anotar(session, flush_context):
        nuevos = {o.user_id for o in session.new if isinstance(o, VerifactuRecord)}
        if nuevos:
            session.info.setdefault("verifactu_nuevos", set()).update(nuevos)

    @event.listens_for(Session, "after_commit")
    def _tras_commit(session):
        nuevos = session.info.pop("verifactu_nuevos", None)
        if nuevos:
            from flask import current_app, has_app_context

            if has_app_context():
                programar_envio(current_app._get_current_object(), nuevos)

    @event.listens_for(Session, "after_rollback")
    def _tras_rollback(session):
        session.info.pop("verifactu_nuevos", None)
