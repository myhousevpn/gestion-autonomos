"""Varias sociedades y comunidades de bienes en una cuenta, inquilinos e histórico de rentas (web, cálculo y MCP)."""
import importlib.util
import io
import json
import zipfile
from datetime import date
from decimal import Decimal as D
from pathlib import Path

import pytest
import sqlalchemy as sa
from flask import g

from app import tenancy
from app.extensions import db
from app.fiscal.calculators import calculate
from app.fiscal.calendar import applicable_models
from app.mcp.tools import TOOLS
from app.models import (AuditLog, Contact, EntityMember, Invoice, InvoiceLine, Lease, LeaseRent, Property, RentalIncome,
                        Tenant, User)
from app.rentals import service
from app.rentals.calculator import compute
from app.rentals.routes import generate_monthly_incomes
from tests.conftest import login, make_user
from tests.test_mcp_parity import mcp  # noqa: F401

NIF_SL, NIF_CB, NIF_ANA, NIF_LUIS = "B12345674", "E12345674", "12345678Z", "00000000T"


@pytest.fixture()
def ana(app):
    return make_user("ana@x.es")


def _cb(account, *members):
    h = tenancy.create_entity(account, "Hermanos Ruiz, C.B.", "comunidad_bienes", NIF_CB, "MD")
    for name, nif, pct, *rest in members:
        tenancy.save_member(h, None, {"name": name, "nif": nif, "pct": pct, "start_date": rest[0] if rest else None,
                                      "end_date": rest[1] if len(rest) > 1 else None})
        db.session.flush()
    db.session.commit()
    return h


def _prop(h, **kw):
    data = dict(user_id=h.id, alias="Piso", use="vivienda", urban=True, ownership_pct=D(100),
                acquisition_kind="onerosa", acquisition_date=date(2015, 1, 1), acquisition_price=D(100000),
                acquisition_costs=D(0), cadastral_value=D(50000), cadastral_building_value=D(25000),
                cadastral_revised=True, depreciation_pct=D(3), prior_depreciation=D(0))
    data.update(kw)
    p = Property(**data)
    db.session.add(p)
    db.session.flush()
    return p


def _lease(p, **kw):
    data = dict(user_id=p.user_id, property_id=p.id, tenant_name="Inés Sol", kind="vivienda",
                contract_date=date(2022, 1, 1), start_date=date(2022, 1, 1), monthly_rent=D(500), vat_rate=D(0),
                withholding_rate=D(0), price_limit="sin_limite")
    data.update(kw)
    lz = Lease(**data)
    db.session.add(lz)
    db.session.flush()
    return lz


# ---------------------------------------------------------------------------
# Titulares
# ---------------------------------------------------------------------------
def test_una_cuenta_con_varias_sociedades(app, ana):
    sl = tenancy.create_entity(ana, "Reformas, S.L.", "sl", NIF_SL)
    cb = _cb(ana, ("Ana", NIF_ANA, "50"), ("Luis", NIF_LUIS, "50"))
    assert [h.id for h in tenancy.holders_of(ana)] == [ana.id, cb.id, sl.id]
    assert sl.profile.is_empresa and cb.profile.is_atribucion and not cb.profile.is_empresa
    assert {"200", "202"} <= set(applicable_models(sl.profile)) and "184" not in applicable_models(sl.profile)
    assert "184" in applicable_models(cb.profile) and not {"200", "130", "100"} & set(applicable_models(cb.profile))
    for args, msg in ((("X", "nada"), "Forma jurídica"), (("X", "sl", "B00000001"), "NIF"), (("", "sl"), "nombre"),
                      (("Otra", "sl", NIF_SL), "Ya llevas")):
        with pytest.raises(tenancy.HolderError, match=msg):
            tenancy.create_entity(ana, *args)
    with pytest.raises(tenancy.HolderError):
        tenancy.create_entity(sl, "Hija", "sl")


def test_porcentajes_de_los_comuneros(app, ana):
    cb = _cb(ana, ("Ana", NIF_ANA, "60"), ("Luis", NIF_LUIS, "40"))
    with pytest.raises(tenancy.HolderError, match="superaría"):
        tenancy.save_member(cb, None, {"name": "Eva", "pct": "10"})
    luis = tenancy.members_of(cb.id)[1]
    tenancy.save_member(cb, luis, {"end_date": "2026-06-30"})
    tenancy.save_member(cb, None, {"name": "Eva", "pct": "40", "start_date": "2026-07-01"})
    db.session.commit()
    assert tenancy.members_total(tenancy.members_of(cb.id), date(2026, 12, 1)) == 100
    with pytest.raises(tenancy.HolderError):
        tenancy.save_member(ana, None, {"name": "Eva", "pct": "10"})


