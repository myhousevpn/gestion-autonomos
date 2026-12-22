"""Lógica de personal: trabajadores, contratos, nóminas, seguros sociales, registro de jornada y finiquitos.

La web y el MCP llaman a estas funciones; ninguna presenta nada a la Seguridad Social, al SEPE ni a Hacienda:
preparan los datos, los documentos y el paso a paso con el enlace oficial.
"""
from __future__ import annotations

import calendar
import json
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal as D

from ..extensions import db
from ..models import (EmploymentContract, Employee, Payslip, PayrollSSPayment, TaxProfile, TimeEntry, money)
from . import finiquito as fin
from . import payroll
from .params import GROUPS, params_for
from .params import _BY_YEAR as _PARAM_YEARS

ZERO = D("0")

CONTRACT_TYPES = {
    "indefinido": {
        "nombre": "Indefinido ordinario", "claves": {"completa": "100", "parcial": "200"}, "temporal": False,
        "duracion": "Sin fecha de fin.",
        "descripcion": "El contrato normal desde la reforma laboral de 2021. Úsalo siempre que el trabajo sea estable.",
    },
    "fijo_discontinuo": {
        "nombre": "Fijo discontinuo", "claves": {"completa": "300", "parcial": "300"}, "temporal": False,
        "duracion": "Indefinido, con periodos de actividad y llamamientos por escrito.",
        "descripcion": "Para trabajos de temporada o intermitentes que se repiten cada año (art. 16 ET).",
    },
    "temporal_produccion": {
        "nombre": "Temporal por circunstancias de la producción", "claves": {"completa": "402", "parcial": "502"},
        "temporal": True,
        "duracion": "Máximo 6 meses (hasta 1 año si lo amplía el convenio); o 90 días al año para situaciones "
                    "ocasionales previsibles.",
        "descripcion": "Solo para un aumento puntual e imprevisible del trabajo. Hay que escribir la causa concreta y "
                       "su relación con la duración (art. 15.2 ET).",
    },
    "sustitucion": {
        "nombre": "Sustitución de persona trabajadora", "claves": {"completa": "410", "parcial": "510"},
        "temporal": True,
        "duracion": "Mientras dure la ausencia de la persona sustituida (o 3 meses para cubrir una vacante en "
                    "selección).",
        "descripcion": "Para sustituir a alguien con derecho a reserva de puesto (baja, permiso…). Indica a quién "
                       "sustituye y el motivo (art. 15.3 ET).",
    },
    "formacion_alternancia": {
        "nombre": "Formación en alternancia", "claves": {"completa": "421", "parcial": "421"}, "temporal": True,
        "duracion": "Entre 3 meses y 2 años.",
        "descripcion": "Compatibiliza trabajo y estudios (FP, universidad o certificados). Necesita un plan "
                       "formativo y tutor (art. 11.2 ET).",
    },
    "practica_profesional": {
        "nombre": "Práctica profesional", "claves": {"completa": "420", "parcial": "520"}, "temporal": True,
        "duracion": "Entre 6 meses y 1 año, dentro de los 3 años siguientes al título.",
        "descripcion": "Para dar la primera experiencia a alguien con título reciente (art. 11.3 ET).",
    },
}

TRIAL_LIMITS = "Periodo de prueba máximo (art. 14 ET, salvo convenio): 6 meses para técnicos titulados, 2 meses para " \
               "el resto (3 meses en empresas de menos de 25 trabajadores) y 1 mes en contratos temporales de hasta " \
               "6 meses."


class LaborError(ValueError):
    pass


def _d(v, default=None):
    if v in (None, ""):
        return default
    try:
        return D(str(v).replace(",", "."))
    except Exception as exc:  # noqa: BLE001
        raise LaborError(f"Importe no válido: {v!r}") from exc


def _date(v, default=None):
    if v in (None, ""):
        return default
    if isinstance(v, date):
        return v
    try:
        return datetime.strptime(str(v)[:10], "%Y-%m-%d").date()
    except ValueError:
        try:
            return datetime.strptime(str(v)[:10], "%d/%m/%Y").date()
        except ValueError as exc:
            raise LaborError(f"Fecha no válida: {v!r} (usa AAAA-MM-DD)") from exc


def is_foral(user_id: int) -> bool:
    p = TaxProfile.query.filter_by(user_id=user_id).first()
    return bool(p and (p.territorio or "comun") != "comun")


# ---------------------------------------------------------------------------
# Trabajadores
# ---------------------------------------------------------------------------
EMPLOYEE_FIELDS = ("first_name", "last_names", "nif", "naf", "email", "phone", "address", "postal_code", "city",
                   "province", "iban", "nif_conyuge", "discapacidad", "notes")


