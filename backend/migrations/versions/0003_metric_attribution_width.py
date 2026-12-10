"""metric_attribution_width

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-10 10:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0003"
down_revision: Union[str, Sequence[str], None] = "0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """放宽归因字段，容纳 link_code / platform_video_id 等归因方式。"""
    with op.batch_alter_table("metric_snapshots") as batch_op:
        batch_op.alter_column(
            "attribution",
            existing_type=sa.String(length=10),
            type_=sa.String(length=30),
            existing_nullable=True,
        )


def downgrade() -> None:
    with op.batch_alter_table("metric_snapshots") as batch_op:
        batch_op.alter_column(
            "attribution",
            existing_type=sa.String(length=30),
            type_=sa.String(length=10),
            existing_nullable=True,
        )
