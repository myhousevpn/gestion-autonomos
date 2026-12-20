"""Conformidad de los registros Verifactu con la normativa y los esquemas de la AEAT.

* Los XML se validan contra los XSD oficiales (``tests/aeat_xsd``: SuministroLR, SuministroInformacion y
  RespuestaSuministro tal como los publica la AEAT; solo el import de xmldsig apunta a un esquema mínimo local para
  no depender de la red).
* Las reglas de negocio comprobadas son las del documento «Validaciones y errores» v1.2.2 de la AEAT.
* Ninguna prueba conecta con la AEAT: las respuestas del servicio web se simulan.
"""
from __future__ import annotations

import re
from datetime import date, timedelta
from decimal import Decimal as D
from functools import cache
from pathlib import Path

import pytest
from lxml import etree
from werkzeug.datastructures import MultiDict

from app.extensions import db
from app.invoices import services
from app.models import Contact, Invoice, InvoiceSeries, TaxProfile, UserSettings, VerifactuRecord
from app.verifactu import sender
from app.verifactu import service as vf
from tests.conftest import certificado_de_prueba, make_user

XSD_DIR = Path(__file__).parent / "aeat_xsd"
NS_SUM = vf.NS_SUM
NS_SUM1 = vf.NS_SUM1
NS_R = "https://www2.agenciatributaria.gob.es/static_files/common/internet/dep/aplicaciones/es/aeat/tike/cont/ws/RespuestaSuministro.xsd"
HOY = date.today()


@cache
def _schema(name: str) -> etree.XMLSchema:
    return etree.XMLSchema(etree.parse(str(XSD_DIR / name)))


def _validar_envio(records, profile=None, incidencia=False) -> etree._Element:
    """Valida contra SuministroLR.xsd el cuerpo del envío SOAP que se remitiría con estos registros."""
    env = vf.build_envelope(records, profile, incidencia=incidencia)
    root = etree.fromstring(env.encode("utf-8"))
    body = root.find("{http://schemas.xmlsoap.org/soap/envelope/}Body")[0]
    schema = _schema("SuministroLR.xsd")
    assert schema.validate(body), "\n".join(str(e) for e in schema.error_log)
    return body


def _q(el, path):
    return el.findall(path, {"sum": NS_SUM, "sum1": NS_SUM1})


def _txt(el, path):
    found = _q(el, path)
    return found[0].text if found else None


@pytest.fixture()
def vf_app(app, tmp_path):
    """Usuario con Verifactu activo en producción (certificado de prueba y productor configurados)."""
    certificado_de_prueba(app, tmp_path)
    app.config.update(VERIFACTU_PRODUCER_NIF="B12345674", VERIFACTU_PRODUCER_NAME="Productora de Pruebas SL")
    u = make_user()
    vf.activate(u.id, "produccion")
    db.session.commit()
    return u


def _contact(u, country="ES", nif="B12345674", name=None, eu_operator=False, cp="28013"):
    c = Contact(user_id=u.id, kind="cliente", name=name or f"Cliente {country}", nif=nif, country=country,
                is_eu_operator=eu_operator, address="Calle 1", postal_code=cp, city="Ciudad")
    db.session.add(c)
    db.session.commit()
    return c


def _form(u, contact, *, kind="nacional", lines=(("Servicio", "1000", None, "0"),), d=None, op=None, irpf="0",
          category="servicios", tax=None, invoice_type="F1", oss=None, key=None, mention=None) -> MultiDict:
    series = InvoiceSeries.query.filter_by(user_id=u.id, is_default=True).first()
    form = MultiDict({"series_id": str(series.id), "invoice_type": invoice_type, "category": category,
                      "issue_date": (d or HOY).isoformat(), "operation_kind": kind, "irpf_rate": irpf})
    if contact is not None:
        form["contact_id"] = str(contact.id)
    if op:
        form["operation_date"] = op.isoformat()
    if tax:
        form["tax_kind"] = tax
    if oss:
        form["oss_country"] = oss
    if key:
        form["intracom_key"] = key
    if mention:
        form["legal_mention"] = mention
    for desc, price, vat, sur in lines:
        form.add("line_desc", desc)
        form.add("line_qty", "1")
        form.add("line_price", price)
        form.add("line_discount", "0")
        if vat is not None:
            form.add("line_vat", vat)
        form.add("line_surcharge", sur)
    return form


def _emitir(u, contact, **kw) -> Invoice:
    inv = Invoice(user_id=u.id, direction="emitida", status="borrador")
    services.fill_from_form(inv, _form(u, contact, **kw), u.id)
    db.session.add(inv)
    db.session.flush()
    services.issue(inv)
    db.session.commit()
    return inv


def _alta(inv) -> VerifactuRecord:
    return max((r for r in inv.verifactu_records if r.record_type == "alta"), key=lambda r: r.chain_seq)


def _registro(inv) -> etree._Element:
    body = _validar_envio([_alta(inv)])
    return _q(body, "sum:RegistroFactura/sum1:RegistroAlta")[0]


