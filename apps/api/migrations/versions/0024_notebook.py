"""Independent notebook citations and a one-time, site-scoped historical queue."""

import json

import sqlalchemy as sa
from alembic import op

revision = "0024_notebook"
down_revision = "0023_short_stories"
branch_labels = depends_on = None


def seed(connection, settings):
    # Consent applies only to the original admin on the requested deployment.
    # No model calls in DDL, no replay on restart or when a new account signs up.
    if not settings.auth_enabled:
        return
    try:
        site = json.loads((settings.storage_root / "server-access/access.json").read_text())
    except (OSError, ValueError):
        return
    if "https://121.43.242.50" not in site.get("origins", []):
        return
    connection.execute(
        sa.text("""
        INSERT INTO notebook_jobs(owner_id,expression_id,scene_id,revision,history,state,updated_at)
        SELECT e.owner_id,e.id,s.id,e.revision,1,'queued',CURRENT_TIMESTAMP
        FROM expressions e
        JOIN accounts a ON a.owner_id=e.owner_id AND a.is_admin=1 AND a.active=1
        JOIN expression_scenes es ON es.expression_id=e.id
        JOIN scenes s ON s.id=es.scene_id AND s.owner_id=e.owner_id
        WHERE e.owner_id='local-owner' AND e.deleted_at IS NULL AND s.deleted_at IS NULL
        AND NOT EXISTS (
            SELECT 1 FROM training_units u JOIN link_examples x ON x.unit_id=u.id AND x.active=1
            JOIN scene_chunk_links l ON l.id=x.link_id AND l.scene_id=s.id
            JOIN chunk_senses c ON c.id=l.sense_id
            JOIN expression_words w ON w.expression_id=e.id AND w.word_id=c.word_id
            WHERE u.expression_id=e.id AND u.active=1 AND u.kind='sentence' AND l.owner_id=e.owner_id)
        ORDER BY e.created_at
    """)
    )


def upgrade():
    op.create_table(
        "notebook_phrases",
        sa.Column("id", sa.String(36), primary_key=True),
        *(
            sa.Column(k, sa.String(36), nullable=False)
            for k in ("owner_id", "scene_id", "intent_id", "unit_id", "sense_id")
        ),
        sa.Column("quote", sa.Text(), nullable=False),
        sa.Column("start_char", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["owner_id", "scene_id", "intent_id"],
            ["scene_intents.owner_id", "scene_intents.scene_id", "scene_intents.id"],
        ),
        sa.ForeignKeyConstraint(["owner_id", "unit_id"], ["training_units.owner_id", "training_units.id"]),
        sa.ForeignKeyConstraint(["owner_id", "sense_id"], ["chunk_senses.owner_id", "chunk_senses.id"]),
        sa.UniqueConstraint("owner_id", "intent_id", "unit_id", "sense_id"),
    )
    op.create_index("ix_notebook_scene", "notebook_phrases", ["owner_id", "scene_id", "intent_id"])
    op.create_table(
        "notebook_jobs",
        sa.Column("owner_id", sa.String(36), sa.ForeignKey("owners.id"), primary_key=True),
        sa.Column("expression_id", sa.String(36), primary_key=True),
        sa.Column("scene_id", sa.String(36), primary_key=True),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("preset", sa.String(36)),
        sa.Column("history", sa.Boolean(), nullable=False),
        sa.Column("state", sa.String(12), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["expression_id", "scene_id"],
            ["expression_scenes.expression_id", "expression_scenes.scene_id"],
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("state in ('queued','running','failed','done','skipped')"),
    )
    op.create_index("ix_notebook_queue", "notebook_jobs", ["state", "updated_at"])
    from ownwords.config import get_settings

    seed(op.get_bind(), op.get_context().config.attributes.get("settings") or get_settings())


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT 1 FROM notebook_phrases LIMIT 1")):
        raise RuntimeError("请先备份并导出情景笔记")
    op.drop_table("notebook_jobs")
    op.drop_table("notebook_phrases")
