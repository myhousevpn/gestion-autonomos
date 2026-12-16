"""Personal: retención oficial de IRPF, nóminas, finiquitos, seguros sociales, 111/190 y contabilidad."""
import json
from datetime import date
from decimal import Decimal as D
from types import SimpleNamespace as NS

import pytest

from app.accounting import engine
from app.extensions import db
from app.fiscal.boe import generate
from app.fiscal.calculators import calc_111, calc_190
from app.labor import finiquito as fin
from app.labor import irpf, payroll, service
from app.labor.params import params_for
from app.models import Employee, JournalEntry, Payslip, TimeEntry
from tests.conftest import login, make_user


# ---------------------------------------------------------------------------
# Algoritmo de retenciones de la AEAT
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("year,retrib,cot,situacion,desc,expected", [
    (2026, "25000", "1625", 3, [], "14.09"),
    (2026, "17094", "1111.11", 3, [], "3.06"),
    (2027, "18004", "1170.26", 3, [], "0.01"),
    (2026, "20000", "1300", 3, [], "8.86"),
    (2027, "20000", "1300", 3, [], "7.05"),
])
def test_irpf_official_algorithm(year, retrib, cot, situacion, desc, expected):
    r = irpf.calcular(year, D(retrib), D(cot), irpf.Perceptor(situacion=situacion, descendientes=desc))
    assert r.tipo == D(expected), r.as_dict()


def test_irpf_steps_and_limits():
    r = irpf.calcular(2026, D("25000"), D("1625"), irpf.Perceptor())
    d = r.as_dict()
    assert d["pasos"] and d["tipo"] == 14.09
    # por debajo del límite excluyente (situación 3, sin hijos: 15.876 €) no hay retención
    assert irpf.calcular(2026, D("15000"), D("975"), irpf.Perceptor()).tipo == 0
    # contrato inferior a un año: mínimo del 2 %
    assert irpf.calcular(2026, D("16500"), D("1072.5"), irpf.Perceptor(), contrato_inferior_anio=True).tipo >= 2


def test_irpf_family_reduces_rate():
    solo = irpf.calcular(2026, D("40000"), D("2600"), irpf.Perceptor()).tipo
    fam = irpf.calcular(2026, D("40000"), D("2600"), irpf.Perceptor(
        situacion=2, descendientes=[{"anio": 2015, "entero": True}, {"anio": 2018, "entero": False}])).tipo
    assert fam < solo


# ---------------------------------------------------------------------------
# Nómina
# ---------------------------------------------------------------------------
def _contract(**kw):
    base = dict(tipo="indefinido", start_date=date(2025, 1, 1), end_date=None, extinction_date=None,
                salario_bruto_anual=D("25000"), num_pagas=14, pagas_prorrateadas=False, complementos_mes=None,
                plus_no_salarial_mes=None, jornada="completa", horas_semana=D(40), grupo_cotizacion=5,
                atep_pct=D("1.50"), vacaciones_dias=30)
    base.update(kw)
    return NS(**base)


def _employee(**kw):
    base = dict(birth_date=date(1990, 1, 1), situacion_familiar=3, descendientes=None, ascendientes=None,
                discapacidad="", movilidad_geografica=False, prestamo_vivienda=False, pension_compensatoria=None,
                anualidades_alimentos=None, irpf_manual_pct=None)
    base.update(kw)
    return NS(**base)


def test_payslip_bases_and_quotas():
    n = payroll.compute(_contract(), _employee(), 2026, 3)
    assert n.bccc == D("2083.33") == n.bccp  # 25.000 / 12 (salario + prorrata de 2 pagas)
    assert n.devengado == D("1785.71")
    assert n.ss_trabajador == D("135.41")  # 4,70 + 0,15 + 1,55 + 0,10 %
    assert n.ss_empresa == D("669.79")  # 23,60 + 0,75 + 1,50 + 5,50 + 0,20 + 0,60 %
    assert n.irpf_pct == D("14.09") and n.irpf_importe == D("251.61")
    assert n.liquido == D("1398.69")


