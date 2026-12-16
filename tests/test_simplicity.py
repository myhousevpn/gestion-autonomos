"""Sencillez: Inicio dice qué toca hacer; el territorio foral cambia menú, plazos y avisos."""
from app.extensions import db
from app.labor import service
from app.models import TaxProfile
from tests.conftest import login, make_user


def test_dashboard_lists_pending_tasks(app, client):
    u = make_user()
    login(client, u, app)
    e = service.save_employee(u.id, {"first_name": "Ana", "last_names": "Sol", "nif": "00000000T"})
    service.save_contract(u.id, e, {"tipo": "indefinido", "inicio": "2026-01-01", "salario_bruto_anual": 20000,
                                    "convenio": "X"})
    db.session.commit()
    html = client.get("/inicio").data.decode()
    assert "Lo que te toca" in html and "alta en la Seguridad Social" in html and "Calcula las nóminas" in html


def test_foral_user_sees_foral_menu_and_deadlines(app, client):
    u = make_user()
    login(client, u, app)
    html = client.get("/inicio").data.decode()
    assert "Hacienda Foral" not in html  # en territorio común no molesta
    p = TaxProfile.query.filter_by(user_id=u.id).first()
    p.territorio, p.comunidad_autonoma = "bizkaia", "PV"
    db.session.commit()
    html = client.get("/inicio").data.decode()
    assert "Hacienda Foral" in html and "Próximos plazos de la Hacienda Foral" in html
    assert "no presentes estos modelos en la AEAT" in client.get("/modelos").data.decode()
    assert "territorio foral" in client.get("/mi-perfil/").data.decode()
