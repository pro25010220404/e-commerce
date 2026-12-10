"""review_dedupe_key

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-09 20:10:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = '0002'
down_revision: Union[str, Sequence[str], None] = '0001'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('reviews') as batch_op:
        batch_op.add_column(sa.Column('dedupe_key', sa.String(length=64), nullable=True))
        batch_op.create_index(
            'idx_review_merchant_dedupe',
            ['merchant_id', 'dedupe_key'],
            unique=True,
        )


def downgrade() -> None:
    with op.batch_alter_table('reviews') as batch_op:
        batch_op.drop_index('idx_review_merchant_dedupe')
        batch_op.drop_column('dedupe_key')
