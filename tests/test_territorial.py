"""IGIC (Canarias), IPSI (Ceuta y Melilla), ventanilla única (369) y bienes en el extranjero (720 y 721)."""
from datetime import date
from decimal import Decimal

import pytest
from werkzeug.datastructures import MultiDict

from app.extensions import db
from app.fiscal import extranjero, indirectos
from app.fiscal.calculators import calculate
from app.fiscal.calendar import applicable_models
from app.invoices import services
from app.models import Contact, Invoice, InvoiceSeries, TaxFiling, TaxProfile, UserSettings
from tests.conftest import login, make_user

D = Decimal


def _profile(u, **kw):
    p = TaxProfile.query.filter_by(user_id=u.id).first()
    for k, v in kw.items():
        setattr(p, k, v)
    db.session.commit()
    return p


def _contact(u, country="ES", eu_operator=False, nif="B12345674", name=None):
    c = Contact(user_id=u.id, kind="ambos", name=name or f"Cliente {country}", nif=nif, country=country,
                is_eu_operator=eu_operator, address="Calle 1", postal_code="35001", city="Ciudad")
    db.session.add(c)
    db.session.commit()
    return c


def _invoice(u, contact, *, direction="emitida", price="1000", d="2026-02-10", kind="nacional", rate=None,
             category=None, tax=None, issue=True, irpf="0", oss_country=None, number="P-1", deductible=True):
    form = MultiDict({"contact_id": str(contact.id), "issue_date": d, "operation_kind": kind, "irpf_rate": irpf,
                      "line_desc": "Servicio", "line_qty": "1", "line_price": price, "line_discount": "0"})
    if rate is not None:
        form["line_vat"] = rate
    if tax:
        form["tax_kind"] = tax
    if oss_country:
        form["oss_country"] = oss_country
    if direction == "emitida":
        series = InvoiceSeries.query.filter_by(user_id=u.id, is_default=True).first()
        form.update({"series_id": str(series.id), "invoice_type": "F1", "category": category or "servicios"})
        inv = Invoice(user_id=u.id, direction="emitida", status="borrador")
    else:
        form.update({"number": number, "category": category or "otros", "deductible": "on" if deductible else "",
                     "deductible_pct": "100"})
        inv = Invoice(user_id=u.id, direction="recibida", status="registrada")
    services.fill_from_form(inv, form, u.id)
    db.session.add(inv)
    db.session.flush()
    if direction == "emitida" and issue:
        services.issue(inv)
    db.session.commit()
    return inv


# ---------------------------------------------------------------------------------------------------------- IGIC
def test_canarias_invoices_carry_igic_and_go_to_420_not_303(app):
    u = make_user()
    _profile(u, comunidad_autonoma="CN")
    client = _contact(u)
    inv = _invoice(u, client, price="1000")
    assert inv.tax_kind == "IGIC" and inv.vat_total == D("70.00") and inv.tax_label == "IGIC"
    supplier = _contact(u, name="Proveedor canario")
    _invoice(u, supplier, direction="recibida", price="200", rate="7", number="F-9")
    r303 = calculate("303", u.id, 2026, "1T")
    assert r303.box("27") == D("0.00") and r303.box("45") == D("0.00")
    r420 = calculate("420", u.id, 2026, "1T")
    assert r420.box("BI 7 %") == D("1000.00") and r420.box("CU 7 %") == D("70.00")
    assert r420.box("CU INT C") == D("14.00") and r420.result == D("56.00") and r420.result_type == "ingresar"
    assert not r420.official_codes
    assert {"420", "425"} <= set(applicable_models(TaxProfile.query.filter_by(user_id=u.id).first()))
    assert "303" not in applicable_models(TaxProfile.query.filter_by(user_id=u.id).first())


def test_igic_rejects_iva_rates_and_intracom(app):
    u = make_user()
    _profile(u, comunidad_autonoma="CN")
    c = _contact(u)
    with pytest.raises(services.InvoiceError, match="Tipo de IGIC no válido"):
        _invoice(u, c, rate="21")
    with pytest.raises(services.InvoiceError, match="exportaciones"):
        _invoice(u, _contact(u, "DE", True), kind="intracomunitaria")


