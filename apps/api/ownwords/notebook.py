"""Read and add grounded notebook phrases without touching review state."""

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import Field
from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from ownwords.intent_resolution import normalized, reference, require_intent, require_scene, resolve_intent
from ownwords.link_routes import enabled
from ownwords.link_service import confirm_links, resolve
from ownwords.models import (
    ChunkSense,
    Expression,
    ExpressionScene,
    NotebookJob,
    Scene,
    SceneIntent,
    TrainingUnit,
    Word,
    now,
)
from ownwords.models import NotebookPhrase as Phrase
from ownwords.ownership import current_owner
from ownwords.paragraphs import clean_options
from ownwords.review_routes import write
from ownwords.schemas import ConfirmedLink, IntentAssignment
from ownwords.services import attach_named, find_expression, problem
from ownwords.training_schemas import Prepare

router = APIRouter(prefix="/api/v1/scene-library")
Database = Annotated[Session, Depends(enabled)]


def phrases(sid=None, iid=None):
    owner = current_owner()
    rows = (
        select(
            Phrase.id,
            Phrase.scene_id,
            Phrase.intent_id,
            Phrase.sense_id,
            Expression.id.label("eid"),
            TrainingUnit.id.label("unit_id"),
        )
        .select_from(Phrase)
        .join(TrainingUnit, TrainingUnit.id == Phrase.unit_id)
        .join(Expression, Expression.id == TrainingUnit.expression_id)
        .join(
            ExpressionScene,
            (ExpressionScene.expression_id == Expression.id) & (ExpressionScene.scene_id == Phrase.scene_id),
        )
        .join(Scene, Scene.id == Phrase.scene_id)
        .join(SceneIntent, SceneIntent.id == Phrase.intent_id)
        .join(ChunkSense, ChunkSense.id == Phrase.sense_id)
        .join(Word, Word.id == ChunkSense.word_id)
        .where(
            Phrase.owner_id == owner,
            TrainingUnit.owner_id == owner,
            TrainingUnit.active.is_(True),
            TrainingUnit.kind == "sentence",
            Expression.owner_id == owner,
            Expression.deleted_at.is_(None),
            Scene.owner_id == owner,
            Scene.deleted_at.is_(None),
            Word.owner_id == owner,
        )
    )
    if sid:
        rows = rows.where(Phrase.scene_id == sid)
    if iid:
        rows = rows.where(Phrase.intent_id == iid)
    return rows


def prune(db, ids):
    """Don't resurrect stale citations if an old sentence or folder is restored."""
    units = select(TrainingUnit.id).where(
        TrainingUnit.owner_id == current_owner(), TrainingUnit.expression_id.in_(ids)
    )
    live = phrases().with_only_columns(Phrase.id).where(TrainingUnit.expression_id.in_(ids))
    db.execute(
        delete(Phrase)
        .where(Phrase.owner_id == current_owner(), Phrase.unit_id.in_(units), Phrase.id.not_in(live))
        .execution_options(synchronize_session=False)
    )


def covered(db, sid, eid):
    from ownwords.scene_library import valid

    return bool(
        db.scalar(phrases(sid).where(Expression.id == eid).limit(1))
        or db.scalar(valid(sid).where(Expression.id == eid).limit(1))
    )


def put(db, expression, intent, options):
    owner = current_owner()
    units = {
        u.position: u
        for u in db.scalars(
            select(TrainingUnit).filter_by(
                owner_id=owner, expression_id=expression.id, kind="sentence", active=True
            )
        )
    }
    for opt in options:
        unit = units[opt["sentence_index"]]
        word = attach_named(db, [opt["text"]], Word)[0]
        sense, _ = resolve(
            db,
            ChunkSense,
            dict(word_id=word.id, normalized_gloss=normalized(opt["meaning"])),
            gloss_zh=opt["meaning"],
        )
        resolve(
            db,
            Phrase,
            dict(intent_id=intent.id, unit_id=unit.id, sense_id=sense.id),
            scene_id=intent.scene_id,
            quote=opt["quote"],
            start_char=unit.en.index(opt["quote"]),
        )


def enqueue(db, expression, sid, preset=None):
    key = (current_owner(), expression.id, sid)
    job = db.get(NotebookJob, key)
    if job and job.state in ("queued", "running") and job.revision == expression.revision:
        return
    if not job:
        job = NotebookJob(owner_id=key[0], expression_id=key[1], scene_id=sid)
        db.add(job)
    job.state, job.revision, job.preset, job.updated_at = "queued", expression.revision, preset, now()


