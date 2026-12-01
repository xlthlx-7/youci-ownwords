"""One durable counted record per validated recording; retain all legacy attempts."""
import json
from alembic import op
import sqlalchemy as sa

revision='0007_practice_records'
down_revision='0006_preset_wordbanks'
branch_labels=None
depends_on=None


def upgrade():
    op.create_table('practice_records',
        sa.Column('attempt_id',sa.String(36),sa.ForeignKey('training_attempts.id'),primary_key=True),
        sa.Column('expression_id',sa.String(36),sa.ForeignKey('expressions.id'),nullable=False),
        sa.Column('unit_id',sa.String(36),sa.ForeignKey('training_units.id'),nullable=False),
        sa.Column('stage',sa.Integer(),nullable=False),sa.Column('eligible',sa.Boolean(),nullable=False),
        sa.Column('completed_at',sa.DateTime(timezone=True),nullable=False))
    op.create_index('ix_practice_records_expression_id','practice_records',['expression_id'])
    db=op.get_bind()
    rows=db.execute(sa.text("SELECT a.*,u.expression_id FROM training_attempts a JOIN training_units u ON a.unit_id=u.id JOIN jobs j ON j.id=a.evaluation_job_id WHERE a.stage IN (1,4) AND a.status='succeeded' AND a.completed_at IS NOT NULL AND j.status='succeeded'")).mappings()
    for a in rows:
        try:
            f=json.loads(a['feedback']) if isinstance(a['feedback'],str) else a['feedback']
            events=json.loads(a['hint_events']) if isinstance(a['hint_events'],str) else a['hint_events']
            if not f or f.get('content') not in ('complete','incomplete') or any(p.get('status')=='uncertain' for p in f.get('points',[])):continue
            if a['focus']=='word' and f.get('target',{}).get('status')=='uncertain':continue
            good=(f['content']=='complete' and (a['focus']!='word' or f.get('target',{}).get('status')=='used') and not any(e.get('kind')!='live_caption' for e in events or []) and bool(a['raw_transcript'].strip()) and a['raw_transcript'].strip()==a['answer_text'].strip())
            db.execute(sa.text('INSERT INTO practice_records (attempt_id,expression_id,unit_id,stage,eligible,completed_at) VALUES (:id,:expr,:unit,:stage,:eligible,:time)'),{'id':a['id'],'expr':a['expression_id'],'unit':a['unit_id'],'stage':a['stage'],'eligible':good,'time':a['completed_at']})
        except (ValueError,TypeError):continue


def downgrade():
    op.drop_index('ix_practice_records_expression_id',table_name='practice_records')
    op.drop_table('practice_records')
