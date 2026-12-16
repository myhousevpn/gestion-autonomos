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
        raise ToolError("No existe ese trabajador. Usa resumen_personal para ver los ids.")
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
def resumen_personal(user, args):
    emps = Employee.query.filter_by(user_id=user.id).order_by(Employee.last_names).all()
    return {**service.summary(user.id), "lista": [service.employee_dict(e) for e in emps],
            "url": _abs_url("labor.index"),
            "como_empezar": "1) guardar_trabajador con sus datos y su modelo 145; 2) guardar_contrato_laboral; "
                            "3) calcular_nominas cada mes, revisar y cambiar_estado_nomina → confirmada / pagada; "
                            "4) seguros_sociales_trabajadores para comprobar el recibo de la Seguridad Social."}


def obtener_trabajador(user, args):
    e = _emp(user, args.get("id"))
    slips = Payslip.query.filter_by(employee_id=e.id).order_by(Payslip.year.desc(), Payslip.month.desc()).all()
    return {**service.employee_dict(e), "contratos": [service.contract_dict(c) for c in e.contracts],
            "nominas": [service.payslip_dict(s) for s in slips], "url": _abs_url("labor.employee", eid=e.id)}


def tipos_contrato_laboral(user, args):
    y = int(args.get("anio") or date.today().year)
    p = params_for(y)
    return {"tipos": service.CONTRACT_TYPES, "periodo_prueba": service.TRIAL_LIMITS,
            "grupos_cotizacion": GROUPS, "smi": {"anio": p.year, "mensual_14_pagas": float(p.smi_mes),
                                                 "diario": float(p.smi_dia), "anual": float(p.smi_anual)},
            "base_maxima_mes": float(p.base_max_mes), "provisional": p.provisional, "avisos": list(p.avisos),
            "fuentes": list(p.fuentes) + ["estatuto-trabajadores", "reforma-laboral-2021", "sepe-modelos-contrato"]}


def listar_nominas(user, args):
    y, m = _ym(args)
    rows = Payslip.query.filter_by(user_id=user.id, year=y, month=m).all()
    return {"anio": y, "mes": m, "nominas": [service.payslip_dict(s) for s in rows],
            "totales": {"bruto": float(sum((Decimal(s.gross) for s in rows), Decimal(0))),
                        "liquido": float(sum((Decimal(s.net) for s in rows), Decimal(0))),
                        "irpf": float(sum((Decimal(s.irpf_amount) for s in rows), Decimal(0))),
                        "coste_empresa": float(sum((Decimal(s.gross) + Decimal(s.ss_company) for s in rows), Decimal(0)))},
            "url": _abs_url("labor.payslips", anio=y, mes=m)}


def obtener_nomina(user, args):
    s = _slip(user, args.get("id"))
    return {**service.payslip_dict(s, full=True), "pdf": _abs_url("labor.payslip_pdf", sid=s.id),
            "descargar_pdf_con": "descargar_nomina_pdf",
            "url": _abs_url("labor.payslip", sid=s.id)}


def simular_nomina(user, args):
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


def calcular_retencion_irpf(user, args):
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


def seguros_sociales_trabajadores(user, args):
    y, m = _ym(args)
    return {**service.ss_month(user.id, y, m), "url": _abs_url("labor.social_security", anio=y, mes=m)}


def resumen_jornada(user, args):
    y, m = _ym(args)
    return {**service.time_summary(user.id, y, m, args.get("trabajador_id")),
            "csv": _abs_url("labor.timesheet", anio=y, mes=m, formato="csv")}


def certificado_retenciones(user, args):
    e = _emp(user, args.get("trabajador_id"))
    y = int(args.get("anio") or date.today().year - 1)
    return {**service.certificate(user.id, e, y), "pdf": _abs_url("labor.certificate_pdf", eid=e.id, year=y),
            "descargar_pdf_con": "descargar_certificado_retenciones_pdf"}


def tramites_laborales(user, args):
    return {"pasos": service.tramites(), "url": _abs_url("labor.tramites")}