def test_payslip_extra_pay_june_and_minimum_base():
    n = payroll.compute(_contract(), _employee(), 2026, 6)
    assert any(ln.concepto == "Paga extraordinaria" and ln.importe == D("1785.71") for ln in n.lineas)
    assert n.bccc == D("2083.33")  # la paga extra no entra en la base del mes: ya está prorrateada
    part = payroll.compute(_contract(jornada="parcial", horas_semana=D(20), salario_bruto_anual=D("9000")),
                           _employee(), 2026, 3)
    assert part.bccc >= D("8.58") * D(20) * D(31) / D(7) - D("0.05")  # base mínima por horas


def test_payslip_solidarity_and_temporal_rates():
    high = payroll.compute(_contract(salario_bruto_anual=D("90000"), pagas_prorrateadas=True, num_pagas=12),
                           _employee(), 2026, 3)
    assert high.bccc == D("5101.20")
    assert any("solidaridad" in ln.concepto for ln in high.lineas)
    temp = payroll.compute(_contract(tipo="temporal_produccion", end_date=date(2026, 6, 30)), _employee(), 2026, 3)
    assert any(ln.concepto.startswith("Desempleo (1,60") for ln in temp.lineas)


def test_payslip_foral_uses_manual_rate():
    n = payroll.compute(_contract(), _employee(), 2026, 3, foral=True)
    assert n.irpf_pct == 0 and any("foral" in a for a in n.avisos)
    n = payroll.compute(_contract(), _employee(irpf_manual_pct=D("12")), 2026, 3, foral=True)
    assert n.irpf_pct == D("12.00")


def test_params_2027_provisional():
    p = params_for(2027)
    assert p.provisional and p.smi_anual == D("18004") and p.mei == (D("0.83"), D("0.17"))
    assert params_for(2026).base_max_mes == D("5101.20") and not params_for(2026).provisional


# ---------------------------------------------------------------------------
# Finiquito
# ---------------------------------------------------------------------------
def test_finiquito_objective_dismissal():
    c = _contract(start_date=date(2026, 1, 1))
    res = fin.compute(c, date(2026, 4, 15), "despido_objetivo", vacaciones_disfrutadas=2)
    assert res["meses_servicio"] == 4
    assert res["indemnizacion"] == pytest.approx(456.62, abs=0.01)  # 20 días/año × 4/12 × 68,49 €
    concepts = [ln["concepto"] for ln in res["lineas"]]
    assert any(c.startswith("Vacaciones no disfrutadas") for c in concepts)
    assert any("verano" in c for c in concepts)
    assert res["preaviso_obligatorio_dias"] == 15


def test_finiquito_temporal_and_short_contract():
    c = _contract(tipo="temporal_produccion", start_date=date(2026, 3, 1), end_date=date(2026, 3, 20))
    res = fin.compute(c, date(2026, 3, 20), "fin_contrato")
    assert res["contrato_corto"] is True and res["indemnizacion"] > 0
    assert fin.compute(_contract(), date(2026, 3, 20), "dimision")["indemnizacion"] == 0
    with pytest.raises(ValueError):
        fin.compute(_contract(), date(2026, 3, 20), "inventada")


# ---------------------------------------------------------------------------
# Flujo completo (web): trabajador → contrato → nóminas → 111/190/contabilidad → finiquito
# ---------------------------------------------------------------------------
@pytest.fixture()
def employer(app, client):
    app.config["WTF_CSRF_ENABLED"] = False
    u = make_user()
    login(client, u, app)
    client.post("/personal/trabajador/nuevo", data={
        "first_name": "Luis", "last_names": "Pérez Gómez", "nif": "00000000T", "birth_date": "1990-05-01",
        "situacion_familiar": "3", "postal_code": "28013", "desc_anio_0": "2020", "desc_entero_0": "on"})
    e = Employee.query.first()
    r = client.post(f"/personal/trabajador/{e.id}/contrato/nuevo", data={
        "tipo": "indefinido", "jornada": "completa", "horas_semana": "40", "start_date": "2026-01-01",
        "grupo_cotizacion": "5", "salario_bruto_anual": "25000", "num_pagas": "14", "vacaciones_dias": "30",
        "atep_pct": "1.50", "convenio": "Oficinas y despachos"})
    assert r.status_code == 302
    return u, e


