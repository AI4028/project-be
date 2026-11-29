"""Store each kiosk's Bluetooth board layout for three-board kiosk finding."""

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("kiosks", sa.Column("board_layout", sa.JSON(), nullable=True))


def downgrade():
    op.drop_column("kiosks", "board_layout")