def test_una_entidad_no_inicia_sesion_y_no_sale_en_admin(app, client):
    admin = make_user("admin@x.es", role="admin")
    cb = _cb(admin)
    login(client, admin, app)
    html = client.get("/admin/usuarios").data.decode()
    assert "entidad.invalid" not in html
    client.post("/logout")
    g.pop("_login_user", None)
    r = client.post("/login", data={"email": cb.email, "password": "!"})
    assert r.status_code == 401


def test_web_cambio_de_sociedad_y_aislamiento(app, client, ana):
    otro = make_user("otro@x.es")
    ajena = _cb(otro)
    login(client, ana, app)
    r = client.post("/sociedades/nueva", data={"name": "Hermanos Ruiz, C.B.", "forma": "comunidad_bienes",
                                               "nif": NIF_CB}, follow_redirects=True)
    assert r.status_code == 200 and "Hermanos Ruiz" in r.data.decode()
    cb = User.query.filter_by(owner_id=ana.id).one()
    # recién creada, queda activa: lo que se da de alta es suyo
    client.post(_url(app, "rentals.property_form"),
                data={"alias": "Local CB", "use": "local", "ownership_pct": "100", "cadastral_value": "80.000",
                      "acquisition_price": "120.000"})
    p = Property.query.filter_by(alias="Local CB").one()
    assert p.user_id == cb.id and p.cadastral_value == 80000 and p.acquisition_price == 120000
    # Pestaña vieja: el formulario pintado para Ana se guarda en Ana aunque la sesión esté en la CB
    client.post(_url(app, "rentals.property_form"), data={"alias": "Piso Ana", "_titular": ana.id})
    assert Property.query.filter_by(alias="Piso Ana").one().user_id == ana.id
    assert client.get(_url(app, "rentals.detail", pid=p.id)).status_code == 404      # ahora se trabaja con Ana
    assert client.get(_url(app, "rentals.detail", pid=p.id, titular=cb.id)).status_code == 200
    # Titulares de otra cuenta: ni verlos, ni cambiarse a ellos, ni escribir en ellos
    assert client.get("/inicio", query_string={"titular": ajena.id}).status_code == 404
    assert client.post("/sociedades/cambiar", data={"holder_id": ajena.id}).status_code == 404
    assert client.post(_url(app, "rentals.property_form"),
                       data={"alias": "Intruso", "_titular": ajena.id}).status_code == 400
    assert Property.query.filter_by(alias="Intruso").count() == 0
    for path in (f"/sociedades/{ajena.id}", f"/sociedades/{ana.id}"):
        assert client.get(path).status_code == 404
    for path in ("editar", "archivar", "eliminar", "miembros"):
        assert client.post(f"/sociedades/{ajena.id}/{path}", data={"name": "x", "pct": "1"}).status_code == 404
    log = AuditLog.query.filter_by(action="property_save").order_by(AuditLog.id).first()
    assert log.user_id == ana.id and log.detail.startswith("[Hermanos Ruiz, C.B.]")


def _url(app, endpoint, **kw):
    with app.test_request_context():
        from flask import url_for

        return url_for(endpoint, **kw)


def test_todas_las_pantallas_con_cada_titular(app, client, ana):
    sl = tenancy.create_entity(ana, "Reformas, S.L.", "sl", NIF_SL)
    cb = _cb(ana, ("Ana", NIF_ANA, "50"), ("Luis", NIF_LUIS, "50"))
    for h in (ana, sl, cb):
        lz = _lease(_prop(h))
        service.assign_tenant(lz, None)
        service.update_rent(lz, "2025-01-01", pct="2,5", reason="ipc")
        generate_monthly_incomes(lz, 2026)
    db.session.commit()
    login(client, ana, app)
    skip = {"auth.logout", "static", "holders.create"}
    urls = [r for r in app.url_map.iter_rules() if "GET" in r.methods and not r.arguments and r.endpoint not in skip
            and not r.endpoint.startswith(("mcp", "admin"))]
    assert len(urls) > 40
    for h in (ana, sl, cb):
        client.post("/sociedades/cambiar", data={"holder_id": h.id})
        for r in urls:
            ok = client.get(r.rule).status_code < 400 or r.endpoint == "settings.logo"      # sin logotipo: 404
            assert ok, (h.name, r.rule)
        p = Property.query.filter_by(user_id=h.id).one()
        for tab in ("resumen", "datos", "historial", "contratos", "ingresos", "gastos", "pendientes"):
            assert client.get(_url(app, "rentals.detail", pid=p.id, tab=tab)).status_code == 200
        for m in applicable_models(h.profile):
            res = client.get(_url(app, "fiscal.model_detail", code=m), follow_redirects=True)
            assert res.status_code == 200, (h.name, m)
    html = client.get(_url(app, "bio.index")).data.decode()
    assert 'value="no_autonomo"' not in html and "Comunidad de bienes" in html


