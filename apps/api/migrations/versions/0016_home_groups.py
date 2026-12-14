"""Keep the selected vocabulary bank and study mode across sessions."""

import sqlalchemy as sa
from alembic import op

revision = "0016_home_groups"
down_revision = "0015_review_groups"
branch_labels = None
depends_on = None


def upgrade():
    # Includes the virtual unassigned bank. Existing groups retain their mixed queue.
    op.add_column("review_groups", sa.Column("bank_id", sa.String(36), nullable=True))
    op.add_column(
        "review_groups",
        sa.Column(
            "mode",
            sa.String(8),
            nullable=False,
            server_default="mixed",
        ),
    )


def downgrade():
    op.drop_column("review_groups", "mode")
    op.drop_column("review_groups", "bank_id")
