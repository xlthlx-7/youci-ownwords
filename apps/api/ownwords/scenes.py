from ownwords.ownership import current_owner
"""Manage path-based scene trees without changing material associations."""
import hashlib
import json
from uuid import uuid4
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, func, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.exc import StaleDataError

from ownwords.models import Scene, Expression, ExpressionScene, Tag, ExpressionTag
from ownwords.services import problem

router = APIRouter(prefix='/api/v1/scenes', tags=['scenes'])


def session(request: Request):
    with request.app.state.session_factory() as db:
        yield db


def path_parts(path: str) -> list[str]:
    parts = [part.strip() for part in path.replace('／', '/').split('/')]
    if not all(parts) or len(parts) > 2 or len(' / '.join(parts)) > 40:
        problem(422, 'INVALID_SCENE_PATH', '场景最多两层，完整路径不超过40字符，每级名称不能为空')
    return parts


def prefixes(path: str):
    parts = path.split(' / ')
    return [' / '.join(parts[:i]) for i in range(1, len(parts) + 1)]


def version(rows):
    return hashlib.sha256(json.dumps(sorted((s.id, s.name) for s in rows), ensure_ascii=False).encode()).hexdigest()


class SceneChange(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=40)
    parent_path: str = Field(default='', max_length=40)
    expected_version: str = Field(min_length=64, max_length=64)


class SceneMove(SceneChange):
    source_path: str = Field(min_length=1, max_length=40)


def load_tree(db, expected_version):
    # Serialize category writes before checking the tree version (SQLite local mode).
    db.execute(text('BEGIN IMMEDIATE'))
    rows = list(db.scalars(select(Scene).where(Scene.owner_id == current_owner())))
    if version(rows) != expected_version:
        problem(409, 'SCENE_TREE_CHANGED', '分类已发生变化，请重新载入分类后再保存')
    return rows


def destination(payload, rows):
    if '/' in payload.name or '／' in payload.name:
        problem(422, 'INVALID_SCENE_NAME', '分类名称只填写当前一级，上级请在下拉框中选择')
    parent = ' / '.join(path_parts(payload.parent_path)) if payload.parent_path else ''
    known = {p for s in rows for p in prefixes(s.name)}
    if parent and parent not in known:
        problem(409, 'PARENT_NOT_FOUND', '所选上级已不存在，请重新选择')
    target = (parent + ' / ' if parent else '') + payload.name
    path_parts(target)
    return target


def ensure_paths(db, rows, path):
    existing = {s.normalized_name for s in rows}
    for name in prefixes(path):
        if name.casefold() not in existing:
            db.add(Scene(owner_id=current_owner(), name=name, normalized_name=name.casefold()))
            existing.add(name.casefold())


def commit(db):
    try:
        db.commit()
    except (IntegrityError, StaleDataError):
        db.rollback()
        problem(409, 'SCENE_CONFLICT', '分类或材料刚刚发生变化，请重新载入后再试')


@router.get('')
def list_scenes(db=Depends(session)):
    rows = list(db.scalars(select(Scene).where(Scene.owner_id == current_owner()).order_by(Scene.name)))
    active = (Expression.owner_id == current_owner(), Expression.deleted_at.is_(None))
    counts = dict(db.execute(select(ExpressionScene.scene_id, func.count(ExpressionScene.expression_id))
        .join(Expression, Expression.id == ExpressionScene.expression_id)
        .where(*active).group_by(ExpressionScene.scene_id)).all())
    pairs=db.execute(select(ExpressionScene.scene_id,Tag.id,Tag.name).join(Expression,Expression.id==ExpressionScene.expression_id)
        .join(ExpressionTag,ExpressionTag.expression_id==Expression.id).join(Tag,Tag.id==ExpressionTag.tag_id)
        .where(*active,Tag.owner_id==current_owner())).all()
    unclassified_count = db.scalar(select(func.count()).select_from(Expression).where(*active, ~Expression.scenes.any()))
    tags={}
    for sid,tid,name in pairs: tags.setdefault(sid,{})[tid]={'id':tid,'name':name}
    return {'items': [{'id': s.id, 'name': s.name, 'expression_count': counts.get(s.id, 0), 'tags':list(tags.get(s.id,{}).values())} for s in rows],
            'version': version(rows), 'unclassified_count': unclassified_count}


@router.post('', status_code=201)
def create_scene(payload: SceneChange, db=Depends(session)):
    rows = load_tree(db, payload.expected_version)
    target = destination(payload, rows)
    if any(p.casefold() == target.casefold() for s in rows for p in prefixes(s.name)):
        problem(409, 'SCENE_EXISTS', '同一上级下已有这个分类，请使用其他名称')
    ensure_paths(db, rows, target)
    commit(db)
    return {'path': target}


@router.patch('')
def change_scene(payload: SceneMove, db=Depends(session)):
    rows = load_tree(db, payload.expected_version)
    source = ' / '.join(path_parts(payload.source_path))
    affected = [s for s in rows if s.name == source or s.name.startswith(source + ' / ')]
    if not affected:
        problem(404, 'SCENE_NOT_FOUND', '找不到这个分类，请重新载入')
    target = destination(payload, rows)
    if target.startswith(source + ' / '):
        problem(422, 'SCENE_CYCLE', '不能把分类移到自身或自己的下级中')
    changes = {s.id: target + s.name[len(source):] for s in affected}
    for path in changes.values():
        path_parts(path)
    occupied = {p.casefold() for s in rows if s.id not in changes for p in prefixes(s.name)}
    if target != source and any(path.casefold() in occupied for path in changes.values()):
        problem(409, 'SCENE_EXISTS', '目标位置已有同名分类，请选择其他名称或上级')
    if target == source:
        return {'path': target}
    # Preserve implicit ancestors when their last child moves away.
    old_parents = prefixes(source)[:-1]
    expressions = db.scalars(select(Expression).where(Expression.owner_id == current_owner(), Expression.deleted_at.is_(None),
        Expression.scenes.any(Scene.id.in_(changes)))).all()
    for expression in expressions:
        expression.revision += 1  # Prevent a stale material editor restoring the old paths.
    # Temporary unique names allow a case-only rename without transient uniqueness conflicts.
    for scene in affected:
        scene.normalized_name = str(uuid4())
    db.flush()
    for scene in affected:
        scene.name = changes[scene.id]
        scene.normalized_name = scene.name.casefold()
    db.flush()
    current = list(db.scalars(select(Scene).where(Scene.owner_id == current_owner())))
    for parent in old_parents:
        ensure_paths(db, current, parent)
        db.flush()
        current = list(db.scalars(select(Scene).where(Scene.owner_id == current_owner())))
    ensure_paths(db, current, target)
    commit(db)
    return {'path': target}