def test_archivar_y_eliminar(app, client, ana):
    login(client, ana, app)
    cb = _cb(ana, ("Ana", NIF_ANA, "50"))
    cid = cb.id
    db.session.add(Contact(user_id=cid, kind="cliente", name="Cliente CB"))
    _lease(_prop(cb))
    db.session.commit()
    client.post("/sociedades/cambiar", data={"holder_id": cid})
    client.post(f"/sociedades/{cid}/archivar", data={"archivar": "1"})
    assert not db.session.get(User, cid).is_active and tenancy.entities_of(ana.id) == []
    assert client.get("/inicio").status_code == 200                       # vuelve a la persona
    client.post(f"/sociedades/{cid}/archivar", data={"archivar": "0"})
    r = client.post(f"/sociedades/{cid}/eliminar", follow_redirects=True)
    assert "eliminada" in r.data.decode()
    db.session.expire_all()
    assert db.session.get(User, cid) is None and Contact.query.filter_by(user_id=cid).count() == 0
    assert Lease.query.count() == Property.query.count() == EntityMember.query.count() == 0


def test_no_se_elimina_con_facturas_emitidas(app, ana):
    sl = tenancy.create_entity(ana, "Reformas, S.L.", "sl", NIF_SL)
    db.session.add(Invoice(user_id=sl.id, direction="emitida", status="emitida", issue_date=date.today(),
                           contact_name="X", number="F-1", year=date.today().year))
    db.session.commit()
    with pytest.raises(tenancy.HolderError, match="Archívala"):
        tenancy.delete_entity(sl)


def test_exportacion_incluye_las_sociedades(app, ana):
    from app.account_data import export_zip

    cb = _cb(ana, ("Ana", NIF_ANA, "50"))
    _lease(_prop(cb))
    db.session.commit()
    raw = export_zip(ana)
    with zipfile.ZipFile(io.BytesIO(raw if isinstance(raw, bytes) else raw.getvalue())) as z:
        data = json.loads(z.read("datos.json"))
    assert "Hermanos Ruiz" in json.dumps(data, ensure_ascii=False) and "Inés Sol" in json.dumps(data, ensure_ascii=False)


# ---------------------------------------------------------------------------
# Comunidad de bienes: 184 y parte de cada comunero
# ---------------------------------------------------------------------------
def _factura(h, direction, day, base, irpf=0):
    inv = Invoice(user_id=h.id, direction=direction, status="emitida", number=f"F-{day}", issue_date=day, year=day.year,
                  contact_name="Cliente", contact_nif="A28015865", category="servicios",
                  irpf_rate=D(100 * irpf) / D(base))
    inv.lines.append(InvoiceLine(position=0, description="Servicios", quantity=D(1), unit_price=D(base), vat_rate=D(21)))
    inv.recompute_totals()
    db.session.add(inv)


def test_184_reparte_la_renta_y_llega_a_la_renta_del_comunero(app, ana):
    cb = _cb(ana, ("Ana", NIF_ANA, "60"), ("Luis", NIF_LUIS, "40"))
    cb.profile.regimen_irpf = "directa_normal"
    lz = _lease(_prop(cb), tenant_nif="X1234567L")
    assert generate_monthly_incomes(lz, 2025) == 12
    _factura(cb, "emitida", date(2025, 5, 5), 10000, 1500)
    db.session.commit()
    r = calculate("184", cb.id, 2025, "0A")
    # alquiler: 6.000 − 3 % de 50.000 (construcción, mitad del coste) = 4.500; actividad: 10.000
    assert r.box("AN") == 10000 and r.box("IN") == 4500 and r.box("RET") == 1500
    rows = r.tables[0]["rows"]
    assert [x["actividad"] for x in rows] == [6000, 4000] and [x["alquiler"] for x in rows] == [2700, 1800]
    assert rows[0]["reduccion"] == D("1620.00")                       # 60 % de 2.700: la aplica Ana en su Renta
    ana.profile.situacion = "comunero"
    ana.profile.obligado_130 = True
    db.session.commit()
    renta = calculate("100", ana.id, 2025, "0A")
    codes = {b.code: b.value for b in renta.boxes}
    assert D("6000") in codes.values() and any("Hermanos Ruiz" in str(t) for t in renta.tables), codes
    p130 = calculate("130", ana.id, 2025, "2T")
    assert p130.box("01") == 6000 and any("Hermanos Ruiz" in w for w in p130.warnings)


