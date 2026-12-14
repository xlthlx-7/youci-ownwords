"""Persist the unseen vocabulary queue, separate from due review groups."""

from alembic import op
import sqlalchemy as sa

revision = "0018_learning_groups"
down_revision = "0017_book_targets"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "learning_groups",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("owner_id", sa.String(length=36), nullable=False),
        sa.Column("bank_id", sa.String(length=36), nullable=False),
        sa.Column("bank_version", sa.String(length=64), nullable=False),
        sa.Column("scene", sa.String(length=40), nullable=False),
        sa.Column("ordering", sa.String(length=8), nullable=False),
        sa.Column("group_size", sa.Integer(), nullable=False),
        sa.Column("previous_group_id", sa.String(length=36), nullable=True),
        sa.Column("client_request_id", sa.String(length=80), nullable=False),
        sa.Column("status", sa.String(length=12), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("ordering IN ('ordered','random')"),
        sa.CheckConstraint("status IN ('active','completed','ended')"),
        sa.CheckConstraint("typeof(group_size)='integer' AND group_size BETWEEN 3 AND 10"),
        sa.CheckConstraint("previous_group_id IS NULL OR previous_group_id<>id"),
        sa.ForeignKeyConstraint(
            ["owner_id", "previous_group_id"],
            ["learning_groups.owner_id", "learning_groups.id"],
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["owners.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("owner_id", "client_request_id"),
        sa.UniqueConstraint("owner_id", "id"),
        sa.UniqueConstraint("previous_group_id"),
    )
    op.create_index(
        "ux_learning_active",
        "learning_groups",
        ["owner_id"],
        unique=True,
        sqlite_where=sa.text("status='active'"),
    )
    op.create_table(
        "learning_group_items",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("owner_id", sa.String(length=36), nullable=False),
        sa.Column("group_id", sa.String(length=36), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("term_key", sa.Text(), nullable=False),
        sa.Column("gloss_key", sa.Text(), nullable=False),
        sa.Column("skips", sa.Integer(), nullable=False),
        sa.Column("state", sa.String(length=12), nullable=False),
        sa.Column("link_id", sa.String(length=36), nullable=True),
        sa.Column("example_id", sa.String(length=36), nullable=True),
        sa.Column("unit_id", sa.String(length=36), nullable=True),
        sa.CheckConstraint(
            "(state IN ('practice','done') AND link_id IS NOT NULL AND example_id IS NOT NULL AND unit_id IS NOT NULL) OR (state IN ('pending','invalid') AND link_id IS NULL AND example_id IS NULL AND unit_id IS NULL)"
        ),
        sa.CheckConstraint("state IN ('pending','practice','done','invalid')"),
        sa.CheckConstraint("position BETWEEN 1 AND 10 AND skips>=0"),
        sa.ForeignKeyConstraint(
            ["owner_id", "group_id"],
            ["learning_groups.owner_id", "learning_groups.id"],
        ),
        sa.ForeignKeyConstraint(
            ["owner_id", "link_id", "example_id", "unit_id"],
            ["link_examples.owner_id", "link_examples.link_id", "link_examples.id", "link_examples.unit_id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("group_id", "position"),
        sa.UniqueConstraint("group_id", "term_key", "gloss_key"),
    )


def downgrade():
    op.drop_table("learning_group_items")
    op.drop_index("ux_learning_active", table_name="learning_groups", sqlite_where=sa.text("status='active'"))
    op.drop_table("learning_groups")
