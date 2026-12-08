from ownwords.ownership import current_owner
"""Browse collected vocabulary by the bank recorded on its linked expressions."""
from sqlalchemy import select,func
from ownwords.models import Word,WordBank,Expression,ExpressionWord,Tag,ExpressionTag

from ownwords.services import iso,problem


def collected(db,sort='newest'):
    statement=select(Word,func.count(Expression.id),func.min(Expression.created_at)).select_from(Word).join(ExpressionWord,ExpressionWord.word_id==Word.id).join(Expression,Expression.id==ExpressionWord.expression_id).where(Word.owner_id==current_owner(),Expression.owner_id==current_owner(),Expression.deleted_at.is_(None)).group_by(Word.id)
    ordering={'newest':func.min(Expression.created_at).desc(),'oldest':func.min(Expression.created_at).asc(),'az':Word.normalized_text.asc(),'za':Word.normalized_text.desc()}[sort]
    banks=db.scalars(select(WordBank).where(WordBank.owner_id==current_owner()).order_by(WordBank.name)).all()
    bank_map={b.id:b for b in banks}
    meanings={}
    for b in banks:
        for word in b.words:meanings.setdefault(word['text'].casefold(),word['meaning'])
    origins={}
    pairs=db.execute(select(ExpressionWord.word_id,Expression.word_bank_id).join(Expression,Expression.id==ExpressionWord.expression_id).where(Expression.owner_id==current_owner(),Expression.deleted_at.is_(None),Expression.word_bank_id.is_not(None))).all()
    for word_id,bank_id in pairs:
        if bank_id in bank_map:origins.setdefault(word_id,set()).add(bank_id)
    result=[]
    for w,count,date in db.execute(statement.order_by(ordering,Word.normalized_text,Word.id)):
        source_ids=sorted(origins.get(w.id,set()))
        meaning=next((x['meaning'] for bid in source_ids for x in bank_map[bid].words if x['text'].casefold()==w.normalized_text),meanings.get(w.normalized_text,''))
        result.append({'id':w.id,'text':w.text,'meaning':meaning,'expression_count':count,'collected_at':iso(date),'banks':[{'id':bid,'name':bank_map[bid].name} for bid in source_ids]})
    return result


def list_words(db,sort,limit,offset,bank_id,q):
    items=collected(db,sort)
    if bank_id=='unassigned':items=[w for w in items if not w['banks']]
    elif bank_id:items=[w for w in items if any(b['id']==bank_id for b in w['banks'])]
    needle=q.strip().casefold()
    if needle:items=[w for w in items if needle in (w['text']+' '+w['meaning']).casefold()]
    return {'items':items[offset:offset+limit],'total':len(items),'limit':limit,'offset':offset}


def word_detail(db,word_id):
    stored=db.scalar(select(Word).where(Word.id==word_id,Word.owner_id==current_owner()))
    if not stored:problem(404,'WORD_NOT_FOUND','词汇不存在')
    word=next((w for w in collected(db) if w['id']==word_id),None)
    if word is None and not (stored.learning_started_at or stored.mastered or stored.learned_at):
        problem(404,'WORD_NOT_FOUND','词汇不存在或尚未关联表达')
    catalogs=db.scalars(select(WordBank).where(WordBank.owner_id==current_owner()).order_by(WordBank.name,WordBank.id))
    memberships={bank.id:entry for bank in catalogs for entry in bank.words if entry['text'].casefold()==stored.normalized_text}
    provenance=[bank['id'] for bank in word['banks']] if word else []
    learning_bank=next((bank_id for bank_id in provenance if bank_id in memberships),next(iter(memberships),'unassigned'))
    if word is None:
        word={'id':stored.id,'text':stored.text,'meaning':memberships.get(learning_bank,{}).get('meaning',''),
            'expression_count':0,'collected_at':iso(stored.learning_started_at),'banks':[]}
    rows=db.execute(select(Tag.id,Tag.name).join(ExpressionTag,ExpressionTag.tag_id==Tag.id).join(Expression,Expression.id==ExpressionTag.expression_id).join(ExpressionWord,ExpressionWord.expression_id==Expression.id).where(Tag.owner_id==current_owner(),Expression.owner_id==current_owner(),Expression.deleted_at.is_(None),ExpressionWord.word_id==word_id).distinct().order_by(Tag.name)).all()
    return {**word,'learning_bank_id':learning_bank,'tags':[{'id':id,'name':name} for id,name in rows]}
