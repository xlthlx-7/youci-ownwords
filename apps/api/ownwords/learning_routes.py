"""Owner-scoped new-word operations, isolated from the existing review 'new' queue."""

from typing import Literal

from fastapi import APIRouter
from pydantic import Field, field_validator
from sqlalchemy.exc import IntegrityError

from ownwords import learning_groups as groups
from ownwords import review_routes
from ownwords.db import uses_learning
from ownwords.group_routes import GroupSession, once
from ownwords.scenes import path_parts
from ownwords.scene_catalog import is_mode
from ownwords.schemas import SingleExpressionFields
from ownwords.services import problem
from ownwords.training_schemas import Prepare

router = APIRouter(prefix="/api/v1/learning/groups")


class Start(Prepare):
    bank_id: str | None = Field(default=None, min_length=1, max_length=36)
    previous_group_id: str | None = Field(default=None, min_length=1, max_length=36)
    order: Literal["ordered", "random"] | None = None
    scene: str | None = Field(default=None, max_length=40)

    @field_validator("scene")
    @classmethod
    def normalize_scene(cls, value):
        if not value:
            return value
        path = " / ".join(path_parts(value))
        if is_mode(path):
            if " / " in path:
                raise ValueError("请选择实际场景")
            return ""
        return path


class End(Prepare):
    action: Literal["end"] = "end"
    revision: int = Field(strict=True, ge=1)


class Step(Prepare):
    item_id: str = Field(min_length=1, max_length=36)
    revision: int = Field(strict=True, ge=1)
    action: Literal["skip", "next"]


class Confirm(Prepare):
    item_id: str = Field(min_length=1, max_length=36)
    revision: int = Field(strict=True, ge=1)
    action: Literal["confirm"] = "confirm"
    practice_now: bool = Field(strict=True)
    expression: SingleExpressionFields


def check(db):
    if not uses_learning(db):
        problem(403, "LEARNING_DISABLED", "新词分组暂未开放")


@router.post("")
def start(payload: Start, db: GroupSession):
    check(db)
    at = review_routes.now()
    ref = once(db, "learn.start", payload, None, lambda: groups.create(db, payload, at))
    if not ref["id"]:
        return {"group": None, "reason": "no_candidates"}
    return {"group": groups.snapshot(db, groups.find(db, ref["id"]), at)}


@router.get("/{gid}")
def get(gid: str, db: GroupSession):
    check(db)
    return groups.snapshot(db, groups.find(db, gid), review_routes.now())


def change(db, gid, payload):
    check(db)
    at = review_routes.now()
    group = groups.find(db, gid)
    try:
        ref = once(db, "learn.advance", payload, gid, lambda: groups.advance(db, group, payload, at))
    except IntegrityError:
        problem(409, "SAVE_CONFLICT", "这项用法刚刚发生变化，请同步进度")
    snapshot = groups.snapshot(db, group, at)
    if "confirmation" in ref:
        snapshot["confirmation"] = ref["confirmation"]
    return snapshot


@router.post("/{gid}/step")
def step(gid: str, payload: Step, db: GroupSession):
    return change(db, gid, payload)


@router.post("/{gid}/confirm")
def confirm(gid: str, payload: Confirm, db: GroupSession):
    return change(db, gid, payload)


@router.post("/{gid}/end")
def end(gid: str, payload: End, db: GroupSession):
    return change(db, gid, payload)
