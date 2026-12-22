"""Bio fiscal del usuario → obligaciones (modelos de la AEAT, Seguridad Social y otros).

``derive`` traduce las respuestas de la bio a los regímenes y a los indicadores
``obligado_*`` que ya usan el calendario, los modelos y los cálculos. ``obligations``
explica, modelo a modelo, si aplica y por qué.

Fuentes: Ley 35/2006 (IRPF) art. 96 y RD 439/2007 arts. 61 y 109; Ley 37/1992 (IVA)
arts. 20, 148 y 164; Orden HAC/1148/2018 y órdenes de cada modelo; RD 1065/2007 (347
y 349); Manual práctico de Renta 2025 (obligación de declarar). Sociedades: Ley 27/2014
(LIS), Ley de Sociedades de Capital y Ley 14/2013 (ver ``fiscal/sociedades.py``).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from datetime import date
from decimal import Decimal

from . import sociedades as soc
from .ccaa import CCAA, is_foral, uses_iva

SITUACIONES = {
    "autonomo": "Autónomo persona física (trabajo por mi cuenta)",
    "empresa": "Empresa (una sociedad: SL, SA, cooperativa…; la app lleva sus impuestos)",
    "atribucion": "Comunidad de bienes u otra entidad en atribución de rentas (sociedad civil sin objeto mercantil, "
                  "herencia yacente…)",
    "societario": "Autónomo societario (administrador o socio de una sociedad; aquí llevo lo mío)",
    "comunero": "Autónomo comunero (trabajo solo a través de una comunidad de bienes; aquí llevo lo mío)",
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


def _exempt_130(p) -> bool:
    """Sin pago fraccionado: 70 % de ingresos con retención (profesionales y agrarios) o la exención desde 2027."""
    return bool(p.tipo_actividad in {"profesional", "agraria"} and p.retenciones_70) or \
        soc.irpf_pf_exempt(date.today().year, p.cifra_negocios_anterior, p.renta_anterior_a_devolver)


def derive(p) -> None:
    """Aplica la bio a los regímenes y a los indicadores de obligaciones del perfil."""
    if p.situacion == "empresa":
        # Una sociedad no tiene IRPF, recargo de equivalencia ni régimen simplificado del IVA (solo personas físicas)
        p.regimen_iva = "exento" if p.actividad_exenta else "general"
        p.obligado_130 = False
        p.obligado_111 = bool(p.tiene_empleados or p.paga_profesionales or p.paga_administrador)
        p.obligado_115 = bool(p.alquila_local)
        p.obligado_349 = bool(p.operaciones_ue)
        p.obligado_347 = bool(p.operaciones_347)
        if p.irpf_default_rate is None or p.irpf_default_rate in (Decimal("15"), Decimal("7")):
            p.irpf_default_rate = Decimal("0")  # las facturas de una sociedad no llevan retención por defecto
        return
    if p.situacion == "atribucion":
        # Régimen de atribución de rentas: IVA y retenciones con su NIF; el pago fraccionado lo hace cada comunero.
        # El recargo de equivalencia y el simplificado también caben si todos los miembros son personas físicas.
        if p.actividad_exenta:
            p.regimen_iva = "exento"
        elif p.tipo_actividad == "comercio_minorista":
            p.regimen_iva = "recargo_equivalencia"
        elif p.regimen_irpf == "modulos":
            p.regimen_iva = "simplificado"
        else:
            p.regimen_iva = "general"
        p.obligado_130 = False
        p.obligado_111 = bool(p.tiene_empleados or p.paga_profesionales)
        p.obligado_115 = bool(p.alquila_local)
        p.obligado_349 = bool(p.operaciones_ue)
        p.obligado_347 = bool(p.operaciones_347)
        return
    if p.situacion == "comunero":
        p.obligado_111 = p.obligado_115 = p.obligado_349 = p.obligado_347 = False
        p.obligado_130 = p.regimen_irpf != "modulos" and not _exempt_130(p)
        return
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
    p.obligado_130 = p.regimen_irpf != "modulos" and not _exempt_130(p)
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
                       note="Para llevar también los impuestos de la sociedad, añádela en «Mis sociedades»: tendrá sus "
                            "propias facturas, modelos y contabilidad dentro de tu misma cuenta."))
        return Summary("Eres autónomo societario: la sociedad presenta sus modelos; tú, la Renta y la cuota "
                       "del RETA.", items, warn)

    if p.situacion == "comunero":
        return _comunero_obligations(p, items, warn)

    if p.situacion == "atribucion":
        return _attribution_obligations(p, ccaa, items, warn)

    if p.situacion == "empresa":
        return _company_obligations(p, ccaa, items, warn)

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
        _indirect_outside_iva(p, ccaa, add)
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
        small = p.cifra_negocios_anterior is not None and p.cifra_negocios_anterior <= Decimal("85000") \
            and p.regimen_iva == "general"
        add(Obligation("303", "IVA trimestral", "Abril, julio, octubre y enero", True,
                       f"Repercutes IVA en tus facturas (régimen {reg}): cada trimestre ingresas la diferencia "
                       "entre el IVA cobrado y el deducible.",
                       note=("Desde 2027 puedes optar por el nuevo régimen de declaración anual del IVA (volumen de "
                             "operaciones del año anterior ≤ 85.000 €): una declaración al año y tres pagos a cuenta "
                             "domiciliados en abril, julio y octubre. La opción para 2027 se ejerce en marzo de 2027 "
                             "con el 036; Hacienda aún no ha aprobado el modelo. RDL 43/2026, pendiente de "
                             "convalidación.") if small else ""))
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
        pct = soc.irpf_pf_rate(date.today().year, p.cifra_negocios_anterior, p.fecha_alta)
        add(Obligation("130", "Pago fraccionado de IRPF", "Abril, julio, octubre y enero", True,
                       f"Actividad {tipo} en estimación directa: adelantas el {pct:g} % del beneficio acumulado. {why}",
                       note="Desde 2027 (RDL 43/2026): 19 % si la cifra de negocios de tu última Renta presentada "
                            "antes del 1 de abril (para 2027, la de 2025) fue inferior a 250.000 € o si entonces aún "
                            "no ejercías la actividad; y sin pagos fraccionados si fue inferior a 85.000 € y esa "
                            "Renta salió a devolver al menos lo que pagaste a cuenta. Indica esa cifra en Mi perfil."))
    elif soc.irpf_pf_exempt(date.today().year, p.cifra_negocios_anterior, p.renta_anterior_a_devolver):
        add(Obligation("130", "Pago fraccionado de IRPF", "—", False,
                       "Exento desde 2027: la cifra de negocios de tu última Renta presentada fue inferior a "
                       "85.000 € y salió a devolver al menos lo pagado a cuenta (art. 109.2 RIRPF, RDL 43/2026)."))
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
    add(Obligation("NOM", "Nóminas, seguros sociales y registro de jornada", "Mensual", bool(p.tiene_empleados),
                   "Tienes trabajadores: nómina y recibo de salarios cada mes, seguros sociales (Sistema RED) hasta el "
                   "último día del mes siguiente y registro diario de jornada." if p.tiene_empleados else
                   "Sin trabajadores por cuenta ajena.", org="Seguridad Social / ITSS",
                   note="Todo esto se hace en «Personal y nóminas»: contratos, nóminas, seguros sociales, jornada y "
                        "finiquitos, con el 111 y el 190 automáticos."))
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

    _oss_and_foreign(p, add, warn)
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
    others = [o for o in items if o.applies and o.org not in {"AEAT", "Seguridad Social", "Seguridad Social / ITSS"}
              and (o.code.isdigit() or o.code == "IPSI")]
    headline = (f"Autónomo con actividad {tipo}: presentas " +
                ", ".join(o.code for o in items if o.applies and o.org == "AEAT" and o.code.isdigit()) +
                (" en la AEAT; " + ", ".join(("el IPSI" if o.code == "IPSI" else o.code) for o in others) + " ante "
                 + others[0].org if others else "") +
                " y pagas tu cuota de autónomo cada mes.")
    return Summary(headline, items, warn)


def _indirect_outside_iva(p, ccaa: str, add) -> None:
    """Canarias (IGIC) y Ceuta y Melilla (IPSI): el 303 y el 390 no proceden."""
    from .indirectos import CITIES, REPEP_LIMIT, is_repep

    add(Obligation("303", "IVA trimestral", "—", False, f"En {CCAA.get(ccaa)} no hay IVA: declaras el "
                   + ("IGIC ante la Agencia Tributaria Canaria." if ccaa == "CN" else "IPSI ante tu Ciudad Autónoma.")))
    add(Obligation("390", "Resumen anual de IVA", "—", False, "No procede fuera del territorio del IVA."))
    if ccaa == "CN":
        repep = is_repep(p)
        add(Obligation("420", "IGIC trimestral", "Abril, julio, octubre (1-20) y enero (1-31)", not repep,
                       "Repercutes IGIC en tus facturas (7 % general) y cada trimestre ingresas la diferencia con el "
                       "IGIC deducible." if not repep else
                       "Estás en el régimen especial del pequeño empresario o profesional: facturas sin IGIC y no "
                       "presentas el 420.", org="Agencia Tributaria Canaria",
                       note=f"Pequeño empresario: personas físicas con un volumen de operaciones del año anterior de "
                            f"hasta {REPEP_LIMIT:,.0f} € pueden facturar sin IGIC («Exención franquicia fiscal»); se "
                            "elige con el modelo 400.".replace(",", ".") if not repep else ""))
        add(Obligation("425", "Resumen anual del IGIC", "Enero", True,
                       "Resumen del año (y, en el pequeño empresario, tu volumen de operaciones).",
                       org="Agencia Tributaria Canaria"))
    else:
        city = CITIES[ccaa]
        add(Obligation("IPSI", "IPSI trimestral (operaciones interiores)",
                       f"Abril, julio y octubre (1-20) y enero (1-{city['jan_end']})", True,
                       "Repercutes IPSI en tus servicios (4 % general según la ordenanza de tu ciudad) e ingresas cada "
                       "trimestre lo repercutido; el IPSI que pagas en tus gastos no se deduce.",
                       org=city["gestor"]))


def _oss_and_foreign(p, add, warn) -> None:
    """Ventanilla única (369) y bienes o criptomonedas en el extranjero (720 y 721)."""
    from .indirectos import tax_for_profile

    if tax_for_profile(p) == "IVA":
        if p.oss_registrado:
            add(Obligation("369", "IVA de la ventanilla única (OSS)", "Trimestral (hasta fin del mes siguiente)",
                           True, "Estás dado de alta en la ventanilla única: declaras el IVA de otros países de la UE "
                           "que cobras a sus particulares (ventas a distancia y servicios electrónicos)."))
        elif p.clientes in {"particulares", "mixto"} and (p.operaciones_ue or p.tipo_actividad in
                                                          {"empresarial", "comercio_minorista"}):
            warn.append("Si vendes a distancia o prestas servicios electrónicos a particulares de otros países de la UE "
                        "y superas 10.000 € al año, esas ventas llevan el IVA del país del cliente: tendrás que darte "
                        "de alta en la ventanilla única (035) y presentar el 369. La app vigila el umbral.")
    uid = getattr(p, "user_id", None)
    if uid:
        from datetime import date as _date

        from . import extranjero

        st = extranjero.summary(uid, _date.today().year - 1)
        for model, info in st["modelos"].items():
            add(Obligation(model, "Bienes en el extranjero" if model == "720" else "Criptomonedas en el extranjero",
                           "1 de enero a 31 de marzo", info["obligado"],
                           ("Con tus datos de " + str(st["ejercicio"]) + " tienes que presentarlo: "
                            + " ".join(info["motivos"][:1])) if info["obligado"] else
                           f"Con tus datos de {st['ejercicio']} no te toca presentarlo (umbral de 50.000 € por bloque "
                           "o aumento de más de 20.000 € desde la última vez)."))


def as_dict(p) -> dict:
    from .tramites import links as _links

    s = obligations(p)
    links = _links()
    company = {}
    if p.situacion == "empresa":
        tramos, rate_text = soc.is_rates(p, date.today().year)
        company = {"forma_juridica": p.forma_juridica, "fecha_constitucion": p.fecha_constitucion.isoformat()
                   if p.fecha_constitucion else None,
                   "activo_total": float(p.activo_total) if p.activo_total is not None else None,
                   "plantilla_media": float(p.plantilla_media) if p.plantilla_media is not None else None,
                   "entidad_patrimonial": p.entidad_patrimonial, "primer_ejercicio_positivo": p.primer_ejercicio_positivo,
                   "modalidad_202": p.modalidad_202, "tamano": soc.size_label(p.cifra_negocios_anterior),
                   "tipo_impuesto_sociedades": rate_text,
                   "cuentas_anuales": soc.mercantile_size(p.activo_total, p.cifra_negocios_anterior, p.plantilla_media)}
    elif p.is_atribucion:
        company = {"forma_juridica": p.forma_juridica, "fecha_constitucion": p.fecha_constitucion.isoformat()
                   if p.fecha_constitucion else None,
                   "tributacion": "Atribución de rentas: no paga IRPF ni Sociedades; tributan sus miembros"}
    return {
        "situacion": p.situacion, "situacion_texto": SITUACIONES.get(p.situacion, ""),
        "bio": p.bio, "actividad": p.actividad, "epigrafe_iae": p.epigrafe_iae,
        "tipo_actividad": p.tipo_actividad, "clientes": p.clientes,
        "regimen_irpf": p.regimen_irpf, "regimen_iva": p.regimen_iva, "comunidad_autonoma": p.comunidad_autonoma,
        "cifra_negocios_anterior": float(p.cifra_negocios_anterior) if p.cifra_negocios_anterior is not None else None,
        **({"empresa": company} if company else {}),
        "resumen": s.headline,
        "obligaciones": [{"modelo": o.code, "nombre": o.name, "organismo": o.org, "periodicidad": o.period,
                          "aplica": o.applies, "motivo": o.reason, "nota": o.note,
                          **({"enlace_oficial": links[o.code][0], "donde": links[o.code][1]}
                             if o.applies and o.code in links else {})} for o in s.items],
        "avisos": s.warnings,
    }


# ---------------------------------------------------------------------------
# Comunidades de bienes y otras entidades en atribución de rentas, y sus comuneros
# ---------------------------------------------------------------------------
def _comunero_obligations(p, items: list, warn: list) -> Summary:
    add = items.append
    add(Obligation("036", "Declaración censal (alta y modificaciones)", "Cuando cambie algo", True,
                   "Cada comunero presenta también su alta censal, además de la de la comunidad."))
    add(Obligation("RETA", "Cuota de autónomo", "Mensual", True,
                   "Los comuneros que trabajan en el negocio de la comunidad cotizan cada uno en el RETA.",
                   org="Seguridad Social"))
    code, other = ("131", "130") if p.regimen_irpf == "modulos" else ("130", "131")
    applies = code == "131" or p.obligado_130
    add(Obligation(code, "Pago fraccionado de IRPF", "Abril, julio, octubre y enero" if applies else "—", applies,
                   "La comunidad no hace pagos fraccionados: los hace cada comunero por su participación (art. 112 "
                   "RIRPF). Si llevas la comunidad en esta cuenta, tu parte entra sola en el cálculo." if applies else
                   "Exento: al menos el 70 % de los ingresos llevó retención, o cumples la exención de 2027."))
    add(Obligation(other, "Pago fraccionado (otro método)", "—", False,
                   f"Según cómo calculas el IRPF te corresponde el {code}."))
    for c, name in (("303", "IVA trimestral"), ("390", "Resumen anual de IVA")):
        add(Obligation(c, name, "—", False, "El IVA lo presenta la comunidad con su propio NIF."))
    add(Obligation("100", "Declaración de la Renta", "Anual (abril-junio)", True,
                   "Declaras la parte de los rendimientos y retenciones que te atribuye la comunidad (coincide con su "
                   "modelo 184) y tus demás rentas."))
    return Summary("Eres autónomo comunero: la comunidad presenta el IVA, las retenciones y el 184; tú, tu cuota del "
                   "RETA, tu pago fraccionado y la Renta.", items, warn)


def _attribution_obligations(p, ccaa: str, items: list, warn: list) -> Summary:
    from .atribucion import is_legal_person

    add = items.append
    forma = soc.FORMAS_ATRIBUCION.get(p.forma_juridica or "", "Entidad en atribución de rentas")
    if is_foral(ccaa):
        warn.append(f"Domicilio fiscal en {CCAA.get(ccaa)}: la atribución de rentas, sus modelos y sus plazos son los de "
                    "la Hacienda Foral. Usa esta lista como orientación.")
    add(Obligation("036", "Declaración censal", "Alta y cada cambio", True,
                   "Alta de la entidad con su NIF, la relación de comuneros y sus porcentajes, y modificación en el plazo "
                   "de un mes cuando cambie algo. Cada comunero que ejerza la actividad presenta además el suyo."))
    add(Obligation("184", "Declaración anual de atribución de rentas", "Enero", True,
                   "Informa de la renta de la entidad y de la parte de cada comunero (art. 90 LIRPF).",
                   note="No la presentan las entidades sin actividad económica y con rentas de hasta 3.000 € al año. Un "
                        "mes después del plazo hay que notificar a cada comunero sus cifras."))
    for c, name in (("200", "Impuesto sobre Sociedades"), ("130", "Pago fraccionado de IRPF"), ("100", "Renta")):
        add(Obligation(c, name, "—", False, {
            "200": "Las entidades en atribución de rentas no tributan por el Impuesto sobre Sociedades (art. 6 LIS).",
            "130": "Lo presenta cada comunero por su participación (art. 112 RIRPF), no la entidad.",
            "100": "La entidad no presenta la Renta: cada comunero declara su parte."}[c]))
    if not uses_iva(ccaa):
        _indirect_outside_iva(p, ccaa, add)
    elif p.regimen_iva in {"exento", "recargo_equivalencia"}:
        why = ("Actividad exenta de IVA (art. 20 LIVA), como el alquiler de viviendas." if p.regimen_iva == "exento" else
               "En recargo de equivalencia el proveedor cobra el IVA más el recargo y no se presenta el 303.")
        add(Obligation("303", "IVA trimestral", "—", False, why,
                       note="Se presenta si hay adquisiciones intracomunitarias o inversión del sujeto pasivo."))
        add(Obligation("390", "Resumen anual de IVA", "—", False, "Sin 303 no hay resumen anual."))
    else:
        add(Obligation("303", "IVA trimestral", "Abril, julio, octubre y enero", True,
                       "La entidad es sujeto pasivo del IVA con su propio NIF (art. 84.Tres LIVA).",
                       note="El alquiler de locales lleva IVA; el de viviendas está exento."))
        add(Obligation("390", "Resumen anual de IVA", "Enero", True, "Resumen anual con el 303 del 4.º trimestre.",
                       note="No lo presentan quienes solo alquilan inmuebles urbanos."))
    add(Obligation("111", "Retenciones de trabajadores y profesionales", "Trimestral (1-20)", p.obligado_111,
                   "La entidad retiene en las nóminas y a los profesionales que paga." if p.obligado_111 else
                   "No paga nóminas ni a profesionales con retención."))
    add(Obligation("190", "Resumen anual de retenciones", "Enero", p.obligado_111,
                   "Resumen del 111 con cada perceptor." if p.obligado_111 else "Sin 111 no hay 190."))
    add(Obligation("115", "Retenciones por alquiler de local", "Trimestral (1-20)", p.obligado_115,
                   "La entidad alquila un local: retiene el 19 % de la renta." if p.obligado_115 else
                   "La entidad no paga el alquiler de ningún local."))
    add(Obligation("180", "Resumen anual del alquiler de local", "Enero", p.obligado_115,
                   "Resumen del 115." if p.obligado_115 else "Sin 115 no hay 180."))
    add(Obligation("349", "Operaciones intracomunitarias", "Trimestral", p.obligado_349,
                   "Opera con empresas de otros países de la UE (alta en el ROI)." if p.obligado_349 else
                   "No opera con empresas de la UE."))
    add(Obligation("347", "Operaciones con terceros", "Febrero", p.obligado_347,
                   "Algún cliente o proveedor supera 3.005,06 € en el año." if p.obligado_347 else
                   "Ningún cliente ni proveedor supera 3.005,06 € al año."))
    add(Obligation("SS", "Seguridad Social de los trabajadores", "Mensual", bool(p.tiene_empleados),
                   "Cotiza por sus trabajadores cada mes (Sistema RED)." if p.tiene_empleados else
                   "Sin trabajadores no hay cotizaciones de la entidad.", org="Seguridad Social",
                   note="Los comuneros que trabajan en el negocio cotizan cada uno en el RETA, a título personal."))
    _oss_and_foreign(p, add, warn)
    uid = getattr(p, "user_id", None)
    if uid:
        from ..tenancy import member_warnings, members_of

        mm = members_of(uid)
        warn += member_warnings(mm)
        if any(is_legal_person(m.nif) for m in mm):
            warn.append("Algún miembro es una sociedad u otra entidad: no cabe la estimación directa simplificada ni los "
                        "regímenes de IVA reservados a personas físicas (simplificado y recargo de equivalencia).")
    warn.append("Una sociedad civil con objeto mercantil (comercio, industria, servicios…) no va aquí: paga el Impuesto "
                "sobre Sociedades y se da de alta como «Empresa».")
    headline = (f"{forma}: presentas " + ", ".join(o.code for o in items if o.applies and o.code.isdigit()
                                                    and o.code != "036") +
                "; no paga IRPF ni Sociedades: cada comunero declara su parte.")
    return Summary(headline, items, warn)


# ---------------------------------------------------------------------------
# Empresa (sociedad)
# ---------------------------------------------------------------------------
def _eur(v) -> str:
    return f"{Decimal(v):,.0f} €".replace(",", ".")


def _company_obligations(p, ccaa: str, items: list, warn: list) -> Summary:
    add = items.append
    year = date.today().year
    incn = p.cifra_negocios_anterior
    tramos, rate_text = soc.is_rates(p, year)
    size = soc.size_label(incn)
    forma = soc.FORMAS_JURIDICAS.get(p.forma_juridica or "", "Sociedad")
    size_txt = {"micro": "microempresa a efectos del Impuesto sobre Sociedades (cifra de negocios < 1 M€)",
                "erd": "empresa de reducida dimensión (cifra de negocios < 10 M€)",
                "general": "empresa con cifra de negocios de 10 M€ o más",
                "desconocido": "sociedad (indica su cifra de negocios para afinar)"}[size]

    if is_foral(ccaa):
        warn.append(f"Domicilio fiscal en {CCAA.get(ccaa)}: el Impuesto sobre Sociedades se rige por la normativa "
                    "foral (otros tipos, modelos y plazos). Usa esta lista como orientación.")
    add(Obligation("036", "Declaración censal", "Alta y cada cambio", True,
                   "Alta antes de empezar (NIF definitivo, actividad, regímenes, ROI) y modificación en el mes "
                   "siguiente a cualquier cambio. En febrero, si quieres cambiar la modalidad del pago fraccionado "
                   "(modelo 202)."))
    add(Obligation("200", "Impuesto sobre Sociedades", "Julio (1-25)", True,
                   f"Toda sociedad lo presenta cada año, aunque no haya tenido actividad. {rate_text}.",
                   note="Se presenta con Sociedades WEB en los 25 días naturales siguientes a los 6 meses del cierre "
                        "(ejercicio natural: del 1 al 25 de julio). La app prepara las cifras desde tus facturas."))
    must_base = incn is not None and incn > soc.PF_BASE_MANDATORY
    if must_base:
        add(Obligation("202", "Pagos fraccionados del Impuesto sobre Sociedades", "Abril, octubre y diciembre (1-20)",
                       True, "Tu cifra de negocios supera 6 M€: pagas sobre la base imponible del año (art. 40.3 LIS) "
                             "y debes presentarlo aunque salga cero."))
    elif p.modalidad_202 == "base":
        add(Obligation("202", "Pagos fraccionados del Impuesto sobre Sociedades", "Abril, octubre y diciembre (1-20)",
                       True, "Has optado por calcularlo sobre la base imponible del año en curso (art. 40.3 LIS): pagas "
                             "si la base acumulada a marzo, septiembre o noviembre es positiva."))
    else:
        add(Obligation("202", "Pagos fraccionados del Impuesto sobre Sociedades", "Abril, octubre y diciembre (1-20)",
                       bool(p.cuota_200_positiva),
                       "Pagas el 18 % de la cuota de tu último Impuesto sobre Sociedades vencido (cuota íntegra "
                       "menos deducciones, bonificaciones y retenciones; art. 40.2 LIS)." if p.cuota_200_positiva else
                       "Tu último Impuesto sobre Sociedades no tuvo cuota positiva: con la modalidad de cuota no hay "
                       "pago fraccionado y no hace falta presentar el 202.",
                       note="Si la sociedad es nueva, no hay pago fraccionado hasta tener un 200 con cuota, salvo que "
                            "optes por la modalidad de base imponible."))

    if not uses_iva(ccaa):
        tax = "IGIC (Agencia Tributaria Canaria)" if ccaa == "CN" else "IPSI (Ciudad Autónoma)"
        add(Obligation("303", "IVA trimestral", "—", False, f"En {CCAA.get(ccaa)} no hay IVA: declaras el {tax}."))
        add(Obligation("390", "Resumen anual de IVA", "—", False, "No procede fuera del territorio del IVA."))
    elif p.regimen_iva == "exento":
        add(Obligation("303", "IVA trimestral", "—", False,
                       "Actividad exenta de IVA (art. 20 LIVA): no repercutes IVA ni presentas el 303 por ella.",
                       note="Sí lo presentas si haces adquisiciones intracomunitarias o compras con inversión del "
                            "sujeto pasivo."))
        add(Obligation("390", "Resumen anual de IVA", "—", False, "Sin 303 no hay resumen anual."))
    else:
        add(Obligation("303", "IVA trimestral", "Abril, julio, octubre y enero", True,
                       "Las sociedades tributan en el régimen general del IVA (el recargo de equivalencia y el "
                       "simplificado son solo para personas físicas)."))
        add(Obligation("390", "Resumen anual de IVA", "Enero", True, "Resumen anual con el 303 del 4.º trimestre."))
    if incn is not None and incn > soc.GRAN_EMPRESA:
        warn.append("Con más de 6.010.121,04 € de volumen de operaciones eres «gran empresa»: el IVA (303) y las "
                    "retenciones (111, 115, 123) pasan a ser mensuales y debes llevar los libros por el SII. La app "
                    "calcula periodos trimestrales: revisa estos modelos con tu asesor.")

    reasons = []
    if p.tiene_empleados:
        reasons.append("pagas nóminas")
    if p.paga_administrador:
        reasons.append(f"retribuyes al administrador (retención del {soc.admin_withholding(incn):g} %)")
    if p.paga_profesionales:
        reasons.append("pagas a profesionales con retención")
    add(Obligation("111", "Retenciones de trabajo, administradores y profesionales", "Trimestral (1-20)",
                   p.obligado_111, ("Ingresas las retenciones porque " + ", ".join(reasons) + ".") if reasons else
                   "No pagas nóminas, ni retribuyes al administrador, ni a profesionales con retención.",
                   note=("Retención del administrador: 35 %, o 19 % si la cifra de negocios del último ejercicio "
                         "cerrado fue inferior a 100.000 € (art. 101.2 LIRPF).") if p.paga_administrador else ""))
    add(Obligation("190", "Resumen anual de retenciones", "Enero", p.obligado_111,
                   "Resumen del 111 con cada perceptor." if p.obligado_111 else "Sin 111 no hay 190."))
    add(Obligation("115", "Retenciones por alquiler de local", "Trimestral (1-20)", p.obligado_115,
                   "La sociedad alquila un local u oficina: retiene el 19 % de la renta." if p.alquila_local
                   else "La sociedad no alquila locales."))
    add(Obligation("180", "Resumen anual del alquiler de local", "Enero", p.obligado_115,
                   "Resumen del 115." if p.obligado_115 else "Sin 115 no hay 180."))
    add(Obligation("123", "Retenciones de dividendos e intereses", "Trimestral (1-20)", bool(p.reparte_dividendos),
                   "Repartes dividendos o pagas intereses a socios o a terceros: retienes el 19 % e ingresas la "
                   "retención el trimestre del pago." if p.reparte_dividendos else
                   "No repartes dividendos ni pagas intereses con retención."))
    add(Obligation("193", "Resumen anual de dividendos e intereses", "Enero", bool(p.reparte_dividendos),
                   "Resumen del 123 con cada perceptor." if p.reparte_dividendos else "Sin 123 no hay 193."))
    add(Obligation("349", "Operaciones intracomunitarias", "Trimestral", p.obligado_349,
                   "Operas con empresas de otros países de la UE (alta en el ROI)." if p.operaciones_ue
                   else "No operas con empresas de la UE."))
    add(Obligation("347", "Operaciones con terceros", "Febrero", p.obligado_347,
                   "Algún cliente o proveedor supera 3.005,06 € en el año." if p.operaciones_347
                   else "Ningún cliente ni proveedor supera 3.005,06 € al año."))
    add(Obligation("232", "Operaciones vinculadas", "Noviembre", bool(p.operaciones_vinculadas),
                   "Operaciones con socios, administradores o sociedades del grupo de más de 250.000 € con la misma "
                   "persona o entidad (o más de 100.000 € en operaciones específicas): se declaran en el 232."
                   if p.operaciones_vinculadas else
                   "No tienes operaciones con personas o entidades vinculadas por encima de los umbrales.",
                   note="Las retribuciones del administrador por su cargo no cuentan como operación vinculada "
                        "(art. 18.2 LIS)." if p.operaciones_vinculadas else ""))

    # Registro Mercantil (no es la AEAT)
    if p.forma_juridica in {"sl", "sa", None, ""}:
        add(Obligation("LIBROS", "Legalización de libros", "Hasta el 30 de abril", True,
                       "Libro diario, de inventarios y cuentas anuales, de actas y de socios (o de contratos con el "
                       "socio único): se legalizan telemáticamente en los 4 meses siguientes al cierre.",
                       org="Registro Mercantil",
                       note="Lleva el libro diario en Contabilidad (PGC de pymes) y descarga allí el diario y las cuentas "
                            "anuales en PDF para legalizarlos con Legalia 2."))
        add(Obligation("CUENTAS", "Cuentas anuales: formular, aprobar y depositar", "Marzo, junio y julio", True,
                       "El administrador las formula en 3 meses (31 de marzo), la junta las aprueba en los 6 primeros "
                       "meses (30 de junio) y se depositan en el Registro Mercantil en el mes siguiente (hasta el 30 de "
                       "julio), con la declaración de titularidad real si ha cambiado.", org="Registro Mercantil",
                       note=_accounts_note(p)))
    elif p.forma_juridica == "cooperativa":
        warn.append("Las cooperativas depositan sus cuentas en el Registro de Cooperativas y tienen tipos propios en "
                    "el Impuesto sobre Sociedades (régimen fiscal de cooperativas): revísalo con tu asesor.")
    if incn is not None:
        if incn < soc.IAE_EXEMPT:
            add(Obligation("IAE", "Impuesto sobre Actividades Económicas", "—", False,
                           f"Exenta: cifra de negocios inferior a 1 M€ ({_eur(incn)}). Solo te das de alta con el 036.",
                           org="Ayuntamiento"))
        else:
            add(Obligation("IAE", "Impuesto sobre Actividades Económicas", "Anual (recibo municipal)", True,
                           "Con 1 M€ o más de cifra de negocios pagas el IAE: alta con el modelo 840 y recibo anual.",
                           org="Ayuntamiento / AEAT"))
    add(Obligation("SS", "Seguridad Social de los trabajadores", "Mensual", bool(p.tiene_empleados),
                   "Cotizas por tus trabajadores cada mes (Sistema RED: liquidación directa y RNT)."
                   if p.tiene_empleados else "Sin trabajadores no hay cotizaciones de empresa.",
                   org="Seguridad Social",
                   note="El administrador o socio con control efectivo cotiza en el RETA como autónomo societario, a "
                        "título personal."))

    if p.ejercicio_no_natural:
        warn.append("Tu ejercicio no coincide con el año natural: el 200 se presenta en los 25 días siguientes a los 6 "
                    "meses del cierre y los pagos fraccionados por la base se calculan desde el inicio del ejercicio. "
                    "El calendario de la app usa el año natural.")
    if incn is None:
        warn.append("Indica la cifra de negocios del último ejercicio cerrado: decide si aplicas los tipos de "
                    "microempresa (< 1 M€) o de reducida dimensión (< 10 M€) y la retención del administrador.")
    if p.entidad_patrimonial:
        warn.append("Entidad patrimonial (más de la mitad del activo son valores o inmuebles no afectos): no aplica "
                    "los tipos de microempresa ni de reducida dimensión, ni los incentivos de las ERD.")
    headline = (f"{forma}, {size_txt}: presentas " +
                ", ".join(o.code for o in items if o.applies and o.code.isdigit() and o.code != "036") +
                "; en el Registro Mercantil legalizas libros y depositas cuentas.")
    return Summary(headline, items, warn)


def _accounts_note(p) -> str:
    sz = soc.mercantile_size(p.activo_total, p.cifra_negocios_anterior, p.plantilla_media)
    if sz["balance_abreviado"] is None:
        return "Indica activo, cifra de negocios y plantilla media para saber qué modelo de cuentas te toca."
    parts = []
    if sz["micro_pgc"]:
        parts.append("puedes aplicar los criterios de microempresas del PGC de pymes")
    if sz["balance_abreviado"]:
        parts.append("balance y memoria abreviados")
    if sz["pyg_abreviada"]:
        parts.append("cuenta de pérdidas y ganancias abreviada")
    text = "Con tus datos: " + ", ".join(parts) + "." if parts else "Con tus datos formulas cuentas normales."
    text += " Auditoría obligatoria." if sz["auditoria"] else " Sin auditoría obligatoria."
    return text + " (La ley exige cumplir los límites dos ejercicios seguidos.)"