def test_420_compensates_negative_quarters(app):
    u = make_user()
    _profile(u, comunidad_autonoma="CN")
    sup = _contact(u, name="Proveedor")
    _invoice(u, sup, direction="recibida", price="1000", rate="7", d="2026-02-01", number="F-1")
    q1 = calculate("420", u.id, 2026, "1T")
    assert q1.result == D("-70.00") and q1.result_type == "compensar"
    _invoice(u, _contact(u), price="3000", d="2026-05-02")
    q2 = calculate("420", u.id, 2026, "2T")
    assert q2.box("COMP") == D("70.00") and q2.result == D("140.00")


def test_repep_invoices_without_igic_and_only_425(app):
    u = make_user()
    p = _profile(u, comunidad_autonoma="CN", igic_regimen="repep")
    inv = _invoice(u, _contact(u), price="500")
    assert inv.operation_kind == "exenta" and inv.vat_total == D("0.00")
    assert "Exención franquicia fiscal" in inv.legal_mention
    models = applicable_models(p)
    assert "425" in models and "420" not in models
    r = calculate("425", u.id, 2026, "0A")
    assert r.box("VOLUMEN") == D("500.00") and r.result_type == "informativa"
    xml = _verifactu_xml(u, inv)
    assert xml is None or ("<sum1:Impuesto>03</sum1:Impuesto>" in xml and "E6" in xml)


def _verifactu_xml(u, inv):
    s = UserSettings.query.filter_by(user_id=u.id).first()
    if not s.verifactu_enabled:
        return None
    rec = next((r for r in inv.verifactu_records if r.record_type == "alta"), None)
    return rec.xml_payload if rec else None


def test_verifactu_tax_codes(app):
    from app.verifactu.service import _desglose_xml

    u = make_user()
    _profile(u, comunidad_autonoma="CN")
    inv = _invoice(u, _contact(u), issue=False)
    xml = _desglose_xml(inv)
    assert "<sum1:Impuesto>03</sum1:Impuesto><sum1:ClaveRegimen>01</sum1:ClaveRegimen>" in xml
    _profile(u, comunidad_autonoma="ML")
    inv2 = _invoice(u, _contact(u, name="Cliente Melilla"), issue=False)
    xml2 = _desglose_xml(inv2)
    # IPSI: la AEAT exige la clave de régimen (01, 08, 11, 18, 19 o 20) y rechaza el registro sin ella desde el
    # 1-1-2027 (validación 15.6 del documento de validaciones, v1.2.2).
    assert "<sum1:Impuesto>02</sum1:Impuesto><sum1:ClaveRegimen>01</sum1:ClaveRegimen>" \
           "<sum1:CalificacionOperacion>S1" in xml2


# ---------------------------------------------------------------------------------------------------------- IPSI
def test_ceuta_ipsi_invoice_model_and_irpf(app):
    u = make_user()
    p = _profile(u, comunidad_autonoma="CE")
    assert services.default_irpf_rate(p) == D("6.00")
    inv = _invoice(u, _contact(u), price="1000", irpf="6")
    assert inv.tax_kind == "IPSI" and inv.vat_total == D("40.00")
    _invoice(u, _contact(u, name="Asesoría"), direction="recibida", price="100", rate="4", number="G-1")
    r = calculate("IPSI", u.id, 2026, "1T")
    assert r.box("CU 4 %") == D("40.00") and r.result == D("40.00") and r.box("SOPORT") == D("4.00")
    r130 = calculate("130", u.id, 2026, "1T")
    # el IPSI soportado no se deduce: es gasto (100 + 4); pago fraccionado al 8 % (reducción del 60 %)
    assert r130.box("02") >= D("104.00")
    assert r130.box("04") == (r130.box("03") * D("0.08")).quantize(D("0.01"))
    assert "IPSI" in applicable_models(p) and "303" not in applicable_models(p)


