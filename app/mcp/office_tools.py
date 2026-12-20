"""Herramientas MCP del resto de la app: modelos y calendario, ajustes, Verifactu,
gastos personales, inmuebles y Seguridad Social.

Igual que en billing_tools, cada herramienta llama a la misma función que usa la
pantalla correspondiente; las ediciones son parciales (lo no indicado se conserva).

Fuera del MCP quedan, a propósito, las acciones de seguridad de la cuenta: inicio de
sesión, 2FA, contraseña, tokens MCP, usuarios (admin) y la exportación completa de
datos. Un token MCP no debe poder ampliar sus propios permisos ni sacar todo de golpe.
"""
from __future__ import annotations

import json
import re
from datetime import date, timedelta
from decimal import Decimal

from werkzeug.datastructures import MultiDict

from ..extensions import db
from ..finance.routes import _fill as fill_expense
from ..finance.services import import_received_invoices
from ..fiscal.calendar import deadlines_between
from ..fiscal.catalog import MODELS
from ..fiscal.ccaa import CCAA, FORAL, NO_IVA, particularities_for
from ..fiscal.routes import (EXPORT_FORMATS, deadline_status, export_model, filings_map, periods_for,
                             save_filing_draft)
from ..models import (InvoiceSeries, Lease, PersonalExpense, Quote, Property, RentalCarryover, RentalExpense, RentalIncome,
                      SocialSecurityPayment, TaxFiling, TaxProfile, User, UserSettings, VerifactuRecord, money)
from ..rentals import rules as rental_rules
from ..rentals.calculator import compute, renta_sheet
from ..rentals.routes import _fill_expense, _fill_income, save_carryover
from ..security import audit
from ..settings.routes import ACTIVITY_KEYS, apply_appearance, apply_series, apply_tax_profile
from ..social.routes import KINDS as SS_KINDS, apply_ss_profile
from ..social.services import events_between, generate_year, get_profile, mark_overdue_paid
from ..utils import parse_date, parse_decimal, period_label, quarter_range
from ..verifactu import sender
from ..verifactu import service as vf_service
from ..verifactu.service import activate, go_live, verify_chain
from .billing_tools import _b64, _own, _r, _s, _w
from .rental_tools import _Form, _attach_b64, _lease_info
from .tools import _DATE, ToolError, _abs_url, _decode_file


def _f(v) -> float:
    return float(v or 0)


def _period_ok(code: str, period: str) -> None:
    if code not in MODELS:
        raise ToolError("Modelo no soportado.")
    if period not in dict(periods_for(code)):
        raise ToolError(f"Periodo no válido para el {code}. Opciones: {', '.join(p for p, _ in periods_for(code))}.")


# ---------------------------------------------------------------------------
# Modelos, libros y calendario
# ---------------------------------------------------------------------------
def descargar_fichero_modelo(user: User, args: dict) -> dict:
    code, year, period = str(args["modelo"]), int(args["ejercicio"]), args["periodo"]
    fmt = args.get("formato", "boe")
    if fmt not in EXPORT_FORMATS:
        raise ToolError("Formato: boe (fichero oficial para importar en la Sede de la AEAT), pdf, csv o json.")
    _period_ok(code, period)
    from ..fiscal.calculators import _saved_inputs

    out = export_model(user.id, code, year, period, fmt, {**_saved_inputs(user.id, code, year, period),
                                                          **{k: _s(v) for k, v in
                                                             (args.get("datos_adicionales") or {}).items()}})
    if fmt == "boe":
        audit("boe_export", f"{code} {year} {period}", user_id=user.id)
    data = _b64(out.content, out.filename, out.mimetype)
    data["avisos"] = out.warnings
    if fmt == "boe":
        data["como_presentar"] = ("En la Sede electrónica de la AEAT, entra en el modelo, elige «Importar» y "
                                  "selecciona este fichero; revisa el borrador y preséntalo con tu certificado o Cl@ve. "
                                  "Para hacerlo en directo con el navegador, usa guia_presentacion_aeat.")
    return data


def guardar_borrador_modelo(user: User, args: dict) -> dict:
    code, year, period = str(args["modelo"]), int(args["ejercicio"]), args["periodo"]
    _period_ok(code, period)
    f, error = save_filing_draft(user.id, code, year, period,
                                 {k: _s(v) for k, v in (args.get("datos_adicionales") or {}).items()})
    if error:
        raise ToolError(error)
    db.session.commit()
    return {"ok": True, "modelo": code, "ejercicio": year, "periodo": period, "resultado": _f(f.result_amount),
            "tipo_resultado": f.result_type}


def desmarcar_modelo_presentado(user: User, args: dict) -> dict:
    code, year, period = str(args["modelo"]), int(args["ejercicio"]), args["periodo"]
    f = TaxFiling.query.filter_by(user_id=user.id, model=code, year=year, period=period).first()
    if not f or f.status != "presentado":
        raise ToolError("Ese modelo no está marcado como presentado.")
    f.status = "borrador"
    f.presented_at = None
    audit("filing_unmarked", f"{code} {year} {period}", user_id=user.id)
    db.session.commit()
    return {"ok": True, "mensaje": "El modelo vuelve a estar pendiente."}


