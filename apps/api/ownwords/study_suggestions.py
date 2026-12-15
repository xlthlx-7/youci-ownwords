"""Find useful meanings inside one account. No external calls or learning writes."""

import re
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ownwords.book_targets import identity
from ownwords.db import uses_learning
from ownwords.link_routes import enabled
from ownwords.models import BookTarget, ChunkSense, Scene, SceneChunkLink, SceneIntent, Word
from ownwords.ownership import current_owner
from ownwords.scenes import path_parts
from ownwords.services import problem

router = APIRouter(prefix="/api/v1/learning")


class Lookup(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    scene: str = Field(min_length=1, max_length=40)
    text: str = Field(min_length=1, max_length=500)
    offset: int = Field(default=0, ge=0, le=10000, strict=True)


def tokens(value):
    """Match whole English words and short Chinese phrases, ignoring common filler."""
    value = value.casefold()
    keys = set(re.findall(r"[a-z]+(?:'[a-z]+)?", value))
    for part in re.findall(r"[\u3400-\u9fff]+", value):
        keys.update(part[i : i + 2] for i in range(len(part) - 1))
    return keys - {
        "我想",
        "想要",
        "今天",
        "希望",
        "我们",
        "我的",
        "一下",
        "自己",
        "一个",
        "想把",
        "想说",
        "a",
        "i",
        "am",
        "the",
        "to",
        "is",
        "at",
        "for",
        "and",
        "it",
        "that",
        "be",
        "of",
        "my",
        "on",
        "in",
        "we",
        "can",
        "would",
        "want",
        "you",
    }


def suggestions(db, payload):
    owner = current_owner()
    name = " / ".join(path_parts(payload.scene)).casefold()
    # Expand a timing cue for retrieval only. It cannot rename a sense or confirm a link.
    utterance = payload.text.casefold()
    if re.search(
        r"(?:晚|迟)(?:半|[一二两三四五六七八九十0-9]+)(?:个?小时|天|周|分钟|个月)|往后(?:挪|移|推)|改晚",
        utterance,
    ):
        utterance += " 推迟"
    query = tokens(utterance)
    english = " " + " ".join(re.findall(r"[a-z]+(?:'[a-z]+)?", utterance)) + " "

    def score(text, gloss):
        phrase = " ".join(re.findall(r"[a-z]+(?:'[a-z]+)?", text.casefold()))
        if phrase and f" {phrase} " in english and tokens(phrase):
            return 5
        parts = [s.strip().casefold() for s in re.split(r"[；;、，,]", gloss)]
        if any(len(part) >= 2 and part in utterance for part in parts):
            return 4
        common = tokens(gloss) & query
        # A generic bigram such as 时间 or 会议 alone is too weak for a compound gloss.
        return min(len(common), 3) if len(common) >= 2 else 0

    known = {}
    sample_links = {}
    rows = (
        select(Word.text, ChunkSense.gloss_zh, Scene.normalized_name, SceneIntent.label_zh, SceneChunkLink.id)
        .select_from(SceneChunkLink)
        .join(ChunkSense, ChunkSense.id == SceneChunkLink.sense_id)
        .join(Word, Word.id == ChunkSense.word_id)
        .join(Scene, Scene.id == SceneChunkLink.scene_id)
        .join(SceneIntent, SceneIntent.id == SceneChunkLink.intent_id)
        .where(
            SceneChunkLink.owner_id == owner,
            ChunkSense.owner_id == owner,
            Word.owner_id == owner,
            Scene.owner_id == owner, Scene.deleted_at.is_(None),
            SceneIntent.owner_id == owner,
        )
    )
    for term, gloss, scene, intent, lid in db.execute(rows):
        key = identity(term, gloss)
        sample_links.setdefault(key, lid)
        same, fit, *_ = known.get(key, (False, 0))
        # Relevance to the meaning outweighs incidental words in an old intent.
        meaning_fit = score(term, gloss)
        intent_fit = len(tokens(intent) & query)
        known[key] = (
            same or scene == name,
            max(fit, meaning_fit * 3 + (intent_fit if intent_fit >= 2 else 0)),
            term,
            gloss,
        )
    ranked = []
    for key, (same, fit, term, gloss) in known.items():
        if fit:
            ranked.append((0, int(same), -fit, key, term, gloss))
    new = (
        select(BookTarget.term, BookTarget.meaning)
        .where(BookTarget.owner_id == owner, BookTarget.gloss_key != "")
        .distinct()
    )
    used = set(known)
    for term, gloss in db.execute(new):
        key = identity(term, gloss)
        if key not in used and (fit := score(term, gloss)):
            ranked.append((1, 0, -fit, key, term, gloss))
            used.add(key)
    # A preset may bundle a matching gloss with other meanings. Display the more
    # relevant card once, without merging any book entries or learning records.
    presented = {}
    visible = []
    for row in sorted(ranked):
        term, gloss = row[3]
        parts = {s.strip() for s in re.split(r"[；;、，,]", gloss) if s.strip()}
        if not presented.setdefault(term, set()).isdisjoint(parts):
            continue
        presented[term].update(parts)
        visible.append(row)
    ranked = visible
    page = []
    for fresh, same, _, key, term, gloss in ranked[payload.offset : payload.offset + 3]:
        reason = (
            "词书中的新义项，适合这次表达"
            if fresh
            else "在这里用过，试试换个说法"
            if same
            else "在其他场景学过，试着用到这里"
        )
        page.append(
            dict(
                text=term,
                meaning=gloss,
                reason=reason,
                link_id=sample_links.get(key),
                learned=not fresh,
                in_scene=bool(same),
            )
        )
    index = payload.offset + len(page)
    return dict(items=page, next_offset=index if index < len(ranked) else None)


@router.post("/suggestions")
def lookup(payload: Lookup, db: Annotated[Session, Depends(enabled)]):
    if not uses_learning(db):
        problem(403, "LEARNING_DISABLED", "场景拓展暂未开放")
    return suggestions(db, payload)
