"""«Lo que te toca»: la lista de tareas pendientes del usuario, en lenguaje sencillo.

La usan la pantalla de Inicio y la herramienta MCP ``panel_inicio`` para que nadie tenga que saber qué mirar:
cada tarea dice qué hacer, por qué, dónde (pantalla) y con qué herramienta MCP.
"""
from __future__ import annotations

from datetime import date, timedelta

MONTHS = ["", "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
          "noviembre", "diciembre"]
ORDER = {"urgente": 0, "importante": 1, "aviso": 2}


def n_(n: int, singular: str, plural: str) -> str:
    """«1 nómina», «4 nóminas»."""
    return f"{n} {singular if n == 1 else plural}"


def _task(nivel, texto, endpoint, tool=None, **kw):
    return {"nivel": nivel, "texto": texto, "endpoint": endpoint, "params": kw, "herramienta_mcp": tool}


def tasks(user_id: int, today: date | None = None) -> list[dict]:
    from .fiscal.routes import deadline_status, filings_map
    from .labor import service as labor
    from .models import (EmploymentContract, Invoice, Payslip, PayrollSSPayment, PersonalExpense, TaxProfile,
                         TicketBaiRecord)
    from .ticketbai.service import territory_of

    today = today or date.today()
    out = []
    profile = TaxProfile.query.filter_by(user_id=user_id).first()
    territory = territory_of(profile)

    if not profile or not profile.perfil_revisado_at:
        out.append(_task("importante", "Completa tu perfil: con unas preguntas sabremos qué impuestos te tocan.",
                         "bio.index", "guardar_perfil_fiscal"))

    # Hacienda: plazos que vencen pronto (territorio común; en foral, ver su calendario)
    if territory == "comun" and profile:
        from .fiscal.calendar import upcoming

        filings = filings_map(user_id)
        for d in upcoming(profile, today, 10):
            st = deadline_status(d, filings, today)
            if st in ("en_plazo", "vencido"):
                out.append(_task("urgente" if (d.end - today).days <= 5 else "importante",
                                 f"Presenta el modelo {d.model} ({d.period} {d.fiscal_year}) antes del "
                                 f"{d.end:%d/%m/%Y}.", "fiscal.model_detail", "calcular_modelo", code=d.model,
                                 ejercicio=d.fiscal_year, periodo=d.period))
    elif territory != "comun":
        from .fiscal import foral

        for d in foral.deadlines(territory, today.year - 1, profile) + foral.deadlines(territory, today.year, profile):
            if d["inicio"] <= today <= d["fin"] and (d["fin"] - today).days <= 10:
                out.append(_task("importante", f"Plazo foral: modelo {d['modelo']} ({d['periodo']}) hasta el "
                                               f"{d['fin']:%d/%m/%Y}. Preséntalo en la sede de tu Hacienda Foral.",
                                 "ticketbai.plazos", "plazos_forales"))

    # Facturas y gastos
    overdue = Invoice.query.filter(Invoice.user_id == user_id, Invoice.direction == "emitida",
                                   Invoice.status == "emitida", Invoice.due_date < today).count()
    if overdue:
        out.append(_task("importante", f"Tienes {n_(overdue, 'factura vencida', 'facturas vencidas')} sin cobrar: "
                                       "reclámalas o márcalas cobradas.", "invoices.index", "listar_facturas", cobro="vencida"))
    pending = PersonalExpense.query.filter_by(user_id=user_id, fiscal_status="pendiente").count()
    if pending:
        out.append(_task("aviso", f"Clasifica {n_(pending, 'gasto', 'gastos')} para saber si desgravan.", "finance.index",
                         "clasificar_gasto"))

    # Personal y nóminas
    contracts = EmploymentContract.query.filter_by(user_id=user_id).all()
    if contracts:
        prev = (today.replace(day=1) - timedelta(days=1))
        months = [(prev.year, prev.month)] + ([(today.year, today.month)] if today.day >= 25 else [])
        for y, m in months:
            active = [c for c in contracts if labor._overlaps(c, y, m)]
            done = {s.contract_id for s in Payslip.query.filter_by(user_id=user_id, year=y, month=m, kind="mensual")}
            missing = [c for c in active if c.id not in done]
            if missing:
                out.append(_task("importante", f"Calcula las nóminas de {MONTHS[m]} de {y} "
                                               f"({n_(len(missing), 'trabajador', 'trabajadores')}).", "labor.payslips", "calcular_nominas",
                                 anio=y, mes=m))
        drafts = Payslip.query.filter_by(user_id=user_id, status="borrador").all()
        if drafts:
            out.append(_task("importante", f"Revisa y confirma {n_(len(drafts), 'nómina', 'nóminas')} en borrador: hasta "
                                           "entonces no cuentan para el 111 ni para los seguros sociales.", "labor.payslips",
                             "cambiar_estado_nomina", anio=drafts[0].year, mes=drafts[0].month))
        unpaid = [s for s in Payslip.query.filter_by(user_id=user_id, status="confirmada").all()
                  if s.period_date < today]
        if unpaid:
            out.append(_task("aviso", f"Marca como pagadas las nóminas ya abonadas ({len(unpaid)}).", "labor.payslips",
                             "cambiar_estado_nomina", anio=unpaid[0].year, mes=unpaid[0].month))
        months_with = {(s.year, s.month) for s in Payslip.query.filter(Payslip.user_id == user_id,
                                                                        Payslip.status != "borrador")}
        paid = {(p.year, p.month) for p in PayrollSSPayment.query.filter_by(user_id=user_id)}
        overdue_ss, soon_ss = [], []
        for y, m in sorted(months_with - paid):
            due = labor.ss_due_date(y, m)
            if due < today:
                overdue_ss.append((y, m, due))
            elif (due - today).days <= 10:
                soon_ss.append((y, m, due))
        if overdue_ss:
            names = ", ".join(f"{MONTHS[m]} {y}" for y, m, _ in overdue_ss[:4]) + ("…" if len(overdue_ss) > 4 else "")
            y, m, _ = overdue_ss[0]
            out.append(_task("urgente", f"Seguros sociales sin registrar: {names}. Si ya se cobraron, anota el pago; "
                                        "si no, págalos cuanto antes en el Sistema RED (hay recargo).",
                             "labor.social_security", "registrar_pago_seguros_sociales", anio=y, mes=m))
        for y, m, due in soon_ss:
            out.append(_task("importante", f"Seguros sociales de {MONTHS[m]} de {y}: se cargan el {due:%d/%m/%Y}. "
                                           "Comprueba el recibo en el Sistema RED y anota el pago.",
                             "labor.social_security", "registrar_pago_seguros_sociales", anio=y, mes=m))
        for c in contracts:
            if c.status != "vigente":
                continue
            name = c.employee.full_name
            if not c.ss_alta_at:
                out.append(_task("urgente", f"{name}: da el alta en la Seguridad Social antes de que empiece y "
                                            "anota la fecha en su contrato.", "labor.contract_form",
                                 "guardar_contrato_laboral", cid=c.id))
            if not c.communicated_at:
                out.append(_task("importante", f"{name}: comunica el contrato al SEPE (Contrat@) en 10 días.",
                                 "labor.contract_form", "guardar_contrato_laboral", cid=c.id))
            if c.end_date and 0 <= (c.end_date - today).days <= 30:
                out.append(_task("importante", f"El contrato de {name} termina el {c.end_date:%d/%m/%Y}: prorrógalo "
                                               "o prepara el finiquito.", "labor.contract_end",
                                 "extinguir_contrato_laboral", cid=c.id))

    # TicketBAI (País Vasco)
    if territory in ("araba", "bizkaia", "gipuzkoa"):
        recs = TicketBaiRecord.query.filter_by(user_id=user_id).all()
        unsigned = [r for r in recs if r.submission_status == "sin_firma"]
        pend = [r for r in recs if r.submission_status == "pendiente"]
        bad = [r for r in recs if r.submission_status == "rechazado"]
        if unsigned:
            out.append(_task("urgente", f"{n_(len(unsigned), 'factura sin', 'facturas sin')} firma TicketBAI: falta el "
                                        "certificado del servidor. Avisa al administrador.", "ticketbai.index", "resumen_foral"))
        if pend:
            out.append(_task("importante", f"Envía {n_(len(pend), 'fichero', 'ficheros')} TicketBAI a tu Hacienda Foral.",
                             "ticketbai.index", "enviar_ticketbai"))
        if bad:
            out.append(_task("urgente", f"{n_(len(bad), 'fichero TicketBAI rechazado', 'ficheros TicketBAI rechazados')}: revisa "
                                        "el motivo.",
                             "ticketbai.index", "listar_ticketbai"))
    return sorted(out, key=lambda t: ORDER[t["nivel"]])
