"""une las dos ramas de migraciones: titulares e inquilinos, y cifrado de datos de trabajadores

Las dos parten de 4c3db5bdaad9 y tocan cosas distintas: da igual cuál de ellas tuviera ya aplicada la instalación.

Revision ID: e58b1f6c02a7
Revises: a41c7e90b2d5, dc39bc430d6e
Create Date: 2026-12-21 18:00:00.000000

"""

# revision identifiers, used by Alembic.
revision = 'e58b1f6c02a7'
down_revision = ('a41c7e90b2d5', 'dc39bc430d6e')
branch_labels = None
depends_on = None


def upgrade():
    pass


def downgrade():
    pass