# ---------------------------------------------------------------- escritura
EMP_PARAMS = {"nombre": "first_name", "apellidos": "last_names", "numero_afiliacion": "naf",
              "fecha_nacimiento": "birth_date", "telefono": "phone", "direccion": "address", "codigo_postal": "postal_code",
              "municipio": "city", "provincia": "province", "notas": "notes", "activo": "active",
              "irpf_tipo_fijo": "irpf_manual_pct", "fecha_modelo_145": "modelo145_fecha"}


def guardar_trabajador(user, args):
    e = _emp(user, args["id"]) if args.get("id") else None
    data = {EMP_PARAMS.get(k, k): v for k, v in args.items() if k != "id"}
    e = service.save_employee(user.id, data, e)
    return {"trabajador": service.employee_dict(e), "url": _abs_url("labor.employee", eid=e.id),
            "siguiente": "Crea su contrato con guardar_contrato_laboral."}


def eliminar_trabajador(user, args):
    e = _emp(user, args.get("id"))
    if Payslip.query.filter(Payslip.employee_id == e.id, Payslip.status != "borrador").first():
        raise ToolError("Tiene nóminas confirmadas: hay que conservarlas 4 años. Márcalo como inactivo "
                        "(guardar_trabajador con active=false).")
    db.session.delete(e)
    return {"eliminado": True}


def guardar_contrato_laboral(user, args):
    c = _contract(user, args["id"]) if args.get("id") else None
    e = c.employee if c else _emp(user, args.get("trabajador_id"))
    data = {k: v for k, v in args.items() if k not in ("id", "trabajador_id")}
    c, avisos = service.save_contract(user.id, e, data, c)
    return {"contrato": service.contract_dict(c), "avisos": avisos, "pdf": _abs_url("labor.contract_pdf", cid=c.id),
            "descargar_pdf_con": "descargar_contrato_laboral_pdf",
            "siguiente": "Da de alta al trabajador en la Seguridad Social antes de que empiece y comunica el contrato "
                         f"al SEPE con Contrat@ (código {c.clave}). Luego guarda las fechas en alta_ss y "
                         "comunicado_sepe."}


def extinguir_contrato_laboral(user, args):
    c = _contract(user, args.get("id"))
    if args.get("simular", True):
        res = fin.compute(c, service._date(args.get("fecha_baja")), args.get("causa", ""),
                          args.get("vacaciones_disfrutadas") or 0, args.get("preaviso_no_dado_dias"))
        return {"simulacion": True, "finiquito": res,
                "siguiente": "Si el usuario está de acuerdo, repite con simular=false para extinguir el contrato."}
    res = service.extinguish(user.id, c, args.get("fecha_baja"), args.get("causa", ""),
                             args.get("vacaciones_disfrutadas") or 0, args.get("preaviso_no_dado_dias"))
    return {**res, "pdf_finiquito": _abs_url("labor.finiquito_pdf", cid=c.id),
            "descargar_pdf_con": "descargar_finiquito_pdf (finiquito) y descargar_nomina_pdf (recibos)",
            "siguiente": "Confirma las dos nóminas, da de baja en la Seguridad Social en 3 días y envía Certific@2."}


def calcular_nominas(user, args):
    y, m = _ym(args)
    variables = {int(k): v for k, v in (args.get("variables_por_contrato") or {}).items()}
    rows = service.generate_month(user.id, y, m, variables)
    return {"nominas": [service.payslip_dict(s) for s in rows],
            "siguiente": "Revísalas con el usuario y confírmalas con cambiar_estado_nomina (estado=confirmada)."}


def ajustar_nomina(user, args):
    s = _slip(user, args.get("id"))
    if s.status != "borrador":
        raise ToolError("Solo se recalculan nóminas en borrador (vuelve a borrador con cambiar_estado_nomina).")
    v = {k: args[k] for k in ("horas_extra", "horas_extra_fm", "incentivos", "anticipo", "dias", "otros_devengos",
                              "otras_deducciones", "it_inicio", "it_fin", "it_tipo", "it_complemento_pct",
                              "it_base_reguladora_diaria") if k in args}
    finq = json.loads(s.contract.finiquito) if s.kind == "finiquito" and s.contract.finiquito else None
    s = service.generate_one(user.id, s.contract, s.year, s.month, v, kind=s.kind, finiquito=finq)
    return service.payslip_dict(s, full=True)


