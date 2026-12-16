"""Herramientas MCP de personal: trabajadores, contratos, nóminas, seguros sociales, jornada y finiquitos."""
from __future__ import annotations

import json
from datetime import date
from decimal import Decimal

from ..accounting import engine
from ..extensions import db
from ..labor import finiquito as fin
from ..labor import irpf, payroll, service
from ..labor.params import GROUPS, params_for
from ..models import Employee, EmploymentContract, Payslip, TimeEntry
from .tools import Tool, ToolError, _abs_url, _reg

OBJ = {"type": "object", "additionalProperties": False}


def _emp(user, eid) -> Employee:
    e = Employee.query.filter_by(id=int(eid or 0), user_id=user.id).first()
    if not e:
        raise ToolError("No existe ese trabajador. Usa personal_resumen para ver los ids.")
    return e


def _contract(user, cid) -> EmploymentContract:
    c = EmploymentContract.query.filter_by(id=int(cid or 0), user_id=user.id).first()
    if not c:
        raise ToolError("No existe ese contrato.")
    return c


def _slip(user, sid) -> Payslip:
    s = Payslip.query.filter_by(id=int(sid or 0), user_id=user.id).first()
    if not s:
        raise ToolError("No existe esa nómina.")
    return s


def _wrap(fn):
    def inner(user, args):
        try:
            return fn(user, args)
        except service.LaborError as exc:
            raise ToolError(str(exc)) from exc
        except ValueError as exc:
            raise ToolError(str(exc)) from exc
    return inner


def _sync(user, year):
    try:
        engine.sync(user.id, year)
    except Exception:  # noqa: BLE001 - un ejercicio cerrado no impide guardar
        pass


def _ym(args):
    today = date.today()
    y, m = int(args.get("anio") or today.year), int(args.get("mes") or today.month)
    if not 1 <= m <= 12:
        raise ToolError("Mes no válido (1-12).")
    return y, m


# ---------------------------------------------------------------- consulta
def personal_resumen(user, args):
    emps = Employee.query.filter_by(user_id=user.id).order_by(Employee.last_names).all()
    return {**service.summary(user.id), "lista": [service.employee_dict(e) for e in emps],
            "url": _abs_url("labor.index"),
            "como_empezar": "1) trabajador_guardar con sus datos y su modelo 145; 2) contrato_guardar; "
                            "3) nominas_calcular cada mes, revisar y nomina_estado → confirmada / pagada; "
                            "4) seguros_sociales_mes para comprobar el recibo de la Seguridad Social."}


def trabajador_ver(user, args):
    e = _emp(user, args.get("id"))
    slips = Payslip.query.filter_by(employee_id=e.id).order_by(Payslip.year.desc(), Payslip.month.desc()).all()
    return {**service.employee_dict(e), "contratos": [service.contract_dict(c) for c in e.contracts],
            "nominas": [service.payslip_dict(s) for s in slips], "url": _abs_url("labor.employee", eid=e.id)}


def contrato_tipos(user, args):
    y = int(args.get("anio") or date.today().year)
    p = params_for(y)
    return {"tipos": service.CONTRACT_TYPES, "periodo_prueba": service.TRIAL_LIMITS,
            "grupos_cotizacion": GROUPS, "smi": {"anio": p.year, "mensual_14_pagas": float(p.smi_mes),
                                                 "diario": float(p.smi_dia), "anual": float(p.smi_anual)},
            "base_maxima_mes": float(p.base_max_mes), "provisional": p.provisional, "avisos": list(p.avisos),
            "fuentes": list(p.fuentes) + ["estatuto-trabajadores", "reforma-laboral-2021", "sepe-modelos-contrato"]}


def nominas_listar(user, args):
    y, m = _ym(args)
    rows = Payslip.query.filter_by(user_id=user.id, year=y, month=m).all()
    return {"anio": y, "mes": m, "nominas": [service.payslip_dict(s) for s in rows],
            "totales": {"bruto": float(sum((Decimal(s.gross) for s in rows), Decimal(0))),
                        "liquido": float(sum((Decimal(s.net) for s in rows), Decimal(0))),
                        "irpf": float(sum((Decimal(s.irpf_amount) for s in rows), Decimal(0))),
                        "coste_empresa": float(sum((Decimal(s.gross) + Decimal(s.ss_company) for s in rows), Decimal(0)))},
            "url": _abs_url("labor.payslips", anio=y, mes=m)}