def save_note(db, expression, payload):
    if not payload.notebook:
        return
    if not db.info["settings"].intent_confirmation_enabled(current_owner()):
        problem(403, "INTENT_DISABLED", "情景归类尚未开启")
    db.flush()
    target = payload.notebook
    scene = next(
        (s for s in expression.scenes if s.name.casefold() == target.scene.casefold() and not s.deleted_at),
        None,
    )
    if not scene or payload.confirmed_links:
        problem(422, "INVALID_NOTE", "请确认归属场景")
    if covered(db, scene.id, expression.id):
        return
    preset = None
    if target.classification:
        preset = resolve_intent(db, scene.id, target.label, target.classification)
    options = clean_options([o.model_dump() for o in target.chunks], [s.en for s in expression.sentences], [])
    if options and preset:
        put(db, expression, preset, options)
    else:
        enqueue(db, expression, scene.id, preset.id if preset else None)


def expression_notes(db, eid):
    rows = (
        phrases()
        .where(Expression.id == eid)
        .with_only_columns(
            Scene.id.label("sid"),
            SceneIntent.id.label("iid"),
            SceneIntent.label_zh,
            Word.text,
            ChunkSense.gloss_zh,
        )
        .order_by(Scene.name, SceneIntent.label_zh, TrainingUnit.position, Phrase.start_char)
    )
    return [dict(row) for row in db.execute(rows).mappings()]


def progress(db):
    rows = db.execute(
        select(NotebookJob.state, func.count())
        .join(Expression, Expression.id == NotebookJob.expression_id)
        .where(NotebookJob.owner_id == current_owner(), Expression.deleted_at.is_(None))
        .group_by(NotebookJob.state)
    )
    counts = dict(rows.all())
    return dict(
        done=counts.get("done", 0),
        waiting=counts.get("queued", 0) + counts.get("running", 0),
        failed=counts.get("failed", 0),
        configured=db.info["settings"].text_configured,
    )


@router.post("/scenes/{sid}/organize/{eid}")
def retry(sid: str, eid: str, db: Database):
    if not db.info["settings"].intent_assist_enabled(current_owner()):
        problem(403, "ASSIST_DISABLED", "AI 整理暂未开启")
    db.execute(text("BEGIN IMMEDIATE"))
    scene = require_scene(db, sid)
    expression = find_expression(db, eid)
    if scene not in expression.scenes or covered(db, sid, eid):
        problem(409, "NOTE_CHANGED", "这份表达已变化，请刷新")
    job = db.get(NotebookJob, (current_owner(), eid, sid))
    enqueue(db, expression, sid, job.preset if job and job.revision == expression.revision else None)
    db.commit()
    return {"queued": True}


class Enroll(Prepare):
    expected_revision: int = Field(ge=1, strict=True)
    intent_id: str = Field(min_length=1, max_length=36)
    ref_version: str = Field(min_length=64, max_length=64)


@router.post("/phrases/{pid}/enroll")
def enroll(pid: str, payload: Enroll, db: Database):
    def add():
        row = db.execute(phrases(iid=payload.intent_id).where(Phrase.id == pid)).first()
        if not row:
            problem(409, "NOTE_CHANGED", "语块已变化，请重新打开情景")
        expression = find_expression(db, row.eid)
        scene = require_scene(db, row.scene_id)
        intent = require_intent(db, scene, row.intent_id)
        ref = reference(scene, intent)
        if expression.revision != payload.expected_revision or ref["ref_version"] != payload.ref_version:
            problem(409, "NOTE_CHANGED", "表达或情景已变化，请重新打开")
        item = db.get(Phrase, pid)
        unit = db.get(TrainingUnit, row.unit_id)
        sense = db.get(ChunkSense, row.sense_id)
        word = db.get(Word, sense.word_id)
        if word not in expression.words:
            if len(expression.words) >= 20:
                problem(422, "WORD_LIMIT", "这份表达的词汇数量已达上限")
            expression.words.append(word)
        choice = ConfirmedLink(
            word=word.text,
            gloss_zh=sense.gloss_zh,
            scene=scene.name,
            intent_zh=intent.label_zh,
            sentence_index=unit.position,
            unit_id=unit.id,
            quote=item.quote,
            start_char=item.start_char,
            end_char=item.start_char + len(item.quote),
        )
        result = confirm_links(db, expression, [choice], assignment=IntentAssignment.model_validate(ref))
        return result

    return write(db, "notebook.enroll", payload, pid, add)