# ---------------------------------------------------------------------------------------------------------- OSS
def test_oss_threshold_forces_destination_vat(app):
    u = make_user()
    consumer = _contact(u, "DE", eu_operator=False, nif="L01X00T47", name="Klaus (particular)")
    _invoice(u, consumer, price="9000", category="servicios_electronicos", rate="21")  # bajo el umbral: IVA español
    with pytest.raises(services.InvoiceError, match="ventanilla única|10.000"):
        _invoice(u, consumer, price="2000", category="servicios_electronicos", rate="21", d="2026-03-01")
    db.session.rollback()
    # servicios profesionales generales a un particular: siguen con IVA español (art. 69 LIVA), sin umbral
    _invoice(u, consumer, price="5000", category="servicios", rate="21", d="2026-03-02")
    with pytest.raises(services.InvoiceError, match="alta en la ventanilla única"):
        _invoice(u, consumer, price="2000", category="servicios_electronicos", kind="oss", d="2026-03-03")
    db.session.rollback()
    _profile(u, oss_registrado=True)
    inv = _invoice(u, consumer, price="2000", category="servicios_electronicos", kind="oss", d="2026-03-04")
    assert inv.oss_country == "DE" and inv.vat_total == D("380.00") and inv.tax_label == "IVA de Alemania"
    r = calculate("369", u.id, 2026, "1T")
    assert r.box("DE CU 19 %") == D("380.00") and r.result == D("380.00")
    r303 = calculate("303", u.id, 2026, "1T")
    assert r303.box("123") == D("2000.00")
    assert r303.box("09") == D("2940.00")  # 9.000 + 5.000 al 21 %: la venta OSS no va al devengado
    from app.verifactu.service import _desglose_xml

    xml = _desglose_xml(inv)
    assert "<sum1:ClaveRegimen>17</sum1:ClaveRegimen><sum1:CalificacionOperacion>N2" in xml
    assert "<sum1:BaseImponibleOimporteNoSujeto>2380.00<" in xml
    assert "369" in applicable_models(TaxProfile.query.filter_by(user_id=u.id).first())


def test_oss_reduced_rate_needs_confirmation(app):
    u = make_user()
    _profile(u, oss_registrado=True)
    consumer = _contact(u, "FR", nif="", name="Marie (particulier)")
    with pytest.raises(services.InvoiceError, match="TEDB"):
        _invoice(u, consumer, kind="oss", category="ventas", rate="5.5", issue=False)
    db.session.rollback()
    form_ok = MultiDict({"contact_id": str(consumer.id), "issue_date": "2026-02-10", "operation_kind": "oss",
                         "irpf_rate": "15", "line_desc": "Libro", "line_qty": "1", "line_price": "100",
                         "line_vat": "5.5", "oss_reduced_ok": "on", "category": "ventas", "invoice_type": "F1",
                         "series_id": str(InvoiceSeries.query.filter_by(user_id=u.id, is_default=True).first().id)})
    inv = Invoice(user_id=u.id, direction="emitida", status="borrador")
    services.fill_from_form(inv, form_ok, u.id)
    assert inv.vat_total == D("5.50") and inv.irpf_rate == 0


def test_oss_rejects_business_customers(app):
    u = make_user()
    _profile(u, oss_registrado=True)
    company = _contact(u, "FR", eu_operator=True, nif="FR12345678901")
    with pytest.raises(services.InvoiceError, match="intracomunitaria"):
        _invoice(u, company, kind="oss", category="ventas")


