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


def test_export_includes_detail_tables_and_token_metadata(app):
    from decimal import Decimal as D

    from app.models import ApiToken, ForeignAsset, ForeignAssetValue

    u = make_user("exp3@x.es")
    a = ForeignAsset(user_id=u.id, kind="cuenta", description="Cuenta en Lisboa", country="PT")
    db.session.add(a)
    db.session.flush()
    db.session.add(ForeignAssetValue(asset_id=a.id, year=2026, value=D("60000")))
    db.session.add(ApiToken(user_id=u.id, name="Claude", prefix="ga_abc", token_hash="h" * 64, can_write=False))
    db.session.commit()
    data = export_rows(u.id)
    assert data["foreign_asset_values"] and data["foreign_asset_values"][0]["asset_id"] == a.id
    assert data["api_tokens"][0]["name"] == "Claude" and "token_hash" not in data["api_tokens"][0]
    assert {"invoice_lines", "quote_lines", "journal_lines"} <= set(data)


def test_retention_expires_after_legal_periods(app):
    """Los plazos de conservación vencen: lo antiguo deja de impedir la supresión (art. 17 RGPD)."""
    from datetime import datetime
    from decimal import Decimal as D

    from app.models import AuditLog, Invoice, InvoiceLine, VerifactuRecord

    u = make_user("old@x.es")
    inv = Invoice(user_id=u.id, direction="recibida", status="pagada", number="V-1", issue_date=date(2019, 5, 1),
                  year=2019, contact_name="Proveedor")
    inv.lines.append(InvoiceLine(position=0, description="x", quantity=D(1), unit_price=D(10), vat_rate=D(21)))
    inv.recompute_totals()
    db.session.add(inv)
    db.session.flush()
    db.session.add(VerifactuRecord(user_id=u.id, invoice_id=inv.id, record_type="alta", chain_seq=1, nif_emisor="X",
                                   num_serie="V-1", fecha_expedicion="01-05-2019", fecha_hora_huso="t", hash="a" * 64,
                                   hash_input="x", created_at=datetime(2019, 5, 1)))
    db.session.add(AuditLog(user_id=u.id, action="invoice_issue", detail="V-1 Proveedor", ip="1.2.3.4"))
    db.session.commit()
    assert retention_blockers(u.id, today=date(2024, 6, 1))            # 2019 aún dentro de los 6 años
    assert retention_blockers(u.id, today=date(2026, 12, 17)) == []    # vencido
    uid = u.id
    delete_all(uid)
    db.session.delete(db.session.get(User, uid))
    db.session.commit()
    assert Invoice.query.count() == 0 and VerifactuRecord.query.count() == 0
    log = AuditLog.query.filter_by(action="invoice_issue").one()
    assert (log.user_id, log.detail, log.ip) == (None, None, None)     # queda el evento, sin datos de la persona
