"""Bio fiscal del usuario → obligaciones (modelos de la AEAT, Seguridad Social y otros).

``derive`` traduce las respuestas de la bio a los regímenes y a los indicadores
``obligado_*`` que ya usan el calendario, los modelos y los cálculos. ``obligations``
explica, modelo a modelo, si aplica y por qué.

Fuentes: Ley 35/2006 (IRPF) art. 96 y RD 439/2007 arts. 61 y 109; Ley 37/1992 (IVA)
arts. 20, 148 y 164; Orden HAC/1148/2018 y órdenes de cada modelo; RD 1065/2007 (347
y 349); Manual práctico de Renta 2025 (obligación de declarar).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .ccaa import CCAA, is_foral, uses_iva

SITUACIONES = {
    "autonomo": "Autónomo persona física (trabajo por mi cuenta)",
    "societario": "Autónomo societario (administrador o socio de una sociedad)",
    "no_autonomo": "No soy autónomo",
}
SITUACIONES_LABORALES = {
    "asalariado": "Trabajo por cuenta ajena", "pensionista": "Pensionista", "desempleado": "En desempleo",
    "estudiante": "Estudiante", "otro": "Otra situación",
}
TIPOS_ACTIVIDAD = {
    "profesional": ("Profesional", "Servicios de una profesión: diseño, programación, consultoría, abogacía, "
                                   "arquitectura, psicología, formación… (sección 2.ª del IAE)."),
    "empresarial": ("Empresarial", "Comercio mayorista, hostelería, fabricación, transporte, reformas, "
                                   "e-commerce, servicios no profesionales… (sección 1.ª del IAE)."),
    "comercio_minorista": ("Comercio minorista", "Vendes a consumidores productos que no transformas (tienda, "
                                                 "puesto de mercado…). Persona física → recargo de equivalencia."),
    "agraria": ("Agrícola, ganadera o forestal", "Explotación agraria (puede aplicar el régimen especial del IVA)."),
}
CLIENTES = {"empresas": "Sobre todo empresas y autónomos", "particulares": "Sobre todo particulares",
            "mixto": "Mezcla de empresas y particulares"}


@dataclass
class Obligation:
    code: str
    name: str
    period: str
    applies: bool
    reason: str
    org: str = "AEAT"
    note: str = ""


@dataclass
class Summary:
    headline: str
    items: list[Obligation] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def applicable(self) -> list[Obligation]:
        return [o for o in self.items if o.applies]

    @property
    def not_applicable(self) -> list[Obligation]:
        return [o for o in self.items if not o.applies]


def derive(p) -> None:
    """Aplica la bio a los regímenes y a los indicadores de obligaciones del perfil."""
    if not p.is_autonomo:
        p.obligado_130 = p.obligado_111 = p.obligado_115 = p.obligado_349 = p.obligado_347 = False
        return
    if p.actividad_exenta:
        p.regimen_iva = "exento"
    elif p.tipo_actividad == "comercio_minorista":
        p.regimen_iva = "recargo_equivalencia"
    elif p.regimen_irpf == "modulos":
        p.regimen_iva = "simplificado"
    else:
        p.regimen_iva = "general"
    exempt_130 = p.tipo_actividad in {"profesional", "agraria"} and p.retenciones_70
    p.obligado_130 = p.regimen_irpf != "modulos" and not exempt_130
    p.obligado_111 = bool(p.tiene_empleados or p.paga_profesionales)
    p.obligado_115 = bool(p.alquila_local)
    p.obligado_349 = bool(p.operaciones_ue)
    p.obligado_347 = bool(p.operaciones_347)


def obligations(p) -> Summary:
    ccaa = p.comunidad_autonoma or "MD"
    items: list[Obligation] = []
    warn: list[str] = []
    add = items.append

    if is_foral(ccaa):
        warn.append(f"Tu domicilio fiscal está en {CCAA.get(ccaa)}: IRPF e IVA se presentan ante la Hacienda Foral, "
                    "con sus propios modelos y plazos. Usa esta lista como orientación.")

    if p.situacion == "no_autonomo":
        lab = SITUACIONES_LABORALES.get(p.situacion_laboral or "", "")
        add(Obligation("100", "Declaración de la Renta", "Anual (abril-junio)", True,
                       "Obligatoria si superas los límites: más de 22.000 € de rendimientos del trabajo de un "
                       "pagador, o más de 15.876 € si tienes varios pagadores y el segundo y siguientes suman más "
                       "de 1.500 €; también, entre otros casos, si cobraste el Ingreso Mínimo Vital. Si no estás "
                       "obligado, preséntala igualmente cuando te salga a devolver.",
                       note="La app te sirve para tus gastos personales, tus inmuebles alquilados y tus "
                            "deducciones de la Renta."))
        if p.trabaja_por_cuenta_ajena or p.situacion_laboral == "asalariado":
            add(Obligation("RETA", "Seguridad Social", "—", False,
                           "Como trabajador por cuenta ajena cotiza tu empresa; no tienes cuotas de autónomo.",
                           org="Seguridad Social"))
        headline = "No eres autónomo" + (f" ({lab.lower()})" if lab else "") + \
                   ": tu obligación principal con Hacienda es la Renta."
        return Summary(headline, items, warn)

    if p.situacion == "societario":
        add(Obligation("RETA", "Cuota de autónomo societario", "Mensual", True,
                       "Como administrador o socio con control efectivo de la sociedad cotizas en el RETA "
                       "(base mínima propia de los societarios).", org="Seguridad Social"))
        add(Obligation("100", "Declaración de la Renta", "Anual (abril-junio)", True,
                       "Declaras tu sueldo o tus rendimientos de la sociedad y tus demás rentas."))
        add(Obligation("SL", "Modelos de la sociedad", "Trimestral y anual", False,
                       "IVA (303/390), retenciones (111/115/190/180), Impuesto sobre Sociedades (200/202), 347, "
                       "349… los presenta la sociedad con su propio NIF, no tú como persona física.",
                       note="Esta app está pensada para personas físicas: no gestiona la contabilidad de la "
                            "sociedad."))
        return Summary("Eres autónomo societario: la sociedad presenta sus modelos; tú, la Renta y la cuota "
                       "del RETA.", items, warn)

    # Autónomo persona física ----------------------------------------------------
    tipo = TIPOS_ACTIVIDAD.get(p.tipo_actividad, TIPOS_ACTIVIDAD["profesional"])[0].lower()
    add(Obligation("036", "Declaración censal (alta y modificaciones)", "Cuando cambie algo", True,
                   "Alta antes de empezar y modificación cuando cambien tu actividad, tu domicilio, tus "
                   "regímenes, el alta en el ROI o la apertura de un local; baja al cesar."))
    add(Obligation("RETA", "Cuota de autónomo", "Mensual", True,
                   "Alta en el RETA antes de empezar; cuota mensual según tus rendimientos netos.",
                   org="Seguridad Social"))

    # IVA
    if not uses_iva(ccaa):
        tax = "IGIC (modelos 420/425 ante la Agencia Tributaria Canaria)" if ccaa == "CN" else \
            "IPSI ante la Ciudad Autónoma"
        add(Obligation("303", "IVA trimestral", "—", False, f"En {CCAA.get(ccaa)} no hay IVA: declaras el {tax}."))
        add(Obligation("390", "Resumen anual de IVA", "—", False, "No procede fuera del territorio del IVA."))
    elif p.regimen_iva == "exento":
        add(Obligation("303", "IVA trimestral", "—", False,
                       "Tu actividad está exenta de IVA (art. 20 Ley del IVA: sanidad, educación, seguros, "
                       "finanzas…): no repercutes IVA ni presentas el 303 por ella.",
                       note="Si compras servicios a empresas de la UE o fuera de ella con inversión del sujeto "
                            "pasivo, debes presentar el 303 de ese trimestre."))
        add(Obligation("390", "Resumen anual de IVA", "—", False, "Sin 303 no hay resumen anual."))
    elif p.regimen_iva == "recargo_equivalencia":
        add(Obligation("303", "IVA trimestral", "—", False,
                       "En recargo de equivalencia tu proveedor te cobra el IVA más el recargo y no presentas 303 "
                       "por esa actividad.",
                       note="Excepciones: adquisiciones intracomunitarias o inversión del sujeto pasivo."))
        add(Obligation("390", "Resumen anual de IVA", "—", False, "Sin 303 no hay resumen anual."))
    else:
        reg = "simplificado (módulos)" if p.regimen_iva == "simplificado" else "general"
        add(Obligation("303", "IVA trimestral", "Abril, julio, octubre y enero", True,
                       f"Repercutes IVA en tus facturas (régimen {reg}): cada trimestre ingresas la diferencia "
                       "entre el IVA cobrado y el deducible."))
        add(Obligation("390", "Resumen anual de IVA", "Enero", True,
                       "Resumen informativo del IVA del año, junto con el 303 del 4.º trimestre.",
                       note="No lo presentan quienes solo alquilan inmuebles urbanos o solo están en el régimen "
                            "simplificado, ni los inscritos en el SII."))

    # IRPF a cuenta
    if p.regimen_irpf == "modulos":
        add(Obligation("131", "Pago fraccionado (módulos)", "Abril, julio, octubre y enero", True,
                       "Tributas en estimación objetiva: pagas a cuenta según los módulos de tu actividad."))
        add(Obligation("130", "Pago fraccionado (estimación directa)", "—", False, "Estás en módulos: usas el 131."))
    elif p.obligado_130:
        why = ("Como actividad empresarial no puedes acogerte a la exención del 70 %." if p.tipo_actividad in
               {"empresarial", "comercio_minorista"} else
               "Menos del 70 % de tus ingresos del año pasado llevó retención.")
        add(Obligation("130", "Pago fraccionado de IRPF", "Abril, julio, octubre y enero", True,
                       f"Actividad {tipo} en estimación directa: adelantas el 20 % del beneficio acumulado. {why}"))
    else:
        add(Obligation("130", "Pago fraccionado de IRPF", "—", False,
                       "Exento: al menos el 70 % de tus ingresos profesionales del año anterior llevó retención "
                       "(art. 109 del Reglamento del IRPF). Revísalo cada año; si empiezas, se mira el trimestre."))

    # Retenciones
    reasons = []
    if p.tiene_empleados:
        reasons.append("pagas nóminas")
    if p.paga_profesionales:
        reasons.append("pagas a profesionales con retención (gestor, abogado, freelance…)")
    add(Obligation("111", "Retenciones de trabajadores y profesionales", "Trimestral (1-20 del mes siguiente)",
                   p.obligado_111, ("Ingresas las retenciones que practicas porque " + " y ".join(reasons) + ".")
                   if reasons else "No tienes empleados ni pagas a profesionales con retención."))
    add(Obligation("190", "Resumen anual de retenciones", "Enero", p.obligado_111,
                   "Resumen del 111 con el detalle de cada perceptor." if p.obligado_111 else "Sin 111 no hay 190."))
    add(Obligation("115", "Retenciones por alquiler de local", "Trimestral (1-20 del mes siguiente)",
                   p.obligado_115, "Alquilas un local u oficina para tu actividad: retienes el 19 % de la renta e "
                   "ingresas la retención." if p.alquila_local else "No alquilas un local para tu actividad.",
                   note="No hay retención si el arrendador te acredita que está exonerado o si la renta anual al "
                        "mismo arrendador no supera 900 €." if p.alquila_local else ""))
    add(Obligation("180", "Resumen anual del alquiler de local", "Enero", p.obligado_115,
                   "Resumen del 115 con los datos del arrendador." if p.obligado_115 else "Sin 115 no hay 180."))

    # Informativas
    add(Obligation("349", "Operaciones intracomunitarias", "Trimestral o mensual", p.obligado_349,
                   "Vendes o compras a empresas de otros países de la UE: necesitas el alta en el ROI (036) y "
                   "declaras esas operaciones." if p.operaciones_ue else "No operas con empresas de la UE."))
    add(Obligation("347", "Operaciones con terceros", "Febrero", p.obligado_347,
                   "Declaras a cada cliente o proveedor con quien superas 3.005,06 € en el año (IVA incluido)."
                   if p.operaciones_347 else "Ningún cliente ni proveedor supera 3.005,06 € al año."))
    add(Obligation("100", "Declaración de la Renta", "Anual (abril-junio)", True,
                   "Todos los autónomos que han estado de alta en el año están obligados: declaras el rendimiento "
                   "de la actividad y tus demás rentas."))

    if p.operaciones_fuera_ue:
        warn.append("Operas con clientes o proveedores de fuera de la UE: las exportaciones de bienes van con DUA y "
                    "los servicios suelen no llevar IVA español (revisa las reglas de localización).")
    if p.tipo_actividad == "profesional" and p.clientes in {"empresas", "mixto"}:
        warn.append("A tus clientes empresas o autónomos debes aplicarles retención de IRPF en la factura (15 %, o "
                    "7 % el año de alta y los dos siguientes).")
    if p.tipo_actividad == "agraria":
        warn.append("Las actividades agrarias pueden acogerse al régimen especial de agricultura, ganadería y "
                    "pesca del IVA (sin 303, con compensación a tanto alzado): revísalo con tu asesor.")
    if p.tipo_actividad == "comercio_minorista" and p.regimen_irpf != "modulos":
        warn.append("En recargo de equivalencia no deduces el IVA soportado: es más coste de tus compras.")
    headline = (f"Autónomo con actividad {tipo}: presentas " +
                ", ".join(o.code for o in items if o.applies and o.org == "AEAT" and o.code.isdigit()) +
                " y pagas tu cuota de autónomo cada mes.")
    return Summary(headline, items, warn)


def as_dict(p) -> dict:
    s = obligations(p)
    return {
        "situacion": p.situacion, "situacion_texto": SITUACIONES.get(p.situacion, ""),
        "bio": p.bio, "actividad": p.actividad, "epigrafe_iae": p.epigrafe_iae,
        "tipo_actividad": p.tipo_actividad, "clientes": p.clientes,
        "regimen_irpf": p.regimen_irpf, "regimen_iva": p.regimen_iva, "comunidad_autonoma": p.comunidad_autonoma,
        "resumen": s.headline,
        "obligaciones": [{"modelo": o.code, "nombre": o.name, "organismo": o.org, "periodicidad": o.period,
                          "aplica": o.applies, "motivo": o.reason, "nota": o.note} for o in s.items],
        "avisos": s.warnings,
    }