def cambiar_estado_nomina(user, args):
    s = _slip(user, args.get("id"))
    service.set_status(s, args.get("estado", ""), args.get("fecha_pago"))
    db.session.flush()
    _sync(user, s.year)
    return {**service.payslip_dict(s), "nota": "Las nóminas confirmadas ya cuentan en la contabilidad, el 111 y el 190."}


def eliminar_nomina(user, args):
    service.delete_payslip(_slip(user, args.get("id")))
    return {"eliminada": True}


def registrar_pago_seguros_sociales(user, args):
    y, m = _ym(args)
    row = service.mark_ss_paid(user.id, y, m, args.get("fecha_pago"), args.get("importe"), args.get("referencia"))
    db.session.flush()
    _sync(user, row.paid_date.year)
    return {"anio": y, "mes": m, "importe": float(row.amount), "fecha": row.paid_date.isoformat()}


def fichar_jornada(user, args):
    t = service.add_time_entry(user.id, _emp(user, args.get("trabajador_id")), args.get("dia"), args.get("entrada"),
                               args.get("salida"), args.get("pausa_minutos") or 0, args.get("notas"))
    return {"id": t.id, "dia": t.day.isoformat(), "horas": round(t.minutes / 60, 2)}


def anular_fichaje(user, args):
    t = TimeEntry.query.filter_by(id=int(args.get("id") or 0), user_id=user.id).first()
    if not t:
        raise ToolError("No existe ese registro de jornada.")
    service.void_time_entry(t, args.get("motivo"))
    return {"anulado": True, "motivo": t.void_reason,
            "nota": "El fichaje queda en el registro marcado como anulado; si hacía falta, ficha el correcto."}


# ---------------------------------------------------------------- documentos en PDF
def _pdf_out(data: bytes, filename: str, url: str) -> dict:
    from .billing_tools import _b64

    return {**_b64(data, filename, "application/pdf"), "url": url,
            "nota": "PDF completo en Base64: puedes guardarlo o adjuntarlo a un correo si el usuario lo pide."}


def _ctx(user):
    from ..models import TaxProfile, UserSettings

    return (TaxProfile.query.filter_by(user_id=user.id).first(),
            UserSettings.query.filter_by(user_id=user.id).first())


def descargar_nomina_pdf(user, args):
    from ..labor import pdfs

    s = _slip(user, args.get("id"))
    if s.status == "borrador":
        raise ToolError("La nómina está en borrador: confírmala (cambiar_estado_nomina) antes de entregar el recibo, "
                        "para que el trabajador firme la versión definitiva.")
    profile, settings = _ctx(user)
    return _pdf_out(pdfs.payslip_pdf(s, profile, settings), pdfs.payslip_filename(s),
                    _abs_url("labor.payslip_pdf", sid=s.id))


def descargar_contrato_laboral_pdf(user, args):
    from ..labor import pdfs

    c = _contract(user, args.get("id"))
    profile, settings = _ctx(user)
    return _pdf_out(pdfs.contract_pdf(c, profile, settings), pdfs.contract_filename(c),
                    _abs_url("labor.contract_pdf", cid=c.id))


def descargar_finiquito_pdf(user, args):
    from ..labor import pdfs

    c = _contract(user, args.get("id"))
    if not c.finiquito:
        raise ToolError("Ese contrato no está extinguido: calcula y confirma antes el finiquito con "
                        "extinguir_contrato_laboral.")
    profile, settings = _ctx(user)
    return _pdf_out(pdfs.finiquito_pdf(c, profile, settings), pdfs.finiquito_filename(c),
                    _abs_url("labor.finiquito_pdf", cid=c.id))


def descargar_certificado_retenciones_pdf(user, args):
    from ..labor import pdfs

    e = _emp(user, args.get("trabajador_id"))
    y = int(args.get("anio") or date.today().year - 1)
    cert = service.certificate(user.id, e, y)
    profile, settings = _ctx(user)
    return _pdf_out(pdfs.certificate_pdf(cert, profile, settings), pdfs.certificate_filename(cert),
                    _abs_url("labor.certificate_pdf", eid=e.id, year=y))


