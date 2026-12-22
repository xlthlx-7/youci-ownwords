"""Read-only, account-local projections of personal expressions and confirmed uses."""

import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from itertools import chain
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, literal, select, text
from sqlalchemy.orm import Session

from ownwords import review_groups, review_routes
from ownwords.dependencies import db_session
from ownwords.intent_resolution import (
    fingerprint,
    normalized,
    reference,
    require_intent,
    require_scene,
    scene_version,
)
from ownwords.link_routes import valid_examples
from ownwords.models import (
    ChunkSense,
    Expression,
    ExpressionScene,
    LinkExample,
    ReviewGroup,
    ReviewGroupIntentScope,
    Scene,
    SceneIntent,
    SceneIntentTerm,
    TrainingUnit,
    Word,
)
from ownwords.models import SceneChunkLink as Link
from ownwords.notebook import phrases, progress
from ownwords.models import NotebookPhrase, NotebookJob
from ownwords.ownership import current_owner
from ownwords.review_policy import study_day
from ownwords.scene_catalog import CATALOG, display_path
from ownwords.services import problem

router = APIRouter(prefix="/api/v1/scene-library")


def reading(request: Request, db: Annotated[Session, Depends(db_session)]):
    db.info["settings"] = request.state.settings
    if not db.info["settings"].scene_library_enabled(current_owner()):
        problem(403, "SCENE_LIBRARY_DISABLED", "场景库暂未开放")
    # SQLite's legacy transaction mode doesn't begin a snapshot on SELECT alone.
    db.execute(text("BEGIN"))
    return db


Reader = Annotated[Session, Depends(reading)]
Limit = Annotated[int, Query(ge=1, le=50)]
Cursor = Annotated[str | None, Query(max_length=96)]


def page(rows, limit, cursor, scope, key):
    """Bind the boundary to an owner, filter and last ordered entity. Never echo search text."""

    def marker(pos, item):
        return str(pos) + "." + fingerprint(current_owner(), scope, pos, key(item))

    start = 0
    if cursor:
        raw, _, _ = cursor.partition(".")
        if not raw.isdecimal() or not (0 < int(raw) <= len(rows)):
            problem(422, "INVALID_CURSOR", "列表已变化，请重新打开")
        start = int(raw)
        if marker(start, rows[start - 1]) != cursor:
            problem(422, "INVALID_CURSOR", "列表已变化，请重新打开")
    batch = rows[start : start + limit]
    end = start + len(batch)
    return batch, (marker(end, batch[-1]) if end < len(rows) else None)


def valid(sid=None, ids=None):
    if ids is None:
        ids = select(Link.id).where(Link.owner_id == current_owner())
        if sid is not None:
            ids = ids.where(Link.scene_id == sid)
    return (
        valid_examples(ids)
        .select_from(LinkExample)
        .where(Link.owner_id == current_owner(), TrainingUnit.owner_id == current_owner())
    )


def membership():
    return (
        select(Scene.id, Scene.name, Expression.id, Expression.updated_at)
        .select_from(ExpressionScene)
        .join(Scene, Scene.id == ExpressionScene.scene_id)
        .join(Expression, Expression.id == ExpressionScene.expression_id)
        .where(
            Expression.owner_id == current_owner(),
            Expression.deleted_at.is_(None),
            Scene.owner_id == current_owner(),
            Scene.deleted_at.is_(None),
        )
    )


@dataclass
class Counts:
    expressions: set = field(default_factory=set)
    confirmed: set = field(default_factory=set)
    intents: set = field(default_factory=set)
    senses: set = field(default_factory=set)
    links: set = field(default_factory=set)
    pending: set = field(default_factory=set)
    due: set = field(default_factory=set)
    next_due_on: date | None = None

    def include(self, row, available, day):
        self.confirmed.add(row.eid)
        self.intents.add(row.intent_id)
        self.senses.add(row.sense_id)
        if not row.link_id:
            return
        self.links.add(row.link_id)
        if row.status == "active" and row.due_on > day:
            if not self.next_due_on or row.due_on < self.next_due_on:
                self.next_due_on = row.due_on
        elif row.link_id in available:
            (self.pending if row.status == "pending" else self.due).add(row.link_id)

    def result(self):
        return {
            "expressions": len(self.expressions),
            "intents": len(self.intents),
            "senses": len(self.senses),
            "links": len(self.links),
            "saved": len(self.expressions - self.confirmed),
            "due": len(self.due),
            "pending": len(self.pending),
            "next_due_on": self.next_due_on,
        }