# ---------------------------------------------------------------------------------------------------------- 720/721
def test_720_first_year_increase_rule_and_extinction(app):
    u = make_user()
    a = extranjero.save_asset(u.id, None, {"kind": "C", "subkind": "1", "condition": "1", "description": "Cuenta N26",
                                           "country": "DE", "entity_name": "N26 Bank", "identifier": "DE89370400440532013000"})
    extranjero.set_value(a, 2024, {"value": "60000", "average_q4": "55000"})
    b = extranjero.save_asset(u.id, None, {"kind": "B", "subkind": "1", "condition": "1",
                                           "description": "Apartamento en Lisboa", "country": "PT"})
    extranjero.set_value(b, 2024, {"value": "40000"})
    db.session.commit()
    r = calculate("720", u.id, 2024, "0A")
    assert r.box("C DECLARA") == "SÍ" and r.box("B DECLARA") == "NO" and r.box("OBLIGADO") == "SÍ"
    db.session.add(TaxFiling(user_id=u.id, model="720", year=2024, period="0A", status="presentado",
                             data_json=__import__("json").dumps(r.to_dict())))
    extranjero.set_value(a, 2025, {"value": "70000", "average_q4": "65000"})  # +10.000: no vuelve a presentarse
    extranjero.set_value(b, 2025, {"value": "40000"})
    db.session.commit()
    r25 = calculate("720", u.id, 2025, "0A")
    assert r25.box("C DECLARA") == "NO" and r25.box("OBLIGADO") == "NO"
    a.extinguished_on = date(2026, 6, 1)
    extranjero.set_value(a, 2026, {"value": "0", "average_q4": "0"})
    extranjero.set_value(b, 2026, {"value": "40000"})
    db.session.commit()
    r26 = calculate("720", u.id, 2026, "0A")
    assert r26.box("C DECLARA") == "SOLO BAJAS" and r26.box("OBLIGADO") == "SÍ"
    row = next(x for x in r26.tables[0]["rows"] if x["clave"] == "C")
    assert row["origen"] == "C" and row["incluido"] == "Sí"


def test_721_crypto_needs_custodian_and_threshold(app):
    u = make_user()
    with pytest.raises(extranjero.AssetError, match="autocustodia"):
        extranjero.save_asset(u.id, None, {"kind": "M", "description": "Bitcoin", "country": "MT"})
    m = extranjero.save_asset(u.id, None, {"kind": "M", "condition": "T", "description": "Bitcoin en Binance",
                                           "country": "MT", "entity_name": "Binance", "identifier": "BTC"})
    extranjero.set_value(m, 2025, {"units": "0.7", "unit_price": "80000", "price_source": "CoinMarketCap"})
    db.session.commit()
    r = calculate("721", u.id, 2025, "0A")
    assert r.box("M 31DIC") == D("56000.00") and r.box("OBLIGADO") == "SÍ"
    assert "721" in applicable_models(TaxProfile.query.filter_by(user_id=u.id).first())


def test_pages_render(app, client):
    u = make_user()
    _profile(u, comunidad_autonoma="CN", oss_registrado=True)
    login(client, u, app)
    for path in ("/modelos/420", "/modelos/425", "/modelos/IPSI", "/modelos/369", "/modelos/720", "/modelos/721",
                 "/bienes-extranjero", "/bienes-extranjero/nuevo", "/facturas/nueva/emitida", "/mi-perfil/",
                 "/modelos", "/calendario", "/ayuda"):
        r = client.get(path)
        assert r.status_code == 200, path
    html = client.get("/modelos/420").data.decode()
    assert "Agencia Tributaria Canaria" in html and "Abrir en la ATC" in html
    r = client.post("/bienes-extranjero/nuevo", data={
        "ejercicio": "2025", "kind": "C", "subkind": "2", "condition": "1", "description": "Ahorro en ING",
        "country": "NL", "entity_name": "ING", "identifier": "NL91ABNA0417164300", "value": "52.000,00",
        "average_q4": "51000"}, follow_redirects=True)
    assert r.status_code == 200 and "Ahorro en ING" in r.data.decode()
    assert "Bienes en el extranjero" in client.get("/inicio").data.decode()


