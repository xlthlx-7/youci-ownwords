"""Index word-bank membership by normalized form AND intended sense, without progress."""

import json

import sqlalchemy as sa
from alembic import op

revision = "0017_book_targets"
down_revision = "0016_home_groups"
branch_labels = None
depends_on = None


def upgrade():
    op.create_index("ux_bank_owner_id", "word_banks", ["owner_id", "id"], unique=True)
    targets = op.create_table(
        "book_targets",
        sa.Column("owner_id", sa.String(36), nullable=False),
        sa.Column("bank_id", sa.String(36), nullable=False),
        sa.Column("term_key", sa.Text(), nullable=False),
        sa.Column("gloss_key", sa.Text(), nullable=False),
        sa.Column("term", sa.String(80), nullable=False),
        sa.Column("meaning", sa.String(100), nullable=False),
        sa.Column("question", sa.String(300), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("bank_id", "term_key", "gloss_key"),
        sa.ForeignKeyConstraint(
            ["owner_id", "bank_id"], ["word_banks.owner_id", "word_banks.id"], ondelete="CASCADE"
        ),
        sa.UniqueConstraint("bank_id", "position"),
    )
    op.create_index("ix_targets_sense", "book_targets", ["owner_id", "term_key", "gloss_key"])
    db = op.get_bind()
    for owner, bank_id, words in db.execute(sa.text("SELECT owner_id, id, words FROM word_banks")):
        rows = {}
        for pos, item in enumerate(json.loads(words)):
            term, gloss = item["text"].strip(), item.get("meaning", "").strip()
            key = term.casefold(), " ".join(gloss.casefold().split())
            rows.setdefault(
                key,
                dict(
                    owner_id=owner,
                    bank_id=bank_id,
                    term_key=key[0],
                    gloss_key=key[1],
                    term=term,
                    meaning=gloss,
                    question=item.get("question", ""),
                    position=pos,
                ),
            )
        if rows:
            db.execute(targets.insert(), list(rows.values()))


def downgrade():
    op.drop_table("book_targets")
    op.drop_index("ux_bank_owner_id", table_name="word_banks")