class Index:
    """Only carry distinct keys, dates and state. Load language after choosing a page."""

    def __init__(self, db, sid=None, iid=None):
        self.day = study_day(review_routes.now())
        self.scenes = defaultdict(Counts)
        self.by_intent = defaultdict(Counts)
        self.categories = defaultdict(Counts)
        self.names, self.latest, self.roots = {}, {}, {}
        all_links = (
            valid(sid)
            .with_only_columns(
                Link.scene_id,
                Link.id.label("link_id"),
                Link.intent_id,
                Link.sense_id,
                Link.status,
                Link.due_on,
                Expression.id.label("eid"),
            )
            .distinct()
        )
        pool = review_groups.candidates(None, self.day).with_only_columns(Link.id)
        expr = membership()
        if sid:
            expr = expr.where(Scene.id == sid)
            pool = pool.where(Link.scene_id == sid)
        if iid:
            # A single intent can be tiny even if its parent scene has thousands of examples.
            pool = pool.where(Link.intent_id == iid)
            all_links = all_links.where(Link.intent_id == iid)
        for scene_id, name, eid, updated in () if iid else db.execute(expr):
            root = display_path(name).partition(" / ")[0]
            k = root.casefold()
            self.names[scene_id] = name
            self.roots[scene_id] = k
            self.scenes[scene_id].expressions.add(eid)
            self.categories[k].expressions.add(eid)
            self.latest[k] = max(self.latest.get(k, updated), updated)
        available = set(db.scalars(pool.distinct()))

        citations = phrases(sid, iid).add_columns(literal(None).label("link_id"))

        for row in chain(db.execute(all_links), db.execute(citations)):
            if not iid:
                self.scenes[row.scene_id].include(row, available, self.day)
                self.categories[self.roots[row.scene_id]].include(row, available, self.day)
            counts = self.by_intent[row.intent_id]
            counts.expressions.add(row.eid)
            counts.include(row, available, self.day)


def active_scope(db, day):
    """Same read snapshot as the counts. Group expiry/repair happens on actual resume."""
    scope = (
        db.execute(
            select(
                ReviewGroup.id,
                ReviewGroup.scene_id,
                ReviewGroup.bank_id,
                ReviewGroup.mode,
                ReviewGroup.direct_only,
                ReviewGroupIntentScope.intent_id,
            )
            .outerjoin(ReviewGroupIntentScope, ReviewGroupIntentScope.group_id == ReviewGroup.id)
            .where(
                ReviewGroup.owner_id == current_owner(),
                ReviewGroup.study_day == day,
                ReviewGroup.status == "active",
            )
        )
        .mappings()
        .first()
    )
    return dict(scope) if scope else None


def scene_info(scene):
    return {
        "id": scene.id,
        "name": scene.name,
        "display_name": display_path(scene.name),
        "scene_version": scene_version(scene),
    }


