"""Empresas (sociedades), microempresas e Impuesto sobre Sociedades; cambios del RDL 43/2026 en el IRPF."""
import json
from datetime import date
from decimal import Decimal as D

import pytest

from app.bio.routes import _parse_amount, apply_bio, get_profile
from app.extensions import db
from app.fiscal import obligations as ob
from app.fiscal import sociedades as soc
from app.fiscal.calculators import calc_123, calc_130, calc_193, calc_200, calc_202, calc_232, calculate
from app.fiscal.calendar import applicable_models, deadlines_for_fiscal_year, mercantile_events
from app.models import ApiToken, Invoice, InvoiceLine, TaxFiling
from app.utils import period_label, period_range
from tests.conftest import make_user

EMPRESA = {"situacion": "empresa", "actividad": "Consultoría informática", "tipo_actividad": "profesional",
           "clientes": "empresas", "comunidad_autonoma": "MD", "forma_juridica": "sl",
           "cifra_negocios_anterior": "300.000", "modalidad_202": "cuota", "cuota_200_positiva": "on",
           "operaciones_347": "on"}


def _empresa(user, **kw):
    p = get_profile(user.id)
    errors = apply_bio(p, {**EMPRESA, **kw})
    assert errors == []
    db.session.commit()
    return p


def _invoice(user, direction, day, base, irpf=D(0), number=None):
    inv = Invoice(user_id=user.id, direction=direction, status="emitida" if direction == "emitida" else "pagada",
                  number=number or f"{direction[:1].upper()}-{day.isoformat()}-{base}", issue_date=day, year=day.year,
                  contact_name="Cliente SA", contact_nif="A28015865", category="servicios", irpf_rate=irpf)
    inv.lines.append(InvoiceLine(position=0, description="Servicios", quantity=D(1), unit_price=D(base), vat_rate=D(21)))
    inv.recompute_totals()
    db.session.add(inv)
    db.session.commit()
    return inv


# ---------------------------------------------------------------------------
# Tipos de gravamen y porcentajes del 202
# ---------------------------------------------------------------------------
class P:
    def __init__(self, incn=None, patrimonial=False, first=None):
        self.cifra_negocios_anterior = None if incn is None else D(incn)
        self.entidad_patrimonial = patrimonial
        self.primer_ejercicio_positivo = first


@pytest.mark.parametrize("year,incn,expected", [
    (2025, 500000, [(D(50000), D(21)), (None, D(22))]),
    (2026, 500000, [(D(50000), D(19)), (None, D(21))]),
    (2027, 500000, [(D(50000), D(17)), (None, D(20))]),
    (2030, 500000, [(D(50000), D(17)), (None, D(20))]),
    (2024, 500000, [(None, D(23))]),
    (2025, 5000000, [(None, D(24))]),
    (2026, 5000000, [(None, D(23))]),
    (2027, 5000000, [(None, D(22))]),
    (2028, 5000000, [(None, D(21))]),
    (2029, 5000000, [(None, D(20))]),
    (2026, 20000000, [(None, D(25))]),
    (2026, None, [(None, D(25))]),
])
def test_tipos_impuesto_sociedades(year, incn, expected):
    assert soc.is_rates(P(incn), year)[0] == expected


def test_tipos_especiales():
    assert soc.is_rates(P(300000, first=2026), 2026)[0] == [(None, D(15))]      # nueva creación
    assert soc.is_rates(P(300000, first=2026), 2027)[0] == [(None, D(15))]
    assert soc.is_rates(P(300000, first=2026), 2028)[0][0][1] == D(17)        # vuelve a micro
    assert soc.is_rates(P(300000, patrimonial=True), 2026)[0] == [(None, D(25))]
    assert soc.is_rates(P(300000, patrimonial=True, first=2026), 2026)[0] == [(None, D(25))]
    cuota, detail = soc.apply_rates(D(120000), soc.is_rates(P(300000), 2026)[0])
    assert cuota == D(24200) and [d[0] for d in detail] == [D(50000), D(70000)]
    assert soc.apply_rates(D(-500), [(None, D(25))])[0] == 0


