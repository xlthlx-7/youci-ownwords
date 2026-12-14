from ownwords.ownership import current_owner
"""Local word banks and short anchor practice queues."""
import json
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field, ConfigDict
from sqlalchemy import select, func, update, text, or_, literal
from ownwords.models import Word, WordBank, Expression, ExpressionWord, SceneChunkLink, ChunkSense, OperationReceipt
from ownwords.db import uses_links, uses_learning
from ownwords import book_targets
from hashlib import sha256
from fastapi import HTTPException

from ownwords.scenes import session
from ownwords.services import problem
from ownwords.word_library import catalog_entries
from ownwords.word_learning import (
    learning_row, linked_question_answers, legacy_learned_ids, saved_counts,
)

PRESET_DESCRIPTIONS = {
    'builtin-cet4':'自主整理的四级核心练习词汇，覆盖学习、生活与基础社会话题。',
    'builtin-cet6':'自主整理的六级进阶练习词汇，侧重观点表达和问题分析。',
    'builtin-ielts':'自主整理的雅思话题词汇，覆盖教育、环境、科技与城市生活。',
    'builtin-business':'商务单词与常用词组，覆盖会议、客户、项目和谈判。',
    'builtin-daily':'日常生活中的实用表达。',
    'builtin-work':'适合讲述工作经历的常用词组。',
}

router = APIRouter(prefix='/api/v1/wordbanks', tags=['wordbanks'])
LearningStatus = Literal['all', 'unlearned', 'learning', 'learned', 'mastered', 'pending', 'active', 'paused', 'archived', 'unlinked']
LINK_FILTERS = {'pending', 'active', 'paused', 'archived', 'unlinked'}
BANK_LIMIT = 10_000
LearningSort = Literal['bank', 'az', 'za', 'new', 'newest', 'oldest']
PERSONAL_BANK = book_targets.PERSONAL_BANK


