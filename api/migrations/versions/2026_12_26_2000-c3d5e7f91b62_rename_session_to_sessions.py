"""rename session to sessions

Revision ID: c3d5e7f91b62
Revises: b8e4d2f61a37
Create Date: 2026-12-26 20:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c3d5e7f91b62'
down_revision: Union[str, Sequence[str], None] = 'b8e4d2f61a37'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.alter_table('session', new_table_name='sessions')


def downgrade() -> None:
    """Downgrade schema."""
    op.alter_table('sessions', new_table_name='session')
