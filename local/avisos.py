#!/usr/bin/env python3
"""Avisos de plazos de la instalación local.

Una vez al día (lo lanza ``gestor.py arrancar``) mira qué modelos vencen en los próximos días (2 por defecto) o han
vencido sin presentar, y qué más está pendiente y es urgente («Lo que te toca»). Los nuevos salen como notificación
del sistema con la frase que hay que decirle a Claude; Claude los lee con la herramienta ``avisos_pendientes`` al
empezar cada conversación y ofrece hacerlo (subir los gastos que falten, preparar el modelo, presentarlo).

    python local/avisos.py [--json] [--notificar] [--dias N]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from local import comun as c  # noqa: E402

ACCIONES = {
    "303": "repasar que estén todas las facturas y gastos del trimestre y preparar el 303",
    "130": "repasar ingresos y gastos del trimestre y preparar el 130",
    "111": "preparar el 111 con las retenciones de nóminas y profesionales",
    "115": "preparar el 115 con las retenciones del alquiler del local",
    "390": "preparar el resumen anual de IVA (390)",
    "347": "revisar clientes y proveedores de más de 3.005,06 € para el 347",
}


def usuario_local(app=None):
    """El usuario de esta instalación personal: el de config.json o, si no, el primer administrador activo."""
    from app.models import User

    email = (c.leer_config().get("usuario_email") or "").strip().lower()
    q = User.query.filter(User.is_active_flag.is_(True), User.owner_id.is_(None))  # las sociedades no son usuarios
    if email:
        u = q.filter(User.email == email).first()
        if u:
            return u
    return q.filter(User.role == "admin").order_by(User.id).first() or q.order_by(User.id).first()


def calcular(user, dias: int, hoy: date | None = None) -> list[dict]:
    """Modelos que vencen en ``dias`` días (o han vencido hace menos de 30 sin presentar) y tareas urgentes."""
    from app.fiscal.calendar import deadlines_between
    from app.fiscal.catalog import MODELS
    from app.fiscal.routes import deadline_status, filings_map
    from app.models import TaxProfile
    from app.todo import tasks
    from app.utils import period_label

    hoy = hoy or date.today()
    profile = TaxProfile.query.filter_by(user_id=user.id).first()
    out: list[dict] = []
    vistos = set()
    if profile is not None:
        filings = filings_map(user.id)
        for d in deadlines_between(hoy - timedelta(days=30), hoy + timedelta(days=max(dias, 0)), profile):
            st = deadline_status(d, filings, hoy)
            if st == "presentado":
                continue
            if d.model in {"720", "721"}:
                from app.fiscal.calculators import calculate

                if calculate(d.model, user.id, d.fiscal_year, "0A").box("OBLIGADO") != "SÍ":
                    continue
            restantes = (d.end - hoy).days
            if st != "vencido" and restantes > dias:
                continue
            clave = f"{d.model}-{d.fiscal_year}-{d.period}"
            vistos.add((d.model, d.fiscal_year, d.period))
            nombre = MODELS[d.model].name if d.model in MODELS else d.model
            cuando = ("vence HOY" if restantes == 0 else "vence mañana" if restantes == 1 else
                      f"vence en {restantes} días" if restantes > 1 else f"venció hace {-restantes} días")
            if st == "proximo":
                cuando += f"; se puede presentar desde el {d.start:%d/%m/%Y}"
            out.append({
                "id": clave, "tipo": "modelo", "modelo": d.model, "nombre": nombre, "ejercicio": d.fiscal_year,
                "periodo": d.period, "periodo_texto": period_label(d.period), "hasta": d.end.isoformat(),
                "dias_restantes": restantes, "estado": st, "urgente": restantes <= 2 and st != "proximo",
                "texto": f"Modelo {d.model} ({period_label(d.period)} {d.fiscal_year}): {cuando} "
                         f"(último día {d.end:%d/%m/%Y}).",
                "propuesta": "¿Quieres que " + ACCIONES.get(d.model, f"prepare el modelo {d.model}") +
                             " y te ayude a presentarlo en la Sede?",
                "herramientas": ["buscar_archivos", "registrar_factura_recibida", "calcular_modelo",
                                 "preparar_presentacion_aeat", "marcar_modelo_presentado"],
            })
    for t in tasks(user.id, hoy):
        p = t.get("params") or {}
        if t["nivel"] != "urgente" or (p.get("code"), p.get("ejercicio"), p.get("periodo")) in vistos:
            continue
        out.append({"id": "tarea-" + hashlib.sha1(t["texto"].encode()).hexdigest()[:10], "tipo": "tarea", "texto": t["texto"],
                    "urgente": True, "herramientas": [t["herramienta_mcp"]] if t.get("herramienta_mcp") else []})
    out.sort(key=lambda a: (a.get("dias_restantes", 99), a["texto"]))
    return out


def calcular_todos(user, dias: int, hoy: date | None = None) -> list[dict]:
    """Avisos de la persona y de todas sus sociedades y comunidades de bienes."""
    from app.tenancy import holder_name, holders_of

    titulares = holders_of(user)
    if len(titulares) == 1:
        return calcular(user, dias, hoy)
    out = []
    for h in titulares:
        for a in calcular(h, dias, hoy):
            out.append({**a, "id": a["id"] if h.id == user.id else f"{h.id}-{a['id']}", "titular_id": h.id,
                        "titular": holder_name(h), "texto": f"{holder_name(h)} · {a['texto']}"})
    out.sort(key=lambda a: (a.get("dias_restantes", 99), a["texto"]))
    return out


def ejecutar(notificar: bool = False, dias: int | None = None) -> dict:
    from app import create_app

    cfg = c.leer_config()
    dias = int(dias if dias is not None else (cfg.get("avisos") or {}).get("dias_antes", 2))
    app = create_app()
    with app.app_context():
        user = usuario_local(app)
        if user is None:
            return {"ok": True, "avisos": [], "notificados": 0, "mensaje": "Todavía no hay ninguna cuenta creada."}
        avisos = calcular_todos(user, dias)
    hoy = date.today().isoformat()
    est = c.leer_estado()
    hechos = {k: v for k, v in (est.get("avisos_notificados") or {}).items()
              if v >= (date.today() - timedelta(days=60)).isoformat()}
    nuevos = [a for a in avisos if hechos.get(a["id"]) != hoy]
    notificados = 0
    if notificar and nuevos:
        if len(nuevos) == 1:
            titulo, cuerpo = "Gestión Autónomos", nuevos[0]["texto"]
        else:
            titulo = f"Gestión Autónomos: {len(nuevos)} avisos"
            cuerpo = " · ".join(a["texto"] for a in nuevos[:3]) + (" …" if len(nuevos) > 3 else "")
        cuerpo += "\nPulsa para abrir la app, o dile a Claude: «Revisa mis avisos»."
        if c.notificar(titulo, cuerpo, url=c.url_base() + "/"):
            notificados = len(nuevos)
        for a in nuevos:
            hechos[a["id"]] = hoy
    c.guardar_estado({"avisos_notificados": hechos, "avisos_ultimos": avisos, "avisos_calculados": c.ahora()})
    return {"ok": True, "dias_antes": dias, "avisos": avisos, "nuevos": len(nuevos), "notificados": notificados}


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--json", action="store_true")
    p.add_argument("--notificar", action="store_true")
    p.add_argument("--dias", type=int)
    a = p.parse_args()
    res = ejecutar(a.notificar, a.dias)
    if a.json:
        print(json.dumps(res, ensure_ascii=False, default=str))
    else:
        for av in res["avisos"]:
            print("•", av["texto"])
        if not res["avisos"]:
            print(res.get("mensaje") or "Nada pendiente en los próximos días.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
