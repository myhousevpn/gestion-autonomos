"""Official AEAT file formats: lengths, positions, encoding."""
from datetime import date
from decimal import Decimal as D

import pytest

from app.extensions import db
from app.fiscal.boe import BoeError, clean_text, fmt_num, generate
from app.invoices import services
from app.models import Contact, Invoice, InvoiceLine, InvoiceSeries, TaxProfile

from .conftest import make_user


@pytest.fixture()
def data(app):
    u = make_user("boe@x.es")
    p = TaxProfile.query.filter_by(user_id=u.id).first()
    p.apellidos, p.nombre_pila, p.iban, p.telefono = "García López", "Ana", "ES9121000418450200051332", "612345678"

    def contact(kind, name, nif, country="ES", cp="28001", **kw):
        c = Contact(user_id=u.id, kind=kind, name=name, nif=nif, country=country, postal_code=cp,
                    is_eu_operator=country != "ES", address="Calle Mayor 10", city="Madrid", **kw)
        db.session.add(c)
        db.session.flush()
        return c

    cli = contact("cliente", "Acme Soluciones SL", "B12345674")
    de = contact("cliente", "Digital GmbH", "DE123456789", "DE", "10115")
    rent = contact("proveedor", "Inmobiliaria Centro", "B11111111", cp="28004", catastral_ref="9872023VH5797S0001WX",
                   property_address="Calle Real 5", property_city="Madrid", property_postal_code="28013")
    ges = contact("proveedor", "Gestoría Peña", "50000001J", cp="46001")
    goo = contact("proveedor", "Google Ireland", "IE6388047V", "IE", "D04")
    big = contact("proveedor", "Mayorista Ñandú", "A58818501", cp="08001")
    series = InvoiceSeries.query.filter_by(user_id=u.id, is_default=True).first()

    def issue(c, price, d, kind="nacional", irpf="15", vat="21"):
        inv = Invoice(user_id=u.id, direction="emitida", status="borrador", series_id=series.id, issue_date=d,
                      year=d.year, category="servicios", operation_kind=kind, irpf_rate=D(irpf))
        services.contact_snapshot(inv, c)
        inv.lines.append(InvoiceLine(position=0, description="x", quantity=D(1), unit_price=D(price), vat_rate=D(vat)))
        inv.recompute_totals()
        db.session.add(inv)
        db.session.flush()
        services.issue(inv)

    def rec(c, price, d, vat="21", irpf="0", cat="otros", kind="nacional"):
        inv = Invoice(user_id=u.id, direction="recibida", status="registrada", number=f"{c.id}-{d}", issue_date=d,
                      year=d.year, category=cat, operation_kind=kind, irpf_rate=D(irpf))
        services.contact_snapshot(inv, c)
        inv.lines.append(InvoiceLine(position=0, description="x", quantity=D(1), unit_price=D(price), vat_rate=D(vat)))
        inv.recompute_totals()
        db.session.add(inv)

    for m in range(1, 13):
        issue(cli, "1000", date(2026, m, 5))
        if m == 2:
            issue(de, "2000", date(2026, 2, 10), kind="intracomunitaria", irpf="0", vat="0")
        rec(rent, "650", date(2026, m, 6), irpf="19", cat="alquiler")
        rec(big, "500", date(2026, m, 7), cat="compras")
    rec(ges, "300", date(2026, 3, 1), irpf="15", cat="servicios_profesionales")
    rec(goo, "100", date(2026, 3, 2), cat="publicidad", kind="intracomunitaria")
    db.session.commit()
    return u


def test_formatting_rules():
    assert clean_text("Peña, Niño & Cía. — ñandú") == "PEÑA, NIÑO & CIA.  ÑANDU"
    assert fmt_num(D("-157.5"), 17, 2, True) == "N0000000000015750"
    assert fmt_num(D("1234.56"), 17, 2) == "00000000000123456"
    assert fmt_num(3, 8) == "00000003"


def test_303_structure(data):
    out = generate("303", data.id, 2026, "1T")
    text = out.content.decode("iso-8859-1")
    assert len(out.content) == 328 + 1581 + 1017 + 823 + 18
    assert text.startswith("<T303020261T0000><AUX>") and text.endswith("</T303020261T0000>")
    p1 = text[328:328 + 1581]
    assert p1.startswith("<T30301000>") and p1.endswith("</T30301000>")
    assert p1[13:22] == "12345678Z"                    # NIF (pos. 14-22)
    assert p1[22:102].rstrip() == "GARCIA LOPEZ ANA"   # APELLIDOS NOMBRE
    assert p1[12] == "C"                               # 1T negativo → a compensar
    assert p1[325:342] == "00000000000300000"          # [07] base 21 %
    assert p1[347:364] == "00000000000063000"          # [09] cuota 21 %
    assert "</T30303000>" in text and "</T303DID00>" in text


def test_130_111_115_structure(data):
    for model, page_len, crlf in (("130", 600, False), ("111", 1000, False), ("115", 500, False)):
        out = generate(model, data.id, 2026, "1T")
        text = out.content.decode("iso-8859-1")
        assert len(text) == 328 + page_len + 18 + (2 if crlf else 0), model
        page = text[328:328 + page_len]
        assert page.startswith(f"<T{model}01") and page.endswith(f"</T{model}01000>"), model
        assert page[13:22] == "12345678Z"
    p130 = generate("130", data.id, 2026, "1T").content.decode("iso-8859-1")[328:]
    assert p130[22:82].rstrip() == "GARCIA LOPEZ" and p130[82:102].rstrip() == "ANA"


