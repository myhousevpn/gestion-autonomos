"""Derechos RGPD sobre todos los datos de un usuario: portabilidad (art. 20) y supresión (art. 17).

Se recorren automáticamente todas las tablas que tienen ``user_id``: así, cada módulo nuevo entra en la
exportación y en el borrado sin tener que acordarse de añadirlo.

La supresión está limitada por las obligaciones legales de conservación (art. 17.3.b RGPD):
* facturas emitidas, registros Verifactu y TicketBAI: art. 66 y 70 LGT, art. 30 Código de Comercio, RD 1007/2023
  y normativa TicketBAI (inalterables);
* nóminas, recibos de salarios, seguros sociales y registro de jornada: 4 años (art. 21 LISOS y art. 34.9 ET).
"""
from __future__ import annotations

from .extensions import db

# Columnas que nunca salen de la base de datos (secretos)
SECRET_COLUMNS = {"token_hash", "code_hash", "password_hash", "totp_secret", "secret"}
SKIP_TABLES = {"recovery_codes", "api_tokens"}


def _owned_tables():
    return [t for t in db.metadata.sorted_tables if "user_id" in t.c]


def export_rows(user_id: int) -> dict:
    """Todas las filas del usuario, tabla a tabla (más las líneas de facturas, presupuestos y asientos)."""
    out = {}
    for t in _owned_tables():
        if t.name in SKIP_TABLES:
            continue
        rows = db.session.execute(t.select().where(t.c.user_id == user_id)).mappings().all()
        out[t.name] = [{k: _plain(v) for k, v in r.items() if k not in SECRET_COLUMNS} for r in rows]
    for child, parent, fk in (("invoice_lines", "invoices", "invoice_id"), ("quote_lines", "quotes", "quote_id"),
                              ("journal_lines", "journal_entries", "entry_id")):
        ct, pt = db.metadata.tables.get(child), db.metadata.tables.get(parent)
        if ct is None or pt is None:
            continue
        ids = [r["id"] for r in out.get(parent, [])]
        rows = db.session.execute(ct.select().where(ct.c[fk].in_(ids))).mappings().all() if ids else []
        out[child] = [{k: _plain(v) for k, v in r.items()} for r in rows]
    return out


def _plain(v):
    if v is None or isinstance(v, (int, float, bool, str)):
        return v
    return v.isoformat() if hasattr(v, "isoformat") else str(v)


def retention_blockers(user_id: int) -> list[str]:
    """Motivos legales que impiden borrar la cuenta (vacío = se puede borrar)."""
    from .models import Invoice, Payslip, TicketBaiRecord, TimeEntry, VerifactuRecord

    reasons = []
    if Invoice.query.filter_by(user_id=user_id).filter(Invoice.status != "borrador").first():
        reasons.append("facturas emitidas o recibidas (art. 66 y 70 LGT, art. 30 Código de Comercio)")
    if VerifactuRecord.query.filter_by(user_id=user_id).first():
        reasons.append("registros Verifactu (RD 1007/2023: inalterables)")
    if TicketBaiRecord.query.filter_by(user_id=user_id).first():
        reasons.append("ficheros TicketBAI o registro encadenado de facturas (normativa foral)")
    if Payslip.query.filter_by(user_id=user_id).filter(Payslip.status != "borrador").first():
        reasons.append("nóminas y seguros sociales (4 años, art. 21 LISOS)")
    if TimeEntry.query.filter_by(user_id=user_id).first():
        reasons.append("registro de jornada (4 años, art. 34.9 ET)")
    return reasons


def delete_all(user_id: int) -> None:
    """Borra todos los datos del usuario (comprobar antes ``retention_blockers``)."""
    if retention_blockers(user_id):
        raise ValueError("Hay datos que la ley obliga a conservar.")
    audit = db.metadata.tables.get("audit_log")
    for t in reversed(_owned_tables()):  # hijos antes que padres
        if t is audit:
            db.session.execute(t.update().where(t.c.user_id == user_id).values(user_id=None))
        else:
            db.session.execute(t.delete().where(t.c.user_id == user_id))
