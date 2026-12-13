"""Expression queries and writes; transaction boundaries remain endpoint-scoped."""
from hashlib import sha256
from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy import select, func, or_, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import defer, lazyload
from sqlalchemy.orm.exc import StaleDataError
from ownwords.dependencies import db_session
from ownwords.ownership import current_owner
from ownwords.models import Expression, Scene, Word, Tag, Sentence, TrainingUnit, now
from ownwords.schemas import ExpressionBatchCreate, ExpressionBulkChange, ExpressionCreate, ExpressionUpdate
from ownwords.expression_changes import adjust_expression_associations, soft_delete_expressions
from ownwords.services import problem, serialize, find_expression, payload_hash, apply_fields
from ownwords.word_learning import remember_expression_learning

router = APIRouter()

@router.get('/api/v1/expressions')
def list_expressions(q: str = Query('', max_length=100), scene_id: str = '', word_id: str = '', tag_id: str = '', scene_path: str = Query('', max_length=40), unclassified: bool = False,
                     limit: int = Query(100, ge=1, le=100), offset: int = Query(0, ge=0), db=Depends(db_session)):
    statement = select(Expression).where(Expression.owner_id == current_owner(), Expression.deleted_at.is_(None))
    if unclassified:
        statement = statement.where(~Expression.scenes.any())
    if q.strip():
        text = q.strip()
        questions = select(TrainingUnit.expression_id).where(
            TrainingUnit.owner_id == current_owner(), TrainingUnit.kind == 'sentence', TrainingUnit.active.is_(True),
            TrainingUnit.cues['question_en'].as_string().icontains(text, autoescape=True),
        )
        statement = statement.where(or_(Expression.title.icontains(text, autoescape=True),
            Expression.task.icontains(text, autoescape=True),
            Expression.memory_anchor.icontains(text, autoescape=True),
            Expression.learning_support['question_en'].as_string().icontains(text, autoescape=True),
            Expression.id.in_(questions),
            Expression.sentences.any(or_(Sentence.en.icontains(text, autoescape=True), Sentence.zh.icontains(text, autoescape=True))),
            Expression.scenes.any(Scene.name.icontains(text, autoescape=True)),
            Expression.words.any(Word.text.icontains(text, autoescape=True)),
            Expression.tags.any(Tag.name.icontains(text, autoescape=True))))
    if scene_id: statement = statement.where(Expression.scenes.any(Scene.id == scene_id))
    if scene_path:
        statement = statement.where(Expression.scenes.any(or_(Scene.name == scene_path, Scene.name.startswith(scene_path + ' / ', autoescape=True))))
    if tag_id: statement = statement.where(Expression.tags.any(Tag.id == tag_id))
    if word_id: statement = statement.where(Expression.words.any(Word.id == word_id))
    total = db.scalar(select(func.count()).select_from(statement.subquery()))
    rows = db.scalars(statement.order_by(Expression.updated_at.desc()).limit(limit).offset(offset)).all()
    return {'items': [serialize(e, include_questions=True) for e in rows], 'total': total, 'limit': limit, 'offset': offset}

@router.get('/api/v1/expressions/{expression_id}')
def read_expression(expression_id: str, db=Depends(db_session)):
    return serialize(find_expression(db, expression_id))

@router.post('/api/v1/expressions/batch', status_code=201)
def create_expression_batch(payload: ExpressionBatchCreate, db=Depends(db_session)):
    owner = current_owner()
    request_key = sha256(payload.client_request_id.encode()).hexdigest()
    # The first row reserves the original ID in the same namespace as single saves.
    item_keys = [payload.client_request_id] + [f'batch:{request_key}:{i}' for i in range(1, len(payload.items))]
    item_digests = ':'.join(payload_hash(item) for item in payload.items)
    digest = sha256(f'ownwords.expressions.batch.v1:{item_digests}'.encode()).hexdigest()
    try:
        with db.begin():
            # Wait for concurrent SQLite writes before checking the idempotency keys.
            db.execute(text('BEGIN IMMEDIATE'))
            existing = {item.client_request_id: item for item in db.scalars(select(Expression).where(
                Expression.owner_id == owner, Expression.client_request_id.in_(item_keys),
            ))}
            if existing:
                if len(existing) != len(item_keys) or any(item.request_hash != digest for item in existing.values()):
                    problem(409, 'IDEMPOTENCY_CONFLICT', '同一保存请求的内容已变化，请重新发起保存')
                if any(item.deleted_at is not None for item in existing.values()):
                    problem(409, 'MATERIAL_DELETED', '这批表达中已有材料被删除，请重新发起保存')
                expressions = [existing[key] for key in item_keys]
            else:
                expressions = []
                for key, item in zip(item_keys, payload.items):
                    expression = Expression(owner_id=owner, client_request_id=key, request_hash=digest)
                    db.add(expression)
                    with db.no_autoflush:
                        apply_fields(db, expression, item)
                    expressions.append(expression)
    except IntegrityError:
        problem(409, 'SAVE_CONFLICT', '关联内容刚刚发生变化，请重试保存')
    return {'items': [serialize(expression) for expression in expressions]}

