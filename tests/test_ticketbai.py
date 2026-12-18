"""TicketBAI (País Vasco), registro encadenado de Navarra y calendario foral."""
import subprocess
from datetime import date

import pytest

from app.extensions import db
from app.fiscal import foral
from app.invoices import services as inv_services
from app.models import TaxProfile, TicketBaiRecord, UserSettings, VerifactuRecord
from app.ticketbai import core, service
from tests.conftest import login, make_user
from tests.test_app import _client_contact, _issue


def test_crc8_official_vector():
    # Ejemplo del Anexo V (Álava): TBAI-00000006Y-251019-btFpwP8dcLGAF-237
    assert core.crc8("TBAI-00000006Y-251019-btFpwP8dcLGAF-") == 237
    assert core.tbai_identifier("00000006Y", "25-10-2019", "btFpwP8dcLGAFxyz") == "TBAI-00000006Y-251019-btFpwP8dcLGAF-237"
    assert len(core.tbai_identifier("00000006Y", "25-10-2019", "btFpwP8dcLGAFxyz")) == 39


def test_qr_url_crc():
    url = core.qr_url("araba", "TBAI-00000006Y-251019-btFpwP8dcLGAF-237", "T", "27174", "4.70")
    base, cr = url.rsplit("&cr=", 1)
    assert base.startswith("https://ticketbai.araba.eus/tbai/qrtbai/?id=TBAI-00000006Y")
    assert int(cr) == core.crc8(base) and len(cr) == 3


@pytest.fixture()
def certs(tmp_path):
    key, crt = tmp_path / "k.pem", tmp_path / "c.pem"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", str(key), "-out", str(crt),
                    "-days", "5", "-subj", "/CN=Prueba TicketBAI"], check=True, capture_output=True)
    return str(crt), str(key)


@pytest.fixture()
def tbai_user(app, client, certs):
    app.config["WTF_CSRF_ENABLED"] = False
    app.config["TICKETBAI_CERT_PEM"], app.config["TICKETBAI_KEY_PEM"] = certs
    u = make_user()
    login(client, u, app)
    p = TaxProfile.query.filter_by(user_id=u.id).first()
    p.nif = "00000006Y"
    UserSettings.query.filter_by(user_id=u.id).first().verifactu_enabled = True
    db.session.commit()
    client.post("/foral/", data={"territorio": "gipuzkoa", "rendimiento_penultimo": "30000",
                                 "licencia": "TBAIGIPRE00000001", "nif_desarrollador": "00000006Y",
                                 "entorno": "pruebas"})
    return u


def test_territory_detection():
    p = TaxProfile(territorio="comun", comunidad_autonoma="PV", codigo_postal="48001")
    assert service.territory_of(p) == "bizkaia"
    p.codigo_postal = "01001"
    assert service.territory_of(p) == "araba"
    p.comunidad_autonoma, p.codigo_postal = "NC", "31001"
    assert service.territory_of(p) == "navarra"
    p.comunidad_autonoma = "MD"
    assert service.territory_of(p) == "comun"


def test_ticketbai_signed_chained_with_qr(tbai_user, client, certs):
    u = tbai_user
    c = _client_contact(u.id)
    i1 = _issue(client, u, c)
    i2 = _issue(client, u, c, price="500", d="2026-02-11")
    r1, r2 = TicketBaiRecord.query.order_by(TicketBaiRecord.chain_seq).all()
    assert r1.signed and r2.signed and r1.territorio == "gipuzkoa"
    assert r1.serie == "A" and not r1.numero.startswith("A")
    assert r2.prev_signature == r1.signature_value[:100]
    assert r1.tbai_id.startswith("TBAI-00000006Y-100226-") and len(r1.tbai_id) == 39
    assert r1.qr_url.startswith("https://tbai.egoitza.gipuzkoa.eus/qr/?id=")
    assert "<IDVersionTBAI>1.2</IDVersionTBAI>" in r1.xml and "<LicenciaTBAI>TBAIGIPRE00000001</LicenciaTBAI>" in r1.xml
    assert "SignaturePolicyIdentifier" in r1.xml and "https://www.gipuzkoa.eus/ticketbai/sinadura" in r1.xml
    from signxml.xades import XAdESVerifier
    XAdESVerifier().verify(r1.xml.encode(), x509_cert=open(certs[0]).read(), expect_references=3)
    assert VerifactuRecord.query.count() == 0  # en el País Vasco no hay Verifactu
    assert service.verify_chain(u.id)["ok"]
    pdf = client.get(f"/facturas/{i1.id}/pdf")
    assert pdf.status_code == 200
    assert client.get("/foral/").status_code == 200 and client.get("/foral/plazos").status_code == 200
    assert client.get(f"/foral/registro/{r1.id}.xml").data.startswith(b"<?xml")
    inv_services.cancel(i2)
    db.session.commit()
    an = TicketBaiRecord.query.filter_by(record_type="anulacion").one()
    assert "urn:ticketbai:anulacion" in an.xml and an.signed
    r1.xml = r1.xml + " "
    with pytest.raises(Exception):
        db.session.commit()
    db.session.rollback()