@router.get("/overview")
def overview(
    db: Reader,
    category_id: str | None = None,
    folders: bool = False,
    category: Annotated[str | None, Query(max_length=40)] = None,
    limit: Limit = 20,
    cursor: Cursor = None,
):
    index = Index(db)
    roots = {
        s.normalized_name: s
        for s in db.scalars(
            select(Scene).where(
                Scene.owner_id == current_owner(), Scene.deleted_at.is_(None), ~Scene.name.contains(" / ")
            )
        )
    }
    if folders:
        for sid, name in db.execute(
            select(Scene.id, Scene.name).filter_by(owner_id=current_owner(), deleted_at=None)
        ):
            key = display_path(name).partition(" / ")[0].casefold()
            index.names[sid], index.roots[sid] = name, key
            index.categories.setdefault(key, Counts())
    labels, representatives = {}, {}
    for sid, name in index.names.items():
        key = index.roots[sid]
        labels[key] = display_path(name).partition(" / ")[0]
        representatives[key] = min(sid, representatives.get(key, sid))
    categories = []
    for key, counts in index.categories.items():
        parent = roots.get(key)
        if not parent:
            parent = next((s for s in roots.values() if display_path(s.name).casefold() == key), None)
        categories.append(
            {
                "id": parent.id if parent else representatives[key],
                "name": display_path(parent.name) if parent else labels[key],
                "counts": counts.result(),
                **(
                    {
                        "path": parent.name
                        if parent
                        else index.names[representatives[key]].partition(" / ")[0],
                        "virtual": parent is None,
                        "color": parent.folder_color if parent else None,
                    }
                    if folders
                    else {}
                ),
            }
        )
    categories.sort(
        key=lambda r: (
            -r["counts"]["expressions"],
            -index.latest[r["name"].casefold()].timestamp() if r["counts"]["expressions"] else 0,
            r["name"].casefold(),
        )
    )
    if folders:
        order = {
            name: i
            for i, name in enumerate(["工作", "日常", "旅行", "学习", "社交", "兴趣", *CATALOG["extra"]])
        }
        categories.sort(key=lambda r: (order.get(r["name"], 100), r["name"].casefold()))
    if category_id:
        category = require_scene(db, category_id).name.partition(" / ")[0]
    selected = display_path(category or "").casefold()
    choice = next((c for c in categories if c["name"].casefold() == selected), None)
    if not choice and categories:
        choice = categories[0]
    rows = []
    if choice:
        selected = choice["name"].casefold()
        names = {v.casefold() for v in index.names.values()}
        for sid, name in index.names.items():
            if index.roots[sid] != selected:
                continue
            label = display_path(name)
            if name != label and label.casefold() in names:
                label += "（原" + name.partition(" / ")[0] + "）"
            rows.append(
                {
                    "id": sid,
                    "name": name,
                    "display_name": label,
                    "direct": " / " not in name,
                    "counts": index.scenes[sid].result(),
                }
            )
        rows.sort(key=lambda r: (not r["direct"], r["display_name"].casefold(), r["id"]))
    items, token = page(rows, limit, cursor, ["overview", selected], lambda r: (r["display_name"], r["id"]))
    unclassified = db.scalar(
        select(func.count(Expression.id)).where(
            Expression.owner_id == current_owner(), Expression.deleted_at.is_(None), ~Expression.scenes.any()
        )
    )
    extras = {}
    if folders:
        pinned = db.scalars(
            select(SceneIntent)
            .where(SceneIntent.owner_id == current_owner(), SceneIntent.pinned_at.is_not(None))
            .order_by(SceneIntent.pinned_at.desc(), SceneIntent.id)
        )
        extras["pins"] = [
            {
                "id": r.id,
                "label": r.label_zh,
                "scene_id": r.scene_id,
                "path": display_path(index.names[r.scene_id]),
            }
            for r in pinned
            if r.id in index.by_intent
        ]
        extras["active"] = active_scope(db, index.day)
        extras["organization"] = progress(db)
    return {
        **extras,
        "categories": categories,
        "selected": choice,
        "items": items,
        "next_cursor": token,
        "unclassified": unclassified,
        "scene_count": len(rows),
        "study_day": index.day,
    }


def usage_rows(sid, intent_ids):
    return (
        select(
            Link.id.label("link_id"),
            Link.intent_id,
            Link.sense_id,
            Link.status,
            Link.revision,
            Link.due_on,
            Word.text,
            ChunkSense.gloss_zh,
        )
        .join(ChunkSense, ChunkSense.id == Link.sense_id)
        .join(Word, Word.id == ChunkSense.word_id)
        .where(
            Link.owner_id == current_owner(),
            Link.scene_id == sid,
            Link.intent_id.in_(intent_ids),
            Link.id.in_(valid(sid).with_only_columns(LinkExample.link_id)),
        )
    )