@pytest.mark.parametrize("rate,incn,pct", [
    (25, 1000, 17), (23, 5000000, 16), (19, 300000, 13), (21, 300000, 15), (22, 300000, 15), (17, 0, 12),
    (20, 0, 14), (15, 0, 10), (25, 10000000, 24), (25, 50000000, 24),
])
def test_porcentaje_202_base(rate, incn, pct):
    assert soc.pf_percentage(D(rate), D(incn)) == D(pct)


def test_tamano_mercantil_y_retencion_administrador():
    assert soc.size_label(D(999999.99)) == "micro" and soc.size_label(D(1000000)) == "erd"
    assert soc.size_label(D(10000000)) == "general" and soc.size_label(None) == "desconocido"
    s = soc.mercantile_size(D(500000), D(800000), D(5))
    assert s == {"micro_pgc": True, "balance_abreviado": True, "pyg_abreviada": True, "auditoria": False}
    s = soc.mercantile_size(D(3000000), D(6000000), D(60))
    assert s["auditoria"] is True and s["balance_abreviado"] is True and s["micro_pgc"] is False
    assert soc.mercantile_size(None, D(1), D(1))["auditoria"] is None
    assert soc.admin_withholding(D(99999)) == D(19) and soc.admin_withholding(D(100000)) == D(35)
    assert soc.admin_withholding(None) == D(35)


# ---------------------------------------------------------------------------
# RDL 43/2026: IRPF de autónomos
# ---------------------------------------------------------------------------
def test_rdl_43_2026_helpers():
    assert soc.dificil_justificacion(2026) == (D(10), D(3000))
    assert soc.dificil_justificacion(2026, 4) == (D(10), D(3000))
    assert soc.dificil_justificacion(2026, 2) == (D(5), D(2000))
    assert soc.dificil_justificacion(2027) == (D(5), D(2000))
    assert soc.irpf_pf_rate(2026, D(100000)) == D(20)
    assert soc.irpf_pf_rate(2027, D(249999)) == D(19) and soc.irpf_pf_rate(2027, D(250000)) == D(20)
    assert soc.irpf_pf_rate(2027, None) == D(20)
    assert soc.irpf_pf_exempt(2027, D(80000), True) and not soc.irpf_pf_exempt(2027, D(80000), False)
    assert not soc.irpf_pf_exempt(2026, D(80000), True) and not soc.irpf_pf_exempt(2027, D(90000), True)


def test_130_aplica_rdl(app, user):
    p = get_profile(user.id)
    assert apply_bio(p, {"situacion": "autonomo", "tipo_actividad": "profesional", "clientes": "particulares",
                         "regimen_irpf": "directa_simplificada", "comunidad_autonoma": "MD",
                         "cifra_negocios_anterior": "40000"}) == []
    db.session.commit()
    _invoice(user, "emitida", date(2026, 11, 10), 20000)
    r4 = calc_130(user.id, 2026, "4T", {})
    assert r4.box("02") == D(2000)                 # 10 % de difícil justificación en 2026 (antes, 5 %)
    assert any("3.000" in w or "43/2026" in w for w in r4.warnings)
    r27 = calc_130(user.id, 2027, "1T", {})
    assert any("19 %" in b.label for b in r27.boxes if b.code == "04")
    # Exención desde 2027 (cifra < 85.000 € y Renta a devolver)
    assert apply_bio(p, {"renta_anterior_a_devolver": "on", "cifra_negocios_anterior": "40000",
                         "situacion": "autonomo"}) == []
    assert not p.obligado_130 or date.today().year < 2027