# ------------------------------------------------------------------------------------------------- XML y XSD
def test_registros_de_todo_tipo_cumplen_el_xsd_y_las_claves(vf_app):
    u = vf_app
    es = _contact(u)
    # Nacional con dos tipos y recargo de equivalencia: una línea de desglose por par (tipo, recargo)
    inv = _emitir(u, es, lines=(("Género A", "100", "21", "5.2"), ("Género B", "100", "10", "1.4"),
                               ("Género C", "50", "21", "5.2")), category="ventas")
    reg = _registro(inv)
    detalles = _q(reg, "sum1:Desglose/sum1:DetalleDesglose")
    assert [(_txt(d, "sum1:TipoImpositivo"), _txt(d, "sum1:TipoRecargoEquivalencia")) for d in detalles] == \
        [("21.00", "5.20"), ("10.00", "1.40")]
    assert _txt(reg, "sum1:CuotaTotal") == "50.70"   # IVA 31,50 + 10; recargo 7,80 + 1,40
    assert _txt(reg, "sum1:ImporteTotal") == "300.70"
    assert _txt(reg, "sum1:Destinatarios/sum1:IDDestinatario/sum1:NIF") == "B12345674"
    si = _q(reg, "sum1:SistemaInformatico")[0]
    assert _txt(si, "sum1:IndicadorMultiplesOT") == "N"  # una sola persona factura en esta instalación
    assert _txt(si, "sum1:NumeroInstalacion") == "PRUEBAS-0001"
    assert _txt(si, "sum1:NIF") == "B12345674"

    # Inversión del sujeto pasivo: S2 con tipo y cuota informados a cero (validación 15.4)
    reg = _registro(_emitir(u, es, kind="isp"))
    d = _q(reg, "sum1:Desglose/sum1:DetalleDesglose")[0]
    assert (_txt(d, "sum1:CalificacionOperacion"), _txt(d, "sum1:TipoImpositivo"), _txt(d, "sum1:CuotaRepercutida")) \
        == ("S2", "0.00", "0.00")

    # Exportación de bienes: clave 02 y solo operación exenta E2 (validación 15.6.1); destinatario con IDType 04
    us = _contact(u, "US", nif="98-7654321", name="ACME Inc.")
    reg = _registro(_emitir(u, us, kind="exportacion", category="ventas"))
    d = _q(reg, "sum1:Desglose/sum1:DetalleDesglose")[0]
    assert (_txt(d, "sum1:ClaveRegimen"), _txt(d, "sum1:OperacionExenta"), _txt(d, "sum1:CalificacionOperacion")) \
        == ("02", "E2", None)
    otro = _q(reg, "sum1:Destinatarios/sum1:IDDestinatario/sum1:IDOtro")[0]
    ident = (_txt(otro, "sum1:CodigoPais"), _txt(otro, "sum1:IDType"), _txt(otro, "sum1:ID"))
    assert ident == ("US", "04", "987654321")

    # Exportación de servicios: no sujeta por localización (01 + N2), nunca clave 02
    reg = _registro(_emitir(u, us, kind="exportacion"))
    d = _q(reg, "sum1:Desglose/sum1:DetalleDesglose")[0]
    assert (_txt(d, "sum1:ClaveRegimen"), _txt(d, "sum1:CalificacionOperacion")) == ("01", "N2")

    # Entrega intracomunitaria de bienes: E5, destinatario con NIF-IVA (IDType 02, con prefijo) y sin CodigoPais
    fr = _contact(u, "FR", nif="12345678901", name="Client SARL", eu_operator=True)
    reg = _registro(_emitir(u, fr, kind="intracomunitaria", category="ventas"))
    otro = _q(reg, "sum1:Destinatarios/sum1:IDDestinatario/sum1:IDOtro")[0]
    assert (_txt(otro, "sum1:CodigoPais"), _txt(otro, "sum1:IDType"), _txt(otro, "sum1:ID")) == \
        (None, "02", "FR12345678901")
    assert _txt(reg, "sum1:Desglose/sum1:DetalleDesglose/sum1:OperacionExenta") == "E5"

    # Grecia: el país es GR (ISO) y el prefijo del NIF-IVA, EL
    gr = _contact(u, "EL", nif="EL123456789", name="Pelatis AE", eu_operator=True)
    reg = _registro(_emitir(u, gr, kind="intracomunitaria"))
    assert _txt(reg, "sum1:Destinatarios/sum1:IDDestinatario/sum1:IDOtro/sum1:ID") == "EL123456789"

    # Exenta (art. 20 LIVA) y no sujeta
    reg = _registro(_emitir(u, es, kind="exenta", mention="Exenta art. 20.Uno.9º LIVA"))
    assert _txt(reg, "sum1:Desglose/sum1:DetalleDesglose/sum1:OperacionExenta") == "E1"
    reg = _registro(_emitir(u, es, kind="no_sujeta"))
    assert _txt(reg, "sum1:Desglose/sum1:DetalleDesglose/sum1:CalificacionOperacion") == "N1"
    # Servicio no sujeto a un cliente de Canarias: clave 08 + N2 (FAQ 22 de la AEAT)
    cn = _contact(u, nif="B12345674", name="Cliente Canarias", cp="35001")
    d = _q(_registro(_emitir(u, cn, kind="no_sujeta")), "sum1:Desglose/sum1:DetalleDesglose")[0]
    assert (_txt(d, "sum1:ClaveRegimen"), _txt(d, "sum1:CalificacionOperacion")) == ("08", "N2")

    # Fecha de operación anterior a la de expedición: se informa FechaOperacion
    reg = _registro(_emitir(u, es, d=HOY, op=HOY - timedelta(days=3)))
    assert _txt(reg, "sum1:FechaOperacion") == vf.fmt_date(HOY - timedelta(days=3))

    # Textos: sin caracteres de control y recortados a la longitud del XSD
    largo = _contact(u, name="Cliente\x07 con un nombre larguísimo " + "x" * 200)
    reg = _registro(_emitir(u, largo, lines=(("Concepto\tcon\x0btabulador", "100", None, "0"),)))
    nombre = _txt(reg, "sum1:Destinatarios/sum1:IDDestinatario/sum1:NombreRazon")
    assert len(nombre) == 120 and "\x07" not in nombre
    assert _txt(reg, "sum1:DescripcionOperacion") == "Concepto con tabulador"


