"""Browse a confirmed use from either side, with one lifecycle per link."""

from datetime import date
from hashlib import sha256
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, or_, select, text

from ownwords.db import uses_links
from ownwords.dependencies import db_session
from ownwords.link_service import ensure_initialized, initialize_progress
from ownwords.models import (
    ChunkSense,
    Expression,
    ExpressionScene,
    ExpressionWord,
    LinkExample,
    LinkEvent,
    OperationReceipt,
    Scene,
    SceneChunkLink as Link,
    SceneIntent,
    TrainingUnit,
    Word,
)
from ownwords.ownership import current_owner
from ownwords.scenes import path_parts
from ownwords.services import problem

router = APIRouter(prefix='/api/v1/links')
LinkStatus = Literal['pending', 'active', 'paused', 'archived']


def enabled(db=Depends(db_session)):
    if not uses_links(db):
        problem(403, 'LINKS_DISABLED', '用法管理尚未开启')
    return db


def link_query():
    return (
        select(Link, Scene.name, Word.id, Word.text, ChunkSense.gloss_zh, SceneIntent.label_zh)
        .join(Scene, Scene.id == Link.scene_id)
        .join(SceneIntent, SceneIntent.id == Link.intent_id)
        .join(ChunkSense, ChunkSense.id == Link.sense_id)
        .join(Word, Word.id == ChunkSense.word_id)
        .where(Link.owner_id == current_owner())
    )


def valid_examples(ids):
    return (
        select(
            LinkExample.link_id,
            LinkExample.unit_id,
            LinkExample.quote,
            TrainingUnit.en,
            TrainingUnit.zh,
            Expression.id,
            Expression.title,
            Expression.memory_anchor,
        )
        .join(TrainingUnit, TrainingUnit.id == LinkExample.unit_id)
        .join(Expression, Expression.id == TrainingUnit.expression_id)
        .join(Link, Link.id == LinkExample.link_id)
        .join(ChunkSense, ChunkSense.id == Link.sense_id)
        .join(
            ExpressionScene,
            (ExpressionScene.expression_id == Expression.id) & (ExpressionScene.scene_id == Link.scene_id),
        )
        .join(
            ExpressionWord,
            (ExpressionWord.expression_id == Expression.id) & (ExpressionWord.word_id == ChunkSense.word_id),
        )
        .where(
            LinkExample.owner_id == current_owner(),
            LinkExample.link_id.in_(ids),
            LinkExample.active.is_(True),
            TrainingUnit.active.is_(True),
            TrainingUnit.kind == 'sentence',
            Expression.owner_id == current_owner(),
            Expression.deleted_at.is_(None),
        )
    )


def describe(row, count):
    link, scene, word_id, word, gloss, intent, removed = row
    return dict(
        id=link.id,
        scene_id=link.scene_id,
        scene=scene,
        **({"scene_removed": True} if removed else {}),
        word_id=word_id,
        word=word,
        sense_id=link.sense_id,
        gloss_zh=gloss,
        intent_id=link.intent_id,
        intent_zh=intent,
        status=link.status,
        revision=link.revision,
        due_on=link.due_on,
        example_count=count,
        last_outcome=link.last_outcome,
    )


@router.get('')
def list_links(
    scene_id: str = '',
    scene_path: str = '',
    direct: bool = False,
    word_id: str = '',
    sense_id: str = '',
    status: LinkStatus | None = None,
    q: str = Query('', max_length=100),
    offset: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    db=Depends(enabled),
):
    ensure_initialized(db)
    query = link_query().add_columns(Scene.deleted_at)
    if scene_id:
        name = db.scalar(select(Scene.name).filter_by(owner_id=current_owner(), id=scene_id, deleted_at=None))
        if not name:
            problem(404, 'SCENE_NOT_FOUND', '找不到这个场景')
        scene_path = name
    if scene_path:
        key = ' / '.join(path_parts(scene_path)).casefold()
        exact = Scene.normalized_name == key
        query = query.where(
            exact if direct else or_(exact, Scene.normalized_name.startswith(key + ' / ', autoescape=True))
        )
    if word_id:
        query = query.where(Word.id == word_id)
    if sense_id:
        query = query.where(Link.sense_id == sense_id)
    query = query.where(Link.status == status if status else Link.status != 'archived')
    if q.strip():
        query = query.where(
            or_(
                *(
                    field.contains(q.strip().casefold(), autoescape=True)
                    for field in (
                        Word.normalized_text,
                        Scene.normalized_name,
                        ChunkSense.normalized_gloss,
                        SceneIntent.normalized_label,
                    )
                )
            )
        )
    total = db.scalar(query.with_only_columns(func.count(Link.id)))
    rows = db.execute(
        query.order_by(ChunkSense.normalized_gloss, Link.sense_id, Link.id).offset(offset).limit(limit)
    ).all()
    ids = [row[0].id for row in rows]
    counts = (
        dict(
            db.execute(
                valid_examples(ids)
                .with_only_columns(LinkExample.link_id, func.count(LinkExample.id))
                .group_by(LinkExample.link_id)
            ).all()
        )
        if ids
        else {}
    )
    return dict(
        items=[describe(row, counts.get(row[0].id, 0)) for row in rows],
        total=total,
        offset=offset,
        limit=limit,
    )


