"""Update a whole situation without replacing a learner's evidence or scheduling IDs."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, select, text, update
from sqlalchemy.orm import Session

from ownwords.dependencies import db_session
from ownwords.intent_resolution import (
    conflict,
    normalized,
    reference,
    register,
    require_intent,
    require_scene,
    scene_version,
)
from ownwords.models import (
    Expression,
    ExpressionScene,
    ReviewGroup,
    ReviewGroupIntentScope,
    SceneChunkLink,
    SceneIntent,
    SceneIntentTerm,
    now,
)
from ownwords.ownership import current_owner
from ownwords.scene_library import valid
from ownwords.notebook import phrases
from ownwords.models import NotebookPhrase
from ownwords.scenes import commit
from ownwords.services import problem

router = APIRouter(prefix="/api/v1/scene-library")


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    ref_version: str = Field(min_length=64, max_length=64)


class Pin(Change):
    action: Literal["pin"]
    pinned: bool = Field(strict=True)


class Rename(Change):
    action: Literal["rename"]
    label: str = Field(min_length=2, max_length=24)


class Move(Change):
    action: Literal["move"]
    scene_id: str = Field(min_length=1, max_length=36)
    scene_version: str = Field(min_length=64, max_length=64)


def check_names(db, note, dest, keys):
    owner = current_owner()
    for model, name, iid in (
        (SceneIntent, SceneIntent.normalized_label, SceneIntent.id),
        (SceneIntentTerm, SceneIntentTerm.normalized_term, SceneIntentTerm.intent_id),
    ):
        if db.scalar(
            select(iid)
            .where(model.owner_id == owner, model.scene_id == dest, iid != note.id, name.in_(keys))
            .limit(1)
        ):
            conflict()


def relocate(db, note, dest, expressions):
    owner, sid = current_owner(), note.scene_id
    if dest == sid:
        return
    term = SceneIntentTerm
    keys = set(db.scalars(select(term.normalized_term).filter_by(owner_id=owner, intent_id=note.id)))
    check_names(db, note, dest, keys | {note.normalized_label})

    # A single expression may also support other notes in the source folder.
    other = set(
        db.scalars(
            valid(sid)
            .with_only_columns(Expression.id)
            .where(SceneChunkLink.intent_id != note.id, Expression.id.in_(expressions))
        )
    )
    other.update(
        db.scalars(
            phrases(sid)
            .with_only_columns(Expression.id)
            .where(NotebookPhrase.intent_id != note.id, Expression.id.in_(expressions))
        )
    )
    present = set(
        db.scalars(
            select(ExpressionScene.expression_id).where(
                ExpressionScene.scene_id == dest, ExpressionScene.expression_id.in_(expressions)
            )
        )
    )
    db.add_all(ExpressionScene(expression_id=eid, scene_id=dest) for eid in expressions - present)
    db.execute(
        delete(ExpressionScene).where(
            ExpressionScene.scene_id == sid, ExpressionScene.expression_id.in_(expressions - other)
        )
    )

    # Both sides of composite FKs include scene_id. Defer their checks to this
    # transaction's commit. Only groups explicitly bound to this note follow it.
    db.execute(text("PRAGMA defer_foreign_keys=ON"))
    scope = ReviewGroupIntentScope
    groups = select(scope.group_id).filter_by(owner_id=owner, scene_id=sid, intent_id=note.id)
    db.execute(
        update(ReviewGroup)
        .where(ReviewGroup.owner_id == owner, ReviewGroup.id.in_(groups))
        .values(scene_id=dest)
    )
    for model in (scope, term, NotebookPhrase):
        db.execute(
            update(model).filter_by(owner_id=owner, scene_id=sid, intent_id=note.id).values(scene_id=dest)
        )
    note.scene_id = dest


@router.patch("/scenes/{sid}/intents/{iid}")
def change_note(
    sid: str, iid: str, payload: Pin | Rename | Move, db: Annotated[Session, Depends(db_session)]
):
    owner = current_owner()
    if not db.info["settings"].scene_library_enabled(owner):
        problem(403, "SCENE_LIBRARY_DISABLED", "场景库暂未开放")
    db.execute(text("BEGIN IMMEDIATE"))
    scene = require_scene(db, sid)
    note = require_intent(db, scene, iid)
    if reference(scene, note)["ref_version"] != payload.ref_version:
        problem(409, "INTENT_STALE", "情景已经变化，请刷新后再操作")
    expressions = set(
        db.scalars(valid(sid).with_only_columns(Expression.id).where(SceneChunkLink.intent_id == iid))
    )
    expressions.update(db.scalars(phrases(sid, iid).with_only_columns(Expression.id)))
    if not expressions:
        problem(404, "INTENT_EMPTY", "这个情景已没有有效表达")
    if isinstance(payload, Pin):
        note.pinned_at = (note.pinned_at or now()) if payload.pinned else None
    else:
        if isinstance(payload, Move):
            dest = require_scene(db, payload.scene_id)
            if scene_version(dest) != payload.scene_version:
                problem(409, "SCENE_CHANGED", "目标文件夹已变化，请重新选择")
            relocate(db, note, dest.id, expressions)
        else:
            label = " ".join(payload.label.split())
            key = normalized(label)
            if len(label) < 2:
                problem(422, "INVALID_LABEL", "情景名称至少需要两个字符")
            check_names(db, note, sid, {key})
            # Promoting the note's own alias must leave exactly one title.
            db.execute(
                delete(SceneIntentTerm)
                .filter_by(owner_id=owner, scene_id=sid, intent_id=iid)
                .where((SceneIntentTerm.kind == "title") | (SceneIntentTerm.normalized_term == key))
            )
            note.label_zh, note.normalized_label = label, key
            register(db, note, label, "title")
        db.execute(
            update(SceneChunkLink)
            .filter_by(owner_id=owner, intent_id=iid)
            .values(scene_id=note.scene_id, revision=SceneChunkLink.revision + 1)
        )
        db.execute(
            update(Expression)
            .where(Expression.owner_id == owner, Expression.id.in_(expressions))
            .values(revision=Expression.revision + 1)
        )
    commit(db)
    return {"id": iid, "scene_id": note.scene_id, "pinned": bool(note.pinned_at)}