class BankWord(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    text: str = Field(min_length=1, max_length=80)
    meaning: str = Field(min_length=1, max_length=100)
    question: str = Field(default='', max_length=300)


class BankInput(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=40)
    words: list[BankWord] = Field(min_length=0, max_length=20_000)
    client_request_id: str = Field(min_length=8, max_length=80)


def additions(words, existing=(), *, by_sense=False):
    def identity(term, meaning):
        return book_targets.identity(term, meaning) if by_sense else term.strip().casefold()
    keys = {identity(word['text'], word['meaning']) for word in existing}
    added = []
    for word in words:
        key = identity(word.text, word.meaning)
        if key not in keys:
            keys.add(key)
            added.append(word.model_dump())
    duplicate = len(words) - len(added)
    capacity(len(keys), duplicate)
    return added, duplicate


def bank_contents(payload, *, skip_duplicates=False, by_sense=False):
    words, duplicate = additions(payload.words, by_sense=by_sense)
    if duplicate and not skip_duplicates:
        problem(422, 'DUPLICATE_WORD', '词书中同一词义不能重复' if by_sense else '词库中的词汇不能重复')
    return words


def capacity(total, duplicates=0):
    if total > BANK_LIMIT:
        excess = total - BANK_LIMIT
        raise HTTPException(status_code=422, detail=dict(code='BANK_LIMIT', excess=excess, duplicates=duplicates,
            message=f'每个自建词库最多 10,000 条，去重后超出 {excess} 条，跳过 {duplicates} 条重复记录。请调整后重试。'))


def bank_version(bank):
    import hashlib,json
    return hashlib.sha256(json.dumps([bank.name,bank.words],ensure_ascii=False,sort_keys=True).encode()).hexdigest()

def bank_data(bank):
    return {'version':bank_version(bank),'id':bank.id,'name':bank.name,'word_count':len(bank.words),'builtin':bank.builtin,'description':PRESET_DESCRIPTIONS.get(bank.id,'你自己整理的词汇与词组。')}


def learning_catalog(db, bank_id):
    """Each entry has a stable sort position, a normalized key and its original JSON."""
    if bank_id == PERSONAL_BANK:
        entries = catalog_entries().subquery()
        included = (or_(Word.id.in_(saved_counts().with_only_columns(ExpressionWord.word_id)),
                        Word.id.in_(select(ChunkSense.word_id).where(ChunkSense.owner_id == current_owner())))
                    if uses_links(db) else or_(Word.learning_started_at.is_not(None), Word.learned_at.is_not(None), Word.mastered))
        catalog = select(
            Word.normalized_text.label('key'), Word.normalized_text.label('position'),
            func.json_object('text', Word.text, 'meaning', '', 'question', '').label('entry'),
        ).where(Word.owner_id == current_owner(), Word.normalized_text.not_in(select(entries.c.key)),
                included)
        return {'id': PERSONAL_BANK, 'name': '我的词汇', 'builtin': False,
                'description': '从自己的表达里积累的词汇与词组。'}, catalog.subquery()
    bank = db.scalar(select(WordBank).where(WordBank.id == bank_id, WordBank.owner_id == current_owner()))
    if not bank:
        problem(404, 'BANK_NOT_FOUND', '词库不存在，请重新选择')
    return bank_data(bank), catalog_entries().where(WordBank.id == bank_id).subquery()


def _entries(catalog):
    return select(catalog.c.entry, Word).select_from(catalog).outerjoin(
        Word, (Word.owner_id == current_owner()) & (Word.normalized_text == catalog.c.key)
    )


def study_word(db, bank_id, query):
    key = query.strip().casefold()
    _, catalog = learning_catalog(db, bank_id)
    row = db.execute(_entries(catalog).where(catalog.c.key == key)).first()
    if not row:
        problem(404, 'WORD_NOT_FOUND', '词库中没有这个词')
    return key, json.loads(row[0]), row[1]


def usage_rows(db, rows, status='all'):
    ids = [word.id for _, word in rows if word]
    saved = dict(db.execute(saved_counts(ids)).all()) if ids else {}
    counts = {}
    if ids:
        query = select(ChunkSense.word_id, SceneChunkLink.status, func.count()).join(
            SceneChunkLink, SceneChunkLink.sense_id == ChunkSense.id).where(
            ChunkSense.owner_id == current_owner(), ChunkSense.word_id.in_(ids))
        if status in LINK_FILTERS:
            query = query.where(SceneChunkLink.status == status)
        for wid, state, n in db.execute(query.group_by(ChunkSense.word_id, SceneChunkLink.status)):
            counts.setdefault(wid, {})[state] = n
    result = []
    for entry, word in rows:
        wid = word.id if word else None
        stats = counts.get(wid, {})
        result.append(dict(**entry, id=wid, saved_count=saved.get(wid, 0), link_counts=stats, link_count=sum(stats.values())))
    return result


def usage_page(db, bank, catalog, status, sort, needle, limit, offset):
    query = _entries(catalog)
    if status != 'all' and status not in LINK_FILTERS:
        problem(422, 'INVALID_FILTER', '请按用法状态筛选')
    if uses_learning(db):
        return book_targets.entries(db, bank, status, sort, needle, limit, offset)
    if status != 'all':
        ids = select(ChunkSense.word_id).join(SceneChunkLink, SceneChunkLink.sense_id == ChunkSense.id).where(
            ChunkSense.owner_id == current_owner())
        if status == 'unlinked':
            query = query.where(or_(Word.id.is_(None), Word.id.not_in(ids)))
        else:
            query = query.where(Word.id.in_(ids.where(SceneChunkLink.status == status)))
    if needle:
        glosses = select(ChunkSense.word_id).where(ChunkSense.owner_id == current_owner(),
                                                  func.instr(ChunkSense.normalized_gloss, needle) > 0)
        query = query.where(or_(func.instr(catalog.c.key, needle) > 0,
            func.instr(func.casefold(func.json_extract(catalog.c.entry, '$.meaning')), needle) > 0,
            Word.id.in_(glosses)))
    total = db.scalar(query.with_only_columns(func.count()))
    if bank['id'] == PERSONAL_BANK:
        bank['word_count'] = db.scalar(select(func.count()).select_from(catalog))
    position = catalog.c.position
    if bank['id'] == PERSONAL_BANK and sort in ('new', 'newest', 'oldest'):
        position = select(func.min(Expression.created_at)).join(ExpressionWord).where(
            ExpressionWord.word_id == Word.id, Expression.owner_id == current_owner(),
            Expression.deleted_at.is_(None)).correlate(Word).scalar_subquery()
    order = {'az':catalog.c.key, 'za':catalog.c.key.desc(), 'new':position.desc(), 'newest':position.desc()}.get(sort,position)
    rows = db.execute(query.order_by(order, catalog.c.key).offset(offset).limit(limit)).all() if offset < total else []
    return {**bank, 'items': usage_rows(db, [(json.loads(entry), word) for entry,word in rows], status),
            'total':total, 'limit':limit, 'offset':offset, 'link_mode':True}


@router.get('/{bank_id}/entries')
@router.get('/{bank_id}/learning')
def bank_learning(bank_id: str, status: LearningStatus = 'all', sort: LearningSort = 'bank',
                  q: str = Query('', max_length=100), limit: int = Query(20, ge=1, le=100),
                  offset: int = Query(0, ge=0), db=Depends(session)):
    bank, catalog = learning_catalog(db, bank_id)
    if uses_links(db):
        return usage_page(db, bank, catalog, status, sort, q.strip().casefold(), limit, offset)
    if status in LINK_FILTERS:
        problem(422, 'INVALID_FILTER', '用法筛选尚未开启')
    columns = catalog.c
    query = _entries(catalog)
    needle = q.strip().casefold()
    if needle:
        searchable = columns.key + literal(' ') + func.casefold(func.json_extract(columns.entry, '$.meaning'))
        query = query.where(func.instr(searchable, needle) > 0)

    # Only these filters need to resolve historical achievements before pagination.
    earned = None
    if status == 'mastered':
        query = query.where(Word.mastered.is_(True))
    elif status != 'all':
        query = query.where(Word.mastered.is_not(True))
        saved = saved_counts().subquery()
        started = or_(Word.learning_started_at.is_not(None), Word.learned_at.is_not(None), Word.id.in_(select(saved.c.word_id)))
        if status == 'unlearned':
            query = query.where(or_(Word.id.is_(None), ~started))
        else:
            query = query.where(started)
            candidates = query.with_only_columns(Word.id).where(Word.learned_at.is_(None))
            earned = legacy_learned_ids(db, candidates)
            learned = or_(Word.learned_at.is_not(None), Word.id.in_(earned))
            query = query.where(learned if status == 'learned' else ~learned)

    position = columns.position
    order = {'az': (columns.key,), 'za': (columns.key.desc(),),
             'oldest': (Word.learning_started_at, position),
             'newest': (Word.learning_started_at.desc(), position.desc())}
    total = db.scalar(query.with_only_columns(func.count()))
    if bank_id == PERSONAL_BANK:
        bank['word_count'] = total if not needle and status == 'all' else db.scalar(
            select(func.count()).select_from(catalog))
    rows = db.execute(query.order_by(*order.get('newest' if sort == 'new' else sort, (position,)))
                      .limit(limit).offset(offset)).all() if offset < total else []
    ids = [word.id for _, word in rows if word]
    counts = dict(db.execute(saved_counts(ids)).all()) if ids else {}
    if earned is None:
        pending = [word.id for _, word in rows if word and not word.learned_at and word.id in counts]
        earned = legacy_learned_ids(db, pending) if pending else set()
    items = [learning_row(json.loads(entry), word, counts.get(word.id, 0) if word else 0,
                          bool(word and word.id in earned)) for entry, word in rows]
    return {**bank, 'items': items, 'total': total, 'offset': offset, 'limit': limit}


def _word_status(db, entry, word):
    count = 0
    if word:
        saved = db.execute(saved_counts([word.id])).first()
        count = saved[1] if saved else 0
    earned = bool(count and not word.learned_at and legacy_learned_ids(db, [word.id]))
    return learning_row(entry, word, count, earned)


@router.get('/{bank_id}/learning/detail')
def bank_learning_detail(bank_id: str, meaning: str | None = Query(None, max_length=200), word: str = Query(min_length=1, max_length=80),
                         limit: int | None = Query(None, ge=1, le=100),
                         offset: int = Query(0, ge=0), db=Depends(session)):
    if uses_learning(db):
        status = book_targets.one_entry(db, bank_id, word, meaning)
        key, word_id = word.strip().casefold(), status.get("id")
    else:
        key, entry, row = study_word(db, bank_id, word)
        word_id = row.id if row else None
        status = usage_rows(db, [(entry, row)])[0] if uses_links(db) else _word_status(db, entry, row)
    expressions = []
    if offset < status['saved_count']:
        # Older clients omit limit and expect all matches. Status always covers every page.
        query = select(Expression).join(ExpressionWord, ExpressionWord.expression_id == Expression.id).where(
            Expression.owner_id == current_owner(), Expression.deleted_at.is_(None),
            ExpressionWord.word_id == word_id,
        ).order_by(Expression.created_at.desc(), Expression.id).limit(limit).offset(offset)
        if uses_learning(db) and status.get("sense_id"):
            matches = book_targets.linked_materials([status["sense_id"]]).subquery()
            query = query.where(Expression.id.in_(select(matches.c.expression_id)))
        expressions = linked_question_answers(db, db.scalars(query).all(), key)
    return {**status, 'expressions': expressions}


class MarkMastered(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    word: str = Field(min_length=1, max_length=80)
    mastered: bool = Field(strict=True)


@router.put('/{bank_id}/learning/mastery')
def mark_mastered(bank_id: str, payload: MarkMastered, db=Depends(session)):
    if uses_links(db):
        problem(409, 'MASTERY_RETIRED', '请在对应场景管理用法')
    with db.begin():
        db.execute(text('BEGIN IMMEDIATE'))
        key, entry, row = study_word(db, bank_id, payload.word)
        if row is None and payload.mastered:
            row = Word(owner_id=current_owner(), text=entry['text'], normalized_text=key)
            db.add(row)
        if row is not None:
            row.mastered = payload.mastered
            db.flush()
        return _word_status(db, entry, row)


@router.get('')
def banks(db=Depends(session)):
    rows = db.scalars(select(WordBank).where(WordBank.owner_id == current_owner()).order_by(WordBank.builtin.desc(),WordBank.name)).all()
    return {'items':[bank_data(b) for b in rows]}


@router.post('', status_code=201)
def add_bank(payload: BankInput, db=Depends(session)):
    from sqlalchemy.exc import IntegrityError
    previous=db.scalar(select(WordBank).where(WordBank.owner_id==current_owner(),WordBank.client_request_id==payload.client_request_id))
    words = bank_contents(payload, skip_duplicates=uses_links(db), by_sense=uses_learning(db))
    if previous:
        if previous.name!=payload.name or previous.words!=words:
            problem(409,'BANK_REQUEST_CONFLICT','请求内容已变化，请重新添加词库')
        return bank_data(previous)
    if db.scalar(select(WordBank.id).where(WordBank.owner_id==current_owner(),WordBank.name==payload.name)):
        problem(409,'BANK_EXISTS','已有同名词库，请更换名称')
    bank=WordBank(owner_id=current_owner(),name=payload.name,words=words,builtin=False,client_request_id=payload.client_request_id)
    db.add(bank)
    try:
        book_targets.index_book(db, bank)
        db.commit()
    except IntegrityError:
        db.rollback()
        problem(409,'BANK_CONFLICT','词库已被保存，请重新载入后查看')
    return bank_data(bank)


@router.get('/senses/lookup')
def term_meanings(word: str = Query(min_length=1, max_length=80), db=Depends(session)):
    if not uses_learning(db):
        problem(403, "LEARNING_DISABLED", "词义建议暂未开启")
    return {"meanings": book_targets.meanings(db, word)}


@router.get('/{bank_id}')
def bank_words(bank_id: str, after: str = Query('',max_length=80), db=Depends(session), compact: bool=False, target: str=''):
    bank=db.scalar(select(WordBank).where(WordBank.owner_id==current_owner(),WordBank.id==bank_id))
    if not bank: problem(404,'BANK_NOT_FOUND','词库不存在，请重新选择')
    learned=dict(db.execute(select(Expression.bank_word,func.count(Expression.id)).where(
        Expression.owner_id==current_owner(),Expression.word_bank_id==bank.id,Expression.deleted_at.is_(None)).group_by(Expression.bank_word)).all())
    if compact:
        start=next((i+1 for i,w in enumerate(bank.words) if w['text']==after),0)
        def ordered():
            for i in range(len(bank.words)):
                yield bank.words[(start+i)%len(bank.words)]
        first=next(ordered(),None)
        candidate=next((w for w in ordered() if w['text']!=after and not learned.get(w['text'])),first)
        selected=next((w for w in bank.words if w['text']==target),None) if target else candidate
        def counted(w):
            return {**w,'saved_count':learned.get(w['text'],0)} if w else None
        return {**bank_data(bank),'words':[counted(selected)] if selected else [],'next_word':counted(candidate)}
    words=[{**w,'saved_count':learned.get(w['text'],0)} for w in bank.words]
    start=next((i+1 for i,w in enumerate(words) if w['text']==after),0)
    rotated=words[start:]+words[:start]
    candidate=next((w for w in rotated if not w['saved_count']),rotated[0] if rotated else None)
    return {**bank_data(bank),'words':words,'next_word':candidate}


class BankUpdate(BankInput):
    version: str = Field(min_length=64,max_length=64)


@router.put('/{bank_id}')
def edit_bank(bank_id:str,payload:BankUpdate,db=Depends(session)):
    from sqlalchemy.exc import IntegrityError
    bank=db.scalar(select(WordBank).where(WordBank.id==bank_id,WordBank.owner_id==current_owner()))
    if not bank:problem(404,'BANK_NOT_FOUND','词库不存在')
    if bank.builtin:problem(403,'PRESET_READONLY','请先复制预设词库')
    words = bank_contents(payload, by_sense=uses_learning(db))
    if bank_version(bank)!=payload.version:
        if bank.name==payload.name and bank.words==words:return bank_data(bank)
        problem(409,'BANK_CHANGED','词库已在其他页面更新，请刷新后重试')
    old_name,old_words=bank.name,bank.words
    try:
        changed=db.execute(update(WordBank).where(WordBank.id==bank.id,WordBank.owner_id==current_owner(),WordBank.name==old_name,WordBank.words==old_words).values(name=payload.name,words=words))
        if changed.rowcount!=1:db.rollback();problem(409,'BANK_CHANGED','词库已更新，请刷新后重试')
        book_targets.index_book(db, bank, words)
        db.commit();db.refresh(bank)
    except IntegrityError:
        db.rollback();problem(409,'BANK_EXISTS','已有同名词库，请更换名称')
    return bank_data(bank)


class ImportWords(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    words: list[BankWord] = Field(min_length=1, max_length=20_000)

@router.post('/import/preview')
def preview_new_bank(payload: ImportWords, db=Depends(session)):
    added, duplicate = additions(payload.words, by_sense=uses_learning(db))
    return dict(added=len(added), duplicate=duplicate, total=len(added), sample=added[:20])


class BankImport(ImportWords):
    version: str = Field(min_length=64, max_length=64)
    client_request_id: str = Field(min_length=8, max_length=80)
    preview: bool = False


@router.post('/{bank_id}/import')
def import_entries(bank_id: str, payload: BankImport, db=Depends(session)):
    owner = current_owner()
    digest = sha256((bank_id + payload.model_dump_json()).encode()).hexdigest()
    with db.begin():
        if not payload.preview:
            db.execute(text('BEGIN IMMEDIATE'))
        bank = db.scalar(select(WordBank).filter_by(owner_id=owner, id=bank_id))
        if not bank:
            problem(404, 'BANK_NOT_FOUND', '词库不存在')
        if bank.builtin:
            problem(403, 'PRESET_READONLY', '请先复制预设词库')
        if not payload.preview:
            receipt = db.get(OperationReceipt, (owner, 'bank.import', payload.client_request_id))
            if receipt:
                if receipt.request_hash != digest:
                    problem(409, 'IDEMPOTENCY_CONFLICT', '本次导入内容已变化，请重新预览')
                return receipt.result
        if bank_version(bank) != payload.version:
            problem(409, 'BANK_CHANGED', '词库已更新，请刷新后重新预览')
        added, duplicate = additions(payload.words, bank.words, by_sense=uses_learning(db))
        total = len(bank.words) + len(added)
        if payload.preview:
            return dict(added=len(added), duplicate=duplicate, total=total, sample=added[:20])
        bank.words = bank.words + added
        book_targets.index_book(db, bank)
        result = dict(**bank_data(bank), added=len(added), duplicate=duplicate, total=total)
        db.add(OperationReceipt(owner_id=owner, operation='bank.import', client_request_id=payload.client_request_id,
                                request_hash=digest, result=result))
    return result
