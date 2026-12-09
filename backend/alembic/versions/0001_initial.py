"""Initial gift planning schema."""
from alembic import op
import sqlalchemy as sa

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("people",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("preferences", sa.JSON(), nullable=False),
        sa.Column("brands", sa.JSON(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=False))
    op.create_table("occasions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("person_id", sa.Integer(), sa.ForeignKey("people.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("title", sa.String(120), nullable=False),
        sa.Column("date", sa.String(10)),
        sa.Column("budget_cents", sa.Integer()),
        sa.Column("completed", sa.Boolean(), nullable=False))
    op.create_table("candidates",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("occasion_id", sa.Integer(), sa.ForeignKey("occasions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("url", sa.String(2048), nullable=False),
        sa.UniqueConstraint("occasion_id", "url"))
    op.create_table("gifts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("occasion_id", sa.Integer(), sa.ForeignKey("occasions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("candidate_id", sa.Integer(), sa.ForeignKey("candidates.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("purchased", sa.Boolean(), nullable=False),
        sa.UniqueConstraint("occasion_id", "candidate_id"))


def downgrade():
    op.drop_table("gifts")
    op.drop_table("candidates")
    op.drop_table("occasions")
    op.drop_table("people")
