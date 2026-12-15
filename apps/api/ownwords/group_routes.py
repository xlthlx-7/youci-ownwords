"""Short serialized group transitions. Receipts point to the live snapshot."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import Field
from sqlalchemy import text, update
from sqlalchemy.orm import Session

from ownwords import review_groups as groups
from ownwords import review_routes
from ownwords.db import uses_learning
from ownwords.link_questions import digest
from ownwords.link_routes import enabled
from ownwords.link_service import initialize_progress
from ownwords.models import OperationReceipt, ReviewPreference
from ownwords.ownership import current_owner
from ownwords.review_policy import study_day
from ownwords.services import problem
from ownwords.training_schemas import Prepare

router = APIRouter(prefix="/api/v1/review")


class StartGroup(Prepare):
    intent_id: str | None = Field(default=None, min_length=1, max_length=36, exclude_if=lambda v: v is None)
    direct_only: bool = Field(default=False, strict=True, exclude_if=lambda v: not v)
    bank_id: str | None = Field(default=None, min_length=1, max_length=36)
    mode: Literal["new", "review", "mixed"] | None = None
    scene_id: str | None = Field(default=None, min_length=1, max_length=36)
    previous_group_id: str | None = Field(default=None, min_length=1, max_length=36)
    allow_early: bool = Field(default=False, strict=True)


class Size(Prepare):
    group_size: int = Field(strict=True, ge=3, le=10)


def transaction(db: Annotated[Session, Depends(enabled)]):
    if not db.info["settings"].groups_enabled(current_owner()):
        problem(403, "GROUPS_DISABLED", "分组复习暂未开放")
    with db.begin():
        db.execute(text("BEGIN IMMEDIATE"))
        initialize_progress(db, current_owner())
        yield db


GroupSession = Annotated[Session, Depends(transaction)]


def once(db, op, payload, entity, fn):
    key = (current_owner(), op, payload.client_request_id)
    fingerprint = digest([entity, payload.model_dump()])
    receipt = db.get(OperationReceipt, key)
    if receipt:
        if receipt.request_hash != fingerprint:
            problem(409, "REQUEST_CONFLICT", "同一请求的内容已变化")
        return receipt.result
    result = fn()
    db.add(
        OperationReceipt(
            owner_id=key[0], operation=op, client_request_id=key[2], request_hash=fingerprint, result=result
        )
    )
    db.flush()
    return result


@router.get("/home")
def home(db: GroupSession, scene_id: str | None = None):
    at = review_routes.now()
    active = groups.active(db, at)
    from ownwords import learning_groups
    learning = learning_groups.active(db, at) if uses_learning(db) else None
    return dict(
        learning_enabled=uses_learning(db),
        learning=learning_groups.snapshot(db, learning, at, brief=True) if learning else None,
        group_size=groups.size(db),
        active=groups.snapshot(db, active, at, brief=True) if active else None,
        recent=groups.recent_expressions(db),
        **groups.home_scopes(db, study_day(at), scene_id),
    )


@router.get("/summary")
def summary(db: GroupSession, scene_id: str | None = None, intent_id: str | None = None):
    at = review_routes.now()
    choices = groups.scenes(db)
    selected = groups.scope(db, scene_id, iid=intent_id)
    active = groups.active(db, at)
    return dict(
        scene_id=scene_id,
        **({"intent_id":intent_id} if intent_id else {}),
        scenes=choices,
        group_size=groups.size(db),
        active=groups.snapshot(db, active, at, brief=True) if active else None,
        **groups.summary(db, selected, study_day(at)),
    )


@router.put("/preferences")
def preferences(payload: Size, db: GroupSession):
    def save():
        # Leave the consent revision untouched: a size change cannot cancel a running evaluation.
        owner = current_owner()
        changed = db.execute(
            update(ReviewPreference)
            .where(ReviewPreference.owner_id == owner)
            .values(group_size=payload.group_size)
        )
        if not changed.rowcount:
            db.add(ReviewPreference(owner_id=owner, group_size=payload.group_size))
        return {"group_size": payload.group_size}

    return once(db, "review.size", payload, None, save)


@router.post("/groups")
def start(payload: StartGroup, db: GroupSession):
    at = review_routes.now()
    ref = once(db, "review.group", payload, None, lambda: groups.create_group(db, payload, at))
    if ref["id"]:
        return {"group": groups.snapshot(db, groups.find(db, ref["id"]), at)}
    return dict(
        group=None,
        reason="no_candidates",
        **({"intent_id":ref["intent_id"]} if ref.get("intent_id") else {}),
        **groups.summary(
            db, groups.scope(db, ref["scene_id"], ref.get("bank_id"), existing=True,
                             iid=ref.get("intent_id"),direct=ref.get("direct_only",False)),
            study_day(at), ref.get("mode", "mixed")
        ),
    )


@router.get("/groups/{group_id}")
def read(group_id: str, db: GroupSession):
    return groups.snapshot(db, groups.find(db, group_id), review_routes.now())


@router.post("/groups/{group_id}/end")
def end(group_id: str, payload: Prepare, db: GroupSession):
    at = review_routes.now()
    g = groups.find(db, group_id)

    def finish():
        groups.refresh(db, g, at)
        if g.status in ("active", "completed"):
            g.status = "ended"
            g.ended_at = at
        return {"id": g.id}

    once(db, "review.end", payload, group_id, finish)
    return groups.snapshot(db, g, at)