def descargar_libros_registro(user: User, args: dict) -> dict:
    from ..fiscal.libros import build_workbook

    year = int(args.get("ejercicio") or date.today().year)
    hasta = args.get("hasta") or ""
    until = quarter_range(year, int(hasta[0]))[1] if re.fullmatch(r"[1-4]T", hasta) else None
    amort = parse_decimal(args.get("amortizacion"), Decimal(0))
    libros = build_workbook(user.id, year, until=until, amortizacion=amort if amort > 0 else None)
    audit("libros_export", f"{year} {hasta or 'anual'}", user_id=user.id)
    out = _b64(libros.content, libros.filename,
               "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    out["avisos"] = libros.warnings
    return out


def calendario_fiscal(user: User, args: dict) -> dict:
    today = date.today()
    start = parse_date(args.get("desde"), today.replace(day=1))
    end = parse_date(args.get("hasta"), start + timedelta(days=90))
    if end < start or (end - start).days > 800:
        raise ToolError("Rango no válido (máximo unos dos años).")
    profile = TaxProfile.query.filter_by(user_id=user.id).first()
    filings = filings_map(user.id)
    items = []
    for d in deadlines_between(start, end, profile):
        if args.get("modelo") and d.model != str(args["modelo"]):
            continue
        items.append({"tipo": "modelo", "modelo": d.model, "nombre": MODELS[d.model].name,
                      "periodo": d.period, "periodo_texto": f"{period_label(d.period)} {d.fiscal_year}",
                      "ejercicio": d.fiscal_year, "desde": d.start.isoformat(), "hasta": d.end.isoformat(),
                      "domiciliacion_hasta": d.domiciliation_end.isoformat() if d.domiciliation_end else None,
                      "estado": deadline_status(d, filings, today), "aproximado": d.approximate,
                      "url": _abs_url("fiscal.model_detail", code=d.model, ejercicio=d.fiscal_year, periodo=d.period)})
    if not args.get("modelo"):
        for ev in events_between(user.id, start, end):
            items.append({"tipo": "seguridad_social", "fecha": ev["date"].isoformat(), "titulo": ev["title"],
                          "detalle": ev["detail"]})
        from ..fiscal.calendar import mercantile_events

        for ev in mercantile_events(profile, start, end):
            items.append({"tipo": "registro_mercantil", "fecha": ev["date"].isoformat(), "titulo": ev["title"],
                          "detalle": ev["detail"]})
    items.sort(key=lambda i: i.get("hasta") or i.get("fecha"))
    return {"desde": start.isoformat(), "hasta": end.isoformat(), "eventos": items,
            "ics_url": _abs_url("fiscal.calendar_ics")}


def ayuda_comunidad_autonoma(user: User, args: dict) -> dict:
    profile = TaxProfile.query.filter_by(user_id=user.id).first()
    ccaa = args.get("ccaa") or (profile.comunidad_autonoma if profile else "MD")
    if ccaa not in CCAA:
        raise ToolError(f"Comunidad no válida. Opciones: {', '.join(CCAA)}.")
    return {"ccaa": ccaa, "nombre": CCAA[ccaa], "regimen_foral": ccaa in FORAL, "sin_iva": ccaa in NO_IVA,
            "particularidades": [{"tema": t, "detalle": d} for t, d in particularities_for(ccaa)]}


def panel_inicio(user: User, args: dict) -> dict:
    """Lo mismo que la pantalla de Inicio: lo que te toca hacer, trimestre en curso, impuestos estimados y plazos."""
    from ..fiscal.calculators import calc_130, calc_303
    from ..fiscal.calendar import upcoming
    from ..models import Invoice
    from ..social.services import upcoming as ss_upcoming
    from ..stats import totals_between
    from ..utils import quarter_of

    today = date.today()
    q = quarter_of(today)
    start, end = quarter_range(today.year, q)
    profile = TaxProfile.query.filter_by(user_id=user.id).first()
    tq = totals_between(user.id, start, end)
    ty = totals_between(user.id, date(today.year, 1, 1), date(today.year, 12, 31))
    iva = calc_303(user.id, today.year, f"{q}T", {"compensar_anteriores": "0"})
    irpf = calc_130(user.id, today.year, f"{q}T", {}) if profile and profile.situacion == "autonomo" and \
        profile.regimen_irpf != "modulos" and profile.obligado_130 else None
    filings = filings_map(user.id)
    from ..fiscal import foral
    from ..ticketbai.service import territory_of
    from ..todo import tasks

    territory = territory_of(profile)
    pend = Invoice.query.filter_by(user_id=user.id, direction="emitida", status="emitida") \
        .order_by(Invoice.issue_date.asc()).all()
    ss_next = (ss_upcoming(user.id, today, 1) or [None])[0]
    is_est = None
    if profile and profile.situacion == "empresa":
        from ..fiscal.calculators import _saved_inputs, calc_200

        est = calc_200(user.id, today.year, "0A", {**_saved_inputs(user.id, "200", today.year, "0A"), "_sin_pf": "1"})
        is_est = {"base_imponible": _f(est.box("BI")), "cuota_liquida": _f(est.box("CL")), "resumen": est.summary}
    return {
        "trimestre": f"{q}T {today.year}",
        "trimestre_ingresos": _f(tq["income"]), "trimestre_gastos": _f(tq["expenses"]),
        "trimestre_beneficio": _f(tq["profit"]), "anio_ingresos": _f(ty["income"]), "anio_beneficio": _f(ty["profit"]),
        "iva_estimado": {"resultado": _f(iva.result), "tipo": iva.result_type},
        "pago_fraccionado_130_estimado": {"resultado": _f(irpf.result), "tipo": irpf.result_type} if irpf else None,
        "impuesto_sociedades_estimado": is_est,
        "proximos_plazos": ([{"modelo": d.model, "periodo": d.period, "ejercicio": d.fiscal_year,
                              "hasta": d.end.isoformat(), "estado": deadline_status(d, filings, today)}
                             for d in upcoming(profile, today, 75)][:6] if territory == "comun" else
                            [{"modelo": d["modelo"], "periodo": d["periodo"], "hasta": d["fin"].isoformat(),
                              "hacienda": "foral", "orientativo": True}
                             for d in foral.deadlines(territory, today.year - 1, profile) +
                             foral.deadlines(territory, today.year, profile) if d["fin"] >= today][:6]),
        "pendiente_de_cobro": {"facturas": len(pend), "importe": round(sum(_f(i.total) for i in pend), 2),
                               "vencidas": sum(1 for i in pend if i.due_date and i.due_date < today)},
        "presupuestos_pendientes": Quote.query.filter(Quote.user_id == user.id,
                                                      Quote.status.in_(("borrador", "enviado"))).count(),
        "proxima_cuota_ss": {"mes": ss_next.month, "anio": ss_next.year, "importe": _f(ss_next.amount),
                             "fecha": ss_next.due_date.isoformat()} if ss_next else None,
        "gastos_sin_clasificar": PersonalExpense.query.filter_by(user_id=user.id, fiscal_status="pendiente").count(),
        "perfil_completo": bool(profile and profile.complete),
        "lo_que_te_toca": [{"nivel": t["nivel"], "texto": t["texto"], "herramienta": t["herramienta_mcp"],
                            "url": _abs_url(t["endpoint"], **t["params"])} for t in tasks(user.id, today)],
        "territorio": territory,
        "url": _abs_url("main.index"),
    }


# ---------------------------------------------------------------------------
# Ajustes
# ---------------------------------------------------------------------------
_PROFILE_FIELDS = ("nif", "nombre_fiscal", "nombre_comercial", "apellidos", "nombre_pila", "direccion",
                   "codigo_postal", "municipio", "provincia", "telefono", "email_facturacion", "iban", "epigrafe_iae",
                   "actividad", "comunidad_autonoma", "fecha_alta", "clave_actividad", "regimen_irpf", "regimen_iva",
                   "irpf_default_rate", "rendimiento_neto_anterior")
_PROFILE_FLAGS = ("nuevo_autonomo", "obligado_130", "obligado_111", "obligado_115", "obligado_349", "obligado_347")


def _series_dict(s: InvoiceSeries) -> dict:
    return {"id": s.id, "codigo": s.code, "descripcion": s.description, "formato": s.number_format,
            "reinicio_anual": s.reset_yearly, "rectificativa": s.is_rectificative, "simplificada": s.is_simplified,
            "por_defecto": s.is_default, "activa": s.active}


def obtener_ajustes(user: User, args: dict) -> dict:
    p = TaxProfile.query.filter_by(user_id=user.id).first()
    s = UserSettings.query.filter_by(user_id=user.id).first()
    prof = {k: (getattr(p, k).isoformat() if isinstance(getattr(p, k), date) else
                _f(getattr(p, k)) if isinstance(getattr(p, k), Decimal) else getattr(p, k))
            for k in _PROFILE_FIELDS + _PROFILE_FLAGS} if p else {}
    prof["completo"] = bool(p and p.complete)
    return {
        "datos_fiscales": prof,
        "apariencia": {"color_principal": s.primary_color, "color_secundario": s.secondary_color,
                       "color_acento": s.accent_color, "pie_factura": s.invoice_footer, "tiene_logo": bool(s.logo_filename),
                       "recordatorios_email": s.email_reminders, "dias_aviso": s.reminder_days_before} if s else {},
        "series": [_series_dict(x) for x in InvoiceSeries.query.filter_by(user_id=user.id).order_by(InvoiceSeries.code)],
        "verifactu": {"activo": bool(s and s.verifactu_enabled), "entorno": s.verifactu_environment if s else None},
        "claves_actividad": ACTIVITY_KEYS, "comunidades": CCAA,
        "url": _abs_url("settings.index"),
    }


def guardar_datos_fiscales(user: User, args: dict) -> dict:
    p = TaxProfile.query.filter_by(user_id=user.id).first()
    form = {k: _s(v) for k, v in args.items() if k in _PROFILE_FIELDS}
    form.update({k: "on" if v else "" for k, v in args.items() if k in _PROFILE_FLAGS})
    for key in ("regimen_irpf", "regimen_iva", "clave_actividad", "comunidad_autonoma"):
        if key in form and not form[key]:
            form.pop(key)
    warnings = apply_tax_profile(p, MultiDict(form), partial=True)
    db.session.commit()
    return {"ok": True, "avisos": warnings, "completo": p.complete,
            "mensaje": "Datos fiscales guardados." + ("" if p.complete else
                                                     " Aún faltan NIF, nombre o dirección para poder emitir facturas.")}


def guardar_serie(user: User, args: dict) -> dict:
    s = InvoiceSeries.query.filter_by(id=int(args["id"]), user_id=user.id).first() if args.get("id") else \
        InvoiceSeries(user_id=user.id, active=True, reset_yearly=True)
    if args.get("id") and not s:
        raise ToolError("No existe esa serie.")
    form = {"code": s.code or "", "description": s.description or "", "number_format": s.number_format or "",
            "reset_yearly": "on" if s.reset_yearly in (True, None) else "",
            "is_rectificative": "on" if s.is_rectificative else "", "is_simplified": "on" if s.is_simplified else "",
            "active": "on" if s.active in (True, None) else "", "is_default": "on" if s.is_default else ""}
    for arg, key in (("codigo", "code"), ("descripcion", "description"), ("formato", "number_format")):
        if arg in args:
            form[key] = _s(args[arg])
    for arg, key in (("reinicio_anual", "reset_yearly"), ("rectificativa", "is_rectificative"),
                     ("simplificada", "is_simplified"), ("activa", "active"), ("por_defecto", "is_default")):
        if arg in args:
            form[key] = "on" if args[arg] else ""
    errors, warnings = apply_series(user.id, s, MultiDict(form))
    if errors:
        raise ToolError(" ".join(errors))
    db.session.add(s)
    db.session.commit()
    return {"ok": True, "serie": _series_dict(s), "avisos": warnings}


def guardar_apariencia(user: User, args: dict) -> dict:
    s = UserSettings.query.filter_by(user_id=user.id).first()
    form = {}
    for arg, key in (("color_principal", "primary_color"), ("color_secundario", "secondary_color"),
                     ("color_acento", "accent_color"), ("pie_factura", "invoice_footer"),
                     ("dias_aviso", "reminder_days_before")):
        if arg in args:
            form[key] = _s(args[arg])
    if "recordatorios_email" in args:
        form["email_reminders"] = "on" if args["recordatorios_email"] else ""
    if args.get("quitar_logo"):
        form["remove_logo"] = "1"
    decoded = _decode_file(args)
    errors = apply_appearance(user.id, s, MultiDict(form), decoded[0] if decoded else None, partial=True)
    if errors:
        db.session.rollback()
        raise ToolError(" ".join(errors))
    db.session.commit()
    return {"ok": True, "tiene_logo": bool(s.logo_filename)}


# ---------------------------------------------------------------------------
# Verifactu
# ---------------------------------------------------------------------------
def _record_dict(r: VerifactuRecord, xml: bool = False) -> dict:
    d = {"id": r.id, "secuencia": r.chain_seq, "tipo": r.record_type, "factura": r.num_serie,
         "factura_id": r.invoice_id, "fecha_expedicion": r.fecha_expedicion, "importe_total": r.importe_total,
         "huella": r.hash, "huella_anterior": r.prev_hash, "fecha_hora": r.fecha_hora_huso, "qr": r.qr_url,
         "entorno": r.environment, "estado_envio": r.submission_status, "csv_aeat": r.csv_aeat,
         "error_codigo": r.error_code, "error_descripcion": r.error_description, "intentos_envio": r.send_attempts,
         "incidencia": r.incidencia, "subsanacion": r.subsanacion, "rechazo_previo": r.rechazo_previo,
         "subsanado_por": r.superseded_by_id, "se_puede_subsanar": vf_service.subsanable(r)}
    if xml:
        d["xml"] = '<?xml version="1.0" encoding="UTF-8"?>\n' + (r.xml_payload or "").replace(
            "<sum:RegistroFactura>", f'<sum:RegistroFactura xmlns:sum="{vf_service.NS_SUM}">', 1)
    return d


def estado_verifactu(user: User, args: dict) -> dict:
    s = UserSettings.query.filter_by(user_id=user.id).first()
    q = VerifactuRecord.query.filter_by(user_id=user.id)
    records = q.order_by(VerifactuRecord.chain_seq.desc()).limit(min(int(args.get("limite") or 20), 200)).all()
    # Los pendientes y los rechazados que cuentan son los del entorno en uso (los de pruebas ya no se envían).
    q = q.filter(VerifactuRecord.environment == (s.verifactu_environment if s else "pruebas"))
    return {"activo": bool(s and s.verifactu_enabled), "entorno": s.verifactu_environment if s else None,
            "activado_el": s.verifactu_enabled_at.isoformat() if s and s.verifactu_enabled_at else None,
            "certificado_configurado": sender.certificate_configured(), "cadena": verify_chain(user.id),
            "pendientes_de_envio": q.filter(VerifactuRecord.submission_status == "pendiente").count(),
            "rechazados_sin_subsanar": sum(1 for r in q.filter(VerifactuRecord.submission_status.in_(
                ["rechazado", "aceptado_errores"])).all() if vf_service.subsanable(r)),
            "ultimo_error_de_envio": s.verifactu_last_error if s else None,
            "registros": [_record_dict(r) for r in records], "url": _abs_url("verifactu.index"),
            "declaracion_responsable_url": _abs_url("verifactu.declaration")}


def obtener_registro_verifactu(user: User, args: dict) -> dict:
    return _record_dict(_own(VerifactuRecord, user, args.get("id"), "ningún registro"), xml=True)


def activar_verifactu(user: User, args: dict) -> dict:
    if args.get("confirmacion") != "ACTIVAR":
        raise ToolError("Activar Verifactu es irreversible: pide confirmación al usuario y envía confirmacion='ACTIVAR'.")
    env = args.get("entorno", "pruebas")
    s = UserSettings.query.filter_by(user_id=user.id).first()
    if s and s.verifactu_enabled and env == "produccion" and s.verifactu_environment != "produccion":
        go_live(user.id)  # de pruebas a producción (exige certificado y productor configurados)
        audit("verifactu_enabled", "produccion (desde pruebas)", user_id=user.id)
        db.session.commit()
        return {"ok": True, "mensaje": "Verifactu en producción: las facturas que se emitan desde ahora llevan la "
                                       "leyenda VERI*FACTU y se remiten a la AEAT."}
    activate(user.id, env)
    audit("verifactu_enabled", env, user_id=user.id)
    db.session.commit()
    return {"ok": True, "mensaje": "Verifactu activado: cada factura emitida genera un registro encadenado con QR."
            + ("" if env == "produccion" else " En el entorno de pruebas las facturas no son verificables en la AEAT; "
               "para pasar a producción, llama de nuevo con entorno='produccion'.")}


def enviar_verifactu(user: User, args: dict) -> dict:
    result = sender.send_pending(user.id, manual=True)
    if result.get("error"):
        raise ToolError(result["error"])
    if result.get("esperando"):
        return {"ok": False, "enviados": 0, "esperar_segundos": result["esperando"],
                "mensaje": result.get("mensaje") or "La AEAT pide esperar entre envíos; se enviarán solos."}
    return {"ok": True, "enviados": result.get("sent", 0), "aceptados": result.get("aceptado", 0),
            "aceptados_con_errores": result.get("aceptado_errores", 0), "rechazados": result.get("rechazado", 0),
            "sin_respuesta_se_reenviaran": result.get("pendiente", 0)}


def subsanar_verifactu(user: User, args: dict) -> dict:
    rec = _own(VerifactuRecord, user, args.get("id"), "ningún registro")
    try:
        new = vf_service.subsanar(rec)
    except vf_service.VerifactuError as exc:
        raise ToolError(str(exc)) from exc
    audit("verifactu_subsanacion", f"registro {rec.chain_seq} → {new.chain_seq}", user_id=user.id)
    db.session.commit()
    return {"ok": True, "registro": _record_dict(new),
            "mensaje": "Registro de subsanación generado: se remitirá a la AEAT en el siguiente envío."}


# ---------------------------------------------------------------------------
# Mis gastos
# ---------------------------------------------------------------------------
_EXP_MAP = {"fecha": "date", "importe": "amount", "concepto": "concept", "comercio": "merchant",
            "nif_comercio": "merchant_nif", "categoria": "category", "forma_pago": "payment_method", "notas": "notes"}


def editar_gasto(user: User, args: dict) -> dict:
    from .finance_tools import _expense

    e = _own(PersonalExpense, user, args.get("id"), "ningún gasto")
    form = {key: _s(getattr(e, key)) for key in _EXP_MAP.values()}
    form.update({"tags": e.tags or "", "fiscal_status": e.fiscal_status, "deductible_pct": _s(e.deductible_pct),
                 "fiscal_reason": e.fiscal_reason or ""})
    for arg, key in _EXP_MAP.items():
        if arg in args:
            form[key] = _s(args[arg])
    if "etiquetas" in args:
        form["tags"] = ", ".join(args["etiquetas"])
    with db.session.no_autoflush:
        errors = fill_expense(e, MultiDict(form), None)
    if errors:
        db.session.rollback()
        raise ToolError(" ".join(errors))
    decoded = _decode_file(args)
    if decoded:
        from ..documents.storage import save_bytes

        e.document_id = save_bytes(user.id, decoded[0], decoded[1], kind="justificante").id
    db.session.commit()
    return {"ok": True, "gasto": _expense(e), "nota": "Para cambiar si es deducible usa clasificar_gasto."}


def eliminar_gasto(user: User, args: dict) -> dict:
    e = _own(PersonalExpense, user, args.get("id"), "ningún gasto")
    concept = e.concept
    db.session.delete(e)
    db.session.commit()
    return {"ok": True, "eliminado": concept,
            "mensaje": "Si estaba registrado como factura o en un inmueble, allí se conserva."}


def importar_facturas_a_gastos(user: User, args: dict) -> dict:
    n = import_received_invoices(user.id)
    db.session.commit()
    return {"ok": True, "importadas": n}


# ---------------------------------------------------------------------------
# Inmuebles
# ---------------------------------------------------------------------------
def obtener_inmueble(user: User, args: dict) -> dict:
    p = _own(Property, user, args.get("id"), "ningún inmueble")
    year = int(args.get("ejercicio") or date.today().year)
    r = compute(p, year)
    return {
        "id": p.id, "nombre": p.alias, "uso": p.use, "referencia_catastral": p.catastral_ref, "direccion": p.address,
        "titularidad_pct": _f(p.ownership_pct), "ejercicio": year,
        "contratos": [_lease_info(lz) for lz in p.leases],
        "ingresos": [{"id": i.id, "fecha": i.date.isoformat(), "concepto": i.concept, "importe": _f(i.amount),
                      "retencion": _f(i.withholding), "cobrado": i.collected, "contrato_id": i.lease_id,
                      "descripcion": i.description} for i in sorted(p.incomes, key=lambda x: x.date)
                     if i.date.year == year],
        "gastos": [{"id": e.id, "fecha": e.date.isoformat(), "categoria": e.category, "importe": _f(e.amount),
                    "reparto": e.allocation, "descripcion": e.description, "proveedor": e.provider_name,
                    "nif_proveedor": e.provider_nif} for e in sorted(p.expenses, key=lambda x: x.date)
                   if e.date.year == year],
        "pendientes_anos_anteriores": [{"ejercicio_origen": c.origin_year, "importe": _f(c.amount)}
                                       for c in RentalCarryover.query.filter_by(property_id=p.id)],
        "ficha_renta": json.loads(json.dumps(renta_sheet(r), default=str)),
        "avisos": r.warnings, "url": _abs_url("rentals.detail", pid=p.id, ejercicio=year),
    }


def editar_ingreso_inmueble(user: User, args: dict) -> dict:
    i = _own(RentalIncome, user, args.get("id"), "ningún ingreso")
    form = _Form({"date": _s(i.date), "concept": i.concept, "amount": _s(i.amount), "withholding": _s(i.withholding),
                  "lease_id": _s(i.lease_id), "collected": "on" if i.collected else "", "description": i.description})
    for arg, key in (("fecha", "date"), ("concepto", "concept"), ("importe", "amount"), ("retencion", "withholding"),
                     ("contrato_id", "lease_id"), ("descripcion", "description")):
        if arg in args:
            form[key] = _s(args[arg])
    if "cobrado" in args:
        form["collected"] = "on" if args["cobrado"] else ""
    with db.session.no_autoflush:
        errors = _fill_income(i, i.property, form, {})
    if errors:
        db.session.rollback()
        raise ToolError(" ".join(errors))
    doc = _attach_b64(user, args, i)
    db.session.commit()
    return {"ok": True, "ingreso_id": i.id, "documento": doc}


def editar_gasto_inmueble(user: User, args: dict) -> dict:
    e = _own(RentalExpense, user, args.get("id"), "ningún gasto de inmueble")
    form = _Form({"date": _s(e.date), "category": e.category, "amount": _s(e.amount), "allocation": e.allocation,
                  "description": e.description, "provider_name": e.provider_name, "provider_nif": e.provider_nif})
    for arg, key in (("fecha", "date"), ("categoria", "category"), ("importe", "amount"), ("reparto", "allocation"),
                     ("descripcion", "description"), ("proveedor", "provider_name"), ("nif_proveedor", "provider_nif")):
        if arg in args:
            form[key] = _s(args[arg])
    with db.session.no_autoflush:
        errors = _fill_expense(e, form, {})
    if errors:
        db.session.rollback()
        raise ToolError(" ".join(errors))
    doc = _attach_b64(user, args, e)
    db.session.commit()
    return {"ok": True, "gasto_id": e.id, "documento": doc}


_RENTAL_KINDS = {"inmueble": (Property, "ningún inmueble"), "contrato": (Lease, "ningún contrato"),
                 "ingreso": (RentalIncome, "ningún ingreso"), "gasto": (RentalExpense, "ningún gasto de inmueble")}


def eliminar_elemento_inmueble(user: User, args: dict) -> dict:
    kind = args.get("tipo")
    if kind not in _RENTAL_KINDS:
        raise ToolError("'tipo' debe ser inmueble, contrato, ingreso o gasto.")
    model, what = _RENTAL_KINDS[kind]
    obj = _own(model, user, args.get("id"), what)
    if kind == "inmueble":
        audit("property_delete", obj.alias, user_id=user.id)
    db.session.delete(obj)
    db.session.commit()
    msg = {"inmueble": "Inmueble eliminado con sus contratos, ingresos y gastos (los documentos se conservan).",
           "contrato": "Contrato eliminado. Sus ingresos se conservan sin contrato asignado."}.get(kind, "Eliminado.")
    return {"ok": True, "mensaje": msg}


def guardar_pendiente_inmueble(user: User, args: dict) -> dict:
    p = _own(Property, user, args.get("inmueble_id"), "ningún inmueble")
    error = save_carryover(p, int(args.get("ejercicio_origen") or 0), parse_decimal(args.get("importe"), None))
    if error:
        raise ToolError(error)
    db.session.commit()
    return {"ok": True, "pendientes": [{"ejercicio_origen": c.origin_year, "importe": _f(c.amount)}
                                       for c in RentalCarryover.query.filter_by(property_id=p.id)]}


# ---------------------------------------------------------------------------
# Seguridad Social
# ---------------------------------------------------------------------------
_SS_MAP = {"numero_afiliacion": "affiliation_number", "alta": "start_date", "baja": "end_date", "tipo": "kind",
           "rendimientos_previstos_mes": "expected_monthly_income", "base_elegida": "chosen_base",
           "tarifa_plana_inicio": "flat_rate_start", "tarifa_plana_meses": "flat_rate_months", "notas": "notes"}
_SS_FLAGS = {"pluriactividad": "multiple_activity", "domiciliada": "direct_debit",
             "registrar_como_gasto": "register_as_expense"}


def guardar_datos_reta(user: User, args: dict) -> dict:
    p = get_profile(user.id)
    form = {key: _s(getattr(p, key)) for key in _SS_MAP.values()}
    form.update({key: "on" if getattr(p, key) else "" for key in _SS_FLAGS.values()})
    for arg, key in _SS_MAP.items():
        if arg in args:
            form[key] = _s(args[arg])
    for arg, key in _SS_FLAGS.items():
        if arg in args:
            form[key] = "on" if args[arg] else ""
    errors = apply_ss_profile(p, MultiDict(form))
    if errors:
        db.session.rollback()
        raise ToolError(" ".join(errors))
    db.session.commit()
    n = generate_year(user.id, date.today().year)
    audit("ss_profile", "perfil RETA actualizado (MCP)", user_id=user.id)
    db.session.commit()
    return {"ok": True, "cuotas_nuevas": n, "mensaje": "Datos del RETA guardados y cuotas del año recalculadas."}


def generar_cuotas_ss(user: User, args: dict) -> dict:
    p = get_profile(user.id)
    if not p.start_date:
        raise ToolError("Primero guarda la fecha de alta en el RETA (guardar_datos_reta).")
    year = int(args.get("ejercicio") or date.today().year)
    n = generate_year(user.id, year)
    db.session.commit()
    return {"ok": True, "ejercicio": year, "cuotas_nuevas": n, "mensaje": "Las cuotas pagadas no se tocan."}


def pagar_cuotas_vencidas_ss(user: User, args: dict) -> dict:
    n = mark_overdue_paid(user)
    db.session.commit()
    return {"ok": True, "marcadas_pagadas": n}


def editar_pago_ss(user: User, args: dict) -> dict:
    pay = _own(SocialSecurityPayment, user, args.get("id"), "ningún pago")
    if "importe" in args:
        amount = parse_decimal(args["importe"], None)
        if amount is None or amount <= 0:
            raise ToolError("El importe debe ser mayor que 0.")
        pay.amount = money(amount)
    if args.get("base"):
        pay.base = money(parse_decimal(args["base"]))
    if "fecha_cargo" in args:
        pay.due_date = parse_date(args["fecha_cargo"], pay.due_date)
    if "descripcion" in args:
        pay.description = (args["descripcion"] or "").strip()[:255] or pay.description
    if "fecha_pago" in args and pay.status == "pagada":
        pay.paid_date = parse_date(args["fecha_pago"], pay.paid_date)
    db.session.commit()
    return {"ok": True, "pago": {"id": pay.id, "anio": pay.year, "mes": pay.month, "tipo": pay.kind,
                                 "importe": _f(pay.amount), "estado": pay.status}}


def deshacer_pago_ss(user: User, args: dict) -> dict:
    pay = _own(SocialSecurityPayment, user, args.get("id"), "ningún pago")
    pay.status = "prevista"
    pay.paid_date = None
    db.session.commit()
    return {"ok": True, "mensaje": "La cuota vuelve a estar prevista. Si se registró como gasto, revisa la factura "
                                   "de Seguridad Social y el apunte en Mis gastos."}


def eliminar_pago_ss(user: User, args: dict) -> dict:
    pay = _own(SocialSecurityPayment, user, args.get("id"), "ningún pago")
    db.session.delete(pay)
    db.session.commit()
    return {"ok": True, "mensaje": "Movimiento eliminado (la factura y el gasto que generó, si los hay, se conservan)."}


# ---------------------------------------------------------------------------
# Registro
# ---------------------------------------------------------------------------
_MODEL = {"modelo": {"type": "string", "enum": list(MODELS)}, "ejercicio": {"type": "integer"},
          "periodo": {"type": "string", "description": "1T-4T (trimestrales), 1P-3P (pagos del 202: abril, octubre, "
                                                       "diciembre), 0A (anuales), AL/MO/BA (036)"}}
_EXTRA = {"datos_adicionales": {"type": "object", "description": "Entradas manuales del modelo (p. ej. "
                                                                 "amortizaciones, cuotas a compensar)"}}
_ID = {"id": {"type": "integer"}}
_B64 = {"nombre_fichero": {"type": "string"}, "contenido_base64": {"type": "string"}}

_r("descargar_fichero_modelo", "Descargar el fichero de un modelo AEAT",
   "Genera el fichero del modelo: 'boe' es el formato oficial para importarlo en la Sede electrónica de la AEAT "
   "(303, 130, 131, 111, 115, 180, 190, 347, 349, 390…); también pdf, csv o json. Devuelve Base64 y avisos.",
   {**_MODEL, "formato": {"type": "string", "enum": sorted(EXPORT_FORMATS)}, **_EXTRA}, descargar_fichero_modelo,
   ["modelo", "ejercicio", "periodo"])
_w("guardar_borrador_modelo", "Guardar el borrador de un modelo",
   "Congela el cálculo actual como borrador (no lo presenta).", {**_MODEL, **_EXTRA}, guardar_borrador_modelo,
   ["modelo", "ejercicio", "periodo"])
_w("desmarcar_modelo_presentado", "Desmarcar un modelo presentado",
   "Vuelve a dejarlo pendiente (por ejemplo, si se marcó por error).", _MODEL, desmarcar_modelo_presentado,
   ["modelo", "ejercicio", "periodo"])
_r("descargar_libros_registro", "Descargar los libros registro (XLSX AEAT)",
   "Libros registro de IVA e IRPF en el formato electrónico de la AEAT, para Renta WEB o un requerimiento. "
   "'hasta' = 1T-4T limita al fin de ese trimestre (modelo 130).",
   {"ejercicio": {"type": "integer"}, "hasta": {"type": "string", "enum": ["1T", "2T", "3T", "4T"]},
    "amortizacion": {"type": "number", "description": "Dotación anual a amortizaciones (opcional)"}},
   descargar_libros_registro)
_r("calendario_fiscal", "Calendario fiscal y de Seguridad Social",
   "Plazos de los modelos que aplican al usuario (con su estado), cargos de la Seguridad Social e hitos del Registro "
   "Mercantil (sociedades) en un rango.",
   {"desde": _DATE, "hasta": _DATE, "modelo": {"type": "string", "enum": list(MODELS)}}, calendario_fiscal)
_r("panel_inicio", "Por dónde empezar: lo que te toca y resumen",
   "EMPIEZA AQUÍ. Devuelve «lo_que_te_toca»: la lista de tareas pendientes ordenadas por urgencia (modelos que "
   "vencen, nóminas por calcular o confirmar, seguros sociales, altas y comunicaciones de contratos, facturas "
   "vencidas, gastos sin clasificar, ficheros TicketBAI), cada una con la herramienta que la resuelve. Además: "
   "trimestre en curso, impuestos estimados, próximos plazos (forales si el usuario tributa en el País Vasco o "
   "Navarra), pendiente de cobro y próxima cuota de autónomos.", {},
   panel_inicio)
_r("ayuda_comunidad_autonoma", "Particularidades de una comunidad autónoma",
   "Diferencias fiscales de la comunidad (forales, Canarias/Ceuta/Melilla sin IVA, deducciones autonómicas…).",
   {"ccaa": {"type": "string", "enum": list(CCAA)}}, ayuda_comunidad_autonoma)

_r("obtener_ajustes", "Ver los ajustes", "Datos fiscales del emisor, apariencia de las facturas, series y Verifactu.",
   {}, obtener_ajustes)
_w("guardar_datos_fiscales", "Guardar los datos fiscales del emisor",
   "NIF, nombre, dirección, IBAN, comunidad, epígrafe IAE, regímenes y retención por defecto. Solo cambia lo indicado.",
   {"nif": {"type": "string"}, "nombre_fiscal": {"type": "string"}, "nombre_comercial": {"type": "string"},
    "apellidos": {"type": "string"}, "nombre_pila": {"type": "string"}, "direccion": {"type": "string"},
    "codigo_postal": {"type": "string"}, "municipio": {"type": "string"}, "provincia": {"type": "string"},
    "telefono": {"type": "string"}, "email_facturacion": {"type": "string"}, "iban": {"type": "string"},
    "epigrafe_iae": {"type": "string"}, "actividad": {"type": "string"},
    "comunidad_autonoma": {"type": "string", "enum": list(CCAA)}, "fecha_alta": _DATE,
    "clave_actividad": {"type": "string", "enum": list(ACTIVITY_KEYS)},
    "regimen_irpf": {"type": "string", "enum": ["directa_simplificada", "directa_normal", "modulos"]},
    "regimen_iva": {"type": "string", "enum": ["general", "simplificado", "recargo_equivalencia", "exento"]},
    "irpf_default_rate": {"type": "number", "minimum": 0, "maximum": 50},
    "rendimiento_neto_anterior": {"type": "number"}, "nuevo_autonomo": {"type": "boolean"},
    "obligado_130": {"type": "boolean"}, "obligado_111": {"type": "boolean"}, "obligado_115": {"type": "boolean"},
    "obligado_349": {"type": "boolean"}, "obligado_347": {"type": "boolean"}}, guardar_datos_fiscales)
_w("guardar_serie", "Crear o modificar una serie de facturación",
   "Formato con {serie}, {year}, {yy} y {num:04d}. Una serie con facturas emitidas no puede cambiar código ni formato.",
   {"id": {"type": "integer"}, "codigo": {"type": "string"}, "descripcion": {"type": "string"},
    "formato": {"type": "string"}, "reinicio_anual": {"type": "boolean"}, "rectificativa": {"type": "boolean"},
    "simplificada": {"type": "boolean"}, "por_defecto": {"type": "boolean"}, "activa": {"type": "boolean"}},
   guardar_serie)
_w("guardar_apariencia", "Personalizar tus facturas y presupuestos",
   "Color de tus facturas y presupuestos en PDF (#rrggbb), pie de factura, recordatorios por email y logo "
   "(PNG/JPG/WEBP en Base64, máx. 2 MB; sale en el menú y en los documentos). La estética de la app es fija.",
   {"color_principal": {"type": "string"}, "color_secundario": {"type": "string"},
    "color_acento": {"type": "string"}, "pie_factura": {"type": "string"},
    "recordatorios_email": {"type": "boolean"}, "dias_aviso": {"type": "integer", "minimum": 1, "maximum": 30},
    "quitar_logo": {"type": "boolean"}, **_B64}, guardar_apariencia)

_r("estado_verifactu", "Estado de Verifactu", "Si está activo, integridad de la cadena de huellas, registros recientes "
   "y pendientes de envío.", {"limite": {"type": "integer", "minimum": 1, "maximum": 200}}, estado_verifactu)
_r("obtener_registro_verifactu", "Ver un registro Verifactu", "Detalle con huella, QR y XML.", _ID,
   obtener_registro_verifactu, ["id"])
_w("activar_verifactu", "Activar Verifactu (irreversible)",
   "Activa el modo Verifactu. Irreversible: confirma antes con el usuario y envía confirmacion='ACTIVAR'. "
   "entorno='pruebas' usa la preproducción de la AEAT (las facturas NO son verificables y lo indican); "
   "entorno='produccion' emite facturas con la leyenda VERI*FACTU y exige que la instalación tenga certificado y "
   "productor configurados. Si ya está activo en pruebas, llamar con entorno='produccion' lo pasa a producción.",
   {"entorno": {"type": "string", "enum": ["pruebas", "produccion"]}, "confirmacion": {"type": "string"}},
   activar_verifactu, ["confirmacion"])
_w("enviar_verifactu", "Enviar registros Verifactu a la AEAT",
   "Envía ya los registros pendientes (normalmente se envían solos al emitir). Necesita el certificado configurado. "
   "Respeta el tiempo de espera entre envíos que marca la AEAT. Devuelve cuántos se aceptaron, con errores o "
   "rechazados; el motivo de cada rechazo está en estado_verifactu.", {}, enviar_verifactu)
_w("subsanar_verifactu", "Subsanar un registro Verifactu rechazado",
   "Genera el registro de subsanación de uno rechazado o aceptado con errores (se_puede_subsanar=true), con los datos "
   "actuales de la factura; se remite en el siguiente envío. Úsalo si el error era del programa o del envío. Si el "
   "error está en los datos de la factura (importe, cliente, NIF…), lo que procede es una factura rectificativa: "
   "explícaselo al usuario y confirma antes de subsanar.", _ID, subsanar_verifactu, ["id"])

_w("editar_gasto", "Modificar un gasto de Mis gastos",
   "Cambia fecha, importe, concepto, comercio, categoría, forma de pago, etiquetas, notas o el justificante. "
   "Para la clasificación fiscal usa clasificar_gasto.",
   {"id": {"type": "integer"}, "fecha": _DATE, "importe": {"type": "number", "exclusiveMinimum": 0},
    "concepto": {"type": "string"}, "comercio": {"type": "string"}, "nif_comercio": {"type": "string"},
    "categoria": {"type": "string"}, "forma_pago": {"type": "string"},
    "etiquetas": {"type": "array", "items": {"type": "string"}}, "notas": {"type": "string"}, **_B64},
   editar_gasto, ["id"])
_w("eliminar_gasto", "Eliminar un gasto de Mis gastos", "", _ID, eliminar_gasto, ["id"], destructive=True)
_w("importar_facturas_a_gastos", "Traer las facturas recibidas a Mis gastos",
   "Añade al registro de gastos las facturas recibidas que aún no estén.", {}, importar_facturas_a_gastos)

_r("obtener_inmueble", "Ver un inmueble en detalle",
   "Contratos, ingresos, gastos, pendientes de años anteriores y ficha de la Renta del ejercicio.",
   {"id": {"type": "integer"}, "ejercicio": {"type": "integer"}}, obtener_inmueble, ["id"])
_w("editar_ingreso_inmueble", "Modificar un ingreso de alquiler", "",
   {"id": {"type": "integer"}, "fecha": _DATE, "concepto": {"type": "string",
                                                             "enum": list(rental_rules.INCOME_CONCEPTS)},
    "importe": {"type": "number"}, "retencion": {"type": "number"}, "contrato_id": {"type": "integer"},
    "cobrado": {"type": "boolean"}, "descripcion": {"type": "string"}, **_B64}, editar_ingreso_inmueble, ["id"])
_w("editar_gasto_inmueble", "Modificar un gasto de un inmueble", "",
   {"id": {"type": "integer"}, "fecha": _DATE, "categoria": {"type": "string",
                                                             "enum": list(rental_rules.CATEGORIES)},
    "importe": {"type": "number"}, "reparto": {"type": "string", "enum": list(rental_rules.ALLOCATIONS)},
    "descripcion": {"type": "string"}, "proveedor": {"type": "string"}, "nif_proveedor": {"type": "string"}, **_B64},
   editar_gasto_inmueble, ["id"])
_w("eliminar_elemento_inmueble", "Eliminar un inmueble, contrato, ingreso o gasto",
   "Eliminar un inmueble borra también sus contratos, ingresos y gastos (los documentos se conservan).",
   {"tipo": {"type": "string", "enum": list(_RENTAL_KINDS)}, "id": {"type": "integer"}},
   eliminar_elemento_inmueble, ["tipo", "id"], destructive=True)
_w("guardar_pendiente_inmueble", "Gastos pendientes de años anteriores",
   "Intereses y reparación/conservación que excedieron los ingresos en años anteriores (se compensan en 4 años). "
   "Importe 0 lo elimina.", {"inmueble_id": {"type": "integer"}, "ejercicio_origen": {"type": "integer"},
                              "importe": {"type": "number", "minimum": 0}},
   guardar_pendiente_inmueble, ["inmueble_id", "ejercicio_origen", "importe"])

_w("guardar_datos_reta", "Guardar mis datos del RETA",
   "Alta/baja, tipo de autónomo, rendimientos previstos, base elegida, tarifa plana… y recalcula las cuotas del año.",
   {"numero_afiliacion": {"type": "string"}, "alta": _DATE, "baja": _DATE,
    "tipo": {"type": "string", "enum": list(SS_KINDS)}, "rendimientos_previstos_mes": {"type": "number"},
    "base_elegida": {"type": "number"}, "tarifa_plana_inicio": _DATE,
    "tarifa_plana_meses": {"type": "integer", "enum": [0, 12, 24]}, "pluriactividad": {"type": "boolean"},
    "domiciliada": {"type": "boolean"}, "registrar_como_gasto": {"type": "boolean"}, "notas": {"type": "string"}},
   guardar_datos_reta)
_w("generar_cuotas_ss", "Generar las cuotas previstas del año", "", {"ejercicio": {"type": "integer"}},
   generar_cuotas_ss)
_w("pagar_cuotas_vencidas_ss", "Marcar como pagadas las cuotas ya cargadas",
   "Marca pagadas las cuotas previstas cuya fecha de cargo ya pasó.", {}, pagar_cuotas_vencidas_ss)
_w("editar_pago_ss", "Modificar un pago o cuota de la Seguridad Social", "",
   {"id": {"type": "integer"}, "importe": {"type": "number"}, "base": {"type": "number"}, "fecha_cargo": _DATE,
    "descripcion": {"type": "string"}, "fecha_pago": _DATE}, editar_pago_ss, ["id"])
_w("deshacer_pago_ss", "Deshacer el pago de una cuota", "La deja como prevista.", _ID, deshacer_pago_ss, ["id"])
_w("eliminar_pago_ss", "Eliminar un movimiento de la Seguridad Social", "", _ID, eliminar_pago_ss, ["id"],
   destructive=True)