def term_rows(db, sid, ids):
    aliases = defaultdict(list)
    if ids:
        stmt = select(SceneIntentTerm).where(
            SceneIntentTerm.owner_id == current_owner(),
            SceneIntentTerm.scene_id == sid,
            SceneIntentTerm.intent_id.in_(ids),
            SceneIntentTerm.kind == "alias",
        )
        for t in db.scalars(stmt.order_by(SceneIntentTerm.normalized_term)):
            aliases[t.intent_id].append(t.raw_term)
    return aliases


def intent_query(sid):
    return (
        select(SceneIntent)
        .where(SceneIntent.owner_id == current_owner(), SceneIntent.scene_id == sid)
        .order_by(SceneIntent.normalized_label, SceneIntent.id)
    )


def describe(scene, intent, alias=None):
    return {"id": intent.id, "label": intent.label_zh, "classification": reference(scene, intent, alias)}


@router.get("/scenes/{sid}")
def scene_detail(sid: str, db: Reader, limit: Limit = 20, cursor: Cursor = None):
    scene = require_scene(db, sid)
    index = Index(db, sid)
    rows = [r for r in db.scalars(intent_query(sid)) if r.id in index.by_intent]
    rows.sort(key=lambda r: (r.pinned_at is not None, r.pinned_at), reverse=True)
    batch, token = page(
        rows, limit, cursor, ["scene", sid], lambda r: (bool(r.pinned_at), r.normalized_label, r.id)
    )
    summaries = {}
    previews = defaultdict(list)
    if batch:
        ids = [i.id for i in batch]
        latest = (
            valid(sid)
            .with_only_columns(
                Link.intent_id,
                Expression.original_text,
                TrainingUnit.zh,
                Expression.updated_at,
                func.row_number()
                .over(partition_by=Link.intent_id, order_by=(Expression.updated_at.desc(), LinkExample.id))
                .label("row_num"),
            )
            .where(Link.intent_id.in_(ids))
            .subquery()
        )
        for row in db.execute(select(latest).where(latest.c.row_num == 1)):
            # Do not leak target words from bilingual originals in the closed notebook.
            excerpt = next((v for v in (row.original_text, row.zh) if v and not re.search("[A-Za-z]", v)), "")
            summaries[row.intent_id] = {
                "excerpt": excerpt[:120],
                "updated_at": row.updated_at.isoformat() + "Z",
            }
        rank = func.row_number().over(partition_by=Link.intent_id, order_by=(Word.normalized_text, Link.id))
        q = usage_rows(sid, ids).add_columns(rank.label("n")).subquery()
        for item in db.execute(select(q).where(q.c.n <= 2).order_by(q.c.n)).mappings():
            previews[item.intent_id].append({k: v for k, v in item.items() if k != "n"})
        extra = (
            phrases(sid)
            .add_columns(
                Word.text,
                ChunkSense.gloss_zh,
                TrainingUnit.zh,
                Expression.updated_at,
                func.row_number()
                .over(
                    partition_by=NotebookPhrase.intent_id,
                    order_by=(Expression.updated_at.desc(), NotebookPhrase.id),
                )
                .label("n"),
            )
            .where(NotebookPhrase.intent_id.in_(ids))
            .subquery()
        )
        for r in db.execute(select(extra).where(extra.c.n <= 3).order_by(extra.c.n)):
            preview = previews[r.intent_id]
            if len(preview) < 2 and not any(v["sense_id"] == r.sense_id for v in preview):
                preview.append(dict(text=r.text, gloss_zh=r.gloss_zh, sense_id=r.sense_id, link_id=None))
            stamp = r.updated_at.isoformat() + "Z"
            if summaries.get(r.intent_id, {}).get("updated_at", "") < stamp:
                summaries[r.intent_id] = dict(
                    updated_at=stamp, excerpt="" if re.search("[A-Za-z]", r.zh) else r.zh[:120]
                )
    items = [
        dict(
            **describe(scene, r),
            counts=index.by_intent[r.id].result(),
            preview=previews[r.id],
            pinned=bool(r.pinned_at),
            **summaries.get(r.id, {}),
        )
        for r in batch
    ]
    return {
        "scene": scene_info(scene),
        "counts": index.scenes[sid].result(),
        "items": items,
        "next_cursor": token,
        "study_day": index.day,
        "active": active_scope(db, index.day),
    }


