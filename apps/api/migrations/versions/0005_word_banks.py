"""Word banks, personal anchors and two-level scene compatibility."""
from alembic import op
import sqlalchemy as sa

revision='0005_word_banks'
down_revision='0004_tags'
branch_labels=None
depends_on=None


def upgrade():
    op.create_table('word_banks',sa.Column('id',sa.String(36),primary_key=True),
        sa.Column('owner_id',sa.String(36),sa.ForeignKey('owners.id'),nullable=False),
        sa.Column('name',sa.String(40),nullable=False),sa.Column('words',sa.JSON(),nullable=False),
        sa.Column('builtin',sa.Boolean(),nullable=False),sa.Column('client_request_id',sa.String(80),nullable=False),
        sa.UniqueConstraint('owner_id','name'),sa.UniqueConstraint('owner_id','client_request_id'))
    # SQLite batch recreation would fire CASCADE on material links and training units.
    # ADD COLUMN with an inline nullable FK preserves the existing table and all associations.
    op.add_column('expressions',sa.Column('memory_anchor',sa.Text(),nullable=False,server_default=''))
    op.add_column('expressions',sa.Column('bank_word',sa.String(80),nullable=False,server_default=''))
    op.execute('ALTER TABLE expressions ADD COLUMN word_bank_id VARCHAR(36) REFERENCES word_banks(id)')
    table=sa.table('word_banks',sa.column('id',sa.String),sa.column('owner_id',sa.String),sa.column('name',sa.String),
        sa.column('words',sa.JSON),sa.column('builtin',sa.Boolean),sa.column('client_request_id',sa.String))
    work=[('take ownership','主动承担责任','有没有一件事，原本没人负责，后来你主动接了下来？'),('follow up','跟进','你最近跟进过哪件事情？'),('work with','与……合作','你和谁一起做过什么事？'),('on track','按计划推进','哪件事正在按你的计划推进？'),('figure out','弄明白、找到办法','你最近弄明白了什么问题？'),('bring up','提出','你有没有在讨论中提出过一个问题或建议？'),('reach out','主动联系','你上次主动联系别人，是为了什么事？'),('make progress','取得进展','你最近在哪件事上有了进展？')]
    daily=[('make time for','腾出时间','你最近特意为哪件事腾出了时间？'),('catch up','聊聊近况、赶上进度','你最近和谁聊了近况，或补上了什么进度？'),('look forward to','期待','你最近期待的一件小事是什么？'),('get used to','习惯','你花了一段时间才习惯什么事？'),('give it a try','试一试','你最近尝试了什么新鲜事？'),('keep in touch','保持联系','你和谁一直保持联系？'),('take a break','休息一下','你通常在什么时候让自己休息一下？'),('work out','锻炼、解决','你有没有坚持锻炼，或解决一件麻烦事的经历？')]
    for key,name,items in [('work','职场常用词组',work),('daily','日常实用表达',daily)]:
        op.bulk_insert(table,[{'id':'builtin-'+key,'owner_id':'local-owner','name':name,'builtin':True,'client_request_id':'builtin-'+key,
            'words':[{'text':t,'meaning':m,'question':q} for t,m,q in items]}])
    db=op.get_bind()
    rows=db.execute(sa.text('SELECT id,name,normalized_name FROM scenes')).mappings().all()
    occupied={r['normalized_name'] for r in rows if len(r['name'].split(' / '))<=2}
    changes=[]
    for row in rows:
        parts=row['name'].split(' / ')
        if len(parts)<=2: continue
        target=parts[0]+' / '+' · '.join(parts[1:])
        if target.casefold() in occupied: target=target[:29]+' · '+row['id'][:8]
        occupied.add(target.casefold());changes.append((row['id'],target))
    for sid,name in changes:
        db.execute(sa.text('UPDATE scenes SET normalized_name=:temp WHERE id=:id'),{'temp':'migrating-'+sid,'id':sid})
    for sid,name in changes:
        db.execute(sa.text('UPDATE scenes SET name=:name,normalized_name=:norm WHERE id=:id'),{'name':name,'norm':name.casefold(),'id':sid})
    if changes:
        ids=[sid for sid,_ in changes]
        stmt=sa.text('UPDATE expressions SET revision=revision+1 WHERE id IN (SELECT expression_id FROM expression_scenes WHERE scene_id IN :ids)').bindparams(sa.bindparam('ids',expanding=True))
        db.execute(stmt,{'ids':ids})


def downgrade():
    for name in ['word_bank_id','bank_word','memory_anchor']:
        op.drop_column('expressions',name)
    op.drop_table('word_banks')
    # Scene path flattening intentionally remains: IDs and associations were preserved.
