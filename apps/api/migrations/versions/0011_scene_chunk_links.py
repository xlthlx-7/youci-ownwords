"""Add owner-scoped scene usages, evidence references and release markers."""

from alembic import op
import sqlalchemy as sa

revision = "0011_scene_chunk_links"
down_revision = "0010_keyword_practice_counts"
branch_labels = None
depends_on = None


def upgrade():
    op.create_index("ux_scenes_owner_ref", "scenes", ["owner_id", "id"], unique=True)
    op.create_index("ux_units_owner_ref", "training_units", ["owner_id", "id"], unique=True)
    op.create_index("ux_words_owner_ref", "words", ["owner_id", "id"], unique=True)
    op.create_table(
        "operation_receipts",
        sa.Column("owner_id", sa.String(length=36), nullable=False),
        sa.Column("operation", sa.String(length=32), nullable=False),
        sa.Column("client_request_id", sa.String(length=80), nullable=False),
        sa.Column("request_hash", sa.String(length=64), nullable=False),
        sa.Column("result", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["owners.id"],
        ),
        sa.PrimaryKeyConstraint("owner_id", "operation", "client_request_id"),
    )
    op.create_table(
        "progress_initializations",
        sa.Column("owner_id", sa.String(length=36), nullable=False),
        sa.Column("release", sa.String(length=20), nullable=False),
        sa.Column("initialized_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["owners.id"],
        ),
        sa.PrimaryKeyConstraint("owner_id", "release"),
    )
    op.create_table(
        "chunk_senses",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("owner_id", sa.String(length=36), nullable=False),
        sa.Column("word_id", sa.String(length=36), nullable=False),
        sa.Column("gloss_zh", sa.Text(), nullable=False),
        sa.Column("normalized_gloss", sa.Text(), nullable=False),
        sa.Column("accepted_forms", sa.JSON(), server_default="[]", nullable=False),
        sa.CheckConstraint("length(trim(gloss_zh)) > 0 AND length(trim(normalized_gloss)) > 0"),
        sa.ForeignKeyConstraint(
            ["owner_id", "word_id"],
            ["words.owner_id", "words.id"],
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["owners.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("owner_id", "id"),
        sa.UniqueConstraint("owner_id", "word_id", "normalized_gloss"),
    )
    op.create_table(
        "scene_intents",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("owner_id", sa.String(length=36), nullable=False),
        sa.Column("scene_id", sa.String(length=36), nullable=False),
        sa.Column("label_zh", sa.Text(), nullable=False),
        sa.Column("normalized_label", sa.Text(), nullable=False),
        sa.CheckConstraint("length(trim(label_zh)) > 0 AND length(trim(normalized_label)) > 0"),
        sa.ForeignKeyConstraint(
            ["owner_id", "scene_id"],
            ["scenes.owner_id", "scenes.id"],
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["owners.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("owner_id", "scene_id", "id"),
        sa.UniqueConstraint("owner_id", "scene_id", "normalized_label"),
    )
    op.create_table(
        "scene_chunk_links",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("owner_id", sa.String(length=36), nullable=False),
        sa.Column("scene_id", sa.String(length=36), nullable=False),
        sa.Column("intent_id", sa.String(length=36), nullable=False),
        sa.Column("sense_id", sa.String(length=36), nullable=False),
        sa.Column("status", sa.String(length=12), server_default="pending", nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_settled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_outcome", sa.Text(), nullable=True),
        sa.Column("independent_streak", sa.Integer(), server_default="0", nullable=False),
        sa.Column("due_on", sa.Date(), nullable=True),
        sa.Column("interval_days", sa.Integer(), nullable=True),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("policy_version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("revision", sa.Integer(), server_default="1", nullable=False),
        sa.CheckConstraint(
            "(status = 'archived' AND due_on IS NULL AND archived_at IS NOT NULL) OR (status <> 'archived' AND archived_at IS NULL)"
        ),
        sa.CheckConstraint("status <> 'active' OR due_on IS NOT NULL"),
        sa.CheckConstraint("status <> 'pending' OR due_on IS NULL"),
        sa.CheckConstraint("status IN ('pending','active','paused','archived')"),
        sa.CheckConstraint("independent_streak >= 0 AND (interval_days IS NULL OR interval_days > 0)"),
        sa.ForeignKeyConstraint(
            ["owner_id", "scene_id", "intent_id"],
            ["scene_intents.owner_id", "scene_intents.scene_id", "scene_intents.id"],
        ),
        sa.ForeignKeyConstraint(
            ["owner_id", "sense_id"],
            ["chunk_senses.owner_id", "chunk_senses.id"],
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["owners.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("owner_id", "id"),
        sa.UniqueConstraint("owner_id", "scene_id", "intent_id", "sense_id"),
    )
    op.create_index("ix_links_due", "scene_chunk_links", ["owner_id", "status", "due_on"], unique=False)
    op.create_index("ix_links_sense", "scene_chunk_links", ["owner_id", "sense_id", "scene_id"], unique=False)
    op.create_table(
        "link_examples",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("owner_id", sa.String(length=36), nullable=False),
        sa.Column("link_id", sa.String(length=36), nullable=False),
        sa.Column("unit_id", sa.String(length=36), nullable=False),
        sa.Column("verified_revision", sa.Integer(), nullable=False),
        sa.Column("quote", sa.Text(), nullable=False),
        sa.Column("start_char", sa.Integer(), nullable=False),
        sa.Column("end_char", sa.Integer(), nullable=False),
        sa.Column("active", sa.Boolean(), server_default=sa.text("1"), nullable=False),
        sa.CheckConstraint("start_char >= 0 AND end_char > start_char AND active IN (0,1)"),
        sa.CheckConstraint("verified_revision > 0 AND length(trim(quote)) > 0"),
        sa.ForeignKeyConstraint(
            ["owner_id", "link_id"],
            ["scene_chunk_links.owner_id", "scene_chunk_links.id"],
        ),
        sa.ForeignKeyConstraint(
            ["owner_id", "unit_id"],
            ["training_units.owner_id", "training_units.id"],
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["owners.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("owner_id", "link_id", "unit_id", "start_char", "end_char"),
    )
    op.create_index("ix_examples_unit", "link_examples", ["owner_id", "unit_id", "active"], unique=False)


def downgrade():
    op.drop_index("ix_examples_unit", table_name="link_examples")
    op.drop_table("link_examples")
    op.drop_index("ix_links_sense", table_name="scene_chunk_links")
    op.drop_index("ix_links_due", table_name="scene_chunk_links")
    op.drop_table("scene_chunk_links")
    op.drop_table("scene_intents")
    op.drop_table("chunk_senses")
    op.drop_table("progress_initializations")
    op.drop_table("operation_receipts")
    op.drop_index("ux_words_owner_ref", table_name="words")
    op.drop_index("ux_units_owner_ref", table_name="training_units")
    op.drop_index("ux_scenes_owner_ref", table_name="scenes")
