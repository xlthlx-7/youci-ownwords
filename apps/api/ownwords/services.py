from ownwords.ownership import current_owner
from ownwords.db import uses_links
import hashlib
import json
from collections import defaultdict
from datetime import timezone
from itertools import batched
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, object_session, load_only

from ownwords.models import Expression, Sentence, Scene, Word, Tag, WordBank, TrainingUnit, TrainingProgress, PracticeRecord, now
from ownwords.practice_summary import summarize_records
from ownwords.schemas import ExpressionFields

def problem(status: int, code: str, message: str):
    raise HTTPException(status_code=status, detail={'code': code, 'message': message})

def payload_hash(payload: ExpressionFields) -> str:
    data = payload.model_dump(exclude={'client_request_id', 'expected_revision'})
    # Old single requests and batch items must retain their pre-V3 digest.
    if not data.get('confirmed_links'):
        data.pop('confirmed_links', None)
    return hashlib.sha256(json.dumps(data, ensure_ascii=False, sort_keys=True).encode()).hexdigest()

def find_expression(db: Session, expression_id: str) -> Expression:
    result = db.scalar(select(Expression).where(Expression.id == expression_id, Expression.owner_id == current_owner(), Expression.deleted_at.is_(None)))
    if not result:
        problem(404, 'NOT_FOUND', '找不到这份表达')
    return result

def attach_named(db: Session, names: list[str], kind):
    result = []
    attribute = 'normalized_name' if kind in (Scene, Tag) else 'normalized_text'
    for name in names:
        item = db.scalar(select(kind).where(kind.owner_id == current_owner(), getattr(kind, attribute) == name.casefold()))
        if item is None:
            item = kind(owner_id=current_owner(), **{attribute: name.casefold(), 'name' if kind in (Scene, Tag) else 'text': name})
            db.add(item)
            db.flush()
        result.append(item)
    return result

def apply_fields(db: Session, expression: Expression, payload: ExpressionFields):
    if payload.word_bank_id:
        bank=db.scalar(select(WordBank).where(WordBank.owner_id==current_owner(),WordBank.id==payload.word_bank_id))
        if not bank or payload.bank_word not in [w['text'] for w in bank.words]:
            problem(422,'INVALID_BANK_WORD','词库或所选词汇不存在，请重新选择')
        if payload.source!='word' or payload.bank_word.casefold() not in [w.casefold() for w in payload.words]:
            problem(422,'INVALID_BANK_WORD','材料必须保留当前词库中的目标词')
    elif payload.bank_word:
        problem(422,'INVALID_BANK_WORD','请同时选择词库')
    expression.memory_anchor=payload.memory_anchor
    expression.word_bank_id=payload.word_bank_id or None
    expression.bank_word=payload.bank_word
    expression.title = payload.title
    expression.source = payload.source
    expression.task = payload.task
    expression.original_text = payload.original_text
    expression.learning_support = payload.learning_support.model_dump() if payload.learning_support else None
    expression.tags = attach_named(db, payload.tags, Tag)
    if getattr(payload, 'classification', None):
        parents = {name.split(' / ')[0] for name in payload.scenes if ' / ' in name}
        attach_named(db, sorted(parents), Scene)
    expression.scenes = attach_named(db, payload.scenes, Scene)
    expression.words = attach_named(db, payload.words, Word)
    for word in expression.words:
        if not uses_links(db) and word.learning_started_at is None:
            word.learning_started_at = expression.created_at or now()
    old = [(sentence.en, sentence.zh) for sentence in expression.sentences]
    incoming = [(sentence.en, sentence.zh) for sentence in payload.sentences]
    options = getattr(payload, "optional_chunks", [])
    if options:
        from ownwords.paragraphs import clean_options
        expression.optional_chunks = clean_options(
            [c.model_dump() for c in options], [s.en for s in payload.sentences],
            [c.word for c in payload.confirmed_links])
    elif old != incoming:
        expression.optional_chunks = None
    if old != incoming:
        reusable = {}
        for sentence in expression.sentences:
            reusable.setdefault((sentence.en,sentence.zh),[]).append(sentence)
        updated=[]
        for i,s in enumerate(payload.sentences):
            matches=reusable.get((s.en,s.zh),[])
            sentence=matches.pop(0) if matches else Sentence(en=s.en,zh=s.zh)
            sentence.position=i
            updated.append(sentence)
        expression.sentences=updated
        from ownwords.training_units import sync_units
        sync_units(db,expression)


def iso(value):
    return value.replace(tzinfo=timezone.utc).isoformat() if value and value.tzinfo is None else value.isoformat()

