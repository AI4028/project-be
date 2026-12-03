"""Update the pilot cafe listing on existing installations."""
from alembic import op
import sqlalchemy as sa

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None

photo = "/media/stores/gist-cafe-eden.png"
stores = sa.table("stores", sa.column("id"), sa.column("name"), sa.column("name_en"), sa.column("image_url"))


def replace(column, previous, updated):
    op.execute(stores.update().where(stores.c.id == "gist-cafe", column == previous).values({column: updated}))


def upgrade():
    replace(stores.c.name, "GIST 카페 (데모)", "GIST 카페 이든")
    replace(stores.c.name_en, "GIST Cafe (demo)", "GIST Cafe E:DUEN")
    replace(stores.c.image_url, None, photo)


def downgrade():
    replace(stores.c.name, "GIST 카페 이든", "GIST 카페 (데모)")
    replace(stores.c.name_en, "GIST Cafe E:DUEN", "GIST Cafe (demo)")
    replace(stores.c.image_url, photo, None)
