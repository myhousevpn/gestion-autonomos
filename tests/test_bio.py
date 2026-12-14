"""Bio fiscal: de las respuestas del usuario a los modelos que debe presentar."""
import pytest

from app.bio.routes import apply_bio, get_profile
from app.extensions import db
from app.fiscal import obligations as ob
from app.fiscal.calendar import applicable_models
from app.models import ApiToken, SocialSecurityProfile, TaxProfile
from tests.conftest import make_user

AUTONOMO = {"situacion": "autonomo", "tipo_actividad": "profesional", "clientes": "empresas",
            "regimen_irpf": "directa_simplificada", "comunidad_autonoma": "VC", "operaciones_347": "on"}


def _apply(user, **kw):
    p = get_profile(user.id)
    assert apply_bio(p, {**AUTONOMO, **kw}) == []
    db.session.commit()
    return p


def _codes(p):
    return {o.code for o in ob.obligations(p).applicable}


def test_profesional_basico(app, user):
    p = _apply(user)
    assert set(applicable_models(p)) == {"303", "390", "130", "347", "100"}
    assert {"036", "RETA", "303", "390", "130", "347", "100"} <= _codes(p)
    assert p.regimen_iva == "general" and p.perfil_revisado_at
    assert any("retención de IRPF" in w for w in ob.obligations(p).warnings)


def test_exencion_130_por_retenciones_solo_profesionales(app, user):
    p = _apply(user, retenciones_70="on")
    assert "130" not in applicable_models(p)
    reason = next(o for o in ob.obligations(p).items if o.code == "130").reason
    assert "70 %" in reason
    p = _apply(user, retenciones_70="on", tipo_actividad="empresarial")
    assert "130" in applicable_models(p)          # la exención no alcanza a las actividades empresariales


@pytest.mark.parametrize("kw,present,absent", [
    (dict(tiene_empleados="on"), {"111", "190"}, set()),
    (dict(paga_profesionales="on"), {"111", "190"}, set()),
    (dict(alquila_local="on"), {"115", "180"}, set()),
    (dict(operaciones_ue="on"), {"349"}, set()),
    (dict(actividad_exenta="on"), set(), {"303", "390"}),
    (dict(tipo_actividad="comercio_minorista", clientes="particulares"), {"130"}, {"303", "390"}),
    (dict(regimen_irpf="modulos", tipo_actividad="empresarial"), {"131", "303"}, {"130"}),
    (dict(comunidad_autonoma="CN"), {"130"}, {"303", "390"}),
])
def test_respuestas_activan_modelos(app, user, kw, present, absent):
    p = _apply(user, **kw)
    models = set(applicable_models(p))
    assert present <= models and not (absent & models)
    assert present <= _codes(p) and not (absent & _codes(p))


def test_regimen_iva_derivado(app, user):
    assert _apply(user, actividad_exenta="on").regimen_iva == "exento"
    assert _apply(user, tipo_actividad="comercio_minorista").regimen_iva == "recargo_equivalencia"
    assert _apply(user, regimen_irpf="modulos", tipo_actividad="empresarial").regimen_iva == "simplificado"
    assert _apply(user).regimen_iva == "general"
    p = get_profile(user.id)
    assert apply_bio(p, {**AUTONOMO, "tipo_actividad": "comercio_minorista", "actividad_exenta": "on"})


def test_no_autonomo_y_societario(app, user):
    ss = SocialSecurityProfile(user_id=user.id, kind="persona_fisica", flat_rate_months=0, direct_debit=True,
                               register_as_expense=True, multiple_activity=False)
    db.session.add(ss)
    db.session.commit()
    p = _apply(user, situacion="no_autonomo", situacion_laboral="asalariado")
    assert applicable_models(p) == ["100"]
    s = ob.obligations(p)
    assert [o.code for o in s.applicable] == ["100"] and "22.000" in s.applicable[0].reason
    assert not (p.obligado_130 or p.obligado_347)
    p = _apply(user, situacion="societario")
    assert applicable_models(p) == ["100"] and {"RETA", "100"} == _codes(p)
    assert db.session.get(SocialSecurityProfile, ss.id).kind == "societario"
    _apply(user, trabaja_por_cuenta_ajena="on")
    assert db.session.get(SocialSecurityProfile, ss.id).kind == "persona_fisica"
    assert db.session.get(SocialSecurityProfile, ss.id).multiple_activity


def test_pantalla(auth_client, user):
    c = auth_client
    assert "Cuéntanos quién eres" in c.get("/inicio").get_data(as_text=True)
    assert c.get("/mi-perfil/").status_code == 200
    r = c.post("/mi-perfil/", data={**AUTONOMO, "bio": "Diseñadora freelance", "actividad": "Diseño gráfico",
                                    "alquila_local": "on"}, follow_redirects=True)
    page = r.get_data(as_text=True)
    assert r.status_code == 200 and "Modelo 115" in page and "Ahora debes presentar: 115" in page
    p = TaxProfile.query.filter_by(user_id=user.id).one()
    assert p.bio == "Diseñadora freelance" and p.obligado_115 and not p.obligado_349
    assert "Cuéntanos quién eres" not in c.get("/inicio").get_data(as_text=True)
    cal = c.get("/calendario").get_data(as_text=True)
    assert "115" in cal


def test_mcp_perfil(client, app):
    u = make_user("bio@x.es")
    tok, raw = ApiToken.generate(u.id, "Claude")
    db.session.add(tok)
    db.session.commit()

    def call(name, args):
        return client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                         "params": {"name": name, "arguments": args}},
                           headers={"Authorization": f"Bearer {raw}"}).json["result"]

    assert call("perfil_fiscal", {})["structuredContent"]["completado"] is False
    res = call("guardar_perfil_fiscal", {"situacion": "autonomo", "actividad": "Fisioterapia",
                                         "bio": "Fisio con consulta alquilada", "tipo_actividad": "profesional",
                                         "clientes": "particulares", "actividad_exenta": True, "alquila_local": True})
    sc = res["structuredContent"]
    assert not res["isError"] and {"115", "180"} <= set(sc["modelos_nuevos"]) and "303" in sc["modelos_retirados"]
    assert sc["regimen_iva"] == "exento"
    # Solo cambia lo que se envía
    res = call("guardar_perfil_fiscal", {"operaciones_ue": True})
    sc = res["structuredContent"]
    assert sc["modelos_nuevos"] == ["349"]
    assert TaxProfile.query.filter_by(user_id=u.id).one().alquila_local
    g = call("guia_deducibilidad", {})["structuredContent"]
    assert g["perfil_del_usuario"]["actividad"] == "Fisioterapia"
    assert call("guardar_perfil_fiscal", {"situacion": "jubilado"})["isError"]