def employee_dict(e: Employee) -> dict:
    c = e.current_contract
    return {"id": e.id, "nombre": e.full_name, "nombre_pila": e.first_name, "apellidos": e.last_names, "nif": e.nif,
            "naf": e.naf, "fecha_nacimiento": e.birth_date.isoformat() if e.birth_date else None, "email": e.email,
            "telefono": e.phone, "direccion": e.address, "cp": e.postal_code, "ciudad": e.city,
            "provincia": e.province, "iban": e.iban, "activo": e.active,
            "modelo_145": {"situacion_familiar": e.situacion_familiar, "nif_conyuge": e.nif_conyuge,
                           "discapacidad": e.discapacidad or "", "movilidad_geografica": e.movilidad_geografica,
                           "prestamo_vivienda": e.prestamo_vivienda,
                           "pension_compensatoria": float(e.pension_compensatoria or 0),
                           "anualidades_alimentos": float(e.anualidades_alimentos or 0),
                           "descendientes": json.loads(e.descendientes or "[]"),
                           "ascendientes": json.loads(e.ascendientes or "[]"),
                           "fecha": e.modelo145_fecha.isoformat() if e.modelo145_fecha else None},
            "irpf_tipo_fijo": float(e.irpf_manual_pct) if e.irpf_manual_pct is not None else None,
            "contrato_vigente": contract_dict(c) if c else None}


def save_employee(user_id: int, data: dict, employee: Employee | None = None) -> Employee:
    from ..contacts.routes import validate_spanish_nif as valid_nif

    e = employee or Employee(user_id=user_id)
    for f in EMPLOYEE_FIELDS:
        if f in data:
            setattr(e, f, (str(data[f]).strip() or None) if data[f] is not None else None)
    if "nombre" in data and not data.get("first_name"):
        e.first_name = str(data["nombre"]).strip()
    if "apellidos" in data:
        e.last_names = str(data["apellidos"]).strip()
    if not (e.first_name and e.last_names and e.nif):
        raise LaborError("Faltan el nombre, los apellidos o el NIF/NIE del trabajador.")
    e.nif = e.nif.upper().replace(" ", "").replace("-", "")
    if not valid_nif(e.nif):
        raise LaborError(f"El NIF/NIE {e.nif} no es válido.")
    if "birth_date" in data or "fecha_nacimiento" in data:
        e.birth_date = _date(data.get("birth_date") or data.get("fecha_nacimiento"))
    if "situacion_familiar" in data:
        sf = int(data["situacion_familiar"] or 3)
        if sf not in (1, 2, 3):
            raise LaborError("Situación familiar: 1 (monoparental), 2 (cónyuge a cargo) o 3 (otras).")
        e.situacion_familiar = sf
    if e.discapacidad not in (None, "", "33", "33mov", "65"):
        raise LaborError("Discapacidad: vacío, 33, 33mov o 65.")
    for b in ("movilidad_geografica", "prestamo_vivienda", "active"):
        if b in data:
            setattr(e, b, str(data[b]).lower() in ("1", "true", "on", "si", "sí", "yes"))
    for f in ("pension_compensatoria", "anualidades_alimentos"):
        if f in data:
            setattr(e, f, _d(data[f]))
    if "irpf_manual_pct" in data or "irpf_tipo_fijo" in data:
        v = _d(data.get("irpf_manual_pct", data.get("irpf_tipo_fijo")))
        if v is not None and not ZERO <= v <= D("47"):
            raise LaborError("El tipo de IRPF fijo debe estar entre 0 y 47 %.")
        e.irpf_manual_pct = v
    for f in ("descendientes", "ascendientes"):
        if f in data:
            v = data[f]
            if isinstance(v, str):
                v = json.loads(v or "[]")
            if not isinstance(v, list):
                raise LaborError(f"{f}: debe ser una lista.")
            for item in v:
                if not isinstance(item, dict) or not str(item.get("anio", "")).isdigit():
                    raise LaborError(f"{f}: cada elemento necesita el año de nacimiento («anio»).")
            setattr(e, f, json.dumps(v, ensure_ascii=False))
    if "modelo145_fecha" in data:
        e.modelo145_fecha = _date(data["modelo145_fecha"])
    if e.iban:
        e.iban = e.iban.replace(" ", "").upper()
    if not employee:
        db.session.add(e)
    db.session.flush()
    return e


# ---------------------------------------------------------------------------
# Contratos
# ---------------------------------------------------------------------------
def contract_dict(c: EmploymentContract) -> dict:
    t = CONTRACT_TYPES.get(c.tipo, {})
    return {"id": c.id, "trabajador_id": c.employee_id, "trabajador": c.employee.full_name if c.employee else None,
            "tipo": c.tipo, "tipo_texto": t.get("nombre", c.tipo), "clave_sepe": c.clave, "causa": c.causa,
            "inicio": c.start_date.isoformat(), "fin": c.end_date.isoformat() if c.end_date else None,
            "periodo_prueba_dias": c.trial_days, "jornada": c.jornada, "horas_semana": float(c.horas_semana or 0),
            "horario": c.horario, "centro_trabajo": c.centro_trabajo, "puesto": c.puesto, "categoria": c.categoria,
            "grupo_cotizacion": c.grupo_cotizacion, "grupo_texto": GROUPS.get(c.grupo_cotizacion),
            "convenio": c.convenio, "salario_bruto_anual": float(c.salario_bruto_anual),
            "num_pagas": c.num_pagas, "pagas_prorrateadas": c.pagas_prorrateadas,
            "complementos_mes": float(c.complementos_mes or 0), "plus_no_salarial_mes": float(c.plus_no_salarial_mes or 0),
            "vacaciones_dias": c.vacaciones_dias, "atep_pct": float(c.atep_pct or 0), "estado": c.status,
            "fecha_baja": c.extinction_date.isoformat() if c.extinction_date else None,
            "causa_baja": c.extinction_cause,
            "comunicado_sepe": c.communicated_at.isoformat() if c.communicated_at else None,
            "alta_ss": c.ss_alta_at.isoformat() if c.ss_alta_at else None,
            "finiquito": json.loads(c.finiquito) if c.finiquito else None}


