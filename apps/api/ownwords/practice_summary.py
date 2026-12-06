"""Derive durable counts and levels from saved, validated recording attempts.
Old stage 2/3 attempts remain intact but do not contribute to the new two-mode view.
"""
from datetime import timezone
from zoneinfo import ZoneInfo
from sqlalchemy import select
from sqlalchemy.orm import object_session
from ownwords.models import TrainingUnit,PracticeRecord


def explicit_hints(events):
    return sum(e.get('kind')!='live_caption' for e in (events or []))


def record_is_eligible(attempt, feedback):
    return (feedback.get('content')=='complete' and (attempt.focus!='word' or feedback.get('target',{}).get('status')=='used')
        and not explicit_hints(attempt.hint_events) and bool(attempt.raw_transcript.strip()) and attempt.answer_text.strip()==attempt.raw_transcript.strip())


def practice_summary(expression,unit_id=None):
    db=object_session(expression)
    empty={'level':1,'chinese_count':0,'english_count':0}
    if db is None:return empty
    rows=db.execute(select(PracticeRecord,TrainingUnit).join(TrainingUnit,TrainingUnit.id==PracticeRecord.unit_id)
        .where(PracticeRecord.expression_id==expression.id)).all()
    if unit_id is not None:rows=[(r,u) for r,u in rows if u.id==unit_id and u.kind=='sentence']
    counts={1:0,4:0};stable=[];free=[]
    active_units=db.scalars(select(TrainingUnit).where(TrainingUnit.expression_id==expression.id,TrainingUnit.active.is_(True))).all()
    if unit_id is not None:active_units=[u for u in active_units if u.id==unit_id and u.kind=='sentence']
    required_sentences={sid for unit in active_units for sid in unit.sentence_ids}
    required_paragraphs={u.id for u in active_units if u.kind=='paragraph'}
    for record,unit in rows:
        counts[record.stage]+=1
        if unit.active and record.eligible:
            stable.append((record,unit))
            if record.stage==4:free.append((record,unit))
    covered={sid for _,u in stable for sid in u.sentence_ids}
    level=2 if len(stable)>=2 and required_sentences and required_sentences.issubset(covered) else 1
    days={a.completed_at.replace(tzinfo=timezone.utc).astimezone(ZoneInfo('Asia/Shanghai')).date() for a,_ in free}
    if level==2 and len(stable)>=3 and len(free)>=2 and len(days)>=2 and required_paragraphs.issubset({u.id for _,u in free}):level=3
    return {'level':level,'chinese_count':counts[1],'english_count':counts[4]}