def nomina_ver(user, args):
    s = _slip(user, args.get("id"))
    return {**service.payslip_dict(s, full=True), "pdf": _abs_url("labor.payslip_pdf", sid=s.id),
            "url": _abs_url("labor.payslip", sid=s.id)}


def nomina_simular(user, args):
    """Nómina de prueba sin guardar nada (p. ej. «¿cuánto me cuesta contratar a alguien por 22.000 €?»)."""
    y, m = _ym(args)
    from types import SimpleNamespace as NS

    tipo = args.get("tipo", "indefinido")
    if tipo not in service.CONTRACT_TYPES:
        raise ToolError(f"Tipo de contrato: {', '.join(service.CONTRACT_TYPES)}")
    c = NS(tipo=tipo, start_date=date(y, 1, 1), end_date=None, extinction_date=None,
           salario_bruto_anual=Decimal(str(args["salario_bruto_anual"])), num_pagas=int(args.get("num_pagas") or 14),
           pagas_prorrateadas=bool(args.get("pagas_prorrateadas")), complementos_mes=None, plus_no_salarial_mes=None,
           jornada=args.get("jornada", "completa"), horas_semana=Decimal(str(args.get("horas_semana") or 40)),
           grupo_cotizacion=int(args.get("grupo_cotizacion") or 7), atep_pct=Decimal(str(args.get("atep_pct") or "1.50")))
    e = NS(birth_date=date(int(args["anio_nacimiento"]), 1, 1) if args.get("anio_nacimiento") else None,
           situacion_familiar=int(args.get("situacion_familiar") or 3), descendientes=json.dumps(args.get("descendientes") or []),
           ascendientes="[]", discapacidad=args.get("discapacidad", ""), movilidad_geografica=False,
           prestamo_vivienda=False, pension_compensatoria=None, anualidades_alimentos=None,
           irpf_manual_pct=args.get("irpf_tipo_fijo"))
    n = payroll.compute(c, e, y, m, foral=service.is_foral(user.id))
    out = n.as_dict()
    out["coste_anual_empresa_aprox"] = float(payroll.r2(Decimal(str(out["totales"]["ss_empresa"])) * 12 +
                                                         c.salario_bruto_anual))
    out["nota"] = "Simulación: no se ha guardado nada. El coste anual es aproximado (salario + 12 meses de cuota empresa)."
    return out


def retencion_irpf_calcular(user, args):
    y = int(args.get("anio") or date.today().year)
    retrib = Decimal(str(args["retribucion_anual"]))
    cot = Decimal(str(args.get("cotizaciones_anuales") or (retrib * Decimal("0.065")).quantize(Decimal("0.01"))))
    p = irpf.Perceptor(anio_nacimiento=args.get("anio_nacimiento"), situacion=int(args.get("situacion_familiar") or 3),
                       descendientes=args.get("descendientes") or [], ascendientes=args.get("ascendientes") or [],
                       discapacidad=args.get("discapacidad", ""), movilidad_geografica=bool(args.get("movilidad_geografica")),
                       prestamo_vivienda=bool(args.get("prestamo_vivienda")),
                       pensionista=bool(args.get("pensionista")), desempleado=bool(args.get("desempleado")),
                       ceuta_melilla=bool(args.get("ceuta_melilla")))
    r = irpf.calcular(y, retrib, cot, p, contrato_inferior_anio=bool(args.get("contrato_inferior_anio")))
    return {**r.as_dict(), "fuentes": [f"algoritmo-retenciones-{min(max(y, 2026), 2027)}", "reglamento-irpf", "modelo-145"],
            "aviso": "Algoritmo estatal de la AEAT. En el País Vasco y Navarra las retenciones usan tablas forales."
            if service.is_foral(user.id) else None}


def seguros_sociales_mes(user, args):
    y, m = _ym(args)
    return {**service.ss_month(user.id, y, m), "url": _abs_url("labor.social_security", anio=y, mes=m)}


def jornada_resumen(user, args):
    y, m = _ym(args)
    return {**service.time_summary(user.id, y, m, args.get("trabajador_id")),
            "csv": _abs_url("labor.timesheet", anio=y, mes=m, formato="csv")}