def test_ventanilla_unica_igic_ipsi_y_rectificativas(vf_app):
    u = vf_app
    p = TaxProfile.query.filter_by(user_id=u.id).first()
    p.oss_registrado = True
    db.session.commit()
    # Venta a distancia a un particular de otro Estado miembro: clave 17, N2, IVA extranjero dentro de la base y
    # destinatario identificado con su documento (IDType 04).
    de = _contact(u, "DE", nif="L01X00T47", name="Klaus (particular)")
    inv = _emitir(u, de, kind="oss", category="servicios_electronicos", oss="DE")
    reg = _registro(inv)
    d = _q(reg, "sum1:Desglose/sum1:DetalleDesglose")[0]
    assert (_txt(d, "sum1:ClaveRegimen"), _txt(d, "sum1:CalificacionOperacion"),
            _txt(d, "sum1:BaseImponibleOimporteNoSujeto")) == ("17", "N2", "1190.00")
    assert _txt(reg, "sum1:CuotaTotal") == "0.00" and _txt(reg, "sum1:ImporteTotal") == "1190.00"
    assert _txt(reg, "sum1:Destinatarios/sum1:IDDestinatario/sum1:IDOtro/sum1:IDType") == "04"

    # Rectificativa de una factura: hereda el impuesto y la clase de operación, y es «por diferencias» (I)
    rect = services.create_rectificative(inv, "Devolución")
    db.session.flush()
    assert (rect.tax_kind, rect.operation_kind, rect.oss_country) == ("IVA", "oss", "DE")
    services.issue(rect)
    db.session.commit()
    reg = _registro(rect)
    assert _txt(reg, "sum1:TipoRectificativa") == "I"
    assert _txt(reg, "sum1:FacturasRectificadas/sum1:IDFacturaRectificada/sum1:NumSerieFactura") == inv.number
    assert _txt(reg, "sum1:ImporteTotal") == "-1190.00"

    # Canarias (IGIC): régimen simplificado → clave 21; servicio a la península → 08 + N2
    p.comunidad_autonoma, p.regimen_iva = "CN", "simplificado"
    db.session.commit()
    cn = _contact(u, name="Cliente Las Palmas", cp="35001")
    d = _q(_registro(_emitir(u, cn)), "sum1:Desglose/sum1:DetalleDesglose")[0]
    assert (_txt(d, "sum1:Impuesto"), _txt(d, "sum1:ClaveRegimen"), _txt(d, "sum1:TipoImpositivo")) == \
        ("03", "21", "7.00")
    mad = _contact(u, name="Cliente Madrid", cp="28013")
    d = _q(_registro(_emitir(u, mad, kind="no_sujeta")), "sum1:Desglose/sum1:DetalleDesglose")[0]
    assert (_txt(d, "sum1:ClaveRegimen"), _txt(d, "sum1:CalificacionOperacion")) == ("08", "N2")
    # IGIC: exportación de bienes → 02 + E2
    us = _contact(u, "US", nif="98-7654321", name="ACME Inc.")
    d = _q(_registro(_emitir(u, us, kind="exportacion", category="ventas")), "sum1:Desglose/sum1:DetalleDesglose")[0]
    assert (_txt(d, "sum1:ClaveRegimen"), _txt(d, "sum1:OperacionExenta")) == ("02", "E2")

    # Melilla (IPSI): la clave de régimen es obligatoria (01) desde el 1-1-2027
    p.comunidad_autonoma, p.regimen_iva = "ML", "general"
    db.session.commit()
    ml = _contact(u, name="Cliente Melilla", cp="52001")
    d = _q(_registro(_emitir(u, ml)), "sum1:Desglose/sum1:DetalleDesglose")[0]
    assert (_txt(d, "sum1:Impuesto"), _txt(d, "sum1:ClaveRegimen")) == ("02", "01")


def test_regimenes_especiales_del_iva(vf_app):
    u = vf_app
    p = TaxProfile.query.filter_by(user_id=u.id).first()
    es = _contact(u)
    for regimen, clave in (("recargo_equivalencia", "18"), ("simplificado", "20"), ("general", "01")):
        p.regimen_iva = regimen
        db.session.commit()
        reg = _registro(_emitir(u, es, category="ventas"))
        assert _txt(reg, "sum1:Desglose/sum1:DetalleDesglose/sum1:ClaveRegimen") == clave, regimen


def test_indicador_multiples_obligados_y_numero_de_instalacion(vf_app):
    u = vf_app
    inv1 = _emitir(u, _contact(u))
    # Se calcula por usuario (FAQ 3): que otra persona use la misma instalación no cambia nada…
    otra = make_user("otra@example.com")
    TaxProfile.query.filter_by(user_id=otra.id).first().nif = "00000000T"
    db.session.commit()
    inv2 = _emitir(u, _contact(u))
    # …pero si este usuario factura con otro NIF (otra facturación), sus registros llevan «S»
    TaxProfile.query.filter_by(user_id=u.id).first().nif = "00000001R"
    db.session.commit()
    inv3 = _emitir(u, _contact(u))
    s1 = _q(_registro(inv1), "sum1:SistemaInformatico")[0]
    s2 = _q(_registro(inv2), "sum1:SistemaInformatico")[0]
    s3 = _q(_registro(inv3), "sum1:SistemaInformatico")[0]
    assert [_txt(x, "sum1:IndicadorMultiplesOT") for x in (s1, s2, s3)] == ["N", "N", "S"]
    assert _txt(s1, "sum1:NumeroInstalacion") == _txt(s2, "sum1:NumeroInstalacion")  # no cambia entre registros


