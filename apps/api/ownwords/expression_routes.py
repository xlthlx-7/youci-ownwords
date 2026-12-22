"""Expression queries and writes; transaction boundaries remain endpoint-scoped."""
from hashlib import sha256
from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response
from sqlalchemy import select, func, or_, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import defer, lazyload, load_only, selectinload
from sqlalchemy.orm.exc import StaleDataError
from ownwords.dependencies import db_session
from ownwords.notebook import expression_notes, save_note
from ownwords.ownership import current_owner
from ownwords.models import Expression, Scene, Word, Tag, Sentence, TrainingUnit, OperationReceipt, now
from ownwords.schemas import ExpressionBatchCreate, ExpressionBulkChange, ExpressionCreate, ExpressionUpdate
from ownwords.expression_changes import adjust_expression_associations, soft_delete_expressions
from ownwords.services import problem, serialize, serialize_many, find_expression, payload_hash, apply_fields
from ownwords.link_service import confirm_links, expression_links, reconcile_examples
from ownwords.word_learning import remember_expression_learning

router = APIRouter()

@router.get('/api/v1/expressions')
def list_expressions(q: str = Query('', max_length=100), scene_id: str = '', word_id: str = '', tag_id: str = '', scene_path: str = Query('', max_length=40), unclassified: bool = False,
                     limit: int = Query(100, ge=1, le=100), offset: int = Query(0, ge=0),
                     preview: bool = False, db=Depends(db_session)):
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
    total = db.scalar(statement.with_only_columns(func.count(Expression.id)))
    page = statement.order_by(Expression.updated_at.desc(), Expression.id.desc()).limit(limit).offset(offset)
    if preview:
        rows = db.scalars(page.options(
            load_only(Expression.id, Expression.title, Expression.revision),
            lazyload(Expression.tags), lazyload(Expression.words),
            selectinload(Expression.sentences).load_only(Sentence.en),
            selectinload(Expression.scenes).load_only(Scene.name),
        ))
        items = [{'id': e.id, 'title': e.title, 'revision': e.revision,
                  'scenes': [{'id': s.id, 'name': s.name} for s in e.scenes],
                  'sentences': [{'en': s.en} for s in e.sentences]} for e in rows]
    else:
        items = serialize_many(db, db.scalars(page), include_questions=True)
    return {'items': items, 'total': total, 'limit': limit, 'offset': offset}

@router.get('/api/v1/expressions/{expression_id}')
def read_expression(expression_id: str, request: Request, db=Depends(db_session)):
    return single_result(db, find_expression(db, expression_id), request)


def single_result(db, expression, request, summary=None):
    enabled = request.state.settings.links_enabled(current_owner())
    result = serialize(expression, include_units=enabled)
    if enabled:
        result['confirmed_links'] = expression_links(db, expression.id)
        if request.state.settings.scene_library_enabled(current_owner()):
            notes = expression_notes(db, expression.id)
            if notes:
                result['notebook_phrases'] = notes
        if expression.optional_chunks:
            result['optional_chunks'] = expression.optional_chunks
        if summary is not None:
            result['link_summary'] = {k: v for k, v in summary.items() if k != 'confirmation'}
            if 'confirmation' in summary:
                result['confirmation'] = summary['confirmation']
    return result

@router.post('/api/v1/expressions/batch', status_code=201)
def create_expression_batch(payload: ExpressionBatchCreate, request: Request, db=Depends(db_session)):
    owner = current_owner()
    selected = any(item.confirmed_links for item in payload.items)
    if selected and not request.state.settings.links_enabled(owner):
        problem(403, 'LINKS_DISABLED', '用法确认暂未开启，请移除选择后仅保存表达')
    summaries = []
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
                if selected:
                    receipt = db.get(OperationReceipt, (owner, 'expression.batch', payload.client_request_id))
                    if not receipt or receipt.request_hash != digest:
                        problem(409, 'SAVE_CONFLICT', '批次确认记录不存在，请重新载入')
                    summaries = receipt.result['summaries']
            else:
                expressions = []
                for key, item in zip(item_keys, payload.items):
                    expression = Expression(owner_id=owner, client_request_id=key, request_hash=digest)
                    db.add(expression)
                    with db.no_autoflush:
                        apply_fields(db, expression, item)
                    save_note(db,expression,item)
                    expressions.append(expression)
                    if selected:
                        summaries.append(confirm_links(db, expression, item.confirmed_links)
                                         if item.confirmed_links else None)
                if selected:
                    db.add(OperationReceipt(owner_id=owner, operation='expression.batch',
                        client_request_id=payload.client_request_id, request_hash=digest,
                        result={'summaries': summaries}))
    except IntegrityError:
        problem(409, 'SAVE_CONFLICT', '关联内容刚刚发生变化，请重试保存')
    items = serialize_many(db, expressions, include_units=selected)
    for item, summary in zip(items, summaries):
        if summary:
            item['link_summary'] = summary
            item['confirmed_links'] = expression_links(db,item['id'])
    return {'items': items}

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

