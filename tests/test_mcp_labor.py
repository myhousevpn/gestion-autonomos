"""MCP: personal, nóminas y territorio foral (todo lo de la web también por el MCP)."""
from app.extensions import db
from app.models import TaxProfile
from tests.test_mcp_parity import mcp  # noqa: F401  (fixture)


def test_mcp_payroll_cycle(mcp):  # noqa: F811
    p = TaxProfile.query.filter_by(user_id=mcp.user.id).first()
    p.nif, p.nombre_fiscal = "12345678Z", "Ana Autónoma"
    db.session.commit()
    assert mcp("tipos_contrato_laboral", anio=2026)["smi"]["anual"] == 17094.0
    e = mcp("guardar_trabajador", nombre="Marta", apellidos="Ruiz", nif="00000000T", fecha_nacimiento="1992-03-01",
            situacion_familiar=3, descendientes=[{"anio": 2024, "entero": True}], codigo_postal="28013")["trabajador"]
    c = mcp("guardar_contrato_laboral", trabajador_id=e["id"], tipo="indefinido", inicio="2026-01-01",
            salario_bruto_anual=24000, num_pagas=14, grupo_cotizacion=7, convenio="Comercio")
    assert c["contrato"]["clave_sepe"] == "100" and c["pdf"].endswith("/pdf")
    err = mcp("guardar_contrato_laboral", check=False, trabajador_id=e["id"], tipo="temporal_produccion",
              inicio="2026-01-01", fin="2026-02-01", salario_bruto_anual=24000)
    assert err["isError"] and "causa" in err["content"][0]["text"]
    assert mcp("resumen_personal")["activos"] == 1
    sim = mcp("simular_nomina", anio=2026, mes=3, salario_bruto_anual=22000)
    assert sim["totales"]["liquido"] > 0 and sim["coste_anual_empresa_aprox"] > 22000
    ret = mcp("calcular_retencion_irpf", anio=2026, retribucion_anual=25000, cotizaciones_anuales=1625)
    assert ret["tipo"] == 14.09
    slips = mcp("calcular_nominas", anio=2026, mes=1)["nominas"]
    assert len(slips) == 1
    sid = slips[0]["id"]
    v = mcp("ajustar_nomina", id=sid, incentivos=100, otros_devengos=[{"concepto": "Plus idiomas", "importe": 50}])
    assert v["devengado"] > slips[0]["devengado"]
    assert mcp("obtener_nomina", id=sid)["detalle"]["retencion"]["pasos"]
    assert mcp("cambiar_estado_nomina", id=sid, estado="confirmada")["estado"] == "confirmada"
    assert mcp("eliminar_nomina", check=False, id=sid)["isError"]
    assert mcp("cambiar_estado_nomina", id=sid, estado="pagada", fecha_pago="2026-01-30")["fecha_pago"] == "2026-01-30"
    assert mcp("listar_nominas", anio=2026, mes=1)["totales"]["liquido"] > 0
    ss = mcp("seguros_sociales_trabajadores", anio=2026, mes=1)
    assert ss["total"] > 0 and ss["vence"] == "2026-02-28"
    assert mcp("registrar_pago_seguros_sociales", anio=2026, mes=1, fecha_pago="2026-02-27")["importe"] == ss["total"]
    t = mcp("fichar_jornada", trabajador_id=e["id"], dia="2026-01-05", entrada="08:00", salida="16:00")
    assert t["horas"] == 8.0
    assert mcp("resumen_jornada", anio=2026, mes=1)["resumen"][0]["horas"] == 8.0
    assert mcp("anular_fichaje", check=False, id=t["id"])["isError"]  # sin motivo
    assert mcp("anular_fichaje", id=t["id"], motivo="Hora de salida equivocada")["anulado"]
    assert mcp("resumen_jornada", anio=2026, mes=1)["resumen"][0]["horas"] == 0
    cert = mcp("certificado_retenciones", trabajador_id=e["id"], anio=2026)
    assert cert["rendimientos_integros"] > 0 and cert["descargar_pdf_con"] == "descargar_certificado_retenciones_pdf"
    import base64

    def pdf_ok(r, name_start):
        return base64.b64decode(r["contenido_base64"])[:5] == b"%PDF-" and r["nombre_fichero"].startswith(name_start) \
            and r["tipo_mime"] == "application/pdf" and r["url"]
    assert pdf_ok(mcp("descargar_nomina_pdf", id=sid), "nomina-2026-01-00000000T")
    assert pdf_ok(mcp("descargar_contrato_laboral_pdf", id=c["contrato"]["id"]), "contrato-00000000T")
    assert pdf_ok(mcp("descargar_certificado_retenciones_pdf", trabajador_id=e["id"], anio=2026),
                  "certificado-retenciones-2026")
    err = mcp("descargar_finiquito_pdf", check=False, id=c["contrato"]["id"])
    assert err["isError"] and "extinguir_contrato_laboral" in err["content"][0]["text"]
    assert len(mcp("tramites_laborales")["pasos"]) == 5
    assert mcp("obtener_trabajador", id=e["id"])["nominas"]
    sim = mcp("extinguir_contrato_laboral", id=c["contrato"]["id"], fecha_baja="2026-03-31", causa="despido_improcedente")
    assert sim["simulacion"] and sim["finiquito"]["indemnizacion"] > 0
    done = mcp("extinguir_contrato_laboral", id=c["contrato"]["id"], fecha_baja="2026-03-31", causa="despido_improcedente",
               simular=False)
    assert done["nomina_finiquito"]["tipo"] == "finiquito"
    assert pdf_ok(mcp("descargar_finiquito_pdf", id=c["contrato"]["id"]), "finiquito-00000000T-2026-03-31")
    draft = done["nomina_mes"]["id"]
    err = mcp("descargar_nomina_pdf", check=False, id=draft)
    assert err["isError"] and "borrador" in err["content"][0]["text"]
    mcp("cambiar_estado_nomina", id=done["nomina_finiquito"]["id"], estado="confirmada")
    assert pdf_ok(mcp("descargar_nomina_pdf", id=done["nomina_finiquito"]["id"]), "finiquito-2026-03")
    assert mcp("eliminar_trabajador", check=False, id=e["id"])["isError"]
    e2 = mcp("guardar_trabajador", nombre="Temp", apellidos="Borrar", nif="00000001R")["trabajador"]
    assert mcp("eliminar_trabajador", id=e2["id"])["eliminado"]