def test_184_por_dias_si_cambian_los_comuneros(app, ana):
    cb = _cb(ana, ("Ana", NIF_ANA, "50"), ("Luis", NIF_LUIS, "50", None, "2025-06-30"),
             ("Eva", None, "50", "2025-07-01"))
    cb.profile.regimen_irpf = "directa_normal"
    _factura(cb, "emitida", date(2025, 5, 5), 36500)
    db.session.commit()
    r = calculate("184", cb.id, 2025, "0A")
    assert [x["actividad"] for x in r.tables[0]["rows"]] == [18250, 9050, 9200]
    assert any("por días" in w for w in r.warnings) and any("NIF" in w for w in r.warnings)


def test_alquiler_de_una_sl_no_lleva_reduccion_ni_imputacion(app, ana):
    sl = tenancy.create_entity(ana, "Pisos, S.L.", "sl", NIF_SL)
    lz = _lease(_prop(sl, depreciation_pct=D(2)), end_date=date(2025, 6, 30))
    generate_monthly_incomes(lz, 2025)
    db.session.commit()
    r = compute(lz.property, 2025)
    assert r.income == 3000 and r.reduction == 0 and r.imputed_income == 0 and r.reduced_net == r.net
    assert any("Impuesto sobre Sociedades" in w for w in r.warnings)
    mia = _lease(_prop(ana), end_date=date(2025, 6, 30))
    generate_monthly_incomes(mia, 2025)
    db.session.commit()
    r = compute(mia.property, 2025)
    assert r.reduction > 0 and r.imputed_income > 0


# ---------------------------------------------------------------------------
# Inquilinos e histórico de rentas
# ---------------------------------------------------------------------------
def test_historico_de_rentas_y_mensualidades(app, ana):
    lz = _lease(_prop(ana))
    generate_monthly_incomes(lz, 2025)
    db.session.commit()
    row, done, pending = service.update_rent(lz, "2025-04-01", pct="2,2", reason="ipc")
    assert row.monthly_rent == D("511.00") and (done, pending) == (0, 9)
    service.delete_rent(row)
    row, done, pending = service.update_rent(lz, "2025-04-16", amount="560", reason="acuerdo", recalc=True)
    db.session.commit()
    assert (done, pending) == (9, 0)
    por_mes = {i.date.month: i.amount for i in RentalIncome.query.filter_by(lease_id=lz.id)}
    assert por_mes[3] == 500 and por_mes[4] == 530 and por_mes[5] == 560       # abril: 15 días a cada precio
    service.update_rent(lz, "2026-01-01", pct="-10", reason="rebaja")
    db.session.commit()
    assert generate_monthly_incomes(lz, 2026) == 12
    h = service.rent_history(lz)
    assert [s["rent"] for s in h] == [500, 560, 504] and h[1]["to"] == date(2025, 12, 31)
    assert h[1]["change"] == 12 and h[2]["change"] == -10 and h[2]["current"]
    assert lz.rent_on(date(2023, 1, 1)) == 500
    for kw, msg in ((dict(effective="2022-01-01", amount="1"), "empieza"), (dict(effective="x", amount="1"), "fecha"),
                    (dict(effective="2026-05-01"), "solo uno"), (dict(effective="2026-05-01", amount="1", pct="1"), "solo uno"),
                    (dict(effective="2026-05-01", amount="0"), "mayor que 0"),
                    (dict(effective="2026-05-01", amount="9", reason="z"), "Motivo")):
        with pytest.raises(service.RentalError, match=msg):
            service.update_rent(lz, kw.pop("effective"), **kw)


def test_una_mensualidad_corregida_a_mano_no_se_toca(app, ana):
    lz = _lease(_prop(ana))
    generate_monthly_incomes(lz, 2025)
    i = RentalIncome.query.filter_by(lease_id=lz.id).order_by(RentalIncome.date.desc()).first()
    i.amount = D(450)
    db.session.commit()
    _, done, _ = service.update_rent(lz, "2025-11-01", amount=600, recalc=True)
    assert done == 1 and i.amount == 450