S = {"type": "string"}
N = {"type": "number"}
I = {"type": "integer"}
B = {"type": "boolean"}
YM = {"anio": I, "mes": {"type": "integer", "minimum": 1, "maximum": 12}}
FAM = {"type": "array", "items": {"type": "object"},
       "description": "Hijos y descendientes que conviven con él: [{\"anio\": 2020, \"entero\": true, \"discapacidad\": \"\"}]. "
                      "entero=false si se comparte con el otro progenitor."}
FAM_ASC = {"type": "array", "items": {"type": "object"},
           "description": "Ascendientes mayores de 65 que conviven con él: [{\"anio\": 1950, \"convivencia\": 1, "
                          "\"discapacidad\": \"\"}]; convivencia = nº de descendientes con los que viven."}
DATE = {"type": "string", "description": "Fecha AAAA-MM-DD"}


def d(schema: dict, description: str) -> dict:
    return {**schema, "description": description}

_reg(Tool("resumen_personal", "Personal: resumen",
          "Trabajadores, contratos vigentes y avisos (contratos que terminan, altas o comunicaciones pendientes).",
          {**OBJ, "properties": {}}, _wrap(resumen_personal)))
_reg(Tool("obtener_trabajador", "Ver trabajador", "Datos, modelo 145, contratos y nóminas de un trabajador.",
          {**OBJ, "properties": {"id": I}, "required": ["id"]}, _wrap(obtener_trabajador)))
_reg(Tool("tipos_contrato_laboral", "Tipos de contrato y parámetros",
          "Modalidades de contrato (con su código SEPE y cuándo usarlas), periodo de prueba, grupos de cotización, "
          "SMI y base máxima del año.", {**OBJ, "properties": {"anio": I}}, _wrap(tipos_contrato_laboral)))
_reg(Tool("listar_nominas", "Nóminas del mes", "Nóminas de un mes con sus totales.",
          {**OBJ, "properties": YM}, _wrap(listar_nominas)))
_reg(Tool("obtener_nomina", "Ver nómina", "Detalle de una nómina: devengos, deducciones, bases, cuotas de empresa, "
          "cálculo paso a paso del IRPF y enlace al recibo de salarios en PDF.",
          {**OBJ, "properties": {"id": I}, "required": ["id"]}, _wrap(obtener_nomina)))
_reg(Tool("simular_nomina", "Simular una nómina",
          "Calcula una nómina sin guardar nada: neto, IRPF, cuotas y coste para la empresa de un salario.",
          {**OBJ, "properties": {**YM, "salario_bruto_anual": N, "num_pagas": I, "pagas_prorrateadas": B,
                                 "tipo": {"type": "string", "enum": list(service.CONTRACT_TYPES)},
                                 "jornada": {"type": "string", "enum": ["completa", "parcial"]}, "horas_semana": N,
                                 "grupo_cotizacion": {"type": "integer", "minimum": 1, "maximum": 11}, "atep_pct": N,
                                 "anio_nacimiento": I, "situacion_familiar": {"type": "integer", "enum": [1, 2, 3]},
                                 "descendientes": FAM, "discapacidad": {"type": "string", "enum": ["", "33", "33mov", "65"]},
                                 "irpf_tipo_fijo": N},
           "required": ["salario_bruto_anual"]}, _wrap(simular_nomina)))
_reg(Tool("calcular_retencion_irpf", "Calcular retención de IRPF",
          "Tipo de retención de un trabajador con el algoritmo oficial de la AEAT (2026 o 2027), con todos los pasos.",
          {**OBJ, "properties": {"anio": I, "retribucion_anual": N, "cotizaciones_anuales": N, "anio_nacimiento": I,
                                 "situacion_familiar": {"type": "integer", "enum": [1, 2, 3]}, "descendientes": FAM,
                                 "ascendientes": FAM, "discapacidad": {"type": "string", "enum": ["", "33", "33mov", "65"]},
                                 "movilidad_geografica": B, "prestamo_vivienda": B, "pensionista": B, "desempleado": B,
                                 "ceuta_melilla": B, "contrato_inferior_anio": B},
           "required": ["retribucion_anual"]}, _wrap(calcular_retencion_irpf)))