def test_eu_rates_table_is_complete():
    assert len(indirectos.EU_STANDARD_RATES) == 26  # los 27 Estados miembros menos España
    assert indirectos.EU_STANDARD_RATES["FI"] == D("25.5") and indirectos.EU_STANDARD_RATES["HU"] == D("27")
    assert indirectos.eu_code("EL") == "GR"


# ---------------------------------------------------------------------------------------------------------- MCP
from tests.test_mcp_parity import mcp  # noqa: E402,F401


def test_mcp_igic_invoice_defaults_and_tools(mcp):  # noqa: F811
    _profile(mcp.user, comunidad_autonoma="CN")
    info = mcp("impuesto_indirecto")
    assert info["impuesto"] == "IGIC" and info["tipo_por_defecto"] == 7.0 and "420" in info["modelos"]
    r = mcp("crear_factura", tipo="emitida", contacto={"nombre": "Cliente Canario", "nif": "B12345674",
                                                       "direccion": "Calle 1", "codigo_postal": "35001",
                                                       "ciudad": "Las Palmas"},
            lineas=[{"descripcion": "Diseño", "precio": 100}])
    f = r["factura"]
    assert f["impuesto"] == "IGIC" and f["lineas"][0]["iva_pct"] == 7.0
    calc = mcp("calcular_modelo", modelo="420", ejercicio=date.today().year,
               periodo=f"{(date.today().month - 1) // 3 + 1}T")
    assert calc["casillas_oficiales"] is False
    g = mcp("registrar_factura_recibida", proveedor_nombre="Papelería", numero="T-1", base_imponible=50)
    assert g["factura"]["impuesto"] == "IGIC" and g["factura"]["iva"] == 3.5


def test_mcp_oss_and_foreign_assets(mcp):  # noqa: F811
    st = mcp("estado_ventanilla_unica", ejercicio=2026)
    assert st["umbral"] == 10000.0 and st["tipos_generales_iva_ue"]["DE"] == 19.0
    r = mcp("guardar_bien_extranjero", tipo="C", subclave="1", condicion="1", descripcion="Cuenta en Revolut",
            pais="LT", entidad="Revolut Bank UAB", identificacion="LT601010012345678901",
            valoracion={"ejercicio": 2025, "valor": 75000, "saldo_medio_4t": 70000})
    assert r["modelo"] == "720" and r["bien"]["valoraciones"][0]["valor"] == 75000.0
    lst = mcp("listar_bienes_extranjero", ejercicio=2025)
    assert lst["modelos"]["720"]["obligado"] is True and lst["modelos"]["720"]["bloques"]["C"] == "SÍ"
    bad = mcp("guardar_bien_extranjero", check=False, tipo="M", descripcion="BTC", pais="MT")
    assert bad["isError"] and "autocustodia" in bad["content"][0]["text"]
    d = mcp("eliminar_bien_extranjero", id=r["bien"]["id"])
    assert d["ok"]


def test_eu_consumer_is_not_operator(app):
    from werkzeug.datastructures import MultiDict as MD

    from app.contacts.routes import _fill
    from app.models import Contact

    c = Contact(user_id=1)
    _fill(c, MD({"name": "Klaus", "country": "DE", "nif": "L01X00T47"}))
    assert c.is_eu_operator is False  # particular: sin NIF-IVA con prefijo
    _fill(c, MD({"name": "Müller GmbH", "country": "DE", "nif": "DE123456789"}))
    assert c.is_eu_operator is True  # NIF-IVA alemán
    _fill(c, MD({"name": "Müller GmbH", "country": "DE", "nif": "DE123456789", "eu_flag_present": "1"}))
    assert c.is_eu_operator is False  # la casilla del formulario manda
    _fill(c, MD({"name": "Nikos", "country": "GR", "nif": "EL123456789"}))
    assert c.is_eu_operator is True  # Grecia usa el prefijo EL


