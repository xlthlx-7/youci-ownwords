"""Derive durable counts and levels from saved, validated recording attempts.
Old stage 2/3 attempts remain intact but do not contribute to the new two-mode view.
"""
from collections import defaultdict
from datetime import timezone
from itertools import batched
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
    if db is None:return {'level':1,'chinese_count':0,'english_count':0}
    records=select(PracticeRecord,TrainingUnit).join(TrainingUnit,TrainingUnit.id==PracticeRecord.unit_id).where(PracticeRecord.expression_id==expression.id)
    units=select(TrainingUnit).where(TrainingUnit.expression_id==expression.id,TrainingUnit.active.is_(True))
    if unit_id is not None:
        records=records.where(TrainingUnit.id==unit_id,TrainingUnit.kind=='sentence')
        units=units.where(TrainingUnit.id==unit_id,TrainingUnit.kind=='sentence')
    return summarize_records(db.execute(records).all(),db.scalars(units).all())


def completed_sentence_units(db, units):
    """Apply the same level rule to multiple active sentences without per-sentence queries."""
    active = {unit.id: unit for unit in units if unit.active and unit.kind == 'sentence'}
    if not active:
        return set()
    grouped = defaultdict(list)
    for ids in batched(active,500):
        for record in db.scalars(select(PracticeRecord).where(PracticeRecord.unit_id.in_(ids), PracticeRecord.eligible.is_(True))):
            grouped[record.unit_id].append((record, active[record.unit_id]))
    return {unit_id for unit_id, records in grouped.items() if summarize_records(records, [active[unit_id]])['level'] == 3}


def summarize_records(rows, active_units):
    counts={1:0,4:0};stable=[];free=[]
    required_sentences={sid for unit in active_units for sid in unit.sentence_ids}
    required_paragraphs={u.id for u in active_units if u.kind=='paragraph'}
    for record,unit in rows:
        if record.counts_toward_practice:
            counts[record.stage]+=1
        if unit.active and record.eligible:
            stable.append((record,unit))
            if record.stage==4:free.append((record,unit))
    covered={sid for _,u in stable for sid in u.sentence_ids}
    level=2 if len(stable)>=2 and required_sentences and required_sentences.issubset(covered) else 1
    days={a.completed_at.replace(tzinfo=timezone.utc).astimezone(ZoneInfo('Asia/Shanghai')).date() for a,_ in free}
    if level==2 and len(stable)>=3 and len(free)>=2 and len(days)>=2 and required_paragraphs.issubset({u.id for _,u in free}):level=3
    return {'level':level,'chinese_count':counts[1],'english_count':counts[4]}
