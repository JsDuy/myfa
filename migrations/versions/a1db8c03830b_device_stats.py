from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

# revision identifiers
revision: str = 'a1db8c03830b'
down_revision: Union[str, Sequence[str], None] = '62aae8a89bf6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'device_stats',
        sa.Column('device_id', sa.Integer(), primary_key=True),
        sa.Column('last_seq', sa.Integer(), server_default='0'),
        sa.Column('total_packets', sa.Integer(), server_default='0'),
        sa.Column('missing_packets', sa.Integer(), server_default='0'),
        sa.Column('duplicate_packets', sa.Integer(), server_default='0'),
        sa.Column(
            'updated_at',
            sa.DateTime(timezone=True),
            server_default=sa.func.now()
        ),
        sa.ForeignKeyConstraint(
            ['device_id'],
            ['devices.id'],
            ondelete='CASCADE'
        )
    )


def downgrade() -> None:
    op.drop_table('device_stats')