def test_quote_follows_igic_repep_and_oss_rules(app):
    from app.quotes import services as qs

    u = make_user()
    _profile(u, comunidad_autonoma="CN", igic_regimen="repep")
    c = _contact(u)
    q = qs.new_quote(u.id)
    assert q.tax_kind == "IGIC"
    qs.fill(q, MultiDict({"contact_id": str(c.id), "issue_date": "2026-03-01", "operation_kind": "nacional",
                          "irpf_rate": "0", "line_desc": "Web", "line_qty": "1", "line_price": "500",
                          "line_vat": "0"}), u.id)
    db.session.add(q)
    db.session.flush()
    assert q.operation_kind == "exenta" and q.vat_total == 0 and indirectos.REPEP_MENTION in q.legal_mention
    inv = qs.to_invoice(q)
    assert inv.tax_kind == "IGIC" and inv.vat_total == 0 and indirectos.REPEP_MENTION in inv.legal_mention

    _profile(u, comunidad_autonoma="MD", igic_regimen="general", oss_registrado=True, oss_desde=date(2026, 1, 1))
    de = _contact(u, "DE", nif="", name="Lena")
    q2 = qs.new_quote(u.id)
    form = {"contact_id": str(de.id), "issue_date": "2026-03-01", "operation_kind": "oss",
            "category": "servicios_electronicos", "irpf_rate": "15", "line_desc": "App", "line_qty": "1",
            "line_price": "100", "line_vat": "7"}
    with pytest.raises(qs.QuoteError, match="TEDB"):
        qs.fill(q2, MultiDict(form), u.id)
    form["line_vat"] = "19"
    qs.fill(q2, MultiDict(form), u.id)
    assert q2.irpf_rate == 0 and q2.vat_total == D("19.00") and q2.tax_label == "IVA de Alemania"


def test_expense_to_business_invoice_uses_home_tax(app):
    from app.finance.services import register_as_business_invoice
    from app.models import PersonalExpense

    u = make_user()
    _profile(u, comunidad_autonoma="CN", igic_regimen="general")
    e = PersonalExpense(user_id=u.id, date=date(2026, 3, 2), concept="Portátil", amount=D("107"),
                        merchant="Tienda Las Palmas", fiscal_status="actividad", category="otros")
    db.session.add(e)
    db.session.commit()
    inv = register_as_business_invoice(e, u, {"numero": "T-1"})  # sin tipo: IGIC general 7 %
    assert inv.tax_kind == "IGIC" and inv.vat_total == D("7.00") and inv.base_total == D("100.00")
    e2 = PersonalExpense(user_id=u.id, date=date(2026, 3, 3), concept="Licencia", amount=D("121"),
                         merchant="Proveedor Madrid", fiscal_status="actividad", category="otros")
    db.session.add(e2)
    db.session.commit()
    inv2 = register_as_business_invoice(e2, u, {"numero": "M-1", "tipo_iva": "IVA|21"})  # proveedor peninsular
    assert inv2.tax_kind == "IVA" and inv2.vat_total == D("21.00")


def test_operation_labels_follow_tax(app):
    from app.models import operation_label

    assert operation_label("nacional", "IGIC") == "Operación interior (IGIC)"
    assert operation_label("exenta", "IPSI") == "Exenta de IPSI"
    assert "IVA" in operation_label("nacional", "IVA")


def test_quote_pdf_uses_igic_label(app):
    import io

    import pypdf

    from app.pdf import invoice_pdf
    from app.quotes import services as qs

    u = make_user()
    p = _profile(u, comunidad_autonoma="CN", igic_regimen="general")
    c = _contact(u)
    q = qs.new_quote(u.id)
    qs.fill(q, MultiDict({"contact_id": str(c.id), "issue_date": "2026-03-01", "operation_kind": "nacional",
                          "irpf_rate": "15", "line_desc": "Web", "line_qty": "1", "line_price": "1000",
                          "line_vat": "7"}), u.id)
    db.session.add(q)
    db.session.flush()
    text = "".join(pg.extract_text() for pg in pypdf.PdfReader(io.BytesIO(invoice_pdf(q, p, None))).pages)
    assert "Cuota IGIC" in text and "Cuota IVA" not in text and "7 %" in text