def certificado_retenciones(user, args):
    e = _emp(user, args.get("trabajador_id"))
    y = int(args.get("anio") or date.today().year - 1)
    return {**service.certificate(user.id, e, y), "pdf": _abs_url("labor.certificate_pdf", eid=e.id, year=y)}


def tramites_laborales(user, args):
    return {"pasos": service.tramites(), "url": _abs_url("labor.tramites")}


# ---------------------------------------------------------------- escritura
def trabajador_guardar(user, args):
    e = _emp(user, args["id"]) if args.get("id") else None
    data = {k: v for k, v in args.items() if k != "id"}
    e = service.save_employee(user.id, data, e)
    return {"trabajador": service.employee_dict(e), "url": _abs_url("labor.employee", eid=e.id),
            "siguiente": "Crea su contrato con contrato_guardar."}


def trabajador_eliminar(user, args):
    e = _emp(user, args.get("id"))
    if Payslip.query.filter(Payslip.employee_id == e.id, Payslip.status != "borrador").first():
        raise ToolError("Tiene nóminas confirmadas: hay que conservarlas 4 años. Márcalo como inactivo "
                        "(trabajador_guardar con active=false).")
    db.session.delete(e)
    return {"eliminado": True}


def contrato_guardar(user, args):
    c = _contract(user, args["id"]) if args.get("id") else None
    e = c.employee if c else _emp(user, args.get("trabajador_id"))
    data = {k: v for k, v in args.items() if k not in ("id", "trabajador_id")}
    c, avisos = service.save_contract(user.id, e, data, c)
    return {"contrato": service.contract_dict(c), "avisos": avisos, "pdf": _abs_url("labor.contract_pdf", cid=c.id),
            "siguiente": "Da de alta al trabajador en la Seguridad Social antes de que empiece y comunica el contrato "
                         f"al SEPE con Contrat@ (código {c.clave}). Luego guarda las fechas en alta_ss y "
                         "comunicado_sepe."}


def contrato_extinguir(user, args):
    c = _contract(user, args.get("id"))
    if args.get("simular", True):
        res = fin.compute(c, service._date(args.get("fecha_baja")), args.get("causa", ""),
                          args.get("vacaciones_disfrutadas") or 0, args.get("preaviso_no_dado_dias"))
        return {"simulacion": True, "finiquito": res,
                "siguiente": "Si el usuario está de acuerdo, repite con simular=false para extinguir el contrato."}
    res = service.extinguish(user.id, c, args.get("fecha_baja"), args.get("causa", ""),
                             args.get("vacaciones_disfrutadas") or 0, args.get("preaviso_no_dado_dias"))
    return {**res, "pdf_finiquito": _abs_url("labor.finiquito_pdf", cid=c.id),
            "siguiente": "Confirma las dos nóminas, da de baja en la Seguridad Social en 3 días y envía Certific@2."}


def nominas_calcular(user, args):
    y, m = _ym(args)
    variables = {int(k): v for k, v in (args.get("variables_por_contrato") or {}).items()}
    rows = service.generate_month(user.id, y, m, variables)
    return {"nominas": [service.payslip_dict(s) for s in rows],
            "siguiente": "Revísalas con el usuario y confírmalas con nomina_estado (estado=confirmada)."}


def nomina_variables(user, args):
    s = _slip(user, args.get("id"))
    if s.status != "borrador":
        raise ToolError("Solo se recalculan nóminas en borrador (vuelve a borrador con nomina_estado).")
    v = {k: args[k] for k in ("horas_extra", "horas_extra_fm", "incentivos", "anticipo", "dias", "otros_devengos",
                              "otras_deducciones", "it_inicio", "it_fin", "it_tipo", "it_complemento_pct",
                              "it_base_reguladora_diaria") if k in args}
    finq = json.loads(s.contract.finiquito) if s.kind == "finiquito" and s.contract.finiquito else None
    s = service.generate_one(user.id, s.contract, s.year, s.month, v, kind=s.kind, finiquito=finq)
    return service.payslip_dict(s, full=True)