def test_web_inquilinos_y_precios(app, client, ana):
    login(client, ana, app)
    p = _prop(ana)
    db.session.commit()
    pid = p.id
    base = {"tenant_name": "Inés Sol", "tenant_nif": "X1234567L", "kind": "vivienda", "contract_date": "2020-01-01",
            "end_date": "2023-12-31", "monthly_rent": "600", "deposit": "600", "vat_rate": "0", "withholding_rate": "0"}
    new = _url(app, "rentals.lease_form", pid=pid)
    assert client.post(new, data=base).status_code == 302
    ines = Tenant.query.one()
    # el mismo inquilino vuelve (elegido de la lista) y otro nuevo sin NIF
    client.post(new, data={**base, "tenant_id": ines.id, "tenant_name": "", "tenant_nif": "", "contract_date": "2024-03-01",
                           "end_date": "2025-02-28", "monthly_rent": "700"})
    client.post(new, data={**base, "tenant_name": "Paco Luz", "tenant_nif": "", "contract_date": "2025-04-01",
                           "end_date": "", "monthly_rent": "800"})
    assert Tenant.query.count() == 2 and Lease.query.count() == 3
    paco = Lease.query.filter_by(tenant_name="Paco Luz").one()
    assert 'value="800,00"' in client.get(new).data.decode()             # renta del contrato anterior, ya puesta
    r = client.post(_url(app, "rentals.rent_update", lid=paco.id), data={"effective_date": "2026-04-01", "pct": "2,5",
                                                                        "reason": "irav"}, follow_redirects=True)
    html = r.data.decode()
    assert "820,00" in html and "Inés Sol" in html and "Paco Luz" in html and "Periodos vacíos" in html
    h = service.property_history(db.session.get(Property, pid))
    assert [g["days"] for g in h["gaps"]] == [60, 31] and not h["overlaps"]
    csv = client.get(_url(app, "rentals.history_csv", pid=pid)).data.decode("utf-8-sig")
    assert "Paco Luz" in csv and "820,00" in csv and len(csv.strip().splitlines()) == 5
    # corregir el nombre en el contrato corrige la ficha: no nace otro inquilino
    client.post(_url(app, "rentals.lease_form", lid=paco.id), data={
        **base, "tenant_name": "Francisco Luz", "tenant_nif": "00000000T", "contract_date": "2025-04-01", "end_date": "",
        "monthly_rent": "800"})
    assert Tenant.query.count() == 2 and Tenant.query.filter_by(name="Francisco Luz", nif="00000000T").count() == 1
    # y con contratos no se puede borrar
    client.post(_url(app, "rentals.tenant_delete", tid=ines.id))
    assert db.session.get(Tenant, ines.id) is not None
    otro = make_user("otro@x.es")
    client.post("/logout")
    c2 = client
    login(c2, otro, app)
    rid = LeaseRent.query.one().id
    assert c2.get(_url(app, "rentals.tenant_detail", tid=ines.id)).status_code == 404
    assert c2.get(_url(app, "rentals.history_csv", pid=pid)).status_code == 404
    assert c2.post(_url(app, "rentals.rent_delete", rid=rid)).status_code == 404
    assert c2.post(_url(app, "rentals.rent_update", lid=paco.id), data={"pct": "1"}).status_code == 404
    otra = _prop(otro)
    db.session.commit()
    r = c2.post(_url(app, "rentals.lease_form", pid=otra.id), data={**base, "tenant_id": ines.id})
    assert r.status_code == 200 and Lease.query.filter_by(user_id=otro.id).count() == 0


# ---------------------------------------------------------------------------
# MCP
# ---------------------------------------------------------------------------
def test_mcp_todas_las_herramientas_admiten_titular(app):
    for name, t in TOOLS.items():
        assert t.account or "titular_id" in t.schema["properties"], name
    assert {"listar_titulares", "crear_titular", "editar_titular", "eliminar_titular", "guardar_miembro_titular",
            "eliminar_miembro_titular", "listar_inquilinos", "obtener_inquilino", "guardar_inquilino",
            "eliminar_inquilino", "actualizar_renta_alquiler", "eliminar_actualizacion_renta",
            "historial_inmueble"} <= set(TOOLS)