def validate_contract(c: EmploymentContract, p=None) -> list[str]:
    """Errores que impiden guardar y avisos legales."""
    avisos = []
    if c.tipo not in CONTRACT_TYPES:
        raise LaborError(f"Tipo de contrato desconocido: {c.tipo}. Usa uno de: {', '.join(CONTRACT_TYPES)}")
    t = CONTRACT_TYPES[c.tipo]
    if c.jornada not in ("completa", "parcial"):
        raise LaborError("Jornada: completa o parcial.")
    if c.grupo_cotizacion not in GROUPS:
        raise LaborError("Grupo de cotización: del 1 al 11.")
    if not c.salario_bruto_anual or D(c.salario_bruto_anual) <= 0:
        raise LaborError("Indica el salario bruto anual.")
    if c.num_pagas not in (12, 13, 14, 15, 16):
        raise LaborError("Número de pagas: entre 12 y 16.")
    if c.end_date and c.end_date < c.start_date:
        raise LaborError("La fecha de fin es anterior a la de inicio.")
    horas = D(c.horas_semana or 0)
    if c.jornada == "completa" and horas > 40:
        raise LaborError("La jornada ordinaria máxima es de 40 horas semanales de promedio (art. 34 ET).")
    if c.jornada == "parcial" and not ZERO < horas < 40:
        raise LaborError("A tiempo parcial, indica las horas semanales (menos de las de un trabajador a tiempo completo).")
    if t["temporal"]:
        if c.tipo != "formacion_alternancia" and not (c.causa or "").strip():
            raise LaborError("Un contrato temporal necesita la causa concreta que lo justifica (art. 15 ET).")
        if c.tipo == "temporal_produccion" and c.end_date and (c.end_date - c.start_date).days > 366:
            raise LaborError("El contrato por circunstancias de la producción no puede durar más de 1 año (art. 15.2 ET).")
        if c.tipo == "temporal_produccion" and c.end_date and (c.end_date - c.start_date).days > 183:
            avisos.append("Más de 6 meses solo es legal si tu convenio sectorial lo amplía (hasta 1 año).")
        if c.tipo == "temporal_produccion" and not c.end_date:
            raise LaborError("Indica la fecha de fin del contrato temporal.")
    p = p or params_for(c.start_date.year)
    anual = D(c.salario_bruto_anual) + D(c.complementos_mes or 0) * 12
    if c.jornada == "completa" and anual < p.smi_anual:
        raise LaborError(f"El salario anual ({anual} €) es inferior al SMI de {p.year} ({p.smi_anual} €).")
    if c.jornada == "parcial":
        minimo = p.smi_anual * horas / D(40)
        if anual < minimo:
            raise LaborError(f"Para {horas} h/semana el mínimo es {money(minimo)} €/año (SMI proporcional).")
    if c.trial_days and c.trial_days > 180:
        raise LaborError("El periodo de prueba no puede pasar de 6 meses (art. 14 ET).")
    if c.trial_days and t["temporal"] and c.end_date and (c.end_date - c.start_date).days <= 183 and c.trial_days > 31:
        raise LaborError("En contratos temporales de hasta 6 meses el periodo de prueba máximo es de 1 mes.")
    if (c.vacaciones_dias or 0) < 30:
        raise LaborError("Las vacaciones mínimas son 30 días naturales al año (art. 38 ET).")
    if not c.convenio:
        avisos.append("Indica el convenio colectivo aplicable: fija el salario mínimo de cada categoría, las pagas, "
                      "la jornada y los pluses. La app no conoce las tablas de cada convenio.")
    return avisos


CONTRACT_FIELDS = {"tipo": str, "causa": str, "jornada": str, "horario": str, "centro_trabajo": str, "puesto": str,
                   "categoria": str, "convenio": str, "notes": str}


