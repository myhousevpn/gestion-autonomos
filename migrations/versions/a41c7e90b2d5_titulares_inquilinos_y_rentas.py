"""titulares (sociedades y comunidades de bienes), inquilinos e histórico de rentas

Revision ID: a41c7e90b2d5
Revises: 4c3db5bdaad9
Create Date: 2026-12-21 10:00:00.000000

"""
from datetime import datetime, timezone

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'a41c7e90b2d5'
down_revision = '4c3db5bdaad9'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'entity_members',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=200), nullable=False),
        sa.Column('nif', sa.String(length=20), nullable=True),
        sa.Column('pct', sa.Numeric(precision=7, scale=4), nullable=False),
        sa.Column('is_manager', sa.Boolean(), nullable=False),
        sa.Column('start_date', sa.Date(), nullable=True),
        sa.Column('end_date', sa.Date(), nullable=True),
        sa.Column('province', sa.String(length=120), nullable=True),
        sa.Column('email', sa.String(length=255), nullable=True),
        sa.Column('phone', sa.String(length=30), nullable=True),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    with op.batch_alter_table('entity_members', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_entity_members_user_id'), ['user_id'], unique=False)

    op.create_table(
        'tenants',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=200), nullable=False),
        sa.Column('nif', sa.String(length=30), nullable=True),
        sa.Column('email', sa.String(length=255), nullable=True),
        sa.Column('phone', sa.String(length=30), nullable=True),
        sa.Column('birth_date', sa.Date(), nullable=True),
        sa.Column('address', sa.String(length=255), nullable=True),
        sa.Column('iban', sa.String(length=40), nullable=True),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    with op.batch_alter_table('tenants', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_tenants_user_id'), ['user_id'], unique=False)

    op.create_table(
        'lease_rents',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('lease_id', sa.Integer(), nullable=False),
        sa.Column('effective_date', sa.Date(), nullable=False),
        sa.Column('monthly_rent', sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column('reason', sa.String(length=15), nullable=False),
        sa.Column('notes', sa.String(length=255), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['lease_id'], ['leases.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('lease_id', 'effective_date', name='uq_lease_rent_date'),
    )
    with op.batch_alter_table('lease_rents', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_lease_rents_lease_id'), ['lease_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_lease_rents_user_id'), ['user_id'], unique=False)

    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.add_column(sa.Column('owner_id', sa.Integer(), nullable=True))
        batch_op.create_index(batch_op.f('ix_users_owner_id'), ['owner_id'], unique=False)
        batch_op.create_foreign_key('fk_users_owner', 'users', ['owner_id'], ['id'], ondelete='CASCADE')

    with op.batch_alter_table('tax_profiles', schema=None) as batch_op:
        batch_op.alter_column('forma_juridica', existing_type=sa.String(length=20), type_=sa.String(length=25),
                              existing_nullable=True)

    with op.batch_alter_table('leases', schema=None) as batch_op:
        batch_op.add_column(sa.Column('tenant_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('deposit', sa.Numeric(precision=12, scale=2), nullable=True))
        batch_op.add_column(sa.Column('extra_guarantee', sa.Numeric(precision=12, scale=2), nullable=True))
        batch_op.add_column(sa.Column('deposit_returned_on', sa.Date(), nullable=True))
        batch_op.create_index(batch_op.f('ix_leases_tenant_id'), ['tenant_id'], unique=False)
        batch_op.create_foreign_key('fk_leases_tenant', 'tenants', ['tenant_id'], ['id'], ondelete='SET NULL')

    _backfill_tenants()


def _backfill_tenants():
    """Una ficha de inquilino por cada NIF (o por nombre, si no hay NIF) de los contratos que ya existían."""
    conn = op.get_bind()
    leases = sa.table('leases', sa.column('id', sa.Integer), sa.column('user_id', sa.Integer),
                      sa.column('tenant_name', sa.String), sa.column('tenant_nif', sa.String),
                      sa.column('tenant_id', sa.Integer))
    tenants = sa.table('tenants', sa.column('id', sa.Integer), sa.column('user_id', sa.Integer),
                       sa.column('name', sa.String), sa.column('nif', sa.String),
                       sa.column('created_at', sa.DateTime))
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    known = {}
    rows = conn.execute(sa.select(leases.c.id, leases.c.user_id, leases.c.tenant_name, leases.c.tenant_nif)
                        .order_by(leases.c.id)).all()
    for lid, uid, name, nif in rows:
        nif = (nif or '').strip().upper() or None
        name = (name or '').strip() or 'Inquilino'
        key = (uid, 'nif', nif) if nif else (uid, 'name', name.casefold())
        if key not in known:
            known[key] = len(known) + 1  # la tabla acaba de crearse: los identificadores se asignan aquí
            conn.execute(tenants.insert().values(id=known[key], user_id=uid, name=name, nif=nif, created_at=now))
        conn.execute(leases.update().where(leases.c.id == lid).values(tenant_id=known[key]))


def downgrade():
    # Las sociedades no caben en el esquema anterior (serían usuarios sueltos): si las hay, no se deshace nada
    n = op.get_bind().execute(sa.text('SELECT COUNT(*) FROM users WHERE owner_id IS NOT NULL')).scalar()
    if n:
        raise RuntimeError(f'Hay {n} sociedad(es) o comunidad(es) registradas: exporta y elimina esas entidades antes '
                           'de volver a la versión anterior.')
    with op.batch_alter_table('leases', schema=None) as batch_op:
        batch_op.drop_constraint('fk_leases_tenant', type_='foreignkey')
        batch_op.drop_index(batch_op.f('ix_leases_tenant_id'))
        batch_op.drop_column('deposit_returned_on')
        batch_op.drop_column('extra_guarantee')
        batch_op.drop_column('deposit')
        batch_op.drop_column('tenant_id')
    with op.batch_alter_table('tax_profiles', schema=None) as batch_op:
        batch_op.alter_column('forma_juridica', existing_type=sa.String(length=25), type_=sa.String(length=20),
                              existing_nullable=True)
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.drop_constraint('fk_users_owner', type_='foreignkey')
        batch_op.drop_index(batch_op.f('ix_users_owner_id'))
        batch_op.drop_column('owner_id')
    op.drop_table('lease_rents')
    op.drop_table('tenants')
    op.drop_table('entity_members')