def test_mcp_sociedades_de_principio_a_fin(mcp):  # noqa: F811
    yo = mcp.user.id
    assert mcp("guardar_inmueble", nombre="Mío")["ok"]                         # una sola persona: sin titular_id
    cb = mcp("crear_titular", nombre="Hermanos Ruiz, C.B.", forma_juridica="comunidad_bienes", nif=NIF_CB,
             miembros=[{"nombre": "Ana", "nif": NIF_ANA, "porcentaje": 50}, {"nombre": "Luis", "nif": NIF_LUIS,
                                                                             "porcentaje": 50}])["titular"]
    assert cb["tipo"] == "comunidad_o_atribucion" and len(cb["miembros"]) == 2 and cb["avisos"] == []
    err = mcp("guardar_inmueble", check=False, nombre="¿De quién?")
    assert err["isError"] and "titular_id" in err["content"][0]["text"] and "Hermanos Ruiz" in err["content"][0]["text"]
    r = mcp("guardar_inmueble", titular_id=cb["id"], nombre="Local CB", uso="local", valor_catastral=80000,
            valor_catastral_construccion=40000, precio_adquisicion=120000, fecha_adquisicion="2018-05-01")
    assert r["titular"]["id"] == cb["id"] and f"titular={cb['id']}" in r["url"]
    pid = r["inmueble_id"]
    assert [i["nombre"] for i in mcp("listar_inmuebles")["inmuebles"]] == ["Mío"]
    data = mcp("obtener_inmueble", titular_id=cb["id"], id=pid)
    assert data["valor_catastral"] == 80000 and data["precio_adquisicion"] == 120000
    assert mcp("obtener_inmueble", check=False, id=pid)["isError"]               # no es del titular por defecto
    t = mcp("guardar_inquilino", titular_id=cb["id"], nombre="Bar Sol, S.L.", nif=NIF_SL)["inquilino"]
    c = mcp("guardar_contrato_alquiler", titular_id=cb["id"], inmueble_id=pid, inquilino_id=t["id"], tipo="local",
            fecha_contrato="2024-01-01", renta_mensual=1000, fianza=2000, iva_pct=21, retencion_pct=19)["contrato"]
    assert c["arrendatario"] == "Bar Sol, S.L." and c["nif"] == NIF_SL and c["fianza"] == 2000
    up = mcp("actualizar_renta_alquiler", titular_id=cb["id"], contrato_id=c["id"], desde="2025-01-01", porcentaje=3,
             motivo="ipc")
    assert up["renta_mensual"] == 1030 and len(up["historico_rentas"]) == 2
    mcp("generar_rentas_alquiler", titular_id=cb["id"], contrato_id=c["id"], ejercicio=2025)
    h = mcp("historial_inmueble", titular_id=cb["id"], inmueble_id=pid)
    assert h["inquilinos"][0]["cobrado"] == 12360 and h["inquilinos"][0]["renta_actual"] == 1030
    ficha = mcp("obtener_inquilino", titular_id=cb["id"], id=t["id"])
    assert ficha["contratos"][0]["inmueble"] == "Local CB"
    assert mcp("listar_inquilinos", titular_id=cb["id"], solo_actuales=True)["inquilinos"][0]["vive_o_alquila"]
    assert mcp("eliminar_inquilino", check=False, titular_id=cb["id"], id=t["id"])["isError"]
    m = mcp("calcular_modelo", titular_id=cb["id"], modelo="184", ejercicio=2025, periodo="0A")
    assert "Luis" in json.dumps(m, ensure_ascii=False)
    panel = mcp("panel_inicio")
    assert panel["otros_titulares"][0]["titular_id"] == cb["id"] and panel["titular"]["id"] == yo
    assert mcp("eliminar_actualizacion_renta", titular_id=cb["id"], actualizacion_id=up["actualizacion_id"],
               recalcular_mensualidades=True)["mensualidades_recalculadas"] == 12
    mcp("editar_titular", titular_id=cb["id"], archivado=True)
    assert mcp("listar_inmuebles", check=False, titular_id=cb["id"])["isError"]
    assert len(mcp("listar_titulares")["titulares"]) == 1
    assert len(mcp("listar_titulares", incluir_archivados=True)["titulares"]) == 2
    assert mcp("eliminar_titular", titular_id=cb["id"])["ok"] and Property.query.count() == 1


def test_mcp_no_llega_a_titulares_de_otra_cuenta(mcp):  # noqa: F811
    ajena = _cb(make_user("otro@x.es"), ("Eva", None, "100"))
    mid = tenancy.members_of(ajena.id)[0].id
    for name, kw in (("listar_inmuebles", {}), ("guardar_inmueble", {"nombre": "x"}), ("editar_titular", {"nombre": "x"}),
                     ("eliminar_titular", {}), ("guardar_miembro_titular", {"id": mid, "porcentaje": 1}),
                     ("eliminar_miembro_titular", {"id": mid}), ("panel_inicio", {})):
        assert mcp(name, check=False, titular_id=ajena.id, **kw)["isError"], name
    assert mcp("editar_titular", check=False, titular_id=mcp.user.id, nombre="x")["isError"]
    assert db.session.get(User, ajena.id) is not None and EntityMember.query.count() == 1