def save_contract(user_id: int, employee: Employee, data: dict, contract: EmploymentContract | None = None):
    c = contract or EmploymentContract(user_id=user_id, employee_id=employee.id)
    if c.status == "extinguido":
        raise LaborError("Este contrato ya está extinguido: no se puede modificar.")
    for f in CONTRACT_FIELDS:
        if f in data:
            setattr(c, f, (str(data[f]).strip() or None) if data[f] is not None else None)
    c.tipo = c.tipo or "indefinido"
    c.jornada = c.jornada or "completa"
    if "start_date" in data or "inicio" in data:
        c.start_date = _date(data.get("start_date") or data.get("inicio"))
    if "end_date" in data or "fin" in data:
        c.end_date = _date(data.get("end_date") or data.get("fin"))
    if not c.start_date:
        raise LaborError("Indica la fecha de inicio.")
    for f, alias in (("trial_days", "periodo_prueba_dias"), ("grupo_cotizacion", None), ("num_pagas", None),
                     ("vacaciones_dias", None)):
        if f in data or (alias and alias in data):
            v = data.get(f, data.get(alias))
            setattr(c, f, int(v) if str(v or "").strip() else None)
    for f in ("horas_semana", "salario_bruto_anual", "complementos_mes", "plus_no_salarial_mes", "atep_pct"):
        if f in data:
            setattr(c, f, _d(data[f]))
    if "pagas_prorrateadas" in data:
        c.pagas_prorrateadas = str(data["pagas_prorrateadas"]).lower() in ("1", "true", "on", "si", "sí", "yes")
    c.grupo_cotizacion = c.grupo_cotizacion or 7
    c.num_pagas = c.num_pagas or 14
    c.vacaciones_dias = c.vacaciones_dias or 30
    if c.horas_semana is None:
        c.horas_semana = D("40") if c.jornada == "completa" else None
    if c.atep_pct is None:
        c.atep_pct = params_for(c.start_date.year).atep_oficina
    if c.pagas_prorrateadas is None:
        c.pagas_prorrateadas = False
    avisos = validate_contract(c)
    c.clave = CONTRACT_TYPES[c.tipo]["claves"][c.jornada]
    for f, alias in (("communicated_at", "comunicado_sepe"), ("ss_alta_at", "alta_ss")):
        if f in data or alias in data:
            setattr(c, f, _date(data.get(f) or data.get(alias)))
    if not contract:
        db.session.add(c)
    profile = TaxProfile.query.filter_by(user_id=user_id).first()
    if profile and not profile.tiene_empleados:
        # Con un contrato ya hay que presentar 111 y 190 y pagar seguros sociales: se refleja en la bio fiscal
        profile.tiene_empleados = True
        profile.obligado_111 = True
        avisos.append("He marcado en tu perfil que tienes trabajadores: ahora te tocan el 111, el 190 y los seguros "
                      "sociales.")
    db.session.flush()
    return c, avisos


def extinguish(user_id: int, c: EmploymentContract, end, cause: str, vacaciones_disfrutadas=0,
               preaviso_no_dado_dias=None) -> dict:
    end = _date(end)
    if c.status == "extinguido":
        raise LaborError("El contrato ya está extinguido.")
    res = fin.compute(c, end, cause, vacaciones_disfrutadas, preaviso_no_dado_dias)
    c.extinction_date, c.extinction_cause, c.status = end, cause, "extinguido"
    c.finiquito = json.dumps(res, ensure_ascii=False)
    db.session.flush()
    monthly = generate_one(user_id, c, end.year, end.month)
    slip = generate_one(user_id, c, end.year, end.month, kind="finiquito", finiquito=res)
    return {"finiquito": res, "nomina_mes": payslip_dict(monthly) if monthly else None,
            "nomina_finiquito": payslip_dict(slip) if slip else None}


# ---------------------------------------------------------------------------
# Nóminas
# ---------------------------------------------------------------------------
def payslip_dict(s: Payslip, full: bool = False) -> dict:
    d = {"id": s.id, "trabajador_id": s.employee_id, "trabajador": s.employee.full_name if s.employee else None,
         "contrato_id": s.contract_id, "anio": s.year, "mes": s.month, "tipo": s.kind, "estado": s.status,
         "devengado": float(s.gross), "base_irpf": float(s.taxable), "liquido": float(s.net),
         "irpf_pct": float(s.irpf_pct), "irpf": float(s.irpf_amount), "ss_trabajador": float(s.ss_worker),
         "ss_empresa": float(s.ss_company), "indemnizacion": float(s.indemnizacion),
         "base_cc": float(s.bccc), "base_cp": float(s.bccp),
         "coste_empresa": float(D(s.gross) + D(s.ss_company)),
         "fecha_pago": s.paid_date.isoformat() if s.paid_date else None}
    if full:
        d["detalle"] = json.loads(s.result)
        d["variables"] = json.loads(s.variables or "{}")
    return d


def _overlaps(c: EmploymentContract, year: int, month: int) -> bool:
    a, b = payroll.month_bounds(year, month)
    end = c.extinction_date or c.end_date
    return c.start_date <= b and (end is None or end >= a)


def _previous(user_id: int, c: EmploymentContract, year: int, month: int) -> dict:
    rows = Payslip.query.filter(Payslip.contract_id == c.id, Payslip.year == year, Payslip.month < month,
                                Payslip.status != "borrador").all()
    return {"percibido": sum((D(s.taxable) for s in rows), ZERO), "retenido": sum((D(s.irpf_amount) for s in rows), ZERO)}


def generate_one(user_id: int, c: EmploymentContract, year: int, month: int, variables: dict | None = None,
                 kind: str = "mensual", finiquito: dict | None = None) -> Payslip | None:
    if kind == "mensual" and not _overlaps(c, year, month):
        return None
    s = Payslip.query.filter_by(contract_id=c.id, year=year, month=month, kind=kind).first()
    if s and s.status != "borrador":
        return s  # confirmada o pagada: no se toca
    if variables is None and s and s.variables:
        variables = json.loads(s.variables)
    v = dict(variables or {})
    if kind == "finiquito":
        v = {}
    prev = _previous(user_id, c, year, month)
    n = payroll.compute(c, c.employee, year, month, v, foral=is_foral(user_id),
                        previous=prev if prev["percibido"] else None, finiquito=finiquito)
    s = s or Payslip(user_id=user_id, employee_id=c.employee_id, contract_id=c.id, year=year, month=month, kind=kind)
    s.variables = json.dumps(v, ensure_ascii=False, default=str)
    s.result = json.dumps(n.as_dict(), ensure_ascii=False, default=lambda o: float(o) if isinstance(o, D) else str(o))
    s.gross, s.taxable, s.net = n.devengado, n.base_irpf, n.liquido
    s.irpf_pct, s.irpf_amount = n.irpf_pct, n.irpf_importe
    s.ss_worker, s.ss_company, s.indemnizacion = n.ss_trabajador, n.ss_empresa, n.indemnizacion
    s.bccc, s.bccp = n.bccc, n.bccp
    if not s.id:
        db.session.add(s)
    db.session.flush()
    return s