_reg(Tool("seguros_sociales_trabajadores", "Seguros sociales del mes",
          "Cuotas de trabajadores y empresa del mes, plazo de pago y estado.", {**OBJ, "properties": YM},
          _wrap(seguros_sociales_trabajadores)))
_reg(Tool("resumen_jornada", "Registro de jornada del mes", "Fichajes del mes y horas por trabajador.",
          {**OBJ, "properties": {**YM, "trabajador_id": I}}, _wrap(resumen_jornada)))
_reg(Tool("certificado_retenciones", "Certificado de retenciones",
          "Datos del certificado anual de retenciones de un trabajador y enlace al PDF.",
          {**OBJ, "properties": {"trabajador_id": I, "anio": I}, "required": ["trabajador_id"]},
          _wrap(certificado_retenciones)))
_reg(Tool("tramites_laborales", "Trámites laborales", "Qué hay que hacer antes de contratar, al contratar, cada mes, "
          "cada trimestre y al terminar un contrato, con el enlace oficial de cada trámite.",
          {**OBJ, "properties": {}}, _wrap(tramites_laborales)))

_reg(Tool("guardar_trabajador", "Guardar trabajador",
          "Crea o modifica un trabajador con sus datos y los del modelo 145 (situación familiar, hijos, "
          "ascendientes, discapacidad…). irpf_manual_pct fija un tipo (tipo voluntario o tablas forales).",
          {**OBJ, "properties": {
              "id": d(I, "Id del trabajador para modificarlo; sin id se crea uno nuevo"),
              "nombre": d(S, "Nombre de pila"), "apellidos": d(S, "Apellidos"), "nif": d(S, "NIF o NIE"),
              "numero_afiliacion": d(S, "Número de afiliación a la Seguridad Social (12 dígitos)"),
              "fecha_nacimiento": DATE, "email": d(S, "Correo del trabajador"), "telefono": d(S, "Teléfono"),
              "direccion": d(S, "Domicilio"), "codigo_postal": d(S, "Código postal"), "municipio": d(S, "Municipio"),
              "provincia": d(S, "Provincia"), "iban": d(S, "Cuenta donde cobra la nómina"),
              "situacion_familiar": d({"type": "integer", "enum": [1, 2, 3]},
                                      "Modelo 145: 1 monoparental con hijos, 2 casado con cónyuge sin rentas (<1.500 €), 3 otras"),
              "nif_conyuge": d(S, "NIF del cónyuge (solo situación 2)"),
              "discapacidad": d({"type": "string", "enum": ["", "33", "33mov", "65"]},
                                "Grado de discapacidad del trabajador: vacío, 33 (33-64 %), 33mov (con movilidad reducida) o 65"),
              "movilidad_geografica": d(B, "Ha cambiado de municipio para aceptar este trabajo"),
              "prestamo_vivienda": d(B, "Paga hipoteca de vivienda habitual comprada antes de 2013"),
              "pension_compensatoria": d(N, "Pensión compensatoria al cónyuge fijada por el juez (€/año)"),
              "anualidades_alimentos": d(N, "Anualidades por alimentos a los hijos fijadas por el juez (€/año)"),
              "descendientes": FAM, "ascendientes": FAM_ASC,
              "irpf_tipo_fijo": d({"type": ["number", "null"]}, "Tipo de IRPF fijo (si el trabajador pide uno mayor o en "
                                                                "territorio foral); null vuelve al cálculo oficial"),
              "fecha_modelo_145": DATE, "notas": d(S, "Notas internas"), "activo": d(B, "false para darlo de baja en la lista")}},
          _wrap(guardar_trabajador), write=True))
_reg(Tool("eliminar_trabajador", "Eliminar trabajador", "Borra un trabajador sin nóminas confirmadas.",
          {**OBJ, "properties": {"id": I}, "required": ["id"]}, _wrap(eliminar_trabajador), write=True,
          destructive=True))
