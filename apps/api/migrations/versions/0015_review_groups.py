"""Persist review group snapshots and a single successor per group."""

from alembic import op
import sqlalchemy as sa

revision = '0015_review_groups'
down_revision = '0014_review_preferences'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'review_groups',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('owner_id', sa.String(length=36), nullable=False),
        sa.Column('client_request_id', sa.String(length=80), nullable=False),
        sa.Column('scene_id', sa.String(length=36), nullable=True),
        sa.Column('previous_group_id', sa.String(length=36), nullable=True),
        sa.Column('study_day', sa.Date(), nullable=False),
        sa.Column('group_size', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(length=12), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('ended_at', sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("status IN ('active','completed','ended','expired')"),
        sa.CheckConstraint("typeof(group_size)='integer' AND group_size BETWEEN 3 AND 10"),
        sa.CheckConstraint('previous_group_id IS NULL OR previous_group_id<>id'),
        sa.ForeignKeyConstraint(
            ['owner_id', 'previous_group_id'],
            ['review_groups.owner_id', 'review_groups.id'],
        ),
        sa.ForeignKeyConstraint(
            ['owner_id', 'scene_id'],
            ['scenes.owner_id', 'scenes.id'],
        ),
        sa.ForeignKeyConstraint(
            ['owner_id'],
            ['owners.id'],
        ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('owner_id', 'client_request_id'),
        sa.UniqueConstraint('owner_id', 'id'),
    )
    op.create_index('ix_review_day', 'review_groups', ['owner_id', 'study_day'], unique=False)
    op.create_index(
        'ux_review_active',
        'review_groups',
        ['owner_id'],
        unique=True,
        sqlite_where=sa.text("status='active'"),
    )
    op.create_index(
        'ux_review_successor',
        'review_groups',
        ['previous_group_id'],
        unique=True,
        sqlite_where=sa.text('previous_group_id IS NOT NULL'),
    )
    op.create_table(
        'review_group_items',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('owner_id', sa.String(length=36), nullable=False),
        sa.Column('group_id', sa.String(length=36), nullable=False),
        sa.Column('link_id', sa.String(length=36), nullable=False),
        sa.Column('example_id', sa.String(length=36), nullable=False),
        sa.Column('unit_id', sa.String(length=36), nullable=False),
        sa.Column('practice_id', sa.String(length=36), nullable=True),
        sa.Column('position', sa.Integer(), nullable=False),
        sa.Column('reason', sa.String(length=12), nullable=False),
        sa.Column('state', sa.String(length=12), nullable=False),
        sa.Column('skips', sa.Integer(), nullable=False),
        sa.CheckConstraint("reason IN ('due','first','early')"),
        sa.CheckConstraint("state IN ('pending','spoken','forgot','invalid')"),
        sa.CheckConstraint('position BETWEEN 1 AND 10 AND skips>=0'),
        sa.ForeignKeyConstraint(
            ['owner_id', 'group_id'],
            ['review_groups.owner_id', 'review_groups.id'],
        ),
        sa.ForeignKeyConstraint(
            ['owner_id', 'link_id', 'example_id', 'unit_id'],
            ['link_examples.owner_id', 'link_examples.link_id', 'link_examples.id', 'link_examples.unit_id'],
        ),
        sa.ForeignKeyConstraint(
            ['owner_id', 'link_id', 'practice_id'],
            ['link_practices.owner_id', 'link_practices.link_id', 'link_practices.id'],
        ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('group_id', 'link_id'),
        sa.UniqueConstraint('group_id', 'position'),
        sa.UniqueConstraint('group_id', 'unit_id'),
        sa.UniqueConstraint('practice_id'),
    )
    op.create_index(
        'ix_review_item_link', 'review_group_items', ['owner_id', 'link_id', 'state'], unique=False
    )
    op.add_column(
        'review_preferences',
        sa.Column(
            'group_size',
            sa.Integer(),
            sa.CheckConstraint("typeof(group_size)='integer' AND group_size BETWEEN 3 AND 10"),
            server_default='5',
            nullable=False,
        ),
    )


def downgrade():
    op.drop_column('review_preferences', 'group_size')
    op.drop_index('ix_review_item_link', table_name='review_group_items')
    op.drop_table('review_group_items')
    op.drop_index(
        'ux_review_successor',
        table_name='review_groups',
        sqlite_where=sa.text('previous_group_id IS NOT NULL'),
    )
    op.drop_index('ux_review_active', table_name='review_groups', sqlite_where=sa.text("status='active'"))
    op.drop_index('ix_review_day', table_name='review_groups')
    op.drop_table('review_groups')
