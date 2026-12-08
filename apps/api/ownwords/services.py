from ownwords.ownership import current_owner
import hashlib
import json
from datetime import timezone
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, object_session

from ownwords.models import Expression, Sentence, Scene, Word, Tag, WordBank, TrainingUnit, TrainingProgress, now
from ownwords.schemas import ExpressionFields

def problem(status: int, code: str, message: str):
    raise HTTPException(status_code=status, detail={'code': code, 'message': message})

def payload_hash(payload: ExpressionFields) -> str:
    data = payload.model_dump(exclude={'client_request_id', 'expected_revision'})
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
    expression.scenes = attach_named(db, payload.scenes, Scene)
    expression.words = attach_named(db, payload.words, Word)
    for word in expression.words:
        if word.learning_started_at is None:
            word.learning_started_at = expression.created_at or now()
    old = [(sentence.en, sentence.zh) for sentence in expression.sentences]
    incoming = [(sentence.en, sentence.zh) for sentence in payload.sentences]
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

def training_summary(expression):
    db=object_session(expression)
    if db is None: return []
    units=db.scalars(select(TrainingUnit).where(TrainingUnit.expression_id==expression.id,TrainingUnit.active.is_(True))).all()
    if not units: return []
    progress=db.scalars(select(TrainingProgress).where(TrainingProgress.unit_id.in_([u.id for u in units]))).all()
    groups={}
    for p in progress:
        if p.focus=='word' and p.target not in [w.text for w in expression.words]: continue
        key=p.stage,p.focus,p.target
        item=groups.setdefault(key,{'stage':p.stage,'focus':p.focus,'target':p.target,'total':sum(u.kind==('sentence' if p.stage==1 else 'paragraph') and (p.focus=='scene' or any(x['word']==p.target for x in u.cues.get('target_usages',[]))) for u in units),'independent':0,'assisted':0,'needs_practice':0})
        if p.mastery in item: item[p.mastery]+=1
    return list(groups.values())


def serialize(expression: Expression, *, include_questions=False):
    from ownwords.practice_summary import practice_summary
    expression_units=object_session(expression).scalars(select(TrainingUnit).where(TrainingUnit.expression_id==expression.id,TrainingUnit.kind=='sentence',TrainingUnit.active.is_(True))).all()
    units_by_sentence={u.sentence_ids[0]:u for u in expression_units if len(u.sentence_ids)==1}
    sentences=[]
    for sentence in expression.sentences:
        unit=units_by_sentence.get(sentence.id)
        cues=unit.cues if unit else {}
        item={'id':sentence.id,'position':sentence.position,'en':sentence.en,'zh':sentence.zh,
            'practice_summary':practice_summary(expression,unit.id) if unit else None,
            'highlights':[x['quote'] for x in cues.get('target_usages',[])]}
        if include_questions:
            question=cues.get('question_en','') if cues.get('question_revision',expression.revision)==expression.revision else ''
            if not question and len(expression.sentences)==1:
                question=(expression.learning_support or {}).get('question_en','')
            item['question_en']=question
        sentences.append(item)
    return {
        'practice_summary':practice_summary(expression),
        'id': expression.id, 'title': expression.title, 'source': expression.source,
        'task': expression.task, 'original_text': expression.original_text, 'revision': expression.revision,
        'memory_anchor': expression.memory_anchor, 'word_bank_id':expression.word_bank_id or '', 'bank_word':expression.bank_word,
        'created_at': iso(expression.created_at), 'updated_at': iso(expression.updated_at),
        'tags': [{'id': t.id, 'name': t.name} for t in expression.tags],
        'scenes': [{'id': s.id, 'name': s.name} for s in expression.scenes],
        'words': [{'id': w.id, 'text': w.text} for w in expression.words],
        'sentences': sentences,
        'training_status': 'not_started',
        'training_summary': training_summary(expression),
        'learning_support': expression.learning_support,
    }