_reg(Tool("guardar_contrato_laboral", "Guardar contrato de trabajo",
          "Crea o modifica el contrato de trabajo de un trabajador (no confundir con guardar_contrato_alquiler). "
          "Comprueba el SMI, la jornada máxima, la causa y duración de los temporales y el periodo de prueba, y "
          "asigna el código de contrato del SEPE. Mira antes tipos_contrato_laboral si dudas qué modalidad usar.",
          {**OBJ, "properties": {
              "id": d(I, "Id del contrato para modificarlo; sin id se crea"),
              "trabajador_id": d(I, "Trabajador (obligatorio al crear)"),
              "tipo": d({"type": "string", "enum": list(service.CONTRACT_TYPES)}, "Modalidad del contrato"),
              "causa": d(S, "Temporales: causa concreta que justifica la temporalidad (obligatoria). Sustitución: a "
                            "quién sustituye y por qué"),
              "inicio": DATE, "fin": d(DATE, "Fecha de fin (obligatoria en el temporal por producción)"),
              "periodo_prueba_dias": d(I, "Días de prueba (máximo legal 6 meses técnicos titulados, 2 meses resto)"),
              "jornada": d({"type": "string", "enum": ["completa", "parcial"]}, "Tipo de jornada"),
              "horas_semana": d(N, "Horas semanales (40 a jornada completa)"),
              "horario": d(S, "Horario de trabajo, en texto"), "centro_trabajo": d(S, "Dirección del centro de trabajo"),
              "puesto": d(S, "Puesto"), "categoria": d(S, "Categoría profesional según el convenio"),
              "grupo_cotizacion": d({"type": "integer", "minimum": 1, "maximum": 11},
                                    "Grupo de cotización a la Seguridad Social (1 ingenieros … 7 auxiliares administrativos, "
                                    "8-11 oficiales y peones con base diaria); ver tipos_contrato_laboral"),
              "convenio": d(S, "Nombre del convenio colectivo aplicable"),
              "salario_bruto_anual": d(N, "Salario bruto anual en euros (sin complementos)"),
              "num_pagas": d(I, "Pagas al año (12 a 16; normalmente 14)"),
              "pagas_prorrateadas": d(B, "true si las pagas extra se cobran repartidas cada mes"),
              "complementos_mes": d(N, "Complementos salariales fijos al mes (€)"),
              "plus_no_salarial_mes": d(N, "Dietas o plus de transporte exentos al mes (€)"),
              "vacaciones_dias": d(I, "Días naturales de vacaciones al año (mínimo 30)"),
              "atep_pct": d(N, "Tipo de accidentes de trabajo (%): 1,50 en oficinas; si no, el de la tarifa de la LGSS"),
              "alta_ss": d(DATE, "Fecha del alta en la Seguridad Social"),
              "comunicado_sepe": d(DATE, "Fecha de comunicación del contrato al SEPE (Contrat@)")}},
          _wrap(guardar_contrato_laboral), write=True))
_reg(Tool("extinguir_contrato_laboral", "Extinguir contrato y calcular finiquito",
          "Calcula el finiquito (vacaciones, partes de pagas extra, indemnización exenta, preaviso). Con simular=true "
          "(por defecto) no cambia nada; con simular=false extingue el contrato y genera la nómina del mes y la de "
          "liquidación. Pide confirmación al usuario antes de simular=false.",
          {**OBJ, "properties": {"id": I, "fecha_baja": S, "causa": {"type": "string", "enum": list(fin.CAUSES)},
                                 "vacaciones_disfrutadas": N, "preaviso_no_dado_dias": I, "simular": B},
           "required": ["id", "fecha_baja", "causa"]}, _wrap(extinguir_contrato_laboral), write=True, destructive=True))
_reg(Tool("calcular_nominas", "Calcular nóminas del mes",
          "Calcula (o recalcula) en borrador las nóminas del mes de todos los contratos. variables_por_contrato: "
          "{id_contrato: {horas_extra, incentivos, dias, anticipo, otros_devengos:[{concepto, importe}], "
          "otras_deducciones:[...]}}. Las confirmadas o pagadas no se tocan.",
          {**OBJ, "properties": {**YM, "variables_por_contrato": {"type": "object"}}}, _wrap(calcular_nominas),
          write=True))
_reg(Tool("ajustar_nomina", "Cambiar variables de una nómina",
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
           "required": ["id"]}, _wrap(ajustar_nomina), write=True))