def nomina_estado(user, args):
    s = _slip(user, args.get("id"))
    service.set_status(s, args.get("estado", ""), args.get("fecha_pago"))
    db.session.flush()
    _sync(user, s.year)
    return {**service.payslip_dict(s), "nota": "Las nóminas confirmadas ya cuentan en la contabilidad, el 111 y el 190."}


def nomina_eliminar(user, args):
    service.delete_payslip(_slip(user, args.get("id")))
    return {"eliminada": True}


def seguros_sociales_pagado(user, args):
    y, m = _ym(args)
    row = service.mark_ss_paid(user.id, y, m, args.get("fecha_pago"), args.get("importe"), args.get("referencia"))
    db.session.flush()
    _sync(user, row.paid_date.year)
    return {"anio": y, "mes": m, "importe": float(row.amount), "fecha": row.paid_date.isoformat()}


def jornada_fichar(user, args):
    t = service.add_time_entry(user.id, _emp(user, args.get("trabajador_id")), args.get("dia"), args.get("entrada"),
                               args.get("salida"), args.get("pausa_minutos") or 0, args.get("notas"))
    return {"id": t.id, "dia": t.day.isoformat(), "horas": round(t.minutes / 60, 2)}


def jornada_borrar(user, args):
    t = TimeEntry.query.filter_by(id=int(args.get("id") or 0), user_id=user.id).first()
    if not t:
        raise ToolError("No existe ese registro de jornada.")
    db.session.delete(t)
    return {"borrado": True}


S = {"type": "string"}
N = {"type": "number"}
I = {"type": "integer"}
B = {"type": "boolean"}
YM = {"anio": I, "mes": {"type": "integer", "minimum": 1, "maximum": 12}}
FAM = {"type": "array", "items": {"type": "object"},
       "description": "[{\"anio\": 2020, \"entero\": true, \"discapacidad\": \"\"}] (ascendientes: convivencia en vez de entero)"}

_reg(Tool("personal_resumen", "Personal: resumen",
          "Trabajadores, contratos vigentes y avisos (contratos que terminan, altas o comunicaciones pendientes).",
          {**OBJ, "properties": {}}, _wrap(personal_resumen)))
_reg(Tool("trabajador_ver", "Ver trabajador", "Datos, modelo 145, contratos y nóminas de un trabajador.",
          {**OBJ, "properties": {"id": I}, "required": ["id"]}, _wrap(trabajador_ver)))
_reg(Tool("contrato_tipos", "Tipos de contrato y parámetros",
          "Modalidades de contrato (con su código SEPE y cuándo usarlas), periodo de prueba, grupos de cotización, "
          "SMI y base máxima del año.", {**OBJ, "properties": {"anio": I}}, _wrap(contrato_tipos)))
_reg(Tool("nominas_listar", "Nóminas del mes", "Nóminas de un mes con sus totales.",
          {**OBJ, "properties": YM}, _wrap(nominas_listar)))
_reg(Tool("nomina_ver", "Ver nómina", "Detalle de una nómina: devengos, deducciones, bases, cuotas de empresa, "
          "cálculo paso a paso del IRPF y enlace al recibo de salarios en PDF.",
          {**OBJ, "properties": {"id": I}, "required": ["id"]}, _wrap(nomina_ver)))
_reg(Tool("nomina_simular", "Simular una nómina",
          "Calcula una nómina sin guardar nada: neto, IRPF, cuotas y coste para la empresa de un salario.",
          {**OBJ, "properties": {**YM, "salario_bruto_anual": N, "num_pagas": I, "pagas_prorrateadas": B,
                                 "tipo": {"type": "string", "enum": list(service.CONTRACT_TYPES)},
                                 "jornada": {"type": "string", "enum": ["completa", "parcial"]}, "horas_semana": N,
                                 "grupo_cotizacion": {"type": "integer", "minimum": 1, "maximum": 11}, "atep_pct": N,
                                 "anio_nacimiento": I, "situacion_familiar": {"type": "integer", "enum": [1, 2, 3]},
                                 "descendientes": FAM, "discapacidad": {"type": "string", "enum": ["", "33", "33mov", "65"]},
                                 "irpf_tipo_fijo": N},
           "required": ["salario_bruto_anual"]}, _wrap(nomina_simular)))
