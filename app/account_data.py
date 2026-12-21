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
SKIP_TABLES = {"recovery_codes"}  # solo contiene resúmenes (hash) de códigos de un uso


def _owned_tables():
    return [t for t in db.metadata.sorted_tables if "user_id" in t.c]


def _child_tables():
    """Tablas de detalle sin ``user_id`` (líneas de factura, de asiento…): (tabla, tabla padre, columna FK)."""
    owned = {t.name for t in _owned_tables()}
    out = []
    for t in db.metadata.sorted_tables:
        if "user_id" in t.c or t.name == "users":
            continue
        for fk in t.foreign_keys:
            if fk.column.table.name in owned:
                out.append((t, fk.column.table.name, fk.parent.name))
                break
    return out


def export_rows(user_id: int) -> dict:
    """Todas las filas del usuario, tabla a tabla, más las tablas de detalle (líneas de facturas, de presupuestos
    y de asientos, valores de bienes en el extranjero…). Nunca salen secretos (SECRET_COLUMNS)."""
    out = {}
    for t in _owned_tables():
        if t.name in SKIP_TABLES:
            continue
        rows = db.session.execute(t.select().where(t.c.user_id == user_id)).mappings().all()
        out[t.name] = [{k: _plain(v) for k, v in r.items() if k not in SECRET_COLUMNS} for r in rows]
    for ct, parent, fk in _child_tables():
        ids = [r["id"] for r in out.get(parent, [])]
        rows = db.session.execute(ct.select().where(ct.c[fk].in_(ids))).mappings().all() if ids else []
        out[ct.name] = [{k: _plain(v) for k, v in r.items() if k not in SECRET_COLUMNS} for r in rows]
    return out


def _plain(v):
    if v is None or isinstance(v, (int, float, bool, str)):
        return v
    return v.isoformat() if hasattr(v, "isoformat") else str(v)


FISCAL_YEARS = 6   # art. 30 Código de Comercio (cubre los 4 años de prescripción de los arts. 66 y 70 LGT)
LABOUR_YEARS = 4   # art. 21 LISOS y art. 34.9 ET


def retention_blockers(user_id: int, today=None) -> list[str]:
    """Motivos legales que impiden borrar la cuenta (vacío = se puede borrar).

    Los plazos se cuentan por ejercicios completos: la documentación de un año deja de bloquear el borrado
    cuando han pasado FISCAL_YEARS (o LABOUR_YEARS) años naturales enteros desde que terminó.
    """
    from datetime import date, datetime

    from .models import Invoice, Payslip, TicketBaiRecord, TimeEntry, VerifactuRecord

    today = today or date.today()
    fiscal_from = date(today.year - FISCAL_YEARS, 1, 1)
    labour_year = today.year - LABOUR_YEARS
    fiscal_dt = datetime(fiscal_from.year, 1, 1)
    reasons = []
    if (Invoice.query.filter_by(user_id=user_id)
            .filter(Invoice.status != "borrador", Invoice.issue_date >= fiscal_from).first()):
        reasons.append(f"facturas emitidas o recibidas desde {fiscal_from.year} (art. 66 y 70 LGT, art. 30 Código de "
                       "Comercio)")
    if VerifactuRecord.query.filter_by(user_id=user_id).filter(VerifactuRecord.created_at >= fiscal_dt).first():
        reasons.append("registros Verifactu (RD 1007/2023: inalterables durante el plazo de conservación)")
    if TicketBaiRecord.query.filter_by(user_id=user_id).filter(TicketBaiRecord.created_at >= fiscal_dt).first():
        reasons.append("ficheros TicketBAI o registro encadenado de facturas (normativa foral)")
    if (Payslip.query.filter_by(user_id=user_id)
            .filter(Payslip.status != "borrador", Payslip.year >= labour_year).first()):
        reasons.append(f"nóminas y seguros sociales desde {labour_year} (4 años, art. 21 LISOS)")
    if TimeEntry.query.filter_by(user_id=user_id).filter(TimeEntry.day >= date(labour_year, 1, 1)).first():
        reasons.append(f"registro de jornada desde {labour_year} (4 años, art. 34.9 ET)")
    return reasons


