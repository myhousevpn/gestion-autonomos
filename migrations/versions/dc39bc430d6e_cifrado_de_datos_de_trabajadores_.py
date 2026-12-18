"""Cifrado de los datos sensibles de trabajadores, caducidad de tokens, autorización de certificado y baja

Revision ID: dc39bc430d6e
Revises: 4c3db5bdaad9
Create Date: 2026-12-18 19:28:50.636395

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql


# revision identifiers, used by Alembic.
revision = 'dc39bc430d6e'
down_revision = '4c3db5bdaad9'
branch_labels = None
depends_on = None

# Columnas de «employees» que pasan a guardarse cifradas (el texto cifrado es más largo: tipo TEXT)
ENCRYPTED = {"naf": 20, "iban": 40, "nif_conyuge": 20, "discapacidad": 6}
# Textos que pueden superar los 64 KB del TEXT de MySQL
LONG_TEXT = (("verifactu_records", "xml_payload", True), ("verifactu_records", "submission_response", True),
             ("tax_filings", "data_json", True), ("ticketbai_records", "xml", False),
             ("ticketbai_records", "submission_response", True), ("payslips", "result", False))


def _recode(transform) -> None:
    """Aplica ``transform`` (cifrar o descifrar) a los datos sensibles ya guardados, con la conexión de la migración."""
    from app.crypto_fields import ENCRYPTED_COLUMNS

    bind = op.get_bind()
    for table, cols in ENCRYPTED_COLUMNS.items():
        rows = bind.execute(sa.text(f"SELECT id, {', '.join(cols)} FROM {table}")).mappings().all()
        for row in rows:
            changes = {c: transform(row[c]) for c in cols if isinstance(row[c], str) and row[c]}
            changes = {c: v for c, v in changes.items() if v is not None and v != row[c]}
            if changes:
                sets = ", ".join(f"{c} = :{c}" for c in changes)
                bind.execute(sa.text(f"UPDATE {table} SET {sets} WHERE id = :id"), {**changes, "id": row["id"]})


def upgrade():
    from app.crypto_fields import PREFIX, encrypt

    with op.batch_alter_table('api_tokens', schema=None) as batch_op:
        batch_op.add_column(sa.Column('expires_at', sa.DateTime(), nullable=True))

    with op.batch_alter_table('employees', schema=None) as batch_op:
        for name, length in ENCRYPTED.items():
            batch_op.alter_column(name, existing_type=sa.VARCHAR(length=length), type_=sa.Text(),
                                  existing_nullable=True)

    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.add_column(sa.Column('can_use_certificate', sa.Boolean(), server_default=sa.false(), nullable=False))
        batch_op.add_column(sa.Column('deletion_requested_at', sa.DateTime(), nullable=True))

    if op.get_bind().dialect.name == "mysql":
        for table, column, nullable in LONG_TEXT:
            op.alter_column(table, column, existing_type=sa.Text(), type_=mysql.MEDIUMTEXT(),
                            existing_nullable=nullable)

    # Los datos que ya había se cifran ahora: desde esta versión no queda ninguno en claro.
    _recode(lambda v: v if v.startswith(PREFIX) else encrypt(v))


def downgrade():
    from app.crypto_fields import PREFIX, decrypt

    # Antes de volver a columnas cortas hay que descifrar: el texto cifrado no cabría.
    _recode(lambda v: decrypt(v) if v.startswith(PREFIX) else v)

    if op.get_bind().dialect.name == "mysql":
        for table, column, nullable in LONG_TEXT:
            op.alter_column(table, column, existing_type=mysql.MEDIUMTEXT(), type_=sa.Text(),
                            existing_nullable=nullable)

    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.drop_column('deletion_requested_at')
        batch_op.drop_column('can_use_certificate')

    with op.batch_alter_table('employees', schema=None) as batch_op:
        for name, length in ENCRYPTED.items():
            batch_op.alter_column(name, existing_type=sa.Text(), type_=sa.VARCHAR(length=length),
                                  existing_nullable=True)

    with op.batch_alter_table('api_tokens', schema=None) as batch_op:
        batch_op.drop_column('expires_at')
