#eec5bcf0dc8a_fix_unique_seq.py
"""fix unique seq

Revision ID: eec5bcf0dc8a
Revises: b7ddb23af25d
Create Date: 2026-03-20 17:24:39.710526

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'eec5bcf0dc8a'
down_revision: Union[str, Sequence[str], None] = 'b7ddb23af25d'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade():
    pass


def downgrade():
    pass