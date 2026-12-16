"""RGPD: la exportación incluye todas las tablas del usuario y el borrado respeta la conservación legal."""
from datetime import date

from app.account_data import delete_all, export_rows, retention_blockers
from app.extensions import db
from app.labor import service
from app.models import Contact, Employee, TimeEntry, User
from tests.conftest import make_user


def test_export_covers_every_owned_table(app):
    u = make_user("rgpd@x.es")
    e = service.save_employee(u.id, {"first_name": "Ana", "last_names": "Sol", "nif": "00000000T"})
    service.add_time_entry(u.id, e, date(2026, 3, 2), "09:00", "17:00")
    db.session.add(Contact(user_id=u.id, kind="cliente", name="Acme", nif="B12345674"))
    db.session.commit()
    data = export_rows(u.id)
    owned = {t.name for t in db.metadata.sorted_tables if "user_id" in t.c} - {"recovery_codes", "api_tokens"}
    assert owned <= set(data)
    assert data["employees"][0]["nif"] == "00000000T" and data["time_entries"] and data["contacts"]
    for rows in data.values():
        for r in rows:
            assert not {"password_hash", "totp_secret", "token_hash"} & set(r)


def test_deletion_blocked_by_retention_and_complete_otherwise(app):
    u = make_user("del@x.es")
    e = service.save_employee(u.id, {"first_name": "Ana", "last_names": "Sol", "nif": "00000000T"})
    service.add_time_entry(u.id, e, date(2026, 3, 2), "09:00", "17:00")
    db.session.commit()
    assert any("jornada" in r for r in retention_blockers(u.id))
    TimeEntry.query.filter_by(user_id=u.id).delete()
    db.session.commit()
    assert retention_blockers(u.id) == []
    delete_all(u.id)
    db.session.delete(db.session.get(User, u.id))
    db.session.commit()
    assert Employee.query.filter_by(user_id=u.id).count() == 0