def test_lo_que_la_aeat_rechazaria_no_se_emite(vf_app):
    u = vf_app
    es = _contact(u)

    def falla(match, **kw):
        inv = Invoice(user_id=u.id, direction="emitida", status="borrador")
        with pytest.raises(services.InvoiceError, match=match):
            services.fill_from_form(inv, _form(u, kw.pop("contact", es), **kw), u.id)
            db.session.add(inv)
            db.session.flush()
            services.issue(inv)
        db.session.rollback()

    falla("posterior a hoy", d=HOY + timedelta(days=1))
    falla("fecha de la operación no puede ser posterior", d=HOY - timedelta(days=2), op=HOY - timedelta(days=1))
    falla("factura completa", kind="isp", invoice_type="F2", contact=None)
    falla("estructura oficial", kind="intracomunitaria",
          contact=_contact(u, "FR", nif="FR123", name="Client SARL", eu_operator=True))
    falla("recargo de equivalencia del 1.4 %", lines=(("Género", "100", "21", "1.4"),), category="ventas")
    p = TaxProfile.query.filter_by(user_id=u.id).first()
    p.oss_registrado = True
    db.session.commit()
    falla("identificar al cliente", kind="oss", oss="FR", category="servicios_electronicos",
          contact=_contact(u, "FR", nif="", name="Marie (particulier)"))
    series = InvoiceSeries.query.filter_by(user_id=u.id, is_default=True).first()
    series.number_format = '{serie}"{num}'
    db.session.commit()
    falla("no vale para Verifactu")


def test_recargo_de_equivalencia_incorrecto_tambien_sin_verifactu(app):
    u = make_user()
    es = _contact(u)
    inv = Invoice(user_id=u.id, direction="emitida", status="borrador")
    services.fill_from_form(inv, _form(u, es, lines=(("Género", "100", "10", "5.2"),), category="ventas"), u.id)
    assert any("1,4 %" in e for e in services.legal_checks(inv))


def test_nif_de_contacto_normalizado(app):
    from app.contacts.routes import _fill

    u = make_user()
    c = Contact(user_id=u.id)
    assert _fill(c, MultiDict({"name": "Cliente", "nif": "b-12.345.674", "country": "es"})) == []
    assert (c.nif, c.country) == ("B12345674", "ES")
    assert _fill(c, MultiDict({"name": "Cliente", "country": "E"})) != []


def test_desglose_agrupa_por_tipo_y_recargo(app):
    u = make_user()
    inv = Invoice(user_id=u.id, direction="emitida", status="borrador")
    services.fill_from_form(inv, _form(u, _contact(u), lines=(("A", "100", "21", "5.2"), ("B", "100", "21", "0"),
                                                             ("C", "100", "21", "5.2")), category="ventas"), u.id)
    groups = [(g["rate"], g["surcharge_rate"], g["base"], g["surcharge"]) for g in inv.vat_breakdown()]
    assert groups == [(D("21"), D("5.2"), D("200.00"), D("10.40")), (D("21"), D("0"), D("100.00"), D("0.00"))]


# --------------------------------------------------------------------------------------- Respuesta y envío
def _respuesta(lineas, estado="ParcialmenteCorrecto", espera=60, nif="12345678Z") -> bytes:
    """Respuesta del servicio web con la estructura de RespuestaSuministro.xsd (se valida contra él)."""
    partes = []
    for ln in lineas:
        dup = ""
        if ln.get("duplicado"):
            dup = ("<tikR:RegistroDuplicado><tik:IdPeticionRegistroDuplicado>20261220000000000001"
                   f"</tik:IdPeticionRegistroDuplicado><tik:EstadoRegistroDuplicado>{ln['duplicado']}"
                   "</tik:EstadoRegistroDuplicado></tikR:RegistroDuplicado>")
        error = ""
        if ln.get("codigo"):
            error = (f"<tikR:CodigoErrorRegistro>{ln['codigo']}</tikR:CodigoErrorRegistro>"
                     f"<tikR:DescripcionErrorRegistro>{ln.get('descripcion', 'Error')}</tikR:DescripcionErrorRegistro>")
        partes.append(
            "<tikR:RespuestaLinea><tikR:IDFactura>"
            f"<tik:IDEmisorFactura>{nif}</tik:IDEmisorFactura><tik:NumSerieFactura>{ln['num']}</tik:NumSerieFactura>"
            f"<tik:FechaExpedicionFactura>{ln['fecha']}</tik:FechaExpedicionFactura></tikR:IDFactura>"
            f"<tikR:Operacion><tik:TipoOperacion>{ln.get('op', 'Alta')}</tik:TipoOperacion></tikR:Operacion>"
            f"<tikR:EstadoRegistro>{ln['estado']}</tikR:EstadoRegistro>{error}{dup}</tikR:RespuestaLinea>")
    resp = (f'<tikR:RespuestaRegFactuSistemaFacturacion xmlns:tikR="{NS_R}" xmlns:tik="{NS_SUM1}">'
            "<tikR:CSV>A-ABCDEFGHIJKLMN</tikR:CSV>"
            "<tikR:Cabecera><tik:ObligadoEmision><tik:NombreRazon>Ana</tik:NombreRazon>"
            f"<tik:NIF>{nif}</tik:NIF></tik:ObligadoEmision></tikR:Cabecera>"
            f"<tikR:TiempoEsperaEnvio>{espera}</tikR:TiempoEsperaEnvio><tikR:EstadoEnvio>{estado}</tikR:EstadoEnvio>"
            + "".join(partes) + "</tikR:RespuestaRegFactuSistemaFacturacion>")
    schema = _schema("RespuestaSuministro.xsd")
    assert schema.validate(etree.fromstring(resp.encode())), "\n".join(str(e) for e in schema.error_log)
    return ('<env:Envelope xmlns:env="http://schemas.xmlsoap.org/soap/envelope/"><env:Body>' + resp
            + "</env:Body></env:Envelope>").encode("utf-8")