def test_without_certificate_records_unsigned(app, client):
    app.config["WTF_CSRF_ENABLED"] = False
    app.config["TICKETBAI_CERT_PEM"] = app.config["VERIFACTU_CERT_PEM"] = ""
    u = make_user()
    login(client, u, app)
    client.post("/foral/", data={"territorio": "araba"})
    _issue(client, u, _client_contact(u.id))
    r = TicketBaiRecord.query.one()
    assert not r.signed and r.tbai_id is None and r.submission_status == "sin_firma"
    st = service.status(u.id)
    assert any("certificado" in a for a in st["avisos"])


def test_navarra_internal_chain_detects_tampering(app, client):
    app.config["WTF_CSRF_ENABLED"] = False
    u = make_user()
    login(client, u, app)
    client.post("/foral/", data={"territorio": "navarra"})
    c = _client_contact(u.id)
    _issue(client, u, c)
    _issue(client, u, c, price="300", d="2026-02-12")
    rows = TicketBaiRecord.query.order_by(TicketBaiRecord.chain_seq).all()
    assert all(r.territorio == "navarra" and r.signature_value for r in rows)
    assert rows[1].prev_signature == rows[0].signature_value[:100]
    assert service.verify_chain(u.id)["ok"]
    db.session.execute(db.text("UPDATE ticketbai_records SET xml = 'x' WHERE id = :i"), {"i": rows[0].id})
    db.session.commit()
    db.session.expire_all()
    assert not service.verify_chain(u.id)["ok"]


def test_lroe_envelope_bizkaia():
    from app.ticketbai.sender import lroe_envelope
    import gzip, json
    rec = TicketBaiRecord(xml="<T:TicketBai/>", fecha_expedicion="10-02-2026")
    prof = TaxProfile(nif="00000006Y", nombre_fiscal="Ana", situacion="autonomo", epigrafe_iae="841")
    body, headers = lroe_envelope([rec], prof)
    xml = gzip.decompress(body).decode()
    assert "<Modelo>140</Modelo>" in xml and "<Epigrafe>841</Epigrafe>" in xml
    assert json.loads(headers["eus-bizkaia-n3-data"])["drs"] == {"mode": "140", "ejer": "2026"}
    prof.situacion = "empresa"
    xml = gzip.decompress(lroe_envelope([rec], prof)[0]).decode()
    assert "<Modelo>240</Modelo>" in xml


def test_foral_calendar_and_models():
    rows = foral.deadlines("bizkaia", 2026)
    # el 25 de abril de 2026 es sábado: el plazo pasa al lunes 27
    assert any(d["modelo"] == "303" and d["fin"] == date(2026, 4, 27) for d in rows)
    assert any(d["modelo"] == "140" for d in rows)
    assert {m.code for m in foral.models("gipuzkoa", 2026)} >= {"300", "110", "130"}
    assert "303" in {m.code for m in foral.models("gipuzkoa", 2027)}
    nav = foral.deadlines("navarra", 2026)
    assert any(d["modelo"] == "F69" and d["fin"] == date(2026, 4, 20) for d in nav)
    assert foral.pago_fraccionado_pv(30000, 500)["a_ingresar"] == 1000.0