# ---------------------------------------------------------------------------
# Migración
# ---------------------------------------------------------------------------
def test_migracion_crea_una_ficha_por_inquilino(tmp_path):
    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    path = next((Path(__file__).parent.parent / "migrations/versions").glob("a41c7e90b2d5*"))
    spec = importlib.util.spec_from_file_location("mig", path)
    mig = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mig)
    engine = sa.create_engine("sqlite://")
    with engine.connect() as conn:
        conn.execute(sa.text("CREATE TABLE leases (id INTEGER PRIMARY KEY, user_id INT, tenant_name TEXT, tenant_nif TEXT, "
                             "tenant_id INT)"))
        conn.execute(sa.text("CREATE TABLE tenants (id INTEGER PRIMARY KEY, user_id INT, name TEXT, nif TEXT, "
                             "created_at DATETIME)"))
        for row in ((1, 1, "Ana", "1A"), (2, 1, "Ana R.", "1a "), (3, 1, "Luis", None), (4, 1, "LUIS", ""), (5, 2, "Ana", "1A")):
            conn.execute(sa.text("INSERT INTO leases (id,user_id,tenant_name,tenant_nif) VALUES (:a,:b,:c,:d)"),
                         dict(zip("abcd", row)))
        with Operations.context(MigrationContext.configure(conn)):
            mig._backfill_tenants()
        assert [t for (t,) in conn.execute(sa.text("SELECT tenant_id FROM leases ORDER BY id"))] == [1, 1, 2, 2, 3]
        assert conn.execute(sa.text("SELECT user_id, name FROM tenants ORDER BY id")).all() == [(1, "Ana"), (1, "Luis"),
                                                                                              (2, "Ana")]


# ---------------------------------------------------------------------------
# Avisos: correo y MCP local
# ---------------------------------------------------------------------------
def test_recordatorios_de_una_sociedad_van_a_quien_la_lleva(app, ana, monkeypatch):
    from freezegun import freeze_time

    from app.models import UserSettings

    h = _cb(ana, ("Ana", NIF_ANA, 60), ("Luis", NIF_LUIS, 40))
    UserSettings.query.filter_by(user_id=ana.id).one().email_reminders = False
    s = UserSettings.query.filter_by(user_id=h.id).one()
    s.email_reminders, s.reminder_days_before = True, 7
    db.session.commit()
    sent = []

    class FakeSMTP:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def starttls(self):
            pass

        def login(self, *a):
            pass

        def send_message(self, msg):
            sent.append(msg)

    monkeypatch.setattr("app.cli.smtplib.SMTP", FakeSMTP)
    app.config.update(MAIL_SERVER="smtp.test", MAIL_FROM="app@x.es")
    with freeze_time("2027-01-29"):    # el 184 de 2026 vence el 1 de febrero de 2027
        res = app.test_cli_runner().invoke(args=["send-reminders"])
    assert "Recordatorios enviados: 1" in res.output, res.output
    assert sent[0]["To"] == "ana@x.es" and "Hermanos Ruiz" in sent[0]["Subject"]
    assert "Modelo 184" in sent[0].get_content()