def test_contract_validation(employer, client):
    u, e = employer
    r = client.post(f"/personal/trabajador/{e.id}/contrato/nuevo", data={
        "tipo": "indefinido", "jornada": "completa", "start_date": "2026-01-01", "salario_bruto_anual": "12000"},
        follow_redirects=True)
    assert "SMI" in r.data.decode()
    with pytest.raises(service.LaborError):
        service.save_contract(u.id, e, {"tipo": "temporal_produccion", "start_date": "2026-01-01",
                                        "end_date": "2026-03-01", "salario_bruto_anual": "20000"})
    c, _ = service.save_contract(u.id, e, {"tipo": "temporal_produccion", "start_date": "2026-01-01",
                                           "end_date": "2026-03-01", "salario_bruto_anual": "20000",
                                           "causa": "Pedido extraordinario"})
    assert c.clave == "402"


def test_full_payroll_flow(employer, client):
    u, e = employer
    for m in (1, 2, 3):
        assert client.post("/personal/nominas/generar", data={"anio": "2026", "mes": str(m)}).status_code == 302
    slips = Payslip.query.order_by(Payslip.month).all()
    assert len(slips) == 3 and all(s.status == "borrador" for s in slips)
    for s in slips:
        client.post(f"/personal/nomina/{s.id}", data={"accion": "confirmada"})
        client.post(f"/personal/nomina/{s.id}", data={"accion": "pagada", "fecha_pago": f"2026-0{s.month}-28"})
    assert all(s.status == "pagada" for s in Payslip.query.all())
    for url in ("/personal/", "/personal/nominas?anio=2026&mes=3", f"/personal/nomina/{slips[0].id}",
                f"/personal/trabajador/{e.id}", "/personal/seguros-sociales?anio=2026&mes=3", "/personal/jornada",
                "/personal/tramites", f"/personal/trabajador/{e.id}/editar"):
        assert client.get(url).status_code == 200, url
    for url in (f"/personal/nomina/{slips[0].id}/pdf", f"/personal/contrato/{e.contracts[0].id}/pdf",
                f"/personal/trabajador/{e.id}/certificado/2026.pdf"):
        r = client.get(url)
        assert r.status_code == 200 and r.data[:4] == b"%PDF", url

    # 111 del 1T con las nóminas
    r111 = calc_111(u.id, 2026, "1T", {})
    assert r111.box("01") == 1
    assert r111.box("02") == sum(D(s.taxable) for s in slips)
    assert r111.box("03") == sum(D(s.irpf_amount) for s in slips)

    # seguros sociales y contabilidad
    ss = service.ss_month(u.id, 2026, 3)
    assert ss["total"] == float(D(slips[2].ss_worker) + D(slips[2].ss_company)) and ss["vence"] == "2026-04-30"
    client.post("/personal/seguros-sociales?anio=2026&mes=3", data={"fecha": "2026-04-30"})
    engine.sync(u.id, 2026)
    db.session.commit()
    entries = JournalEntry.query.filter_by(kind="nomina").all()
    assert len(entries) == 7  # 3 devengos + 3 pagos + 1 seguros sociales
    for je in entries:
        assert sum(D(ln.debit) for ln in je.lines) == sum(D(ln.credit) for ln in je.lines)
    assert engine.saldo(u.id, "465", None, date(2026, 12, 31)) == 0  # nóminas pagadas

    # 190 con clave A y datos del 145, y fichero BOE
    r190 = calc_190(u.id, 2026, "0A", {})
    row = next(x for x in r190.tables[0]["rows"] if x["clave"] == "A")
    assert row["adicionales"]["da_anio"] == 1990 and row["adicionales"]["da_d3_t"] == 0
    assert row["adicionales"]["da_dr_t"] == 1  # hijo nacido en 2020 (≥ 3 años en 2026)
    text = generate("190", u.id, 2026, "0A").content.decode("iso-8859-1")
    rec = text[502:1004]
    assert rec[77] == "A" and rec[78:80] == "01" and "00000000T" in rec


