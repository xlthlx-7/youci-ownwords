"""Collected-word queries and library statistics."""
from typing import Literal
from fastapi import APIRouter, Depends, Query
from sqlalchemy import select, func
from ownwords.dependencies import db_session
from ownwords.ownership import current_owner
from ownwords.models import Expression, ExpressionScene, ExpressionWord

router = APIRouter()

@router.get('/api/v1/words')
def words(sort: Literal['newest', 'oldest', 'az', 'za'] = 'newest',
          limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0), bank_id:str=Query('',max_length=80),q:str=Query('',max_length=100),db=Depends(db_session)):
    from ownwords.word_library import list_words
    return list_words(db,sort,limit,offset,bank_id,q)

@router.get('/api/v1/words/{word_id}')
def word_detail(word_id:str,db=Depends(db_session)):
    from ownwords.word_library import word_detail
    return word_detail(db,word_id)

@router.get('/api/v1/library/stats')
def stats(db=Depends(db_session)):
    active = (Expression.owner_id == current_owner(), Expression.deleted_at.is_(None))
    count = db.scalar(select(func.count()).select_from(Expression).where(*active))
    scene_count = db.scalar(select(func.count(func.distinct(ExpressionScene.scene_id))).join(Expression, Expression.id == ExpressionScene.expression_id).where(*active))
    word_count = db.scalar(select(func.count(func.distinct(ExpressionWord.word_id))).join(Expression, Expression.id == ExpressionWord.expression_id).where(*active))
    return {'expressions': count, 'scenes': scene_count, 'words': word_count}

