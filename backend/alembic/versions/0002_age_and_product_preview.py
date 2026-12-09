"""Add person age and product preview fields."""
from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("people", sa.Column("age", sa.Integer()))
    op.add_column("candidates", sa.Column("image_url", sa.String(2048)))
    op.add_column("candidates", sa.Column("price", sa.String(40)))


def downgrade():
    op.drop_column("candidates", "price")
    op.drop_column("candidates", "image_url")
    op.drop_column("people", "age")