def training_summary(expression, units, progress):
    groups={}
    for p in progress:
        if p.focus=='word' and p.target not in [w.text for w in expression.words]: continue
        key=p.stage,p.focus,p.target
        item=groups.setdefault(key,{'stage':p.stage,'focus':p.focus,'target':p.target,'total':sum(u.kind==('sentence' if p.stage==1 else 'paragraph') and (p.focus=='scene' or any(x['word']==p.target for x in u.cues.get('target_usages',[]))) for u in units),'independent':0,'assisted':0,'needs_practice':0})
        if p.mastery in item: item[p.mastery]+=1
    return list(groups.values())


def serialize(expression: Expression, *, include_questions=False, include_units=False):
    return serialize_many(object_session(expression), [expression], include_questions=include_questions,
                          include_units=include_units)[0]


def serialize_many(db, expressions, *, include_questions=False, include_units=False):
    """Load exercise data for one page, including counts from retired units."""
    items = []
    for page in batched(expressions, 500):
        ids = [e.id for e in page]
        units, records, progress = defaultdict(list), defaultdict(list), defaultdict(list)
        by_id = {}
        for unit in db.scalars(select(TrainingUnit).where(TrainingUnit.expression_id.in_(ids)).options(
            load_only(TrainingUnit.expression_id, TrainingUnit.kind, TrainingUnit.active,
                      TrainingUnit.sentence_ids, TrainingUnit.cues)
        )):
            by_id[unit.id] = unit
            if unit.active:
                units[unit.expression_id].append(unit)
        if uses_links(db):
            for e in page:
                result = _serialize(e, units[e.id], [], [], include_questions, include_units, links=True)
                items.append(result)
            continue
        for record in db.execute(select(
            PracticeRecord.expression_id, PracticeRecord.unit_id, PracticeRecord.stage,
            PracticeRecord.eligible, PracticeRecord.completed_at, PracticeRecord.counts_toward_practice
        ).where(PracticeRecord.expression_id.in_(ids))):
            unit = by_id.get(record.unit_id)
            if unit and unit.expression_id == record.expression_id:
                records[record.expression_id].append((record, unit))
        for eid, row in db.execute(select(TrainingUnit.expression_id, TrainingProgress).join(
            TrainingProgress, TrainingProgress.unit_id == TrainingUnit.id
        ).where(TrainingUnit.expression_id.in_(ids), TrainingUnit.active.is_(True))):
            progress[eid].append(row)
        for e in page:
            items.append(_serialize(e, units[e.id], records[e.id], progress[e.id], include_questions, include_units))
    return items


def _serialize(expression, units, records, progress, include_questions, include_units, links=False):
    units_by_sentence = {u.sentence_ids[0]: u for u in units if u.kind == 'sentence' and len(u.sentence_ids) == 1}
    by_unit = defaultdict(list)
    for record, unit in records:
        if unit.active:
            by_unit[unit.id].append((record, unit))
    sentences=[]
    for sentence in expression.sentences:
        unit=units_by_sentence.get(sentence.id)
        cues=unit.cues if unit else {}
        item={'id':sentence.id,'position':sentence.position,'en':sentence.en,'zh':sentence.zh,
            'practice_summary':summarize_records(by_unit[unit.id], [unit]) if unit and not links else None,
            'highlights':[x['quote'] for x in cues.get('target_usages',[])]}
        if include_units and unit:
            item['unit_id'] = unit.id
        if include_questions:
            question=cues.get('question_en','') if cues.get('question_revision',expression.revision)==expression.revision else ''
            if not question and len(expression.sentences)==1:
                question=(expression.learning_support or {}).get('question_en','')
            item['question_en']=question
        sentences.append(item)
    return {
        'practice_summary':None if links else summarize_records(records, units),
        'id': expression.id, 'title': expression.title, 'source': expression.source,
        'task': expression.task, 'original_text': expression.original_text, 'revision': expression.revision,
        'memory_anchor': expression.memory_anchor, 'word_bank_id':expression.word_bank_id or '', 'bank_word':expression.bank_word,
        'created_at': iso(expression.created_at), 'updated_at': iso(expression.updated_at),
        'tags': [{'id': t.id, 'name': t.name} for t in expression.tags],
        'scenes': [{'id': s.id, 'name': s.name} for s in expression.scenes],
        'words': [{'id': w.id, 'text': w.text} for w in expression.words],
        'sentences': sentences,
        'training_status': None if links else 'not_started',
        'training_summary': training_summary(expression, units, progress),
        'learning_support': expression.learning_support,
    }
