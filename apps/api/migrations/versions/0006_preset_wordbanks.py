"""Add four independently curated 100-entry practice banks; preserve existing banks."""
import json
from pathlib import Path
from alembic import op
import sqlalchemy as sa

revision='0006_preset_wordbanks'
down_revision='0005_word_banks'
branch_labels=None
depends_on=None


def upgrade():
    catalog=json.loads((Path(__file__).resolve().parents[1]/'data/0006_wordbanks.json').read_text())
    db=op.get_bind()
    table=sa.table('word_banks',sa.column('id',sa.String),sa.column('owner_id',sa.String),sa.column('name',sa.String),
        sa.column('words',sa.JSON),sa.column('builtin',sa.Boolean),sa.column('client_request_id',sa.String))
    occupied=set(db.execute(sa.text("SELECT name FROM word_banks WHERE owner_id='local-owner'")).scalars())
    for bank in catalog:
        name=bank['name']
        if name in occupied:
            name=bank['name']+'（预设）'
            index=2
            while name in occupied:
                name=bank['name']+f'（预设{index}）';index+=1
        occupied.add(name)
        op.bulk_insert(table,[{'id':bank['id'],'owner_id':'local-owner','name':name,'words':bank['words'],
            'builtin':True,'client_request_id':bank['id']}])


def downgrade():
    # Keep any bank already used by saved memories; never detach material associations.
    db=op.get_bind()
    for key in ['cet4','cet6','ielts','business']:
        db.execute(sa.text('DELETE FROM word_banks WHERE id=:id AND NOT EXISTS (SELECT 1 FROM expressions WHERE word_bank_id=:id)'),{'id':'builtin-'+key})