def save_single(db, request, payload, expression_id=None):
    owner = current_owner()
    if payload.confirmed_links and not request.state.settings.links_enabled(owner):
        problem(403, 'LINKS_DISABLED', '用法确认暂未开启，仍可仅保存表达')
    if payload.confirmed_links and not payload.client_request_id:
        problem(422, 'REQUEST_ID_REQUIRED', '请提供本次保存的请求编号')
    digest = payload_hash(payload)
    operation = 'expression.update' if expression_id else 'expression.create'
    if expression_id:
        digest = sha256(f'{expression_id}:{payload.expected_revision}:{digest}'.encode()).hexdigest()

    try:
        with db.begin():
            db.execute(text('BEGIN IMMEDIATE'))
            receipt = (db.get(OperationReceipt, (owner, operation, payload.client_request_id))
                       if payload.client_request_id else None)
            if receipt:
                if receipt.request_hash != digest:
                    problem(409, 'IDEMPOTENCY_CONFLICT', '同一保存请求的内容已变化，请重新发起保存')
                saved = find_expression(db, receipt.result['expression_id'])
                return single_result(db, saved, request, receipt.result['summary'])

            existing_units = set()
            replaced = set()
            if expression_id:
                expression = find_expression(db, expression_id)
                if expression.revision != payload.expected_revision:
                    problem(409, 'REVISION_CONFLICT', '材料已被更新，请重新载入后再编辑；当前输入仍保留')
                if payload.replace_example_ids:
                    # Only the evidence the user picked on this expression can move.
                    # Never transfer a link's review progress to a new purpose.
                    replaced = set(payload.replace_example_ids)
                    current = [link for link in expression_links(db, expression_id)
                               if link['example_id'] in replaced]
                    if (len(current) != len(replaced)
                            or len({(link['scene'], link['intent_zh']) for link in current}) != 1):
                        problem(409, 'EXAMPLE_CHANGED', '原句的归类已变化，请重新打开这份表达')
                remember_expression_learning(db, expression)
                if payload.confirmed_links:
                    existing_units = set(db.scalars(select(TrainingUnit.id).filter_by(
                        owner_id=owner, expression_id=expression_id, kind='sentence', active=True)))
            else:
                existing = db.scalar(select(Expression).filter_by(
                    owner_id=owner, client_request_id=payload.client_request_id))
                if existing:
                    if existing.request_hash != digest:
                        problem(409, 'IDEMPOTENCY_CONFLICT', '同一保存请求的内容已变化，请重新发起保存')
                    if existing.deleted_at is not None:
                        problem(409, 'MATERIAL_DELETED', '这份表达已被删除，请重新发起保存')
                    return single_result(db, existing, request)
                expression = Expression(owner_id=owner, client_request_id=payload.client_request_id,
                                        request_hash=digest)
                db.add(expression)
            with db.no_autoflush:
                apply_fields(db, expression, payload)
            if expression_id:
                expression.updated_at = now()
            db.flush()
            summary = None
            if payload.confirmed_links:
                summary = confirm_links(db, expression, payload.confirmed_links, existing_units,
                                        assignment=payload.classification)
            if expression_id:
                if replaced:
                    replaced.difference_update(i['example_id'] for i in summary['confirmation']['items'])
                reconcile_examples(db, [expression.id], replaced=replaced)
            save_note(db,expression,payload)
            if payload.confirmed_links or (expression_id and payload.client_request_id):
                db.add(OperationReceipt(owner_id=owner, operation=operation,
                    client_request_id=payload.client_request_id, request_hash=digest,
                    result={'expression_id': expression.id, 'summary': summary}))
    except StaleDataError:
        problem(409, 'REVISION_CONFLICT', '材料同时发生了更新，请重新载入')
    except IntegrityError:
        problem(409, 'SAVE_CONFLICT', '关联内容刚刚发生变化，请重试保存')
    if summary is not None:
        # Join tables have no insertion order. Read the same projection as GET/replay.
        db.expire(expression, ['scenes', 'tags', 'words'])
    return single_result(db, expression, request, summary)


@router.post('/api/v1/expressions', status_code=201)
def create_expression(payload: ExpressionCreate, request: Request, db=Depends(db_session)):
    return save_single(db, request, payload)


@router.put('/api/v1/expressions/{expression_id}')
def update_expression(expression_id: str, payload: ExpressionUpdate, request: Request, db=Depends(db_session)):
    return save_single(db, request, payload, expression_id)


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