_reg(Tool("retencion_irpf_calcular", "Calcular retención de IRPF",
          "Tipo de retención de un trabajador con el algoritmo oficial de la AEAT (2026 o 2027), con todos los pasos.",
          {**OBJ, "properties": {"anio": I, "retribucion_anual": N, "cotizaciones_anuales": N, "anio_nacimiento": I,
                                 "situacion_familiar": {"type": "integer", "enum": [1, 2, 3]}, "descendientes": FAM,
                                 "ascendientes": FAM, "discapacidad": {"type": "string", "enum": ["", "33", "33mov", "65"]},
                                 "movilidad_geografica": B, "prestamo_vivienda": B, "pensionista": B, "desempleado": B,
                                 "ceuta_melilla": B, "contrato_inferior_anio": B},
           "required": ["retribucion_anual"]}, _wrap(retencion_irpf_calcular)))
_reg(Tool("seguros_sociales_mes", "Seguros sociales del mes",
          "Cuotas de trabajadores y empresa del mes, plazo de pago y estado.", {**OBJ, "properties": YM},
          _wrap(seguros_sociales_mes)))
_reg(Tool("jornada_resumen", "Registro de jornada del mes", "Fichajes del mes y horas por trabajador.",
          {**OBJ, "properties": {**YM, "trabajador_id": I}}, _wrap(jornada_resumen)))
_reg(Tool("certificado_retenciones", "Certificado de retenciones",
          "Datos del certificado anual de retenciones de un trabajador y enlace al PDF.",
          {**OBJ, "properties": {"trabajador_id": I, "anio": I}, "required": ["trabajador_id"]},
          _wrap(certificado_retenciones)))
_reg(Tool("tramites_laborales", "Trámites laborales", "Qué hay que hacer antes de contratar, al contratar, cada mes, "
          "cada trimestre y al terminar un contrato, con el enlace oficial de cada trámite.",
          {**OBJ, "properties": {}}, _wrap(tramites_laborales)))

_reg(Tool("trabajador_guardar", "Guardar trabajador",
          "Crea o modifica un trabajador con sus datos y los del modelo 145 (situación familiar, hijos, "
          "ascendientes, discapacidad…). irpf_manual_pct fija un tipo (tipo voluntario o tablas forales).",
          {**OBJ, "properties": {"id": I, "first_name": S, "last_names": S, "nif": S, "naf": S, "birth_date": S,
                                 "email": S, "phone": S, "address": S, "postal_code": S, "city": S, "province": S,
                                 "iban": S, "situacion_familiar": {"type": "integer", "enum": [1, 2, 3]},
                                 "nif_conyuge": S, "discapacidad": {"type": "string", "enum": ["", "33", "33mov", "65"]},
                                 "movilidad_geografica": B, "prestamo_vivienda": B, "pension_compensatoria": N,
                                 "anualidades_alimentos": N, "descendientes": FAM, "ascendientes": FAM,
                                 "irpf_manual_pct": {"type": ["number", "null"]}, "modelo145_fecha": S, "notes": S,
                                 "active": B}}, _wrap(trabajador_guardar), write=True))
_reg(Tool("trabajador_eliminar", "Eliminar trabajador", "Borra un trabajador sin nóminas confirmadas.",
          {**OBJ, "properties": {"id": I}, "required": ["id"]}, _wrap(trabajador_eliminar), write=True,
          destructive=True))
_reg(Tool("contrato_guardar", "Guardar contrato",
          "Crea o modifica el contrato de un trabajador. Comprueba el SMI, la jornada máxima, la causa y duración "
          "de los temporales y el periodo de prueba, y asigna el código de contrato del SEPE.",
          {**OBJ, "properties": {"id": I, "trabajador_id": I, "tipo": {"type": "string", "enum": list(service.CONTRACT_TYPES)},
                                 "causa": S, "start_date": S, "end_date": S, "trial_days": I,
                                 "jornada": {"type": "string", "enum": ["completa", "parcial"]}, "horas_semana": N,
                                 "horario": S, "centro_trabajo": S, "puesto": S, "categoria": S,
                                 "grupo_cotizacion": {"type": "integer", "minimum": 1, "maximum": 11}, "convenio": S,
                                 "salario_bruto_anual": N, "num_pagas": I, "pagas_prorrateadas": B,
                                 "complementos_mes": N, "plus_no_salarial_mes": N, "vacaciones_dias": I, "atep_pct": N,
                                 "alta_ss": S, "comunicado_sepe": S}}, _wrap(contrato_guardar), write=True))