@router.post('/api/v1/expressions/bulk')
def change_expression_batch(payload: ExpressionBulkChange, db=Depends(db_session)):
    revisions = {item.id: item.revision for item in payload.items}
    statement = select(Expression).where(Expression.owner_id == current_owner(), Expression.id.in_(revisions)).options(
        defer(Expression.learning_support),
    )
    if payload.operation == 'delete':
        statement = statement.options(lazyload(Expression.scenes), lazyload(Expression.tags))
    else:
        other_relation = Expression.tags if payload.operation == 'scenes' else Expression.scenes
        statement = statement.options(lazyload(other_relation), lazyload(Expression.words), lazyload(Expression.sentences))
    try:
        with db.begin():
            db.execute(text('BEGIN IMMEDIATE'))
            expressions = db.scalars(statement).all()
            if len(expressions) != len(revisions) or (payload.operation != 'delete' and any(
                expression.deleted_at is not None for expression in expressions
            )):
                problem(404, 'NOT_FOUND', '部分表达不可用，请刷新后重新选择')
            if any(expression.deleted_at is None and expression.revision != revisions[expression.id]
                   for expression in expressions):
                problem(409, 'REVISION_CONFLICT', '部分表达已更新，请刷新后重新选择')
            if payload.operation == 'delete':
                soft_delete_expressions(db, expressions)
                count = len(expressions)
            else:
                count = adjust_expression_associations(db, expressions, payload.operation, payload.mode, payload.names)
    except StaleDataError:
        problem(409, 'REVISION_CONFLICT', '部分表达已更新，请刷新后重新选择')
    except IntegrityError:
        problem(409, 'SAVE_CONFLICT', '关联内容发生变化，请重试')
    return {'count': count}

@router.post('/api/v1/expressions', status_code=201)
def create_expression(payload: ExpressionCreate, db=Depends(db_session)):
    digest = payload_hash(payload)
    def existing_request():
        item = db.scalar(select(Expression).where(Expression.owner_id == current_owner(), Expression.client_request_id == payload.client_request_id))
        if item and item.request_hash != digest:
            problem(409, 'IDEMPOTENCY_CONFLICT', '同一保存请求的内容已变化，请重新发起保存')
        if item and item.deleted_at is not None:
            problem(409, 'MATERIAL_DELETED', '这份表达已被删除，请重新发起保存')
        return item
    existing = existing_request()
    if existing: return serialize(existing)
    expression = Expression(owner_id=current_owner(), client_request_id=payload.client_request_id, request_hash=digest)
    db.add(expression)
    with db.no_autoflush:
        apply_fields(db, expression, payload)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = existing_request()
        if existing: return serialize(existing)
        problem(409, 'SAVE_CONFLICT', '关联内容刚刚发生变化，请重试保存')
    return serialize(expression)

@router.put('/api/v1/expressions/{expression_id}')
def update_expression(expression_id: str, payload: ExpressionUpdate, db=Depends(db_session)):
    db.execute(text('BEGIN IMMEDIATE'))
    expression = find_expression(db, expression_id)
    if expression.revision != payload.expected_revision:
        problem(409, 'REVISION_CONFLICT', '这份材料已被更新，请重新载入后再编辑；当前输入仍保留')
    remember_expression_learning(db, expression)
    apply_fields(db, expression, payload)
    expression.updated_at = now()
    try:
        db.commit()
    except StaleDataError:
        db.rollback()
        problem(409, 'REVISION_CONFLICT', '材料同时发生了更新，请重新载入')
    except IntegrityError:
        db.rollback()
        problem(409, 'SAVE_CONFLICT', '关联内容发生变化，请重试')
    return serialize(expression)

@router.delete('/api/v1/expressions/{expression_id}', status_code=204)
def delete_expression(expression_id: str, db=Depends(db_session)):
    with db.begin():
        db.execute(text('BEGIN IMMEDIATE'))
        expression = db.scalar(select(Expression).where(
            Expression.id == expression_id, Expression.owner_id == current_owner(),
        ))
        if not expression:
            problem(404, 'NOT_FOUND', '找不到这份表达')
        soft_delete_expressions(db, [expression])
    return Response(status_code=204)

