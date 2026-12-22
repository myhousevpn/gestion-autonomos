"""Territorios forales: modelos, plazos y pago fraccionado de Álava, Bizkaia, Gipuzkoa y Navarra.

Las Haciendas Forales tienen sus propios modelos y calendario. La app los muestra con el enlace oficial de cada
Hacienda y los marca como **orientativos**: cada año se publican en el calendario del contribuyente y pueden
cambiar (p. ej. Gipuzkoa sustituye el modelo 300 por el 303 desde enero de 2027, OF 418/2026).
Los cálculos de IVA de la app sirven igual (el IVA foral es el mismo impuesto con el mismo tipo), pero el
fichero de presentación es el de cada Hacienda: se presenta en su sede con los importes que da la app.
"""
from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

NAMES = {"araba": "Álava / Araba", "bizkaia": "Bizkaia", "gipuzkoa": "Gipuzkoa", "navarra": "Navarra"}
HACIENDAS = {
    "araba": ("Hacienda Foral de Álava", "https://web.araba.eus/es/hacienda"),
    "bizkaia": ("Hacienda Foral de Bizkaia", "https://www.bizkaia.eus/es/hacienda"),
    "gipuzkoa": ("Hacienda Foral de Gipuzkoa", "https://www.gipuzkoa.eus/es/web/ogasuna"),
    "navarra": ("Hacienda Foral de Navarra", "https://hacienda.navarra.es/"),
}
SOURCES = {
    "araba": ("araba-cuestiones-2026", "ticketbai-programa", "euskadi-retenciones-2026"),
    "bizkaia": ("bizkaia-calendario-2026", "bizkaia-modelos", "batuz", "euskadi-retenciones-2026"),
    "gipuzkoa": ("gipuzkoa-303-2027", "ticketbai-programa", "euskadi-retenciones-2026"),
    "navarra": ("hacienda-navarra", "navarra-f69", "navarra-130", "naticket", "navarra-sociedades"),
}


@dataclass
class ForalModel:
    code: str
    name: str
    periodicity: str  # trimestral | anual
    who: str  # todos | autonomo | empresa | empleador | alquiler | ue
    day_end: int = 25
    jan_end: int = 25
    month: int | None = None  # anuales: mes del plazo
    notes: list = field(default_factory=list)