def _fault(code="env:Server", text="Error interno") -> bytes:
    return ('<env:Envelope xmlns:env="http://schemas.xmlsoap.org/soap/envelope/"><env:Body><env:Fault>'
            f"<faultcode>{code}</faultcode><faultstring>{text}</faultstring></env:Fault></env:Body></env:Envelope>"
            ).encode()


class _Resp:
    def __init__(self, content: bytes, status=200):
        self.content, self.status_code = content, status
        self.text = content.decode("utf-8")
        self.ok = status < 400


@pytest.fixture()
def aeat(monkeypatch):
    """Simula el servicio web: cada llamada devuelve la siguiente respuesta de la cola y guarda lo enviado."""
    import requests

    state = {"cola": [], "enviados": []}

    def fake_post(url, data=None, **kw):
        state["enviados"].append({"url": url, "xml": data.decode("utf-8"), "cert": kw.get("cert")})
        item = state["cola"].pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    monkeypatch.setattr(requests, "post", fake_post)
    return state


def _abrir_turno(u):
    s = UserSettings.query.filter_by(user_id=u.id).first()
    s.verifactu_next_send_at = s.verifactu_retry_at = None
    db.session.commit()


def test_respuesta_por_registro_y_control_de_flujo(vf_app, aeat):
    u = vf_app
    es = _contact(u)
    a, b, c = (_emitir(u, es) for _ in range(3))
    ra, rb, rc = _alta(a), _alta(b), _alta(c)
    aeat["cola"].append(_Resp(_respuesta([
        {"num": a.number, "fecha": ra.fecha_expedicion, "estado": "Correcto"},
        {"num": b.number, "fecha": rb.fecha_expedicion, "estado": "Incorrecto", "codigo": 1104,
         "descripcion": "El valor del campo NumSerieFactura es incorrecto."},
        {"num": c.number, "fecha": rc.fecha_expedicion, "estado": "AceptadoConErrores", "codigo": 2000,
         "descripcion": "El NIF del destinatario no está identificado."},
    ], espera=120)))
    res = sender.send_pending(u.id)
    assert res["sent"] == 3 and res["status"] == "aceptado_errores"
    assert (ra.submission_status, rb.submission_status, rc.submission_status) == \
        ("aceptado", "rechazado", "aceptado_errores")
    assert (rb.error_code, rc.error_code) == (1104, 2000) and "NumSerieFactura" in rb.error_description
    assert ra.csv_aeat == "A-ABCDEFGHIJKLMN"
    enviado = etree.fromstring(aeat["enviados"][0]["xml"].encode())
    assert _validar_envio([ra, rb, rc]) is not None
    assert "Incidencia" not in aeat["enviados"][0]["xml"] and enviado is not None
    assert aeat["enviados"][0]["cert"]  # se envía con el certificado configurado

    # TiempoEsperaEnvio = 120 s: hasta entonces no se envía nada más, ni siquiera a mano
    s = UserSettings.query.filter_by(user_id=u.id).first()
    assert 115 <= (s.verifactu_next_send_at - ra.submitted_at).total_seconds() <= 121
    _emitir(u, es)
    res = sender.send_pending(u.id, manual=True)
    assert res["sent"] == 0 and res["esperando"] > 60 and len(aeat["enviados"]) == 1


def test_duplicados_fallos_e_incidencia(vf_app, aeat):
    import requests

    u = vf_app
    es = _contact(u)
    inv = _emitir(u, es)
    rec = _alta(inv)
    # Fallo de conexión: queda pendiente, con incidencia, y se reintenta más tarde
    aeat["cola"].append(requests.ConnectionError("sin red"))
    res = sender.send_pending(u.id)
    assert res["error"] and rec.submission_status == "pendiente" and rec.incidencia and rec.send_attempts == 1
    assert sender.send_pending(u.id)["sent"] == 0 and len(aeat["enviados"]) == 1  # espera al reintento
    # Fault de servidor: se reintenta; la siguiente remisión va marcada con Incidencia=S
    _abrir_turno(u)
    aeat["cola"].append(_Resp(_fault("env:Server", "Servicio no disponible"), 500))
    assert "reintentará" in sender.send_pending(u.id)["error"] and rec.submission_status == "pendiente"
    _abrir_turno(u)
    aeat["cola"].append(_Resp(_respuesta([{"num": inv.number, "fecha": rec.fecha_expedicion, "estado": "Incorrecto",
                                          "codigo": 3000, "descripcion": "Registro de facturación duplicado.",
                                          "duplicado": "Correcta"}], estado="Incorrecto")))
    sender.send_pending(u.id)
    assert "<sum1:RemisionVoluntaria><sum1:Incidencia>S</sum1:Incidencia></sum1:RemisionVoluntaria>" in \
        aeat["enviados"][-1]["xml"]
    _validar_envio([rec], incidencia=True)
    # Duplicado que la AEAT ya tenía como correcto: cuenta como aceptado
    assert rec.submission_status == "aceptado" and "duplicado" in rec.error_description

    # Fault de cliente (mensaje o certificado): no se reintenta solo hasta pasada una hora, pero a mano sí
    inv2 = _emitir(u, es)
    _abrir_turno(u)
    aeat["cola"].append(_Resp(_fault("env:Client", "Codigo[4112].El titular del certificado debe ser Obligado "
                                                   "Emisión, Colaborador Social, Apoderado o Sucesor."), 500))
    res = sender.send_pending(u.id)
    assert "4112" in res["error"] and "4112" in _alta(inv2).error_description
    s = UserSettings.query.filter_by(user_id=u.id).first()
    assert s.verifactu_retry_at - s.verifactu_next_send_at > timedelta(minutes=50) and "4112" in s.verifactu_last_error
    s.verifactu_next_send_at = None
    db.session.commit()
    assert sender.send_pending(u.id)["esperando"]               # automático: espera
    aeat["cola"].append(_Resp(_respuesta([{"num": inv2.number, "fecha": _alta(inv2).fecha_expedicion,
                                           "estado": "Correcto"}], estado="Correcto")))
    assert sender.send_pending(u.id, manual=True)["sent"] == 1  # a mano: se intenta ya
    assert _alta(inv2).submission_status == "aceptado" and s.verifactu_last_error is None