FIRST_PAYROLL_YEAR = min(_PARAM_YEARS)  # primer año con parámetros oficiales de cotización en la app


def generate_month(user_id: int, year: int, month: int, variables_by_contract: dict | None = None) -> list[Payslip]:
    if not 1 <= month <= 12:
        raise LaborError("Mes no válido.")
    if year < FIRST_PAYROLL_YEAR:
        # Los tipos, las bases y el algoritmo de retenciones de años anteriores no están en la app: calcularlas con
        # los valores de otro año daría nóminas incorrectas.
        raise LaborError(f"La aplicación calcula nóminas desde {FIRST_PAYROLL_YEAR}: no tiene los tipos de cotización "
                         f"ni las tablas de retención de {year}.")
    out = []
    contracts = EmploymentContract.query.filter_by(user_id=user_id).all()
    for c in contracts:
        if c.status == "extinguido" and c.extinction_date and (c.extinction_date.year, c.extinction_date.month) < (year, month):
            continue
        s = generate_one(user_id, c, year, month, (variables_by_contract or {}).get(c.id))
        if s:
            out.append(s)
    return out


def set_status(s: Payslip, status: str, paid_date=None) -> Payslip:
    order = {"borrador": 0, "confirmada": 1, "pagada": 2}
    if status not in order:
        raise LaborError("Estado: borrador, confirmada o pagada.")
    if status == "borrador" and s.status == "pagada":
        raise LaborError("Una nómina pagada no puede volver a borrador. Anula el pago primero (estado confirmada).")
    if status == "borrador" and s.status == "confirmada":
        # Se puede corregir mientras no se hayan liquidado sus seguros sociales (el mes siguiente al de la nómina).
        limit_y, limit_m = (s.year + 1, 1) if s.month == 12 else (s.year, s.month + 1)
        today = date.today()
        if (today.year, today.month) > (limit_y, limit_m):
            raise LaborError("Esta nómina es de un mes ya liquidado en los seguros sociales: no puede volver a "
                             "borrador (hay que conservarla 4 años). Si tiene un error, regularízalo en la nómina "
                             "siguiente.")
    if status in ("confirmada", "pagada") and s.status == "borrador" and is_foral(s.user_id) \
            and s.employee.irpf_manual_pct is None:
        raise LaborError(f"Tu empresa tributa en territorio foral: antes de confirmar, escribe en la ficha de "
                         f"{s.employee.full_name} el tipo de IRPF que le corresponde según las tablas de tu Hacienda "
                         "Foral (campo «tipo de IRPF fijo»). Sin él la nómina saldría sin retención.")
    s.status = status
    s.paid_date = (_date(paid_date) or date.today()) if status == "pagada" else None
    db.session.flush()
    return s


def employee_delete_blocker(e) -> str | None:
    """Por qué no se puede borrar un trabajador (None = se puede): su documentación se conserva 4 años."""
    if Payslip.query.filter(Payslip.employee_id == e.id, Payslip.status != "borrador").first():
        return ("Tiene nóminas confirmadas: no se puede borrar (hay que conservarlas 4 años, art. 21 LISOS). "
                "Márcalo como inactivo.")
    if TimeEntry.query.filter_by(employee_id=e.id).first():
        return ("Tiene registro de jornada: no se puede borrar (hay que conservarlo 4 años, art. 34.9 ET). "
                "Márcalo como inactivo.")
    return None


def delete_payslip(s: Payslip) -> None:
    if s.status != "borrador":
        raise LaborError("Solo se pueden borrar nóminas en borrador.")
    db.session.delete(s)
    db.session.flush()


def posted_payslips(user_id: int, start: date, end: date):
    rows = Payslip.query.filter(Payslip.user_id == user_id, Payslip.status != "borrador").all()
    return [s for s in rows if start <= s.period_date <= end]


# ---------------------------------------------------------------------------
# Seguros sociales (RLC/RNT del mes)
# ---------------------------------------------------------------------------
def ss_due_date(year: int, month: int) -> date:
    y, m = (year + 1, 1) if month == 12 else (year, month + 1)
    return date(y, m, calendar.monthrange(y, m)[1])


