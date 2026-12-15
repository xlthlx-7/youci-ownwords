"""Keep a scene's identity for past attempts after its path has been removed."""

import sqlalchemy as sa
from alembic import op

revision = "0021_scene_removal"
down_revision = "0020_intent_scope"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("scenes", sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True))


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT 1 FROM scenes WHERE deleted_at IS NOT NULL LIMIT 1")):
        raise RuntimeError("存在已删除场景的历史记录，不能直接降级")
    op.drop_column("scenes", "deleted_at")