def test_mcp_foral(mcp):  # noqa: F811
    assert mcp("resumen_foral")["estado"]["territorio"] == "comun"
    st = mcp("configurar_territorio", territorio="bizkaia", rendimiento_penultimo=40000, licencia_ticketbai="TBAIBI000",
             entorno="pruebas")
    assert st["territorio"] == "bizkaia" and st["aplica_ticketbai"]
    res = mcp("resumen_foral")
    assert res["pago_fraccionado"]["cuota"] == 2000.0 and res["hacienda_foral"]["modelos"]
    assert any(p["modelo"] == "F69" for p in mcp("plazos_forales", territorio="navarra", anio=2026)["plazos"])
    assert mcp("listar_ticketbai")["cadena"]["ok"]
    assert mcp("enviar_ticketbai", check=False)["isError"]
    assert "error" in mcp("enviar_ticketbai", usuario_ha_confirmado=True)


def test_mcp_labor_isolation_between_users(mcp):  # noqa: F811
    """Con tu token no se ven ni se descargan los trabajadores, nóminas ni contratos de otro usuario."""
    from app.labor import service
    from tests.conftest import make_user

    other = make_user("ajeno@example.com")
    e = service.save_employee(other.id, {"first_name": "Ajeno", "last_names": "X", "nif": "00000000T"})
    c, _ = service.save_contract(other.id, e, {"tipo": "indefinido", "inicio": "2026-01-01",
                                               "salario_bruto_anual": 20000, "convenio": "X"})
    s = service.generate_month(other.id, 2026, 1)[0]
    service.set_status(s, "confirmada")
    db.session.commit()
    for name, args in (("obtener_trabajador", {"id": e.id}), ("descargar_nomina_pdf", {"id": s.id}),
                       ("descargar_contrato_laboral_pdf", {"id": c.id}), ("descargar_finiquito_pdf", {"id": c.id}),
                       ("descargar_certificado_retenciones_pdf", {"trabajador_id": e.id, "anio": 2026}),
                       ("cambiar_estado_nomina", {"id": s.id, "estado": "pagada"})):
        r = mcp(name, check=False, **args)
        assert r["isError"] and "No existe" in r["content"][0]["text"], name
    assert mcp("resumen_personal")["trabajadores"] == 0