def test_respuesta_sin_estado_no_marca_enviado(vf_app, aeat):
    u = vf_app
    rec = _alta(_emitir(u, _contact(u)))
    aeat["cola"].append(_Resp(b"<html>Mantenimiento</html>", 503))
    assert sender.send_pending(u.id)["error"]
    assert rec.submission_status == "pendiente"


def test_subsanacion_de_registros_rechazados(vf_app, aeat, client):
    from tests.conftest import login

    u = vf_app
    es = _contact(u)
    inv = _emitir(u, es)
    rec = _alta(inv)
    aeat["cola"].append(_Resp(_respuesta([{"num": inv.number, "fecha": rec.fecha_expedicion, "estado": "Incorrecto",
                                           "codigo": 1100, "descripcion": "Valor o tipo incorrecto"}],
                                         estado="Incorrecto")))
    sender.send_pending(u.id)
    assert rec.submission_status == "rechazado" and vf.subsanable(rec)
    # Alta por rechazo: Subsanacion=S y RechazoPrevio=X, encadenada a continuación
    login(client, u, None)
    r = client.post(f"/verifactu/registro/{rec.id}/subsanar")
    assert r.status_code == 302
    nuevo = _alta(inv)
    assert nuevo.id != rec.id and rec.superseded_by_id == nuevo.id and nuevo.prev_hash == rec.hash
    reg = _q(_validar_envio([nuevo]), "sum:RegistroFactura/sum1:RegistroAlta")[0]
    assert (_txt(reg, "sum1:Subsanacion"), _txt(reg, "sum1:RechazoPrevio")) == ("S", "X")
    assert not vf.subsanable(rec) and vf.verify_chain(u.id)["ok"]
    with pytest.raises(vf.VerifactuError):
        vf.subsanar(rec)

    # Aceptado con errores: alta de subsanación (sin RechazoPrevio)
    inv2 = _emitir(u, es)
    rec2 = _alta(inv2)
    rec2.submission_status = "aceptado_errores"
    db.session.commit()
    reg = _q(_validar_envio([vf.subsanar(rec2)]), "sum:RegistroFactura/sum1:RegistroAlta")[0]
    assert (_txt(reg, "sum1:Subsanacion"), _txt(reg, "sum1:RechazoPrevio")) == ("S", None)
    db.session.commit()

    # Anulación de una factura cuya alta rechazada no consta en la AEAT: SinRegistroPrevio=S
    inv3 = _emitir(u, es)
    _alta(inv3).submission_status = "rechazado"
    db.session.commit()
    services.cancel(inv3)
    db.session.commit()
    anul = max((r for r in inv3.verifactu_records if r.record_type == "anulacion"), key=lambda r: r.chain_seq)
    reg = _q(_validar_envio([anul]), "sum:RegistroFactura/sum1:RegistroAnulacion")[0]
    assert _txt(reg, "sum1:SinRegistroPrevio") == "S" and _txt(reg, "sum1:RechazoPrevio") is None
    # …y si esa anulación se rechaza, la anulación por rechazo lleva además RechazoPrevio=S
    anul.submission_status = "rechazado"
    db.session.commit()
    reg = _q(_validar_envio([vf.subsanar(anul)]), "sum:RegistroFactura/sum1:RegistroAnulacion")[0]
    assert (_txt(reg, "sum1:SinRegistroPrevio"), _txt(reg, "sum1:RechazoPrevio")) == ("S", "S")
    db.session.commit()
    assert vf.verify_chain(u.id)["ok"]

    # La pantalla del registro muestra el error y, si procede, el botón de subsanar
    page = client.get(f"/verifactu/registro/{rec.id}").get_data(as_text=True)
    assert "Error 1100" in page and "Generar registro de subsanación" not in page
    # El XML descargado es un documento válido por sí solo (declara el espacio de nombres «sum»)
    xml = client.get(f"/verifactu/registro/{nuevo.id}.xml").get_data()
    assert etree.fromstring(xml).tag == f"{{{NS_SUM}}}RegistroFactura"


def test_envio_automatico_al_emitir(vf_app, monkeypatch, app):
    llamadas = []
    monkeypatch.setattr(sender, "programar_envio", lambda a, users: llamadas.append(set(users)))
    u = vf_app
    _emitir(u, _contact(u))
    assert llamadas == [{u.id}]
    # Un commit sin registros nuevos no envía nada
    db.session.commit()
    assert len(llamadas) == 1


def test_programar_envio_solo_con_certificado(app, monkeypatch):
    arrancados = []
    monkeypatch.setattr(sender.threading, "Thread", lambda **kw: arrancados.append(kw) or type(
        "T", (), {"start": lambda self: None})())
    app.config["VERIFACTU_AUTO_SEND"] = True
    sender.programar_envio(app, {1})
    assert arrancados == []  # sin certificado no hay nada que enviar
    app.config["VERIFACTU_AUTO_SEND"] = False
    assert sender.iniciar_envio_periodico(app) is None


