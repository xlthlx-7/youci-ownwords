"""Optional presentation metadata. Existing scene and learning IDs stay intact."""

import sqlalchemy as sa
from alembic import op

revision = "0022_scene_notes"
down_revision = "0021_scene_removal"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("scenes", sa.Column("folder_color", sa.Integer(), nullable=True))
    op.add_column("scene_intents", sa.Column("pinned_at", sa.DateTime(timezone=True), nullable=True))


def downgrade():
    op.drop_column("scene_intents", "pinned_at")
    op.drop_column("scenes", "folder_color")