# ---------------------------------------------------------------------------
# Perfil, obligaciones y calendario
# ---------------------------------------------------------------------------
def test_perfil_empresa_obligaciones(app, user):
    p = _empresa(user, paga_administrador="on", reparte_dividendos="on", operaciones_vinculadas="on",
                 activo_total="400000", plantilla_media="4")
    assert p.is_empresa and p.cifra_negocios_anterior == D(300000) and p.forma_juridica == "sl"
    assert not p.obligado_130 and p.obligado_111 and p.irpf_default_rate == 0
    models = applicable_models(p)
    assert {"303", "390", "200", "202", "111", "190", "123", "193", "232", "347"} <= set(models)
    assert "130" not in models and "100" not in models
    s = ob.obligations(p)
    codes = {o.code for o in s.applicable}
    assert {"036", "200", "202", "LIBROS", "CUENTAS", "123", "232"} <= codes and "IAE" not in codes
    assert "RETA" not in codes and "130" not in codes
    iae = next(o for o in s.items if o.code == "IAE")
    assert "exent" in (iae.reason + iae.name).lower()
    assert "Registro Mercantil" in s.headline
    d = ob.as_dict(p)
    assert d["empresa"]["forma_juridica"] == "sl"


def test_empresa_sin_202_si_cuota_cero(app, user):
    p = _empresa(user, cuota_200_positiva=None)
    p.cuota_200_positiva = False
    db.session.commit()
    assert "202" not in applicable_models(p)
    p.cifra_negocios_anterior = D(7000000)
    assert "202" in applicable_models(p)              # > 6 M€: siempre (modalidad de base)


def test_societario_y_no_autonomo_no_cambian(app, user):
    p = get_profile(user.id)
    assert apply_bio(p, {"situacion": "societario", "comunidad_autonoma": "MD"}) == []
    assert applicable_models(p) == ["100"]
    s = ob.obligations(p)
    assert any("Mis sociedades" in (o.note or "") for o in s.items)


def test_parse_amount_y_errores(app, user):
    assert _parse_amount("1.200.000") == D(1200000) and _parse_amount("180.000") == D(180000)
    assert _parse_amount("95.000,50") == D("95000.50") and _parse_amount("95000.5") == D("95000.5")
    p = get_profile(user.id)
    assert apply_bio(p, {**EMPRESA, "cifra_negocios_anterior": "mucho"})
    assert apply_bio(p, {**EMPRESA, "cifra_negocios_anterior": "-5"})
    assert apply_bio(p, {**EMPRESA, "primer_ejercicio_positivo": "20xx"})


def test_plazos_sociedades():
    dl = {d.key: d for d in deadlines_for_fiscal_year(2026, ["200", "202", "123", "193", "232"])}
    assert dl["200-2026-0A"].start == date(2027, 7, 1) and dl["200-2026-0A"].end == date(2027, 7, 26)
    assert dl["202-2026-1P"].end == date(2026, 4, 20)
    assert dl["202-2026-2P"].end == date(2026, 10, 20)
    assert dl["202-2026-3P"].end == date(2026, 12, 21)                     # 20-12-2026 es domingo
    assert dl["123-2026-4T"].end == date(2027, 1, 20)
    assert dl["193-2026-0A"].end == date(2027, 2, 1)                       # 31-01-2027 es domingo
    assert dl["232-2026-0A"].start == date(2027, 11, 1) and dl["232-2026-0A"].end == date(2027, 11, 30)
    assert period_label("1P") == "1.er pago (abril)"
    assert period_range(2026, "2P") == (date(2026, 1, 1), date(2026, 9, 30))
    assert period_range(2026, "3P") == (date(2026, 1, 1), date(2026, 11, 30))


def test_plazo_200_2025_se_traslada_al_lunes():
    dl = {d.key: d for d in deadlines_for_fiscal_year(2025, ["200"])}
    assert dl["200-2025-0A"].end == date(2026, 7, 27)


def test_hitos_registro_mercantil(app, user):
    p = _empresa(user)
    ev = mercantile_events(p, date(2027, 1, 1), date(2027, 12, 31))
    assert [e["date"] for e in ev] == [date(2027, 3, 31), date(2027, 4, 30), date(2027, 6, 30), date(2027, 7, 30)]
    assert all("2026" in e["title"] for e in ev)
    p.forma_juridica = "cooperativa"
    assert mercantile_events(p, date(2027, 1, 1), date(2027, 12, 31)) == []
    p.forma_juridica, p.situacion = "sl", "autonomo"
    assert mercantile_events(p, date(2027, 1, 1), date(2027, 12, 31)) == []