def test_timesheet_and_finiquito_flow(employer, client):
    u, e = employer
    client.post("/personal/jornada?anio=2026&mes=3", data={"trabajador": str(e.id), "dia": "2026-03-02",
                                                           "entrada": "09:00", "salida": "17:30", "pausa": "30"})
    csv = client.get("/personal/jornada?anio=2026&mes=3&formato=csv").data.decode("utf-8-sig")
    assert "Luis Pérez Gómez;2026-03-02;09:00;17:30;30;8,0" in csv
    with pytest.raises(service.LaborError):
        service.add_time_entry(u.id, e, "2026-03-03", "25:00")
    c = e.contracts[0]
    r = client.post(f"/personal/contrato/{c.id}/extinguir", data={"fecha": "2026-04-15", "causa": "despido_objetivo",
                                                                  "vacaciones_disfrutadas": "2", "accion": "calcular"})
    assert "Indemnizaci" in r.data.decode()
    client.post(f"/personal/contrato/{c.id}/extinguir", data={"fecha": "2026-04-15", "causa": "despido_objetivo",
                                                              "vacaciones_disfrutadas": "2", "accion": "confirmar"})
    db.session.refresh(c)
    assert c.status == "extinguido"
    kinds = {s.kind: s for s in Payslip.query.filter_by(month=4).all()}
    assert set(kinds) == {"mensual", "finiquito"}
    assert kinds["finiquito"].indemnizacion == D("456.62")
    det = json.loads(kinds["finiquito"].result)
    assert not any(ln["concepto"] == "Salario base" for ln in det["lineas"])
    assert client.get(f"/personal/contrato/{c.id}/finiquito.pdf").data[:4] == b"%PDF"
    # la indemnización exenta va al 190 con clave L.05
    for s in kinds.values():
        service.set_status(s, "confirmada")
    db.session.commit()
    rows = calc_190(u.id, 2026, "0A", {}).tables[0]["rows"]
    assert any(x["clave"] == "L" and x["subclave"] == "05" for x in rows)


def test_confirmed_payslip_is_locked(employer):
    u, e = employer
    s = service.generate_month(u.id, 2026, 1)[0]
    service.set_status(s, "confirmada")
    with pytest.raises(service.LaborError):
        service.delete_payslip(s)
    before = s.result
    service.generate_one(u.id, s.contract, 2026, 1, {"incentivos": "100"})
    assert s.result == before


# ---------------------------------------------------------------------------
# Incapacidad temporal (baja médica)
# ---------------------------------------------------------------------------
def test_it_common_illness_split():
    n = payroll.compute(_contract(), _employee(), 2026, 3, {"it_inicio": "2026-03-10", "it_fin": "2026-04-20"})
    lines = {ln.concepto: ln.importe for ln in n.lineas}
    assert lines["Salario base"] == D("476.19")  # 8 días trabajados de 30
    assert lines["Incapacidad temporal a cargo de la empresa (12 días al 60 %)"] == D("499.97")
    assert n.pago_delegado == D("312.48")  # 5 días al 60 % + 2 al 75 % de 69,44 €/día
    assert n.bccc == D("2083.33")  # se sigue cotizando por la base ordinaria
    assert any("primeros días" in a for a in n.avisos)


