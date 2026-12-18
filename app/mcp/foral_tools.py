"""Herramientas MCP de territorio foral: Hacienda Foral, TicketBAI (País Vasco) y registro encadenado de Navarra."""
from __future__ import annotations

from datetime import date

from ..fiscal import foral
from ..models import TaxProfile, TicketBaiRecord, UserSettings
from ..ticketbai import sender, service
from .tools import Tool, ToolError, _abs_url, _reg

OBJ = {"type": "object", "additionalProperties": False}
TERRS = ["comun", "araba", "bizkaia", "gipuzkoa", "navarra"]


def resumen_foral(user, args):
    profile = TaxProfile.query.filter_by(user_id=user.id).first()
    st = service.status(user.id)
    t = st["territorio"]
    out = {"estado": st, "url": _abs_url("ticketbai.index")}
    if t != "comun":
        out["hacienda_foral"] = foral.overview(t, profile, int(args.get("anio") or date.today().year))
        if t in ("araba", "bizkaia", "gipuzkoa") and profile.rendimiento_penultimo:
            out["pago_fraccionado"] = foral.pago_fraccionado_pv(profile.rendimiento_penultimo)
    else:
        out["nota"] = "Tributas en territorio común (AEAT): usa los modelos de la AEAT y Verifactu."
    return out


def plazos_forales(user, args):
    profile = TaxProfile.query.filter_by(user_id=user.id).first()
    t = args.get("territorio") or service.territory_of(profile)
    if t not in foral.NAMES:
        raise ToolError("Indica un territorio foral: araba, bizkaia, gipuzkoa o navarra.")
    y = int(args.get("anio") or date.today().year)
    rows = foral.deadlines(t, y, profile if not args.get("territorio") else None)
    return {"territorio": t, "anio": y, "orientativo": True,
            "plazos": [{**d, "inicio": d["inicio"].isoformat(), "fin": d["fin"].isoformat()} for d in rows],
            "fuentes": list(foral.SOURCES[t])}


def configurar_territorio(user, args):
    profile = TaxProfile.query.filter_by(user_id=user.id).first()
    settings = UserSettings.query.filter_by(user_id=user.id).first()
    if "territorio" in args:
        t = args["territorio"]
        if t not in TERRS:
            raise ToolError(f"Territorio: {', '.join(TERRS)}")
        blocker = service.territory_change_blocker(user.id, t)
        if blocker:
            raise ToolError(blocker)
        profile.territorio = t
        if t in ("araba", "bizkaia", "gipuzkoa"):
            profile.comunidad_autonoma = "PV"
        elif t == "navarra":
            profile.comunidad_autonoma = "NC"
    if args.get("comunidad_autonoma"):
        from ..fiscal.ccaa import CCAA

        if args["comunidad_autonoma"] not in CCAA:
            raise ToolError(f"Comunidad: {', '.join(CCAA)}")
        before = service.territory_snapshot(profile)
        profile.comunidad_autonoma = args["comunidad_autonoma"]
        blocked = service.keep_territory(profile, before)
        if blocked:
            raise ToolError(blocked)
    if "rendimiento_penultimo" in args:
        profile.rendimiento_penultimo = args["rendimiento_penultimo"]
    if "licencia_ticketbai" in args:
        settings.ticketbai_license = (args["licencia_ticketbai"] or "").strip() or None
    if "nif_desarrollador" in args:
        settings.ticketbai_developer_nif = (args["nif_desarrollador"] or "").strip().upper() or None
    if "entorno" in args:
        if args["entorno"] not in ("pruebas", "produccion"):
            raise ToolError("Entorno: pruebas o produccion.")
        if args["entorno"] == "produccion" and settings.ticketbai_environment != "produccion":
            blocked = service.production_blocker(user.id, settings.ticketbai_license)
            if blocked:
                raise ToolError(blocked)
        settings.ticketbai_environment = args["entorno"]
    return service.status(user.id)


def listar_ticketbai(user, args):
    q = TicketBaiRecord.query.filter_by(user_id=user.id).order_by(TicketBaiRecord.chain_seq.desc())
    if args.get("factura_id"):
        q = q.filter_by(invoice_id=int(args["factura_id"]))
    rows = q.limit(int(args.get("limite") or 50)).all()
    return {"cadena": service.verify_chain(user.id),
            "registros": [{**service.record_dict(r, bool(args.get("con_xml"))),
                           "descargar": _abs_url("ticketbai.record_xml", rid=r.id)} for r in rows]}


def enviar_ticketbai(user, args):
    if not args.get("usuario_ha_confirmado"):
        raise ToolError("Enviar a la Hacienda Foral es una presentación oficial: explica al usuario qué ficheros se "
                        "van a enviar y a qué entorno, y llama de nuevo con usuario_ha_confirmado=true solo después "
                        "de su «sí».")
    return sender.send_pending(user.id)


_reg(Tool("resumen_foral", "Hacienda Foral: resumen",
          "Territorio fiscal del usuario (común, Álava, Bizkaia, Gipuzkoa o Navarra), estado de TicketBAI "
          "(certificado, licencia, ficheros pendientes, integridad de la cadena), modelos forales, próximos plazos "
          "y pago fraccionado foral.", {**OBJ, "properties": {"anio": {"type": "integer"}}}, resumen_foral))
_reg(Tool("plazos_forales", "Plazos forales", "Calendario orientativo de modelos de una Hacienda Foral para un ejercicio.",
          {**OBJ, "properties": {"territorio": {"type": "string", "enum": TERRS[1:]}, "anio": {"type": "integer"}}},
          plazos_forales))
_reg(Tool("configurar_territorio", "Configurar territorio foral",
          "Guarda el territorio fiscal, el rendimiento del penúltimo año (pago fraccionado del País Vasco) y los datos "
          "TicketBAI del software (licencia, NIF del desarrollador, entorno).",
          {**OBJ, "properties": {"territorio": {"type": "string", "enum": TERRS}, "rendimiento_penultimo": {"type": "number"},
                                 "comunidad_autonoma": {"type": "string", "description": "Código de comunidad (MD, CT…) al volver a territorio común"},
                                 "licencia_ticketbai": {"type": "string"}, "nif_desarrollador": {"type": "string"},
                                 "entorno": {"type": "string", "enum": ["pruebas", "produccion"]}}},
          configurar_territorio, write=True))
_reg(Tool("listar_ticketbai", "Ficheros TicketBAI",
          "Ficheros TicketBAI de alta y anulación (o huellas de Navarra) con su identificador TBAI, QR, estado de envío "
          "y comprobación de la cadena.",
          {**OBJ, "properties": {"factura_id": {"type": "integer"}, "con_xml": {"type": "boolean"},
                                 "limite": {"type": "integer", "minimum": 1, "maximum": 500}}}, listar_ticketbai))
_reg(Tool("enviar_ticketbai", "Enviar ficheros TicketBAI",
          "Envía los ficheros TicketBAI firmados pendientes a la Hacienda Foral (Álava y Gipuzkoa por REST; Bizkaia "
          "dentro del LROE). Exige el permiso explícito del usuario.",
          {**OBJ, "properties": {"usuario_ha_confirmado": {"type": "boolean"}}}, enviar_ticketbai, write=True))