# ---------------------------------------------------------------------------
# Modelos 200 y 202
# ---------------------------------------------------------------------------
def test_modelo_200_micro_por_tramos(app, user):
    _empresa(user)
    _invoice(user, "emitida", date(2026, 3, 1), 200000)
    _invoice(user, "recibida", date(2026, 3, 1), 50000)
    r = calc_200(user.id, 2026, "0A", {"gastos_personal": "30000", "_sin_pf": "1"})
    assert r.box("RC") == D(120000) and r.box("BI") == D(120000)
    assert r.box("T1") == D(50000) and r.box("Q1") == D(9500)
    assert r.box("T2") == D(70000) and r.box("Q2") == D(14700)
    assert r.box("CL") == D(24200) and r.result == D(24200) and r.result_type == "ingresar"
    assert r.box("B202") == D(24200)


def test_modelo_200_limites(app, user):
    _empresa(user)
    _invoice(user, "emitida", date(2026, 3, 1), 2000000, irpf=D(15))
    r = calc_200(user.id, 2026, "0A", {"bin_compensar": "1800000", "reserva_nivelacion": "500000",
                                       "pagos_fraccionados": "1000", "_sin_pf": "1"})
    # 70 % de 2 M€ = 1,4 M€ (supera el mínimo de 1 M€)
    assert r.box("BIN") == D(1400000) and any("70 %" in w for w in r.warnings)
    assert r.box("RNIV") == D(60000)                                   # 10 % de la base
    assert r.box("RET") == D(300000) and r.box("PF") == D(1000)
    assert r.result_type == "devolver"
    assert any("1 M€ o más" in w for w in r.warnings)


def test_modelo_202_cuota(app, user):
    _empresa(user)
    r = calc_202(user.id, 2026, "2P", {"base_40_2": "10000"})
    assert r.box("03") == D(1800) and r.result == D(1800)
    r = calc_202(user.id, 2027, "1P", {})
    assert r.result == 0 and any("200 de 2025" in w for w in r.warnings)
    # El 200 presentado manda sobre la estimación
    f = TaxFiling(user_id=user.id, model="200", year=2026, period="0A", status="presentado",
                  data_json=json.dumps({"boxes": [{"code": "B202", "value": "5000"}]}))
    db.session.add(f)
    db.session.commit()
    r = calc_202(user.id, 2027, "2P", {})
    assert r.box("01") == D(5000) and r.result == D(900)


def test_modelo_202_cuota_estima_desde_facturas(app, user):
    _empresa(user)
    _invoice(user, "emitida", date(2025, 5, 1), 100000)
    r = calc_202(user.id, 2026, "2P", {})
    # 2025 micro: 21 % sobre 50.000 + 22 % sobre 50.000 = 21.500 → 18 % = 3.870
    assert r.box("01") == D(21500) and r.result == D(3870)


def test_modelo_202_base_y_pagos_anteriores(app, user):
    _empresa(user, modalidad_202="base")
    _invoice(user, "emitida", date(2026, 3, 1), 200000)
    _invoice(user, "recibida", date(2026, 3, 1), 50000)
    p1 = calc_202(user.id, 2026, "1P", {})
    # 13 % × 50.000 + 15 % × 100.000
    assert p1.box("BASE") == D(150000) and p1.result == D(21500)
    p2 = calc_202(user.id, 2026, "2P", {})
    assert p2.box("PA") == D(21500) and p2.result == 0
    _invoice(user, "emitida", date(2026, 10, 15), 100000)
    p3 = calc_202(user.id, 2026, "3P", {})
    assert p3.box("BASE") == D(250000) and p3.box("PA") == D(21500) and p3.result == D(15000)
    # El 200 descuenta los pagos fraccionados estimados
    r = calc_200(user.id, 2026, "0A", {})
    assert r.box("PF") == D(36500)


