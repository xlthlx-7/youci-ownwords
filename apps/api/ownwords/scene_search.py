"""Literal, owner-scoped search. Do not send search phrases through URLs."""

from collections import defaultdict
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, or_, select

from ownwords.intent_resolution import require_scene
from ownwords.models import (
    ChunkSense,
    Expression,
    ExpressionScene,
    LinkExample,
    Scene,
    SceneIntent,
    SceneIntentTerm,
    Sentence,
    Word,
)
from ownwords.models import SceneChunkLink as Link
from ownwords.notebook import phrases
from ownwords.ownership import current_owner
from ownwords.scene_catalog import display_path, path_label
from ownwords.scene_library import Reader, membership, page, valid

router = APIRouter(prefix="/api/v1/scene-library")


class Search(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    q: str = Field(min_length=1, max_length=80)
    scene_id: str | None = Field(default=None, min_length=1, max_length=36)
    category: str | None = Field(default=None, min_length=1, max_length=40)
    folders: bool = False
    kind: Literal["all", "scene", "intent", "sense", "expression"] = "all"
    cursor: str | None = Field(default=None, max_length=96)
    limit: int = Field(default=20, ge=1, le=50, strict=True)


def clip(value, at):
    start = max(at - 12, 0)
    return ("…" if start else "") + value[start : start + 64] + ("…" if len(value) > start + 64 else "")


@router.post("/search")
def search(payload: Search, db: Reader):
    owner = current_owner()
    sid = payload.scene_id
    if sid:
        require_scene(db, sid)
    q = payload.q.casefold()
    category = display_path(payload.category or "").casefold()
    kind = payload.kind
    hits = {}

    def store(kind, entity, scene_id, path, title, field, value, *, needle=q, **detail):
        if sid and sid != scene_id:
            return
        if category and (not path or display_path(path).partition(" / ")[0].casefold() != category):
            return
        at = value.casefold().find(needle)
        if at < 0:
            return
        rank = 0 if needle == value.casefold() else (1 if at == 0 else 2)
        key = (kind, entity, scene_id, detail.get("intent_id"))
        if key in hits and hits[key]["rank"] <= rank:
            return
        # Raw English sentences are opened via the expression editor. A snippet
        # without a precise link and range must never expose an unseen answer.
        snippet = clip(value, at) if field != "en" else "英文例句命中，打开查看"
        hits[key] = dict(
            kind=kind,
            id=entity,
            scene_id=scene_id,
            scene=path,
            display_name=display_path(path) if path else "未归类",
            title=title,
            field=field,
            snippet=snippet,
            rank=rank,
            **detail,
        )

    if kind in ("all", "scene"):
        rows = membership().with_only_columns(Scene.id, Scene.name).distinct()
        if payload.folders:
            rows = select(Scene.id, Scene.name).filter_by(owner_id=owner, deleted_at=None)
        for scene_id, name in db.execute(rows):
            label = display_path(name)
            store(
                "scene",
                scene_id,
                scene_id,
                name,
                label,
                "scene",
                label,
                needle=path_label(payload.q).casefold(),
            )

    if kind in ("all", "intent", "sense"):
        source = (
            valid(sid)
            .with_only_columns(
                Scene.id.label("scene_id"),
                Scene.name,
                SceneIntent.id.label("iid"),
                SceneIntent.label_zh,
                Link.id.label("link_id"),
                Link.sense_id,
            )
            .join(Scene, Scene.id == Link.scene_id)
            .join(SceneIntent, SceneIntent.id == Link.intent_id)
            .where(Scene.owner_id == owner, Scene.deleted_at.is_(None), SceneIntent.owner_id == owner)
        )
        if kind in ("all", "intent"):
            stmt = source.outerjoin(
                SceneIntentTerm,
                (SceneIntentTerm.intent_id == SceneIntent.id)
                & (SceneIntentTerm.kind == "alias")
                & (SceneIntentTerm.owner_id == owner),
            )
            stmt = (
                stmt.add_columns(SceneIntentTerm.raw_term)
                .where(
                    or_(
                        SceneIntent.normalized_label.contains(q, autoescape=True),
                        SceneIntentTerm.normalized_term.contains(q, autoescape=True),
                    )
                )
                .distinct()
            )
            for row in db.execute(stmt):
                store("intent", row.iid, row.scene_id, row.name, row.label_zh, "intent", row.label_zh)
                if row.raw_term:
                    store("intent", row.iid, row.scene_id, row.name, row.label_zh, "alias", row.raw_term)
        if kind in ("all", "sense"):
            stmt = source.join(Word, Word.id == ChunkSense.word_id).add_columns(
                Word.text, ChunkSense.gloss_zh
            )
            stmt = stmt.where(
                or_(
                    Word.normalized_text.contains(q, autoescape=True),
                    ChunkSense.normalized_gloss.contains(q, autoescape=True),
                )
            ).distinct()
            for r in db.execute(stmt):
                for field, value in (("word", r.text), ("meaning", r.gloss_zh)):
                    store(
                        "sense",
                        r.sense_id,
                        r.scene_id,
                        r.name,
                        r.text,
                        field,
                        value,
                        gloss_zh=r.gloss_zh,
                        intent_id=r.iid,
                        intent=r.label_zh,
                        link_id=r.link_id,
                    )
        notes = phrases(sid).add_columns(Scene.name, SceneIntent.label_zh, Word.text, ChunkSense.gloss_zh)
        if kind in ("all", "intent"):
            aliases = notes.outerjoin(
                SceneIntentTerm,
                (SceneIntentTerm.intent_id == SceneIntent.id)
                & (SceneIntentTerm.kind == "alias")
                & (SceneIntentTerm.owner_id == owner),
            ).with_only_columns(
                Scene.id,
                Scene.name,
                SceneIntent.id.label("iid"),
                SceneIntent.label_zh,
                SceneIntentTerm.raw_term,
            )
            for r in db.execute(aliases.distinct()):
                store("intent", r.iid, r.id, r.name, r.label_zh, "intent", r.label_zh)
                if r.raw_term:
                    store("intent", r.iid, r.id, r.name, r.label_zh, "alias", r.raw_term)
        if kind in ("all", "sense"):
            for r in db.execute(
                notes.where(
                    or_(
                        Word.normalized_text.contains(q, autoescape=True),
                        ChunkSense.normalized_gloss.contains(q, autoescape=True),
                    )
                )
            ):
                for field, value in (("word", r.text), ("meaning", r.gloss_zh)):
                    store(
                        "sense",
                        r.sense_id,
                        r.scene_id,
                        r.name,
                        r.text,
                        field,
                        value,
                        gloss_zh=r.gloss_zh,
                        intent_id=r.intent_id,
                        intent=r.label_zh,
                    )
    if kind in ("all", "expression"):
        fields = {
            "title": Expression.title,
            "original_text": Expression.original_text,
            "zh": Sentence.zh,
            "en": Sentence.en,
        }
        stmt = (
            select(Expression.id, Scene.id.label("scene_id"), Scene.name, *fields.values())
            .select_from(Expression)
            .join(Sentence, Sentence.expression_id == Expression.id)
            .outerjoin(ExpressionScene, ExpressionScene.expression_id == Expression.id)
            .outerjoin(Scene, Scene.id == ExpressionScene.scene_id)
            .where(
                Expression.owner_id == owner,
                Expression.deleted_at.is_(None),
                or_(Scene.id.is_(None), Scene.owner_id == owner),
                Scene.deleted_at.is_(None),
                or_(*(func.instr(func.casefold(v), q) > 0 for v in fields.values())),
            )
            .order_by(Expression.id, Sentence.position)
        )
        for row in db.execute(stmt):
            for field in fields:
                store("expression", row.id, row.scene_id, row.name, row.title, field, getattr(row, field))

    def order(r):
        return (r["rank"], r["kind"], r["title"].casefold(), r["id"], r["scene_id"], r.get("intent_id"))

    rows = sorted(hits.values(), key=order)
    batch, token = page(
        rows, payload.limit, payload.cursor, ["search", sid, category, kind, q, payload.folders], order
    )
    # For expression titles and personal text only bind sightings when a full
    # confirmed quote actually occurs in the displayed text.
    by_id = defaultdict(list)
    for item in batch:
        item.pop("rank")
        if item["kind"] == "expression":
            by_id[item["id"]].append(item)
    if by_id:
        stmt = valid().with_only_columns(Expression.id, Link.id.label("lid"), LinkExample.quote)
        for r in db.execute(stmt.where(Expression.id.in_(by_id))):
            for item in by_id[r.id]:
                if r.quote.casefold() in (item["title"] + " " + item["snippet"]).casefold():
                    item.setdefault("link_ids", set()).add(r.lid)
    return {"items": batch, "next_cursor": token}