def test_verify_chain_detecta_xml_alterado(vf_app):
    u = vf_app
    rec = _alta(_emitir(u, _contact(u)))
    assert vf.verify_chain(u.id)["ok"]
    db.session.execute(db.text("UPDATE verifactu_records SET xml_payload = :x WHERE id = :i"),
                       {"x": rec.xml_payload.replace(rec.hash, "0" * 64), "i": rec.id})
    db.session.commit()
    db.session.expire_all()
    report = vf.verify_chain(u.id)
    assert not report["ok"] and any("XML" in e for e in report["errors"])


# ------------------------------------------------------------------------------------------------------- PDF
def test_pdf_qr_tributario_y_totales(vf_app):
    import io

    from pypdf import PdfReader

    from app.models import UserSettings as US
    from app.pdf import invoice_pdf

    u = vf_app
    inv = _emitir(u, _contact(u), irpf="15")
    profile = TaxProfile.query.filter_by(user_id=u.id).first()
    data = invoice_pdf(inv, profile, US.query.filter_by(user_id=u.id).first(), None)
    text = " ".join(PdfReader(io.BytesIO(data)).pages[0].extract_text().split())
    assert text.index("QR tributario:") < text.index("VERI*FACTU") < text.index(inv.number)
    assert "Factura verificable en la sede electrónica de la AEAT" in text
    # Importe del QR (sin restar la retención) a la vista, y aparte el total a pagar
    assert "Importe total factura" in text and "1.210,00" in text and "TOTAL A PAGAR" in text
    assert re.search(r"importe=1210\.00", _alta(inv).qr_url)


def test_avisos_de_registros_rechazados_o_atascados(vf_app, monkeypatch):
    import app.models as models
    from local.avisos import calcular

    u = vf_app
    inv = _emitir(u, _contact(u))
    rec = _alta(inv)

    def avisos():
        return [a for a in calcular(u, 2) if a["tipo"] == "verifactu"]

    assert not avisos()                                  # recién emitido y pendiente: se reintenta solo, sin aviso
    real = models.utcnow
    monkeypatch.setattr(models, "utcnow", lambda: real() + timedelta(days=2))
    UserSettings.query.filter_by(user_id=u.id).first().verifactu_last_error = "Sin conexión con la AEAT"
    db.session.commit()
    [a] = avisos()                                       # más de un día sin llegar: aviso con el motivo
    assert "más de un día" in a["texto"] and "Sin conexión" in a["texto"] and "enviar_verifactu" in a["herramientas"]
    monkeypatch.setattr(models, "utcnow", real)
    rec.submission_status = "rechazado"
    db.session.commit()
    [a] = avisos()
    assert "sin resolver" in a["texto"] and "subsanar_verifactu" in a["herramientas"]
    vf.subsanar(rec)
    db.session.commit()
    assert not [a for a in avisos() if "sin resolver" in a["texto"]]


def test_exenciones_del_igic_y_del_ipsi(vf_app):
    """Validaciones 5.2.2-5.2.3: E1 para las exenciones interiores del IGIC y del IPSI; E6 para el REPEP (FAQ 24)."""
    u = vf_app
    p = TaxProfile.query.filter_by(user_id=u.id).first()
    p.comunidad_autonoma = "CN"
    db.session.commit()
    cn = _contact(u, name="Paciente Las Palmas", cp="35001")
    exenta = {"kind": "exenta", "mention": "Operación exenta del IGIC (art. 50 DL 1/2025)"}
    d = _q(_registro(_emitir(u, cn, **exenta)), "sum1:Desglose/sum1:DetalleDesglose")[0]
    assert (_txt(d, "sum1:Impuesto"), _txt(d, "sum1:ClaveRegimen"), _txt(d, "sum1:OperacionExenta")) == \
        ("03", "01", "E1")
    p.igic_regimen = "repep"
    db.session.commit()
    d = _q(_registro(_emitir(u, cn, **exenta)), "sum1:Desglose/sum1:DetalleDesglose")[0]
    assert (_txt(d, "sum1:ClaveRegimen"), _txt(d, "sum1:OperacionExenta")) == ("18", "E6")
    p.comunidad_autonoma, p.igic_regimen = "ML", "general"
    db.session.commit()
    ml = _contact(u, name="Paciente Melilla", cp="52001")
    d = _q(_registro(_emitir(u, ml, kind="exenta", mention="Operación exenta del IPSI (art. 7 Ley 8/1991)")),
           "sum1:Desglose/sum1:DetalleDesglose")[0]
    assert (_txt(d, "sum1:Impuesto"), _txt(d, "sum1:ClaveRegimen"), _txt(d, "sum1:OperacionExenta")) == \
        ("02", "19", "E1")
    assert not vf.numero_serie_valido(" A-1") and not vf.numero_serie_valido("A-1 ")
    assert vf.numero_serie_valido("A 1")


def test_pendientes_de_pruebas_no_bloquean_produccion(app, tmp_path, aeat):
    certificado_de_prueba(app, tmp_path)
    app.config.update(VERIFACTU_PRODUCER_NIF="B12345674")
    u = make_user()
    vf.activate(u.id, "pruebas")
    db.session.commit()
    es = _contact(u)
    prueba = _alta(_emitir(u, es))
    vf.go_live(u.id)
    db.session.commit()
    real = _alta(_emitir(u, es))
    aeat["cola"].append(_Resp(_respuesta([{"num": real.num_serie, "fecha": real.fecha_expedicion,
                                           "estado": "Correcto"}], estado="Correcto")))
    assert sender.send_pending(u.id)["sent"] == 1
    assert aeat["enviados"][0]["url"] == sender.ENDPOINTS["produccion"]
    assert (real.submission_status, prueba.submission_status) == ("aceptado", "pendiente")
    _abrir_turno(u)
    assert sender.send_pending(u.id)["sent"] == 0 and len(aeat["enviados"]) == 1   # el de pruebas ya no se envía