def ss_month(user_id: int, year: int, month: int) -> dict:
    rows = [s for s in Payslip.query.filter_by(user_id=user_id, year=year, month=month).all()]
    confirmed = [s for s in rows if s.status != "borrador"]
    worker = sum((D(s.ss_worker) for s in confirmed), ZERO)
    company = sum((D(s.ss_company) for s in confirmed), ZERO)
    delegated = pago_delegado(confirmed)
    paid = PayrollSSPayment.query.filter_by(user_id=user_id, year=year, month=month).first()
    p = TaxProfile.query.filter_by(user_id=user_id).first()
    detalle = []
    for s in confirmed:
        det = json.loads(s.result)
        detalle.append({"trabajador": s.employee.full_name, "tipo": s.kind, "base_cc": float(s.bccc),
                        "base_cp": float(s.bccp), "trabajador_cuota": float(s.ss_worker),
                        "empresa_cuota": float(s.ss_company),
                        "lineas_empresa": [ln for ln in det["lineas"] if ln["tipo"] == "empresa"]})
    return {"anio": year, "mes": month, "ccc": p.ccc if p else None, "trabajadores": len({s.employee_id for s in confirmed}),
            "borradores": len(rows) - len(confirmed),
            "cuota_trabajadores": float(money(worker)), "cuota_empresa": float(money(company)),
            "cuotas": float(money(worker + company)), "pago_delegado": float(money(delegated)),
            "total": float(money(worker + company - delegated)), "vence": ss_due_date(year, month).isoformat(),
            "pagado": {"fecha": paid.paid_date.isoformat(), "importe": float(paid.amount), "referencia": paid.reference}
            if paid else None,
            "detalle": detalle,
            "como_pagar": "La liquidación se calcula en el Sistema RED / SILTRA (liquidación directa): la Seguridad "
                          "Social genera el recibo con las bases que le comunicas y lo cobra por domiciliación el "
                          "último día hábil del mes siguiente. Compara su importe con este resumen.",
            "fuentes": ["sistema-red", "lgss", "reglamento-cotizacion"]}


def pago_delegado(slips) -> D:
    """Prestaciones de IT adelantadas por la empresa (se compensan en la liquidación de cuotas)."""
    total = ZERO
    for s in slips:
        total += D(str(json.loads(s.result)["totales"].get("pago_delegado", 0)))
    return money(total)


def mark_ss_paid(user_id: int, year: int, month: int, paid_date=None, amount=None, reference=None) -> PayrollSSPayment:
    info = ss_month(user_id, year, month)
    if not info["total"] and amount in (None, ""):
        raise LaborError("No hay nóminas confirmadas en ese mes.")
    row = PayrollSSPayment.query.filter_by(user_id=user_id, year=year, month=month).first() or \
        PayrollSSPayment(user_id=user_id, year=year, month=month)
    row.amount = _d(amount, D(str(info["total"])))
    row.paid_date = _date(paid_date) or date.today()
    row.reference = reference
    if not row.id:
        db.session.add(row)
    db.session.flush()
    return row


# ---------------------------------------------------------------------------
# Hacienda: 111, 190 y certificado de retenciones
# ---------------------------------------------------------------------------
def withholdings(user_id: int, start: date, end: date):
    """Perceptores, percepciones sujetas e IRPF retenido de las nóminas confirmadas del periodo (111)."""
    rows = posted_payslips(user_id, start, end)
    if not rows:
        return None
    base = sum((D(s.taxable) for s in rows), ZERO)
    ret = sum((D(s.irpf_amount) for s in rows), ZERO)
    return len({s.employee_id for s in rows}), money(base), money(ret), len(rows)


def _ages(items, year):
    return [(year - int(x["anio"])) for x in items]


def annual_by_employee(user_id: int, year: int) -> list[dict]:
    """Datos de cada trabajador para el modelo 190 (clave A y L.05) y su certificado de retenciones."""
    by = defaultdict(list)
    for s in posted_payslips(user_id, date(year, 1, 1), date(year, 12, 31)):
        by[s.employee_id].append(s)
    out = []
    for eid, slips in by.items():
        e = db.session.get(Employee, eid)
        base = sum((D(s.taxable) for s in slips), ZERO)
        ret = sum((D(s.irpf_amount) for s in slips), ZERO)
        ss = sum((D(s.ss_worker) for s in slips), ZERO)
        exenta = ZERO
        for s in slips:
            det = json.loads(s.result)
            exenta += sum((D(str(ln["importe"])) for ln in det["lineas"]
                           if ln["tipo"] == "devengo" and not ln["tributa"] and "Indemnización" in ln["concepto"]), ZERO)
        contracts = {s.contract for s in slips}
        temporal_corto = any(c.tipo in payroll.TEMPORAL and c.end_date and (c.end_date - c.start_date).days < 365
                             for c in contracts)
        desc = json.loads(e.descendientes or "[]")
        asc = json.loads(e.ascendientes or "[]")

        def count(items, cond):
            sel = [x for x in items if cond(x)]
            return len(sel), len([x for x in sel if x.get("entero", True) and int(x.get("convivencia", 1) or 1) == 1])
        d3 = count(desc, lambda x: year - int(x["anio"]) < 3)
        dr = count(desc, lambda x: year - int(x["anio"]) >= 3)
        dd33 = count(desc, lambda x: x.get("discapacidad") == "33")
        ddmr = count(desc, lambda x: x.get("discapacidad") == "33mov")
        dd65 = count(desc, lambda x: x.get("discapacidad") == "65")
        a = count(asc, lambda x: year - int(x["anio"]) < 75)
        a75 = count(asc, lambda x: year - int(x["anio"]) >= 75)
        ad33 = count(asc, lambda x: x.get("discapacidad") == "33")
        admr = count(asc, lambda x: x.get("discapacidad") == "33mov")
        ad65 = count(asc, lambda x: x.get("discapacidad") == "65")
        hijos = sorted(desc, key=lambda x: int(x["anio"]))[:3]
        tres = [(1 if h.get("entero", True) else 2) for h in hijos] + [0, 0, 0]
        adicionales = {
            "da_anio": e.birth_date.year if e.birth_date else 0, "da_situacion": e.situacion_familiar or 3,
            "da_nif_conyuge": (e.nif_conyuge or "") if e.situacion_familiar == 2 else "",
            "da_discapacidad": {"": 0, "33": 1, "33mov": 2, "65": 3}.get(e.discapacidad or "", 0),
            "da_contrato": 2 if temporal_corto else 1, "da_movilidad": 1 if e.movilidad_geografica else 0,
            "da_reducciones": ZERO, "da_gastos": money(ss),
            "da_pension": money(e.pension_compensatoria or 0), "da_anualidades": money(e.anualidades_alimentos or 0),
            "da_d3_t": d3[0], "da_d3_e": d3[1], "da_dr_t": dr[0], "da_dr_e": dr[1], "da_dd33_t": dd33[0],
            "da_dd33_e": dd33[1], "da_ddmr_t": ddmr[0], "da_ddmr_e": ddmr[1], "da_dd65_t": dd65[0], "da_dd65_e": dd65[1],
            "da_a_t": a[0], "da_a_e": a[1], "da_a75_t": a75[0], "da_a75_e": a75[1], "da_ad33_t": ad33[0],
            "da_ad33_e": ad33[1], "da_admr_t": admr[0], "da_admr_e": admr[1], "da_ad65_t": ad65[0], "da_ad65_e": ad65[1],
            "da_h1": tres[0], "da_h2": tres[1], "da_h3": tres[2], "da_prestamo": 1 if e.prestamo_vivienda else 0,
        }
        out.append({"employee_id": eid, "nif": e.nif, "nombre": f"{e.last_names} {e.first_name}".upper(),
                    "nombre_visible": e.full_name, "cp": e.postal_code, "clave": "A", "subclave": "01",
                    "base": money(base), "retencion": money(ret), "ss_trabajador": money(ss),
                    "indemnizacion_exenta": money(exenta), "nominas": len(slips), "adicionales": adicionales})
    return sorted(out, key=lambda r: r["nombre"])