def examples(ids):
    return valid(ids=ids).with_only_columns(
        LinkExample.link_id,
        LinkExample.id.label("example_id"),
        LinkExample.unit_id,
        LinkExample.quote,
        LinkExample.start_char,
        LinkExample.end_char,
        Expression.id.label("expression_id"),
        Expression.title,
        Expression.original_text,
        TrainingUnit.en,
        TrainingUnit.zh,
        Expression.updated_at,
    )


def attach_citations(db, rows):
    """One visible sentence can contain several confirmed senses, even across pages."""
    units = {row["unit_id"] for row in rows}
    if not units:
        return
    citations = defaultdict(list)
    stmt = (
        valid()
        .with_only_columns(
            LinkExample.unit_id, LinkExample.link_id, LinkExample.start_char, LinkExample.end_char
        )
        .where(LinkExample.unit_id.in_(units))
        .order_by(LinkExample.start_char, LinkExample.end_char, LinkExample.link_id)
    )
    for unit_id, link_id, start, end in db.execute(stmt):
        citations[unit_id].append({"link_id": link_id, "start_char": start, "end_char": end})
    for item in rows:
        item["citations"] = citations[item["unit_id"]]


@router.get("/scenes/{sid}/intents/{iid}")
def intent_detail(sid: str, iid: str, db: Reader, limit: Limit = 20, cursor: Cursor = None):
    scene = require_scene(db, sid)
    intent = require_intent(db, scene, iid)
    index = Index(db, sid, iid)
    if iid not in index.by_intent:
        problem(404, "INTENT_EMPTY", "这个情景暂无有效例证，请返回场景库")
    rows = (
        db.execute(
            usage_rows(sid, [iid]).order_by(Word.normalized_text, ChunkSense.normalized_gloss, Link.id)
        )
        .mappings()
        .all()
    )
    batch, token = page(rows, limit, cursor, ["intent", sid, iid], lambda r: (r.text, r.gloss_zh, r.link_id))
    ids = [r.link_id for r in batch]
    rank = func.row_number().over(
        partition_by=LinkExample.link_id, order_by=(Expression.updated_at.desc(), LinkExample.id.desc())
    )
    count = func.count().over(partition_by=LinkExample.link_id)
    q = examples(ids).add_columns(rank.label("n"), count.label("total")).subquery()
    recent = {r.link_id: dict(r) for r in db.execute(select(q).where(q.c.n == 1)).mappings()}
    attach_citations(db, recent.values())
    items = []
    for row in batch:
        example = recent[row.link_id]
        example.pop("n")
        items.append(dict(row, example_count=example.pop("total"), example=example))
    return {
        "scene": scene_info(scene),
        "has_phrases": bool(db.scalar(phrases(sid, iid).limit(1))),
        "intent": dict(**describe(scene, intent), pinned=bool(intent.pinned_at)),
        "counts": index.by_intent[iid].result(),
        "items": items,
        "next_cursor": token,
        "study_day": index.day,
        "active": active_scope(db, index.day),
    }


@router.get("/links/{lid}/examples")
def link_examples(lid: str, db: Reader, limit: Limit = 20, cursor: Cursor = None):
    rows = db.execute(
        examples([lid])
        .with_only_columns(LinkExample.id, Expression.updated_at)
        .order_by(Expression.updated_at.desc(), LinkExample.id.desc())
    ).all()
    if not rows:
        problem(404, "LINK_NOT_FOUND", "未找到该用法的有效例证")
    batch, token = page(rows, limit, cursor, ["examples", lid], lambda r: (str(r.updated_at), r.id))
    items = (
        db.execute(
            examples([lid])
            .where(LinkExample.id.in_([r.id for r in batch]))
            .order_by(Expression.updated_at.desc(), LinkExample.id.desc())
        )
        .mappings()
        .all()
    )
    items = [dict(row) for row in items]
    attach_citations(db, items)
    return {"items": items, "next_cursor": token}


