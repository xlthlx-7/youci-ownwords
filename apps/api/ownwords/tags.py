from ownwords.ownership import current_owner
"""Tag catalog; renames keep association IDs and invalidate stale material editors."""
from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, func, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.exc import StaleDataError

from ownwords.models import Tag, ExpressionTag, Expression
from ownwords.scenes import session
from ownwords.services import problem

router = APIRouter(prefix='/api/v1/tags', tags=['tags'])


class TagName(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=30)


class TagRename(TagName):
    expected_name: str = Field(min_length=1, max_length=30)


def commit(db):
    try:
        db.commit()
    except (IntegrityError, StaleDataError):
        db.rollback()
        problem(409, 'TAG_CONFLICT', '标签或材料已变化，请重新载入后再保存')


@router.get('')
def tags(db=Depends(session)):
    counts = dict(db.execute(select(ExpressionTag.tag_id, func.count(ExpressionTag.expression_id))
        .join(Expression, Expression.id == ExpressionTag.expression_id)
        .where(Expression.owner_id == current_owner(), Expression.deleted_at.is_(None)).group_by(ExpressionTag.tag_id)).all())
    rows = db.scalars(select(Tag).where(Tag.owner_id == current_owner()).order_by(Tag.normalized_name)).all()
    return {'items': [{'id': t.id, 'name': t.name, 'expression_count': counts.get(t.id, 0)} for t in rows]}


@router.post('', status_code=201)
def create_tag(payload: TagName, db=Depends(session)):
    db.execute(text('BEGIN IMMEDIATE'))
    if db.scalar(select(Tag.id).where(Tag.owner_id == current_owner(), Tag.normalized_name == payload.name.casefold())):
        problem(409, 'TAG_EXISTS', '已有同名标签，请直接使用或更换名称')
    tag = Tag(owner_id=current_owner(), name=payload.name, normalized_name=payload.name.casefold())
    db.add(tag)
    commit(db)
    return {'id': tag.id, 'name': tag.name}


@router.patch('/{tag_id}')
def rename_tag(tag_id: str, payload: TagRename, db=Depends(session)):
    db.execute(text('BEGIN IMMEDIATE'))
    tag = db.scalar(select(Tag).where(Tag.id == tag_id, Tag.owner_id == current_owner()))
    if not tag:
        problem(404, 'TAG_NOT_FOUND', '找不到这个标签')
    if tag.name != payload.expected_name:
        problem(409, 'TAG_CHANGED', '标签已被修改，请重新载入后再保存')
    if db.scalar(select(Tag.id).where(Tag.owner_id == current_owner(), Tag.id != tag.id, Tag.normalized_name == payload.name.casefold())):
        problem(409, 'TAG_EXISTS', '已有同名标签，请更换名称')
    if tag.name != payload.name:
        for expression in db.scalars(select(Expression).where(Expression.owner_id == current_owner(), Expression.deleted_at.is_(None), Expression.tags.any(Tag.id == tag.id))):
            expression.revision += 1
        tag.name = payload.name
        tag.normalized_name = payload.name.casefold()
    commit(db)
    return {'id': tag.id, 'name': tag.name}