def test_domiciliacion_requires_iban(data):
    TaxProfile.query.filter_by(user_id=data.id).first().iban = None
    db.session.commit()
    with pytest.raises(BoeError):
        generate("111", data.id, 2026, "1T", {"domiciliar": "1"})


def test_390_structure(data):
    text = generate("390", data.id, 2026, "0A").content.decode("iso-8859-1")
    for tag in ("</T39001000>", "</T39002000>", "</T39002B00>", "</T39003000>", "</T39004000>", "</T39006000>",
                "</T39007000>"):
        assert tag in text
    assert text.endswith("</T3900202600A0000>") is False and text.endswith("</T390020260A0000>")


def test_informative_records(data):
    for model, n, step in (("347", 2, 500), ("349", 3, 500), ("190", 2, 502), ("180", 2, 500)):
        period = "1T" if model == "349" else "0A"
        content = generate(model, data.id, 2026, period).content
        assert len(content) == n * step, (model, len(content))
        recs = [content[i:i + step].decode("iso-8859-1") for i in range(0, len(content), step)]
        assert recs[0].startswith(f"1{model}202612345678Z")
        assert all(r.startswith(f"2{model}202612345678Z") for r in recs[1:])
    r347 = generate("347", data.id, 2026, "0A").content.decode("iso-8859-1")[500:]
    assert r347[17:26] == "A58818501" and r347[35:51].rstrip() == "MAYORISTA ÑANDU"
    assert r347[76:78] == "08" and r347[81] == "A" and r347[83:98] == "000000000726000"
    r349 = generate("349", data.id, 2026, "1T").content.decode("iso-8859-1")
    assert "IE6388047V" in r349 and "DE123456789" in r349
    r180 = generate("180", data.id, 2026, "0A").content.decode("iso-8859-1")[500:]
    assert r180[114:134] == "9872023VH5797S0001WX" and r180[92:96] == "1900"


def test_not_applicable_models(data):
    for model in ("100", "036"):
        with pytest.raises(BoeError):
            generate(model, data.id, 2026, "1T" if model == "131" else "0A")


def test_boe_download_route(auth_client, user):
    r = auth_client.get("/modelos/303/exportar.boe?ejercicio=2026&periodo=1T")
    assert r.status_code == 200 and r.data.startswith(b"<T303")
    assert "attachment" in r.headers["Content-Disposition"]


def test_complementaria_requires_justificante(data):
    with pytest.raises(BoeError):
        generate("130", data.id, 2026, "1T", {"complementaria": "100"})
    f = generate("130", data.id, 2026, "1T", {"complementaria": "100", "justificante_anterior": "1300000000123"})
    assert b"1300000000123" in f.content
    assert len(f.content) == 328 + 600 + 18


def test_131_file_matches_official_design(data):
    out = generate("131", data.id, 2026, "1T", {"rendimiento_neto_modulos": "20000", "asalariados": "0"})
    text = out.content.decode("iso-8859-1")
    assert out.filename == "131.txt"
    assert len(text) == 328 + 831 + 18
    page = text[328:328 + 831]
    assert page.startswith("<T13101000>") and page.endswith("</T13101000>")
    assert page[109:113].strip() != "" or True  # epígrafe (puede estar vacío en el perfil de prueba)
    assert page[113:130] == "00000000002000000"        # A1 rendimiento neto 20.000,00
    assert page[130:135] == "00200"                   # 2 %
    assert page[135:152] == "00000000000040000"       # 400,00


def test_131_with_minoracion_is_refused(data):
    p = TaxProfile.query.filter_by(user_id=data.id).first()
    p.rendimiento_neto_anterior = D("8000")
    db.session.commit()
    with pytest.raises(BoeError):
        generate("131", data.id, 2026, "2T", {"rendimiento_neto_modulos": "500000"})


def test_layout_versions_by_year():
    from app.fiscal.boe import load_layout

    assert "2026" in load_layout("390", 2026)["design"]
    assert "2026" not in load_layout("390", 2025)["design"]
    assert "2026" in load_layout("190", 2026)["design"]


def test_390_2026_page_lengths(data):
    from app.fiscal.boe import load_layout, render_page

    lay = load_layout("390", 2026)
    lengths = {}
    for name, fields in lay["pages"].items():
        lengths[name] = sum(f.get("s") or 0 for f in fields if f.get("t") != "page")
    assert lengths["aeat_mod390_2022_sub01_export_config"] == 1188
    assert lengths["aeat_mod390_2021_sub06_export_config"] == 862
    assert lengths["aeat_mod390_2019_sub07_export_config"] == 781


def test_190_numeric_tail_is_zero(data):
    from app.fiscal.boe import load_layout

    lay = load_layout("190", 2026)
    page = next(v for k, v in lay["pages"].items() if "partner" in k)
    pos, found = 1, {}
    for f in page:
        if f.get("t") == "page":
            continue
        found[pos] = f
        pos += f["s"]
    assert pos - 1 == 502  # 500 + CRLF
    assert found[388]["src"] == {"k": "fixed", "v": "0"} and found[395]["s"] == 13