def certificate(user_id: int, employee: Employee, year: int) -> dict:
    rows = [r for r in annual_by_employee(user_id, year) if r["employee_id"] == employee.id]
    if not rows:
        raise LaborError(f"{employee.full_name} no tiene nóminas confirmadas en {year}.")
    r = rows[0]
    return {"anio": year, "trabajador": employee.full_name, "nif": employee.nif,
            "rendimientos_integros": float(r["base"]), "retenciones": float(r["retencion"]),
            "gastos_deducibles_ss": float(r["ss_trabajador"]),
            "rentas_exentas_indemnizacion": float(r["indemnizacion_exenta"]),
            "nota": "Certificado de retenciones e ingresos a cuenta (art. 108.3 RIRPF). Entrégalo al trabajador antes "
                    "de que empiece el plazo de la declaración de la renta; los datos coinciden con el modelo 190.",
            "fuentes": ["reglamento-irpf"]}


# ---------------------------------------------------------------------------
# Registro de jornada
# ---------------------------------------------------------------------------
def add_time_entry(user_id: int, employee: Employee, day, start: str, end: str | None = None, break_minutes=0,
                   notes: str | None = None) -> TimeEntry:
    import re

    for v in (start, end):
        if v and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", v):
            raise LaborError(f"Hora no válida: {v} (usa HH:MM).")
    t = TimeEntry(user_id=user_id, employee_id=employee.id, day=_date(day) or date.today(), start=start,
                  end=end or None, break_minutes=int(break_minutes or 0), notes=notes)
    db.session.add(t)
    db.session.flush()
    return t


def void_time_entry(t: TimeEntry, reason: str | None) -> TimeEntry:
    """Anula un fichaje sin borrarlo: queda la marca, la fecha y el motivo (fiabilidad del registro)."""
    reason = (reason or "").strip()
    if len(reason) < 3:
        raise LaborError("Escribe el motivo de la anulación (por ejemplo, «hora de salida equivocada»).")
    if t.voided_at:
        raise LaborError("Ese fichaje ya está anulado.")
    t.voided_at, t.void_reason = datetime.now(), reason[:255]
    db.session.flush()
    return t


