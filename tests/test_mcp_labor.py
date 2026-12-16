"""MCP: personal, nóminas y territorio foral (todo lo de la web también por el MCP)."""
from app.extensions import db
from app.models import TaxProfile
from tests.test_mcp_parity import mcp  # noqa: F401  (fixture)


def test_mcp_payroll_cycle(mcp):  # noqa: F811
    p = TaxProfile.query.filter_by(user_id=mcp.user.id).first()
    p.nif, p.nombre_fiscal = "12345678Z", "Ana Autónoma"
    db.session.commit()
    assert mcp("contrato_tipos", anio=2026)["smi"]["anual"] == 17094.0
    e = mcp("trabajador_guardar", first_name="Marta", last_names="Ruiz", nif="00000000T", birth_date="1992-03-01",
            situacion_familiar=3, descendientes=[{"anio": 2024, "entero": True}], postal_code="28013")["trabajador"]
    c = mcp("contrato_guardar", trabajador_id=e["id"], tipo="indefinido", start_date="2026-01-01",
            salario_bruto_anual=24000, num_pagas=14, grupo_cotizacion=7, convenio="Comercio")
    assert c["contrato"]["clave_sepe"] == "100" and c["pdf"].endswith("/pdf")
    err = mcp("contrato_guardar", check=False, trabajador_id=e["id"], tipo="temporal_produccion",
              start_date="2026-01-01", end_date="2026-02-01", salario_bruto_anual=24000)
    assert err["isError"] and "causa" in err["content"][0]["text"]
    assert mcp("personal_resumen")["activos"] == 1
    sim = mcp("nomina_simular", anio=2026, mes=3, salario_bruto_anual=22000)
    assert sim["totales"]["liquido"] > 0 and sim["coste_anual_empresa_aprox"] > 22000
    ret = mcp("retencion_irpf_calcular", anio=2026, retribucion_anual=25000, cotizaciones_anuales=1625)
    assert ret["tipo"] == 14.09
    slips = mcp("nominas_calcular", anio=2026, mes=1)["nominas"]
    assert len(slips) == 1
    sid = slips[0]["id"]
    v = mcp("nomina_variables", id=sid, incentivos=100, otros_devengos=[{"concepto": "Plus idiomas", "importe": 50}])
    assert v["devengado"] > slips[0]["devengado"]
    assert mcp("nomina_ver", id=sid)["detalle"]["retencion"]["pasos"]
    assert mcp("nomina_estado", id=sid, estado="confirmada")["estado"] == "confirmada"
    assert mcp("nomina_eliminar", check=False, id=sid)["isError"]
    assert mcp("nomina_estado", id=sid, estado="pagada", fecha_pago="2026-01-30")["fecha_pago"] == "2026-01-30"
    assert mcp("nominas_listar", anio=2026, mes=1)["totales"]["liquido"] > 0
    ss = mcp("seguros_sociales_mes", anio=2026, mes=1)
    assert ss["total"] > 0 and ss["vence"] == "2026-02-28"
    assert mcp("seguros_sociales_pagado", anio=2026, mes=1, fecha_pago="2026-02-27")["importe"] == ss["total"]
    t = mcp("jornada_fichar", trabajador_id=e["id"], dia="2026-01-05", entrada="08:00", salida="16:00")
    assert t["horas"] == 8.0
    assert mcp("jornada_resumen", anio=2026, mes=1)["resumen"][0]["horas"] == 8.0
    assert mcp("jornada_borrar", id=t["id"])["borrado"]
    assert mcp("certificado_retenciones", trabajador_id=e["id"], anio=2026)["rendimientos_integros"] > 0
    assert len(mcp("tramites_laborales")["pasos"]) == 5
    assert mcp("trabajador_ver", id=e["id"])["nominas"]
    sim = mcp("contrato_extinguir", id=c["contrato"]["id"], fecha_baja="2026-03-31", causa="despido_improcedente")
    assert sim["simulacion"] and sim["finiquito"]["indemnizacion"] > 0
    done = mcp("contrato_extinguir", id=c["contrato"]["id"], fecha_baja="2026-03-31", causa="despido_improcedente",
               simular=False)
    assert done["nomina_finiquito"]["tipo"] == "finiquito"
    assert mcp("trabajador_eliminar", check=False, id=e["id"])["isError"]
    e2 = mcp("trabajador_guardar", first_name="Temp", last_names="Borrar", nif="00000001R")["trabajador"]
    assert mcp("trabajador_eliminar", id=e2["id"])["eliminado"]


def test_mcp_foral(mcp):  # noqa: F811
    assert mcp("foral_resumen")["estado"]["territorio"] == "comun"
    st = mcp("foral_configurar", territorio="bizkaia", rendimiento_penultimo=40000, licencia_ticketbai="TBAIBI000",
             entorno="pruebas")
    assert st["territorio"] == "bizkaia" and st["aplica_ticketbai"]
    res = mcp("foral_resumen")
    assert res["pago_fraccionado"]["cuota"] == 2000.0 and res["hacienda_foral"]["modelos"]
    assert any(p["modelo"] == "F69" for p in mcp("foral_plazos", territorio="navarra", anio=2026)["plazos"])
    assert mcp("ticketbai_registros")["cadena"]["ok"]
    assert mcp("ticketbai_enviar", check=False)["isError"]
    assert "error" in mcp("ticketbai_enviar", usuario_ha_confirmado=True)