def models(territory: str, year: int | None = None, persona_fisica: bool = True) -> list[ForalModel]:
    year = year or date.today().year
    if territory == "navarra":
        out = [ForalModel("F69", "IVA trimestral", "trimestral", "todos", 20, 30,
                          notes=["En Navarra el IVA trimestral se declara en el modelo F69."]),
               ForalModel("390", "Resumen anual del IVA (Navarra)", "anual", "todos", month=1, day_end=30),
               ForalModel("111", "Retenciones del trabajo y de profesionales", "trimestral", "empleador", 20, 20),
               ForalModel("115", "Retenciones de alquileres", "trimestral", "alquiler", 20, 20),
               ForalModel("190", "Resumen anual de retenciones", "anual", "empleador", month=1, day_end=31),
               ForalModel("180", "Resumen anual de retenciones de alquileres", "anual", "alquiler", month=1, day_end=31),
               ForalModel("347", "Operaciones con terceros", "anual", "todos", month=2, day_end=28)]
        if persona_fisica:
            out.insert(1, ForalModel("130", "Pago fraccionado del IRPF", "trimestral", "autonomo", 20, 30,
                                     notes=["El porcentaje y las reducciones de Navarra son distintos de los "
                                            "estatales: calcula el importe con el programa de Hacienda Foral."]))
            out.append(ForalModel("F90", "IRPF anual (Renta)", "anual", "autonomo", month=6, day_end=30,
                                  notes=["La campaña de Navarra suele ir de abril a junio: confirma las fechas."]))
        else:
            out.append(ForalModel("S90", "Impuesto sobre Sociedades", "anual", "empresa", month=7, day_end=25))
        return out
    iva = "303" if territory != "gipuzkoa" or year >= 2027 else "300"
    out = [ForalModel(iva, "IVA trimestral", "trimestral", "todos", 25, 30,
                      notes=["Gipuzkoa: desde enero de 2027 el modelo 303 sustituye al 300 (OF 418/2026)."]
                      if territory == "gipuzkoa" else []),
           ForalModel("390", "Resumen anual del IVA", "anual", "todos", month=1, day_end=30),
           ForalModel("110", "Retenciones del trabajo y de profesionales", "trimestral", "empleador", 25, 25),
           ForalModel("115", "Retenciones de alquileres", "trimestral", "alquiler", 25, 25),
           ForalModel("190", "Resumen anual de retenciones", "anual", "empleador", month=1, day_end=31),
           ForalModel("180", "Resumen anual de retenciones de alquileres", "anual", "alquiler", month=1, day_end=31),
           ForalModel("349", "Operaciones intracomunitarias", "trimestral", "ue", 25, 30)]
    if territory != "bizkaia":
        out.append(ForalModel("347", "Operaciones con terceros", "anual", "todos", month=2, day_end=28))
    if territory == "bizkaia":
        out.append(ForalModel("140" if persona_fisica else "240", "Libro Registro de Operaciones Económicas (LROE)",
                              "trimestral", "todos", 25, 25,
                              notes=["Con TicketBAI, las facturas emitidas ya van al LROE al enviarlas; el resto de "
                                     "apuntes (gastos, bienes de inversión) se completan en Bizkaibai."]))
    if persona_fisica:
        out.insert(1, ForalModel("130", "Pago fraccionado del IRPF", "trimestral", "autonomo", 25, 25,
                                 notes=["Importe general: 5 % del rendimiento neto de la actividad del penúltimo "
                                        "año, menos las retenciones soportadas del trimestre (hay supuestos de "
                                        "exoneración)."]))
        out.append(ForalModel("109", "IRPF anual (Renta)", "anual", "autonomo", month=6, day_end=30,
                              notes=["La campaña foral suele ir de abril a junio: confirma las fechas en tu Hacienda."]))
    else:
        out.append(ForalModel("200", "Impuesto sobre Sociedades", "anual", "empresa", month=7, day_end=25))
    return out


def _applies(m: ForalModel, profile) -> bool:
    # Una comunidad de bienes no paga IRPF ni Sociedades (tributan los comuneros); un comunero no declara el IVA
    situacion = getattr(profile, "situacion", "autonomo")
    if situacion == "atribucion" and m.who in ("autonomo", "empresa"):
        return False
    if situacion == "comunero" and m.who != "autonomo":
        return False
    if m.who in ("todos", "autonomo", "empresa"):
        return True
    if m.who == "empleador":
        return bool(getattr(profile, "tiene_empleados", False) or getattr(profile, "paga_profesionales", False)
                    or getattr(profile, "obligado_111", False))
    if m.who == "alquiler":
        return bool(getattr(profile, "alquila_local", False) or getattr(profile, "obligado_115", False))
    if m.who == "ue":
        return bool(getattr(profile, "operaciones_ue", False) or getattr(profile, "obligado_349", False))
    return True