def delete_all(user_id: int) -> None:
    """Borra todos los datos de un titular (comprobar antes ``retention_blockers``). Una cuenta con sociedades se
    borra titular a titular (ver ``admin.delete_user``)."""
    if retention_blockers(user_id):
        raise ValueError("Hay datos que la ley obliga a conservar.")
    audit = db.metadata.tables.get("audit_log")
    for t in reversed(_owned_tables()):  # hijos antes que padres
        if t is audit:
            # Se conserva solo el tipo de evento y su fecha, sin vínculo con la persona (ni detalle ni IP)
            db.session.execute(t.update().where(t.c.user_id == user_id).values(user_id=None, detail=None, ip=None))
        else:
            db.session.execute(t.delete().where(t.c.user_id == user_id))


def export_zip(user) -> bytes:
    """ZIP de portabilidad (art. 20 RGPD) con todos los datos y documentos del usuario. Lo usan la web (Ajustes →
    Seguridad, con código 2FA) y el MCP local de Claude Desktop (``exportar_todos_mis_datos``)."""
    import io
    import json
    import zipfile
    from datetime import datetime as _dt

    from .documents.storage import document_path
    from .fiscal.libros import build_workbook
    from .models import Document, Invoice
    from .settings.routes import logo_file

    from .tenancy import entities_of, holder_name

    def add_holder(z, holder, prefix: str) -> None:
        """Documentos, logotipo y libros registro de un titular."""
        for doc in Document.query.filter_by(user_id=holder.id).all():
            path = document_path(doc)
            if path.exists():
                z.write(path, f"{prefix}documentos/{doc.id}_{doc.original_name}")
        logo = logo_file(holder.id)
        if logo:
            z.write(logo, f"{prefix}logotipo/{logo.name}")
        for y in sorted({inv.year for inv in Invoice.query.filter_by(user_id=holder.id) if inv.year}):
            libros = build_workbook(holder.id, y)
            z.writestr(f"{prefix}libros_registro/{libros.filename}", libros.content)

    entities = entities_of(user.id, include_archived=True)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        data = {
            "exportado": _dt.now().isoformat(timespec="seconds"),
            "usuario": {"email": user.email, "nombre": user.name, "rol": user.role,
                        "alta": user.created_at.isoformat(),
                        "ultimo_acceso": user.last_login_at.isoformat() if user.last_login_at else None,
                        "condiciones_aceptadas": {
                            "version": user.terms_version,
                            "fecha": user.terms_accepted_at.isoformat() if user.terms_accepted_at else None}},
            "tablas": export_rows(user.id),
        }
        if entities:
            data["entidades"] = [{"id": e.id, "nombre": holder_name(e), "alta": e.created_at.isoformat(),
                                  "archivada": not e.is_active, "tablas": export_rows(e.id)} for e in entities]
        z.writestr("datos.json", json.dumps(data, ensure_ascii=False, indent=1, default=str))
        add_holder(z, user, "")
        for e in entities:
            add_holder(z, e, f"sociedades/{e.id}/")
        z.writestr("LEEME.txt", "Exportación de tus datos (art. 20 RGPD).\n"
                   "datos.json: todos tus registros en JSON, tabla a tabla (facturas, gastos, contabilidad, "
                   "inmuebles, Seguridad Social, trabajadores, nóminas, jornada, TicketBAI, Verifactu…).\n"
                   "También incluye los datos de tu cuenta, la fecha en que aceptaste las condiciones, tus tokens "
                   "de acceso (sin el secreto) y el registro de actividad de tu cuenta.\n"
                   "documentos/: facturas y justificantes originales.\n"
                   "logotipo/: el logotipo que subiste para tus facturas, si lo hay.\n"
                   "libros_registro/: libros de facturas expedidas y recibidas por ejercicio (formato AEAT).\n"
                   "sociedades/: lo mismo para cada sociedad o comunidad de bienes que llevas (el número de la carpeta "
                   "es su «id» en datos.json, apartado «entidades»).\n")
    return buf.getvalue()