def time_summary(user_id: int, year: int, month: int, employee_id: int | None = None) -> dict:
    a, b = payroll.month_bounds(year, month)
    q = TimeEntry.query.filter(TimeEntry.user_id == user_id, TimeEntry.day.between(a, b))
    if employee_id:
        q = q.filter(TimeEntry.employee_id == employee_id)
    entries = q.order_by(TimeEntry.day, TimeEntry.start).all()
    per = defaultdict(int)
    for t in entries:
        per[t.employee_id] += 0 if t.voided_at else t.minutes
    res = []
    for eid, mins in per.items():
        e = db.session.get(Employee, eid)
        c = e.current_contract
        weeks = D((b - a).days + 1) / D(7)
        expected = (D(c.horas_semana or 0) * weeks * 60) if c else ZERO
        res.append({"trabajador_id": eid, "trabajador": e.full_name, "horas": round(mins / 60, 2),
                    "horas_teoricas": float((expected / 60).quantize(D("0.01"))),
                    "exceso": round(max(mins - float(expected), 0) / 60, 2)})
    return {"anio": year, "mes": month, "resumen": res,
            "registros": [{"id": t.id, "trabajador": t.employee.full_name, "dia": t.day.isoformat(), "entrada": t.start,
                           "salida": t.end, "pausa_min": t.break_minutes, "horas": round(t.minutes / 60, 2),
                           "notas": t.notes, "anulado": t.voided_at.isoformat(timespec="minutes") if t.voided_at else None,
                           "motivo_anulacion": t.void_reason,
                           "registrado": t.created_at.isoformat(timespec="minutes") if t.created_at else None}
                          for t in entries],
            "nota": "Registro diario obligatorio de inicio y fin de jornada (art. 34.9 ET). Consérvalo 4 años y tenlo a "
                    "disposición del trabajador, sus representantes y la Inspección de Trabajo. Los fichajes no se "
                    "borran: si uno está mal, se anula con su motivo y se ficha de nuevo.",
            "fuentes": ["registro-jornada", "estatuto-trabajadores"]}


# ---------------------------------------------------------------------------
# Trámites laborales
# ---------------------------------------------------------------------------
def tramites() -> list[dict]:
    from ..legal.sources import get

    def link(sid):
        s = get(sid)
        return {"id": sid, "titulo": s.titulo, "url": s.url} if s else {"id": sid}

    return [
        {"cuando": "Antes de contratar a la primera persona", "pasos": [
            {"paso": "Inscribir la empresa en la Seguridad Social y obtener el código de cuenta de cotización (CCC). "
                     "Elige una mutua para accidentes de trabajo.", "fuente": link("importass")},
            {"paso": "Autorizarte en el Sistema RED (o a tu gestoría) para dar altas y pagar los seguros sociales.",
             "fuente": link("sistema-red")},
            {"paso": "Organizar la prevención de riesgos laborales (evaluación de riesgos y plan de prevención; "
                     "muchas empresas pequeñas contratan un servicio de prevención ajeno).",
             "fuente": link("prevencion-riesgos")},
            {"paso": "Preparar el registro diario de jornada (la app lo lleva en «Registro de jornada»).",
             "fuente": link("registro-jornada")},
        ]},
        {"cuando": "Cada vez que contratas", "pasos": [
            {"paso": "Dar de alta al trabajador en la Seguridad Social ANTES de que empiece a trabajar.",
             "fuente": link("afiliacion")},
            {"paso": "Firmar el contrato por escrito (la app genera el PDF) y comunicarlo al SEPE en los 10 días "
                     "hábiles siguientes con Contrat@.", "fuente": link("contrata")},
            {"paso": "Pedirle el modelo 145 (situación familiar) para calcular su retención de IRPF.",
             "fuente": link("modelo-145")},
            {"paso": "Entregarle la información de riesgos del puesto y, si aplica, formación.",
             "fuente": link("prevencion-riesgos")},
        ]},
        {"cuando": "Cada mes", "pasos": [
            {"paso": "Hacer las nóminas (aquí, en «Nóminas»), confirmarlas y entregar el recibo de salarios firmado.",
             "fuente": link("recibo-salarios")},
            {"paso": "Pagar los seguros sociales: la Seguridad Social los carga el último día del mes siguiente.",
             "fuente": link("sistema-red")},
        ]},
        {"cuando": "Cada trimestre y cada año", "pasos": [
            {"paso": "Modelo 111: retenciones de las nóminas del trimestre (del 1 al 20 del mes siguiente; julio, "
                     "octubre y abril; el 4.º trimestre hasta el 20 de enero).", "fuente": link("ley-irpf")},
            {"paso": "Modelo 190: resumen anual de retenciones (enero) y certificado de retenciones a cada trabajador.",
             "fuente": link("reglamento-irpf")},
        ]},
        {"cuando": "Cuando termina un contrato", "pasos": [
            {"paso": "Calcular el finiquito (aquí, en el contrato → «Extinguir») y entregarlo por escrito.",
             "fuente": link("estatuto-trabajadores")},
            {"paso": "Dar de baja en la Seguridad Social en los 3 días naturales siguientes.",
             "fuente": link("afiliacion")},
            {"paso": "Enviar el certificado de empresa al SEPE con Certific@2 para que pueda cobrar el paro.",
             "fuente": link("certifica2")},
        ]},
    ]


def summary(user_id: int) -> dict:
    emps = Employee.query.filter_by(user_id=user_id).all()
    today = date.today()
    soon = []
    for c in EmploymentContract.query.filter_by(user_id=user_id, status="vigente").all():
        if c.end_date and 0 <= (c.end_date - today).days <= 30:
            soon.append({"contrato_id": c.id, "trabajador": c.employee.full_name, "fin": c.end_date.isoformat()})
        if not c.communicated_at:
            soon.append({"contrato_id": c.id, "trabajador": c.employee.full_name,
                         "aviso": "Contrato sin marcar como comunicado al SEPE (Contrat@)."})
        if not c.ss_alta_at:
            soon.append({"contrato_id": c.id, "trabajador": c.employee.full_name,
                         "aviso": "Contrato sin fecha de alta en la Seguridad Social."})
    return {"trabajadores": len(emps), "activos": len([e for e in emps if e.current_contract]),
            "avisos": soon, "territorio_foral": is_foral(user_id)}