def test_it_professional_and_convenio_complement():
    n = payroll.compute(_contract(), _employee(), 2026, 3, {"it_inicio": "2026-03-10", "it_tipo": "profesional"})
    assert n.pago_delegado == D("1093.68")  # 21 días al 75 % (el día de la baja es salario)
    full = payroll.compute(_contract(), _employee(), 2026, 3, {"it_inicio": "2026-02-20", "it_complemento_pct": 100})
    assert not any(ln.concepto == "Salario base" for ln in full.lineas)
    assert full.devengado == D("2152.64")  # 31 días × 69,44 € al 100 %


def test_it_pago_delegado_in_ss_and_books(employer):
    u, e = employer
    s = service.generate_month(u.id, 2026, 3)[0]
    service.generate_one(u.id, s.contract, 2026, 3, {"it_inicio": "2026-03-10", "it_fin": "2026-04-20"})
    service.set_status(s, "confirmada")
    ss = service.ss_month(u.id, 2026, 3)
    assert ss["pago_delegado"] == 312.48 and ss["total"] == round(ss["cuotas"] - 312.48, 2)
    service.mark_ss_paid(u.id, 2026, 3, "2026-04-30")
    engine.sync(u.id, 2026)
    db.session.commit()
    assert engine.saldo(u.id, "471", None, date(2026, 12, 31)) == 0  # compensado en el recibo
    assert engine.saldo(u.id, "476", None, date(2026, 12, 31)) == 0
    for je in JournalEntry.query.filter_by(kind="nomina").all():
        assert sum(D(ln.debit) for ln in je.lines) == sum(D(ln.credit) for ln in je.lines)


def test_time_entries_are_voided_not_deleted(employer, client):
    u, e = employer
    client.post("/personal/jornada?anio=2026&mes=3", data={"trabajador": str(e.id), "dia": "2026-03-02",
                                                           "entrada": "09:00", "salida": "17:00"})
    t = TimeEntry.query.one()
    r = client.post("/personal/jornada?anio=2026&mes=3", data={"accion": "anular", "id": str(t.id), "motivo": ""},
                    follow_redirects=True)
    assert "motivo" in r.data.decode()
    client.post("/personal/jornada?anio=2026&mes=3", data={"accion": "anular", "id": str(t.id), "motivo": "Error"})
    db.session.refresh(t)
    assert t.voided_at and TimeEntry.query.count() == 1
    assert service.time_summary(u.id, 2026, 3)["resumen"][0]["horas"] == 0
    csv = client.get("/personal/jornada?anio=2026&mes=3&formato=csv").data.decode("utf-8-sig")
    assert "Anulado" in csv.splitlines()[0] and ";Error" in csv


def test_payslip_receipt_separates_non_salary_items():
    n = payroll.compute(_contract(plus_no_salarial_mes=D("60")), _employee(), 2026, 3,
                        {"it_inicio": "2026-03-10", "it_fin": "2026-04-20"})
    by = {ln.concepto: ln.salarial for ln in n.lineas if ln.tipo == "devengo"}
    assert by["Salario base"] is True
    assert not any(v for k, v in by.items() if "IT" in k or "Incapacidad" in k or "dietas" in k)
    assert any("(4,70 %)" in ln.concepto for ln in n.lineas)


def test_foral_payslip_needs_foral_rate_before_confirming(employer):
    u, e = employer
    from app.models import TaxProfile
    TaxProfile.query.filter_by(user_id=u.id).first().territorio = "gipuzkoa"
    s = service.generate_month(u.id, 2026, 1)[0]
    with pytest.raises(service.LaborError, match="foral"):
        service.set_status(s, "confirmada")
    service.save_employee(u.id, {"irpf_manual_pct": "11"}, e)
    s = service.generate_one(u.id, s.contract, 2026, 1)
    assert service.set_status(s, "confirmada").irpf_pct == D("11.00")