def deadlines(territory: str, year: int, profile=None) -> list[dict]:
    """Plazos orientativos del ejercicio ``year`` (los del 4.º trimestre y los anuales caen en ``year + 1``)."""
    persona = (getattr(profile, "situacion", "autonomo") or "autonomo") not in {"empresa", "atribucion"}
    out = []
    for m in models(territory, year, persona):
        if profile is not None and not _applies(m, profile):
            continue
        if m.periodicity == "trimestral":
            for q, month in ((1, 4), (2, 7), (3, 10)):
                out.append({"modelo": m.code, "nombre": m.name, "periodo": f"{q}T {year}",
                            "inicio": date(year, month, 1), "fin": date(year, month, m.day_end), "notas": m.notes})
            out.append({"modelo": m.code, "nombre": m.name, "periodo": f"4T {year}", "inicio": date(year + 1, 1, 1),
                        "fin": date(year + 1, 1, m.jan_end), "notas": m.notes})
        else:
            y = year + 1
            last = min(m.day_end, calendar.monthrange(y, m.month)[1])
            out.append({"modelo": m.code, "nombre": m.name, "periodo": f"Anual {year}",
                        "inicio": date(y, m.month, 1), "fin": date(y, m.month, last), "notas": m.notes})
    from .calendar import next_business_day

    for d in out:
        # El plazo que termina en sábado, domingo o festivo nacional pasa al primer día hábil siguiente (los
        # festivos propios de cada territorio no se tienen en cuenta: compruébalos en el calendario foral).
        moved = next_business_day(d["fin"])
        if moved != d["fin"]:
            d["fin"] = moved
            extra = "El último día cae en sábado, domingo o festivo: pasa al siguiente día hábil."
            notes = d.get("notas")
            d["notas"] = (list(notes) + [extra]) if isinstance(notes, (list, tuple)) else \
                (f"{notes} {extra}".strip() if notes else extra)
    return sorted(out, key=lambda d: (d["fin"], d["modelo"]))


def pago_fraccionado_pv(rendimiento_penultimo, retenciones_trimestre=0) -> dict:
    """Pago fraccionado del País Vasco: 5 % del rendimiento neto del penúltimo año, menos retenciones del trimestre."""
    rn = Decimal(str(rendimiento_penultimo or 0))
    ret = Decimal(str(retenciones_trimestre or 0))
    bruto = (rn * Decimal("0.05")).quantize(Decimal("0.01"))
    return {"rendimiento_penultimo": float(rn), "cuota": float(bruto), "retenciones": float(ret),
            "a_ingresar": float(max(bruto - ret, Decimal("0"))),
            "nota": "Régimen general del pago fraccionado foral (5 % del rendimiento neto del penúltimo año). "
                    "Si el penúltimo año no tuviste actividad o estás en un supuesto especial, consulta a tu "
                    "Hacienda Foral."}


def overview(territory: str, profile=None, year: int | None = None) -> dict:
    from ..legal.sources import get

    year = year or date.today().year
    name, url = HACIENDAS[territory]
    today = date.today()
    dl = [d for d in deadlines(territory, year - 1, profile) + deadlines(territory, year, profile) if d["fin"] >= today]
    persona = (getattr(profile, "situacion", "autonomo") or "autonomo") not in {"empresa", "atribucion"}
    return {"territorio": territory, "nombre": NAMES[territory], "hacienda": name, "web": url,
            "modelos": [{"modelo": m.code, "nombre": m.name, "periodicidad": m.periodicity, "notas": m.notes}
                        for m in models(territory, year, persona) if profile is None or _applies(m, profile)],
            "proximos_plazos": [{**d, "inicio": d["inicio"].isoformat(), "fin": d["fin"].isoformat()} for d in dl[:12]],
            "retenciones_nomina": "Las retenciones de las nóminas usan las tablas forales (no el algoritmo estatal): "
                                  "escribe el tipo de cada trabajador en su ficha." if territory != "navarra" else
                                  "Navarra tiene sus propias tablas de retención: escribe el tipo de cada trabajador "
                                  "en su ficha.",
            "facturacion": "TicketBAI obligatorio: cada factura se firma, encadena y lleva QR." if territory != "navarra"
                           else "NaTicket aún no está regulado: la app guarda una huella encadenada de cada factura.",
            "aviso": "Plazos orientativos: confirma cada año en el calendario oficial de tu Hacienda Foral.",
            "fuentes": [{"id": s, "titulo": get(s).titulo, "url": get(s).url} for s in SOURCES[territory] if get(s)]}
