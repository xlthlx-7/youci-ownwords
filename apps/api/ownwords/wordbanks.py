from ownwords.ownership import current_owner
"""Local word banks and short anchor practice queues."""
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field, ConfigDict, model_validator
from sqlalchemy import select, func, update
from ownwords.models import WordBank, Expression

from ownwords.scenes import session
from ownwords.services import problem

PRESET_DESCRIPTIONS = {
    'builtin-cet4':'自主整理的四级核心练习词汇，覆盖学习、生活与基础社会话题。',
    'builtin-cet6':'自主整理的六级进阶练习词汇，侧重观点表达和问题分析。',
    'builtin-ielts':'自主整理的雅思话题词汇，覆盖教育、环境、科技与城市生活。',
    'builtin-business':'商务单词与常用词组，覆盖会议、客户、项目和谈判。',
    'builtin-daily':'日常生活中的实用表达。',
    'builtin-work':'适合讲述工作经历的常用词组。',
}

router = APIRouter(prefix='/api/v1/wordbanks', tags=['wordbanks'])


class BankWord(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    text: str = Field(min_length=1, max_length=80)
    meaning: str = Field(min_length=1, max_length=100)
    question: str = Field(default='', max_length=300)


class BankInput(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=40)
    words: list[BankWord] = Field(min_length=0, max_length=500)
    client_request_id: str = Field(min_length=8, max_length=80)

    @model_validator(mode='after')
    def unique(self):
        if len({w.text.casefold() for w in self.words}) != len(self.words):
            raise ValueError('词库中的词汇不能重复')
        return self


def bank_version(bank):
    import hashlib,json
    return hashlib.sha256(json.dumps([bank.name,bank.words],ensure_ascii=False,sort_keys=True).encode()).hexdigest()

def bank_data(bank):
    return {'version':bank_version(bank),'id':bank.id,'name':bank.name,'word_count':len(bank.words),'builtin':bank.builtin,'description':PRESET_DESCRIPTIONS.get(bank.id,'你自己整理的词汇与词组。')}


@router.get('')
def banks(db=Depends(session)):
    rows = db.scalars(select(WordBank).where(WordBank.owner_id == current_owner()).order_by(WordBank.builtin.desc(),WordBank.name)).all()
    return {'items':[bank_data(b) for b in rows]}


@router.post('', status_code=201)
def add_bank(payload: BankInput, db=Depends(session)):
    from sqlalchemy.exc import IntegrityError
    previous=db.scalar(select(WordBank).where(WordBank.owner_id==current_owner(),WordBank.client_request_id==payload.client_request_id))
    words=[w.model_dump() for w in payload.words]
    if previous:
        if previous.name!=payload.name or previous.words!=words:
            problem(409,'BANK_REQUEST_CONFLICT','请求内容已变化，请重新添加词库')
        return bank_data(previous)
    if db.scalar(select(WordBank.id).where(WordBank.owner_id==current_owner(),WordBank.name==payload.name)):
        problem(409,'BANK_EXISTS','已有同名词库，请更换名称')
    bank=WordBank(owner_id=current_owner(),name=payload.name,words=words,builtin=False,client_request_id=payload.client_request_id)
    db.add(bank)
    try: db.commit()
    except IntegrityError:
        db.rollback()
        problem(409,'BANK_CONFLICT','词库已被保存，请重新载入后查看')
    return bank_data(bank)


@router.get('/{bank_id}')
def bank_words(bank_id: str, after: str = Query('',max_length=80), db=Depends(session)):
    bank=db.scalar(select(WordBank).where(WordBank.owner_id==current_owner(),WordBank.id==bank_id))
    if not bank: problem(404,'BANK_NOT_FOUND','词库不存在，请重新选择')
    learned=dict(db.execute(select(Expression.bank_word,func.count(Expression.id)).where(
        Expression.owner_id==current_owner(),Expression.word_bank_id==bank.id).group_by(Expression.bank_word)).all())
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
    words=[w.model_dump() for w in payload.words]
    if bank_version(bank)!=payload.version:
        if bank.name==payload.name and bank.words==words:return bank_data(bank)
        problem(409,'BANK_CHANGED','词库已在其他页面更新，请刷新后重试')
    old_name,old_words=bank.name,bank.words
    try:
        changed=db.execute(update(WordBank).where(WordBank.id==bank.id,WordBank.owner_id==current_owner(),WordBank.name==old_name,WordBank.words==old_words).values(name=payload.name,words=words))
        if changed.rowcount!=1:db.rollback();problem(409,'BANK_CHANGED','词库已更新，请刷新后重试')
        db.commit();db.refresh(bank)
    except IntegrityError:
        db.rollback();problem(409,'BANK_EXISTS','已有同名词库，请更换名称')
    return bank_data(bank)