_reg(Tool("cambiar_estado_nomina", "Confirmar o pagar nómina",
          "Cambia el estado de una nómina: confirmada (cuenta para contabilidad, 111, 190 y seguros sociales), "
          "pagada (con fecha) o borrador.",
          {**OBJ, "properties": {"id": I, "estado": {"type": "string", "enum": ["borrador", "confirmada", "pagada"]},
                                 "fecha_pago": S}, "required": ["id", "estado"]}, _wrap(cambiar_estado_nomina), write=True))
_reg(Tool("eliminar_nomina", "Eliminar nómina", "Borra una nómina en borrador.",
          {**OBJ, "properties": {"id": I}, "required": ["id"]}, _wrap(eliminar_nomina), write=True, destructive=True))
_reg(Tool("registrar_pago_seguros_sociales", "Registrar pago de seguros sociales",
          "Marca pagados los seguros sociales del mes (asiento 476 a 572).",
          {**OBJ, "properties": {**YM, "fecha_pago": S, "importe": N, "referencia": S}},
          _wrap(registrar_pago_seguros_sociales), write=True))
_reg(Tool("fichar_jornada", "Fichar jornada", "Añade un registro de jornada (entrada, salida y pausa).",
          {**OBJ, "properties": {"trabajador_id": I, "dia": S, "entrada": S, "salida": S, "pausa_minutos": I, "notas": S},
           "required": ["trabajador_id", "entrada"]}, _wrap(fichar_jornada), write=True))
_reg(Tool("anular_fichaje", "Anular un fichaje",
          "Anula un fichaje equivocado. No se borra: queda marcado como anulado con su motivo, porque el registro de "
          "jornada debe ser fiable (art. 34.9 ET). Después ficha el correcto con fichar_jornada.",
          {**OBJ, "properties": {"id": d(I, "Id del fichaje (lo da resumen_jornada)"),
                                 "motivo": d(S, "Por qué se anula, p. ej. «hora de salida equivocada»")},
           "required": ["id", "motivo"]}, _wrap(anular_fichaje), write=True, destructive=True))

_reg(Tool("descargar_nomina_pdf", "Descargar el recibo de salarios en PDF",
          "Devuelve en Base64 el recibo de salarios oficial (Orden ESS/2098/2014) de una nómina confirmada o pagada, "
          "o el de liquidación si es un finiquito, listo para que lo firme el trabajador o para adjuntarlo a un correo.",
          {**OBJ, "properties": {"id": d(I, "Nómina (id de listar_nominas u obtener_trabajador)")}, "required": ["id"]},
          _wrap(descargar_nomina_pdf)))
_reg(Tool("descargar_contrato_laboral_pdf", "Descargar el contrato de trabajo en PDF",
          "Devuelve en Base64 el contrato de trabajo con el contenido del art. 8.5 del Estatuto de los Trabajadores, "
          "para firmarlo por duplicado.",
          {**OBJ, "properties": {"id": d(I, "Contrato de trabajo (id de obtener_trabajador)")}, "required": ["id"]},
          _wrap(descargar_contrato_laboral_pdf)))
_reg(Tool("descargar_finiquito_pdf", "Descargar el documento de finiquito en PDF",
          "Devuelve en Base64 el documento de liquidación y finiquito de un contrato ya extinguido, con el detalle "
          "de vacaciones, pagas extra, preaviso e indemnización.",
          {**OBJ, "properties": {"id": d(I, "Contrato de trabajo extinguido")}, "required": ["id"]},
          _wrap(descargar_finiquito_pdf)))
_reg(Tool("descargar_certificado_retenciones_pdf", "Descargar el certificado de retenciones en PDF",
          "Devuelve en Base64 el certificado anual de retenciones e ingresos a cuenta de un trabajador (art. 108.3 "
          "RIRPF), con los mismos datos que el modelo 190. Hay que entregárselo antes de la campaña de la Renta.",
          {**OBJ, "properties": {"trabajador_id": d(I, "Trabajador (id de resumen_personal)"),
                                 "anio": d(I, "Ejercicio (por defecto, el año pasado)")},
           "required": ["trabajador_id"]}, _wrap(descargar_certificado_retenciones_pdf)))