@router.get("/scenes/{sid}/intents/{iid}/phrases")
def note_phrases(sid: str, iid: str, db: Reader, limit: Limit = 20, cursor: Cursor = None):
    require_intent(db, require_scene(db, sid), iid)
    rows = (
        db.execute(
            phrases(sid, iid)
            .outerjoin(
                Link,
                (Link.intent_id == NotebookPhrase.intent_id)
                & (Link.sense_id == NotebookPhrase.sense_id)
                & (Link.owner_id == current_owner()),
            )
            .add_columns(
                Word.text,
                ChunkSense.gloss_zh,
                Expression.title,
                Expression.revision,
                TrainingUnit.en,
                TrainingUnit.zh,
                NotebookPhrase.quote,
                NotebookPhrase.start_char,
                Link.status,
                Link.id.label("link_id"),
            )
            .order_by(
                Expression.updated_at.desc(),
                Expression.id,
                TrainingUnit.position,
                NotebookPhrase.start_char,
                NotebookPhrase.id,
            )
        )
        .mappings()
        .all()
    )
    batch, token = page(rows, limit, cursor, ["phrases", sid, iid], lambda r: (r.id, r.revision))
    items = [dict(r) for r in batch]
    attach_citations(db, items)
    return {"items": items, "next_cursor": token}


@router.get("/scenes/{sid}/unfiled")
@router.get("/scenes/{sid}/saved", include_in_schema=False)
def saved(sid: str, db: Reader, limit: Limit = 20, cursor: Cursor = None):
    scene = require_scene(db, sid)
    used = (
        valid(sid).with_only_columns(Expression.id).union_all(phrases(sid).with_only_columns(Expression.id))
    )
    rows = (
        db.execute(
            membership()
            .with_only_columns(Expression.id, Expression.title, Expression.updated_at)
            .where(Scene.id == sid, Expression.id.not_in(used))
            .order_by(Expression.updated_at.desc(), Expression.id.desc())
        )
        .mappings()
        .all()
    )
    batch, token = page(rows, limit, cursor, ["saved", sid], lambda r: (str(r.updated_at), r.id))
    states = dict(
        db.execute(
            select(NotebookJob.expression_id, NotebookJob.state)
            .filter_by(owner_id=current_owner(), scene_id=sid)
            .where(NotebookJob.expression_id.in_([r.id for r in batch]))
        ).all()
    )
    return {
        "scene": scene_info(scene),
        "items": [dict(r, state=states.get(r.id)) for r in batch],
        "configured": db.info["settings"].text_configured,
        "next_cursor": token,
    }


class Choices(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    scene_id: str = Field(min_length=1, max_length=36)
    q: str = Field(default="", max_length=80)
    cursor: str | None = Field(default=None, max_length=96)
    limit: int = Field(default=20, ge=1, le=50, strict=True)


@router.post("/choices")
def choices(payload: Choices, db: Reader):
    scene = require_scene(db, payload.scene_id)
    key = normalized(payload.q)
    sid = scene.id
    query = intent_query(sid)
    if key:
        aliases = select(SceneIntentTerm.intent_id).where(
            SceneIntentTerm.owner_id == current_owner(),
            SceneIntentTerm.scene_id == sid,
            SceneIntentTerm.normalized_term.contains(key, autoescape=True),
        )
        query = query.where(
            SceneIntent.normalized_label.contains(key, autoescape=True) | SceneIntent.id.in_(aliases)
        )
    rows = list(db.scalars(query))
    batch, token = page(
        rows, payload.limit, payload.cursor, ["choices", sid, key], lambda r: (r.id, r.normalized_label)
    )
    aliases = term_rows(db, sid, [i.id for i in batch])
    items = []
    for intent in batch:
        names = aliases[intent.id]
        alias = next(
            (a for a in names if key and key in normalized(a) and key not in intent.normalized_label), None
        )
        items.append(dict(**describe(scene, intent, alias), aliases=names))
    return {"scene": scene_info(scene), "items": items, "next_cursor": token}