@router.get('/{link_id}')
def detail(
    link_id: str, offset: int = Query(0, ge=0), limit: int = Query(10, ge=1, le=50), db=Depends(enabled)
):
    ensure_initialized(db)
    row = db.execute(link_query().add_columns(Scene.deleted_at).where(Link.id == link_id)).one_or_none()
    if not row:
        problem(404, 'LINK_NOT_FOUND', '找不到这项用法')
    examples = valid_examples([link_id])
    total = db.scalar(examples.with_only_columns(func.count(LinkExample.id)))
    page = db.execute(
        examples.add_columns(LinkExample.id).order_by(LinkExample.id).offset(offset).limit(limit)
    )
    return dict(
        **describe(row, total),
        examples=[
            dict(
                example_id=example_id,
                unit_id=unit,
                quote=quote,
                en=en,
                zh=zh,
                expression_id=eid,
                title=title,
                memory_anchor=anchor,
            )
            for _, unit, quote, en, zh, eid, title, anchor, example_id in page
        ],
    )


class LinkAction(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    action: Literal['pause', 'resume', 'archive']
    study_day: date | None = None
    practice_id: str | None = Field(default=None, min_length=1, max_length=36)
    assessment_version: int | None = Field(default=None, strict=True, ge=1)
    expected_revision: int = Field(ge=1, strict=True)
    client_request_id: str = Field(min_length=8, max_length=80)


@router.post('/{link_id}/actions')
def change_link(link_id: str, payload: LinkAction, db=Depends(enabled)):
    owner = current_owner()
    digest = sha256((link_id + payload.model_dump_json()).encode()).hexdigest()
    with db.begin():
        db.execute(text('BEGIN IMMEDIATE'))
        initialize_progress(db, owner)
        link = db.scalar(select(Link).filter_by(owner_id=owner, id=link_id))
        if not link:
            problem(404, 'LINK_NOT_FOUND', '找不到这项用法')
        receipt = db.get(OperationReceipt, (owner, 'link.action', payload.client_request_id))
        if receipt:
            if receipt.request_hash != digest:
                problem(409, 'IDEMPOTENCY_CONFLICT', '请求内容已变化')
            return receipt.result
        if link.revision != payload.expected_revision:
            problem(409, 'REVISION_CONFLICT', '用法刚刚发生变化，请刷新后重试')
        if link.status == 'archived' or (link.status == 'paused') != (payload.action == 'resume'):
            problem(409, 'INVALID_LINK_STATE', '当前状态无法执行此操作')
        from ownwords.review_groups import invalid_items

        affected = 0
        if payload.action == 'archive':
            from ownwords import review_routes
            from ownwords.review_settlement import archive

            if not db.info['settings'].groups_enabled(owner):
                problem(403, 'GROUPS_DISABLED', '归档尚未开放')
            archive(db, link, payload, review_routes.now())
            affected = invalid_items(db, [link.id])
        elif payload.action == 'resume':
            if not db.execute(valid_examples([link_id]).limit(1)).first():
                problem(409, 'EXAMPLE_REQUIRED', '请先补充一条有效例句')
            link.status = 'active' if link.due_on else 'pending'
        else:
            link.status = 'paused'
            affected = invalid_items(db, [link.id])
        db.flush()
        result = dict(
            id=link.id,
            affected_items=affected,
            status=link.status,
            archived_at=link.archived_at.isoformat() if link.archived_at else None,
            revision=link.revision,
            due_on=link.due_on.isoformat() if link.due_on else None,
        )
        data = dict(result)
        if payload.action == 'archive':
            data.update(
                study_day=payload.study_day.isoformat(), assessment_version=payload.assessment_version
            )
        db.add(
            LinkEvent(
                owner_id=owner,
                link_id=link.id,
                practice_id=payload.practice_id if payload.action == 'archive' else None,
                kind=payload.action,
                client_request_id=payload.client_request_id,
                data=data,
            )
        )
        db.add(
            OperationReceipt(
                owner_id=owner,
                operation='link.action',
                client_request_id=payload.client_request_id,
                request_hash=digest,
                result=result,
            )
        )
    return result