def test_mcp_local_con_varias_sociedades(app, tmp_path, monkeypatch):
    from freezegun import freeze_time

    from local import comun as c
    from local.mcp_local import ServidorLocal

    monkeypatch.setenv("GA_HOME", str(tmp_path / "ga"))
    monkeypatch.setattr(c, "abrir_url", lambda url: True)
    monkeypatch.setattr(c, "abrir_carpeta", lambda p: True)
    monkeypatch.setattr(c, "asegurar_servidor", lambda espera=40: True)
    c.guardar_config({"carpeta_documentos": str(tmp_path / "docs")})
    ana = make_user("ana@x.es", role="admin")
    h = _cb(ana, ("Ana", NIF_ANA, 60), ("Luis", NIF_LUIS, 40))
    hid, srv = h.id, ServidorLocal(app)

    def call(name, **args):
        res = srv.atender({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                           "params": {"name": name, "arguments": args}})["result"]
        return res.get("isError", False), res["content"][-1]["text"]

    tools = {t["name"]: t for t in srv.atender({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"]["tools"]}
    for name in ("preparar_presentacion_aeat", "comparar_modelos", "crear_factura", "listar_inquilinos"):
        assert "titular_id" in tools[name]["inputSchema"]["properties"], name
    assert "titular_id" not in tools["estado_instalacion"]["inputSchema"]["properties"]

    with freeze_time("2027-01-31"):
        err, text = call("avisos_pendientes")
        avisos = json.loads(text)["avisos"]
        assert not err and any(a.get("modelo") == "184" and a["titular_id"] == hid for a in avisos)
        assert len({a["id"] for a in avisos}) == len(avisos)
    # Escribir sin decir de quién es se rechaza; con el titular, el fichero es el de la comunidad
    err, text = call("preparar_presentacion_aeat", modelo="303", ejercicio=2026, periodo="1T")
    assert err and "titular_id" in text and "Hermanos Ruiz" in text
    err, text = call("preparar_presentacion_aeat", modelo="303", ejercicio=2026, periodo="1T", titular_id=hid)
    data = json.loads(text)
    assert not err and data["titular"]["id"] == hid
    assert NIF_CB in Path(data["fichero"]["ruta_local"]).read_bytes().decode("latin-1")


# ---------------------------------------------------------------------------
# Importes a la española y registro de actividad
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("raw, value", [
    ("80.000", "80000"), ("1.200.000", "1200000"), ("95.000,50", "95000.50"), ("-1.500", "-1500"), ("80.000 €", "80000"),
    ("80,5", "80.5"), ("95000.5", "95000.5"), ("0.125", "0.125"), ("12.50", "12.50"), ("1234.567", "1234.567"),
    (12.345, "12.345")])
def test_importes_con_punto_de_miles(raw, value):
    from app.utils import parse_amount

    assert parse_amount(raw) == D(value)


def test_los_formularios_de_euros_entienden_el_punto_de_miles(app, client, ana):
    from app.fiscal.extranjero import save_asset, set_value
    from app.models import PersonalExpense, TaxFiling

    login(client, ana, app)
    client.post("/gastos/nuevo", data={"date": "2026-03-01", "amount": "1.250", "concept": "Portátil",
                                       "fiscal_status": "pendiente"})
    assert PersonalExpense.query.filter_by(user_id=ana.id).one().amount == D("1250.00")
    r = client.post(_url(app, "fiscal.save_draft", code="184"), data={
        "ejercicio": "2026", "periodo": "0A", "inp_amortizaciones": "12.000"})
    assert r.status_code == 302
    draft = json.loads(TaxFiling.query.filter_by(user_id=ana.id, model="184").one().data_json)
    assert D(str(draft["inputs"]["amortizaciones"])) == 12000
    year = date.today().year - 1
    cuenta = save_asset(ana.id, None, {"kind": "C", "description": "Cuenta", "country": "DE", "entity_name": "N26",
                                       "identifier": "DE89370400440532013000"})
    set_value(cuenta, year, {"value": "80.000", "average_q4": "75.000"})
    assert cuenta.value_for(year).value == 80000 and cuenta.value_for(year).average_q4 == 75000
    # En monedas virtuales el punto es decimal: 1.234 son 1,234 unidades
    btc = save_asset(ana.id, None, {"kind": "M", "description": "BTC", "country": "MT", "entity_name": "Exchange"})
    set_value(btc, year, {"units": "1.234", "unit_price": "50000", "price_source": "CoinMarketCap"})
    assert btc.value_for(year).value == D("61700.00")


def test_los_cambios_de_alquileres_quedan_en_el_registro(app, client, ana):
    login(client, ana, app)
    client.post(_url(app, "rentals.property_form"), data={"alias": "Ático", "use": "vivienda", "ownership_pct": "100"})
    p = Property.query.filter_by(user_id=ana.id).one()
    client.post(_url(app, "rentals.lease_form", pid=p.id), data={
        "tenant_name": "Inés", "kind": "vivienda", "contract_date": "2024-01-01", "start_date": "2024-01-01",
        "monthly_rent": "1.000"})
    lz = Lease.query.filter_by(user_id=ana.id).one()
    assert lz.monthly_rent == 1000
    client.post(_url(app, "rentals.rent_update", lid=lz.id), data={"effective_date": "2025-01-01", "pct": "2"})
    client.post(_url(app, "rentals.rent_delete", rid=LeaseRent.query.one().id))
    done = {a for (a,) in db.session.query(AuditLog.action).filter_by(user_id=ana.id)}
    assert {"property_save", "lease_save", "lease_rent", "lease_rent_delete"} <= done