def test_modelo_202_base_obligatoria_mas_6m(app, user):
    _empresa(user, cifra_negocios_anterior="12.000.000")
    r = calc_202(user.id, 2026, "1P", {"modalidad": "cuota"})
    assert r.inputs["modalidad"] == "base"
    assert any("obligatoria" in w for w in r.warnings) and any("23 %" in w for w in r.warnings)


def test_modelos_123_193_232(app, user):
    _empresa(user, reparte_dividendos="on", operaciones_vinculadas="on")
    r = calc_123(user.id, 2026, "2T", {"dividendos": "10000", "perceptores": "2"})
    assert r.result == D(1900)
    db.session.add(TaxFiling(user_id=user.id, model="123", year=2026, period="2T", status="presentado",
                             data_json=json.dumps({"inputs": {"dividendos": "10000", "perceptores": "2"}})))
    db.session.commit()
    r193 = calc_193(user.id, 2026, "0A", {})
    assert r193.box("01") == D(10000) and r193.box("02") == D(1900)
    _invoice(user, "emitida", date(2026, 6, 1), 300000, number="V-1")
    r = calc_232(user.id, 2026, "0A", {})
    assert r is not None
    assert calculate("200", user.id, 2026, "0A", {}).model == "200"


# ---------------------------------------------------------------------------
# Web y MCP
# ---------------------------------------------------------------------------
def test_web_empresa(auth_client, user):
    data = {**EMPRESA, "activo_total": "250.000", "plantilla_media": "3"}
    r = auth_client.post("/mi-perfil/", data=data)
    assert r.status_code in (200, 302)
    p = get_profile(user.id)
    assert p.situacion == "empresa" and p.activo_total == D(250000)
    html = auth_client.get("/mi-perfil/").get_data(as_text=True)
    assert "Tu sociedad" in html and "Registro Mercantil" in html
    home = auth_client.get("/inicio").get_data(as_text=True)
    assert "Impuesto sobre Sociedades" in home and "No eres autónomo" not in home
    for code in ("200", "202", "123", "193", "232"):
        page = auth_client.get(f"/modelos/{code}")
        assert page.status_code == 200, code
    idx = auth_client.get("/modelos").get_data(as_text=True)
    assert "Impuesto sobre Sociedades" in idx
    cal = auth_client.get("/calendario?mes=2027-07").get_data(as_text=True)
    assert "s-rm" in cal
    ics = auth_client.get("/calendario.ics").get_data(as_text=True)
    assert "Registro Mercantil" in ics or "Depositar" in ics
    ss = auth_client.get("/seguridad-social/").get_data(as_text=True) \
        if auth_client.get("/seguridad-social/").status_code == 200 else auth_client.get("/seguridad-social").get_data(as_text=True)
    assert "Sistema RED" in ss


def test_mcp_empresa(client, app):
    u = make_user("sl@x.es")
    tok, raw = ApiToken.generate(u.id, "Claude")
    db.session.add(tok)
    db.session.commit()

    def call(name, args):
        return client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                         "params": {"name": name, "arguments": args}},
                           headers={"Authorization": f"Bearer {raw}"}).json["result"]

    res = call("guardar_perfil_fiscal", {"situacion": "empresa", "actividad": "Software", "forma_juridica": "sl",
                                         "cifra_negocios_anterior": 450000, "comunidad_autonoma": "MD",
                                         "tipo_actividad": "profesional", "clientes": "empresas"})
    assert not res["isError"], res
    sc = res["structuredContent"]
    assert "200" in sc["modelos_nuevos"] and "130" not in sc.get("modelos_nuevos", [])
    panel = call("panel_inicio", {})["structuredContent"]
    assert panel["impuesto_sociedades_estimado"] is not None
    cal = call("calendario_fiscal", {"desde": "2027-03-01", "hasta": "2027-07-31"})["structuredContent"]
    assert any(i.get("tipo") == "registro_mercantil" for i in cal["eventos"])
    m = call("calcular_modelo", {"modelo": "202", "ejercicio": 2026, "periodo": "2P", "datos_adicionales": {"base_40_2": 1000}})
    assert not m["isError"], m