def test_respuestas_incompletas_duplicados_ajenos_y_anulados(vf_app, aeat):
    import requests

    u = vf_app
    es = _contact(u)
    a, b = _emitir(u, es), _emitir(u, es)
    ra, rb = _alta(a), _alta(b)
    # Rechazo del envío entero sin líneas: nada consta en la AEAT, todo sigue pendiente
    aeat["cola"].append(_Resp(_respuesta([], estado="Incorrecto")))
    res = sender.send_pending(u.id)
    assert res["error"] and (ra.submission_status, rb.submission_status) == ("pendiente", "pendiente")
    # Respuesta parcial que no trae la línea de un registro: ese sigue pendiente y se reenvía
    _abrir_turno(u)
    aeat["cola"].append(_Resp(_respuesta([{"num": a.number, "fecha": ra.fecha_expedicion, "estado": "Correcto"}],
                                         estado="ParcialmenteCorrecto")))
    res = sender.send_pending(u.id)
    assert (ra.submission_status, rb.submission_status, res["pendiente"]) == ("aceptado", "pendiente", 1)
    # Ya en el reenvío, «duplicado» quiere decir que había llegado: se da por recibido
    _abrir_turno(u)
    aeat["cola"].append(_Resp(_respuesta([{"num": b.number, "fecha": rb.fecha_expedicion, "estado": "Incorrecto",
                                           "codigo": 3000, "duplicado": "Correcta"}], estado="Incorrecto")))
    sender.send_pending(u.id)
    assert rb.submission_status == "aceptado"

    # «Duplicado» en el primer envío: la AEAT tiene otra factura con la misma clave; no se da por buena
    c = _emitir(u, es)
    rc = _alta(c)
    _abrir_turno(u)
    aeat["cola"].append(_Resp(_respuesta([{"num": c.number, "fecha": rc.fecha_expedicion, "estado": "Incorrecto",
                                           "codigo": 3000, "duplicado": "Correcta"}], estado="Incorrecto")))
    sender.send_pending(u.id)
    assert rc.submission_status == "rechazado" and "no le había enviado" in rc.error_description
    assert not vf.subsanable(rc)

    # Tras un fallo de red, la AEAT la tiene ANULADA y aquí sigue vigente: hay que reactivarla (anexo 6.1, OK(5))
    d = _emitir(u, es)
    rd = _alta(d)
    _abrir_turno(u)
    aeat["cola"].append(requests.ConnectionError("sin red"))
    sender.send_pending(u.id)
    _abrir_turno(u)
    aeat["cola"].append(_Resp(_respuesta([{"num": d.number, "fecha": rd.fecha_expedicion, "estado": "Incorrecto",
                                           "codigo": 3000, "duplicado": "Anulada"}], estado="Incorrecto")))
    sender.send_pending(u.id)
    assert rd.submission_status == "aceptado_errores" and vf.subsanable(rd)
    reg = _q(_validar_envio([vf.subsanar(rd)]), "sum:RegistroFactura/sum1:RegistroAlta")[0]
    assert (_txt(reg, "sum1:Subsanacion"), _txt(reg, "sum1:RechazoPrevio")) == ("S", None)
    db.session.commit()


def test_turno_entre_procesos_y_certificado_ilegible(vf_app, aeat, monkeypatch):
    u = vf_app
    es = _contact(u)
    rec = _alta(_emitir(u, es))
    s = UserSettings.query.filter_by(user_id=u.id).first()
    # Otro proceso está enviando: ni con 1.000 registros pendientes se envía a la vez
    monkeypatch.setattr(sender, "BATCH", 1)
    s.verifactu_send_lock_until = vf.utcnow() + timedelta(seconds=60)
    db.session.commit()
    res = sender.send_pending(u.id, manual=True)
    assert res["sent"] == 0 and res["esperando"] and not aeat["enviados"]
    # Tras un fallo, el reintento espera aunque haya 1.000 pendientes
    s.verifactu_send_lock_until = None
    s.verifactu_retry_at = vf.utcnow() + timedelta(minutes=5)
    db.session.commit()
    assert sender.send_pending(u.id)["esperando"] and not aeat["enviados"]
    # El fichero de la clave ha desaparecido: error claro, sin excepción, y no cuenta como intento
    _abrir_turno(u)
    aeat["cola"].append(FileNotFoundError("Could not find the TLS key file"))
    res = sender.send_pending(u.id)
    assert "certificado" in res["error"] and rec.submission_status == "pendiente" and rec.send_attempts == 0
    assert not rec.incidencia and s.verifactu_send_lock_until is None


def test_pantalla_y_estado_tras_pasar_a_produccion(app, tmp_path, client):
    from app.mcp.office_tools import estado_verifactu
    from tests.conftest import login

    certificado_de_prueba(app, tmp_path)
    app.config.update(VERIFACTU_PRODUCER_NIF="B12345674")
    u = make_user()
    vf.activate(u.id, "pruebas")
    db.session.commit()
    _emitir(u, _contact(u))
    vf.go_live(u.id)
    db.session.commit()
    assert estado_verifactu(u, {})["pendientes_de_envio"] == 0
    login(client, u, None)
    assert "Pruebas: ya no se envía" in client.get("/verifactu/").get_data(as_text=True)
