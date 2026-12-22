"""One repair pass for failed historical imports only. No AI calls during migration."""

import json

import sqlalchemy as sa
from alembic import op

revision = "0025_note_citations"
down_revision = "0024_notebook"
branch_labels = depends_on = None


def upgrade():
    from ownwords.config import get_settings

    settings = op.get_context().config.attributes.get("settings") or get_settings()
    if not settings.auth_enabled:
        return
    try:
        site = json.loads((settings.storage_root / "server-access/access.json").read_text())
    except (OSError, ValueError):
        return
    if "https://121.43.242.50" not in site.get("origins", []):
        return
    # The worker rechecks membership, consent, revision and valid coverage
    # immediately before requesting AI and again before writing the result.
    op.get_bind().execute(
        sa.text("""
        UPDATE notebook_jobs SET state='queued', updated_at=CURRENT_TIMESTAMP
        WHERE history=1 AND state='failed' AND owner_id='local-owner'
          AND EXISTS (SELECT 1 FROM accounts a WHERE a.owner_id=notebook_jobs.owner_id
                      AND a.active=1 AND a.is_admin=1)
          AND EXISTS (SELECT 1 FROM expressions e WHERE e.id=notebook_jobs.expression_id
                      AND e.owner_id=notebook_jobs.owner_id AND e.deleted_at IS NULL
                      AND e.revision=notebook_jobs.revision)
    """)
    )


def downgrade():
    # No schema changes. Completed citations remain usable by 0024.
    pass