_reg(Tool("contrato_extinguir", "Extinguir contrato y calcular finiquito",
          "Calcula el finiquito (vacaciones, partes de pagas extra, indemnización exenta, preaviso). Con simular=true "
          "(por defecto) no cambia nada; con simular=false extingue el contrato y genera la nómina del mes y la de "
          "liquidación. Pide confirmación al usuario antes de simular=false.",
          {**OBJ, "properties": {"id": I, "fecha_baja": S, "causa": {"type": "string", "enum": list(fin.CAUSES)},
                                 "vacaciones_disfrutadas": N, "preaviso_no_dado_dias": I, "simular": B},
           "required": ["id", "fecha_baja", "causa"]}, _wrap(contrato_extinguir), write=True, destructive=True))
_reg(Tool("nominas_calcular", "Calcular nóminas del mes",
          "Calcula (o recalcula) en borrador las nóminas del mes de todos los contratos. variables_por_contrato: "
          "{id_contrato: {horas_extra, incentivos, dias, anticipo, otros_devengos:[{concepto, importe}], "
          "otras_deducciones:[...]}}. Las confirmadas o pagadas no se tocan.",
          {**OBJ, "properties": {**YM, "variables_por_contrato": {"type": "object"}}}, _wrap(nominas_calcular),
          write=True))
_reg(Tool("nomina_variables", "Cambiar variables de una nómina",
          "Recalcula una nómina en borrador con horas extra, incentivos, días, anticipos, otros conceptos o una baja "
          "médica (incapacidad temporal: días sin prestación, a cargo de la empresa y en pago delegado).",
          {**OBJ, "properties": {"id": I, "horas_extra": N, "horas_extra_fm": N, "incentivos": N, "anticipo": N,
                                 "dias": I, "otros_devengos": {"type": "array", "items": {"type": "object"}},
                                 "otras_deducciones": {"type": "array", "items": {"type": "object"}},
                                 "it_inicio": {"type": "string", "description": "Inicio de la baja médica (AAAA-MM-DD)"},
                                 "it_fin": {"type": "string", "description": "Fecha del alta; vacío si sigue de baja"},
                                 "it_tipo": {"type": "string", "enum": ["comun", "profesional"]},
                                 "it_complemento_pct": {"type": "number", "description": "Mejora del convenio: % hasta el que la empresa completa la prestación"},
                                 "it_base_reguladora_diaria": {"type": "number"}},
           "required": ["id"]}, _wrap(nomina_variables), write=True))
_reg(Tool("nomina_estado", "Confirmar o pagar nómina",
          "Cambia el estado de una nómina: confirmada (cuenta para contabilidad, 111, 190 y seguros sociales), "
          "pagada (con fecha) o borrador.",
          {**OBJ, "properties": {"id": I, "estado": {"type": "string", "enum": ["borrador", "confirmada", "pagada"]},
                                 "fecha_pago": S}, "required": ["id", "estado"]}, _wrap(nomina_estado), write=True))
_reg(Tool("nomina_eliminar", "Eliminar nómina", "Borra una nómina en borrador.",
          {**OBJ, "properties": {"id": I}, "required": ["id"]}, _wrap(nomina_eliminar), write=True, destructive=True))
_reg(Tool("seguros_sociales_pagado", "Registrar pago de seguros sociales",
          "Marca pagados los seguros sociales del mes (asiento 476 a 572).",
          {**OBJ, "properties": {**YM, "fecha_pago": S, "importe": N, "referencia": S}},
          _wrap(seguros_sociales_pagado), write=True))
_reg(Tool("jornada_fichar", "Fichar jornada", "Añade un registro de jornada (entrada, salida y pausa).",
          {**OBJ, "properties": {"trabajador_id": I, "dia": S, "entrada": S, "salida": S, "pausa_minutos": I, "notas": S},
           "required": ["trabajador_id", "entrada"]}, _wrap(jornada_fichar), write=True))
_reg(Tool("jornada_borrar", "Borrar fichaje", "Borra un registro de jornada.",
          {**OBJ, "properties": {"id": I}, "required": ["id"]}, _wrap(jornada_borrar), write=True, destructive=True))
