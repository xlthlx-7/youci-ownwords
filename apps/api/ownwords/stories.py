"""One situation, one answer, separately verifiable evidence per matched use."""

from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import Field
from sqlalchemy import case, select
from sqlalchemy.orm import Session

from ownwords import review_routes
from ownwords.intent_resolution import require_intent, require_scene
from ownwords.keyword_feedback import tokens
from ownwords.link_assessment import enqueue, latest
from ownwords.link_questions import resolve_target
from ownwords.link_routes import enabled
from ownwords.models import (
    Job,
    LinkAssessment,
    LinkDailyResult,
    LinkExample,
    LinkPractice,
    SceneChunkLink,
    StoryRound,
    TrainingAttempt,
    now,
    uid,
)
from ownwords.ownership import current_owner
from ownwords.review_policy import VERSION, study_day, utc
from ownwords.scene_library import valid
from ownwords.services import problem
from ownwords.training_schemas import Prepare

Database = Annotated[Session, Depends(enabled)]
router = APIRouter(prefix="/api/v1/stories")


class Open(Prepare):
    scene_id: str = Field(min_length=1, max_length=36)
    intent_id: str = Field(min_length=1, max_length=36)


class Answer(Prepare):
    answer: str = Field(min_length=1, max_length=4000)
    transcription_job_id: str | None = Field(default=None, min_length=1, max_length=36)


def check(db):
    if not db.info["settings"].intent_practice_enabled(current_owner()):
        problem(403, "STORY_DISABLED", "情景练习暂未开放")


def get_round(db, rid, pending=True):
    check(db)
    row = db.scalar(select(StoryRound).filter_by(id=rid, owner_id=current_owner()))
    if not row:
        problem(404, "ROUND_UNKNOWN", "没有找到本轮练习")
    if pending and (row.results is not None or utc(row.created_at) + timedelta(hours=2) < now()):
        problem(409, "ROUND_CLOSED", "本轮已结束，请重新开始")
    return row


def targets(db, row):
    for saved in row.snapshot["targets"]:
        t = resolve_target(db, saved["lid"], saved["eid"], saved["revision"])
        if t.version != saved["version"] or t.link.intent_id != row.snapshot["iid"]:
            problem(409, "STORY_CHANGED", "情景已变化，请重新练习")
        yield t, saved


@router.post("")
def begin(payload: Open, db: Database):
    def create():
        check(db)
        scene = require_scene(db, payload.scene_id)
        intent = require_intent(db, scene, payload.intent_id)
        link = SceneChunkLink
        at = now()
        query = (
            valid(scene.id)
            .with_only_columns(link.id, LinkExample.id)
            .where(link.intent_id == intent.id, link.status.in_(("active", "pending")))
            .order_by(
                case((link.due_on <= study_day(at), 0), (link.due_on.is_(None), 1), else_=2),
                link.due_on,
                link.last_settled_at,
                link.id,
                LinkExample.id,
            )
        )
        chosen = {}
        for lid, eid in db.execute(query):
            if lid not in chosen:
                chosen[lid] = resolve_target(db, lid, eid)
            if len(chosen) == 3:
                break
        if not chosen:
            problem(409, "STORY_EMPTY", "这个情景暂无可练用法")
        items = list(chosen.values())
        cue = next(
            (
                v
                for t in items
                for v in (t.personal_cue, t.anchor)
                if v
                and len(v) <= 150
                and not any(c.isascii() and c.isalpha() for c in v)
                and all(not x.contains(v) for x in items)
            ),
            "",
        )
        question = next(
            (q for t in items if (q := t.question(db)) and all(x.usable(q) for x in items)),
            "What would you say in this situation?",
        )
        title = intent.label_zh if all(not t.contains(intent.label_zh) for t in items) else "说说你当时的想法"
        name = scene.name if all(not t.contains(scene.name) for t in items) else "我的场景"
        task = {"scene": name, "title": title, "cue": cue, "question": question}
        snapshot = {
            "iid": intent.id,
            "task": task,
            "targets": [
                {
                    "lid": t.link.id,
                    "eid": t.example.id,
                    "version": t.version,
                    "revision": t.link.revision,
                    "seen": review_routes.seen(db, t, at) or not t.neutral(name + " " + title + " " + cue),
                }
                for t in items
            ],
        }
        row = StoryRound(owner_id=current_owner(), snapshot=snapshot)
        db.add(row)
        db.flush()
        return {"id": row.id, **task}

    return review_routes.write(db, "story.open", payload, None, create)


def practice(db, row, t, kind):
    task = row.snapshot["task"]
    p = LinkPractice(
        owner_id=current_owner(),
        link_id=t.link.id,
        example_id=t.example.id,
        unit_id=t.example.unit_id,
        mode="free",
        client_request_id=uid(),
        content_version=t.version,
        prompt_snapshot={"mode": "free", "question": task["question"], "scene": task["scene"]},
        practice_kind=kind,
    )
    db.add(p)
    db.flush()
    return p


@router.post("/{rid}/record")
def record(rid: str, payload: Prepare, db: Database):
    def prepare():
        row = get_round(db, rid)
        t, _ = next(targets(db, row))
        carrier = (
            db.get(LinkPractice, row.recording_id)
            if row.recording_id
            else practice(db, row, t, "story_audio")
        )
        row.recording_id = carrier.id
        return review_routes.media(db, carrier)

    return review_routes.write(db, "story.record", payload, rid, prepare)


def source_for(db, row, payload, at):
    carrier = db.get(LinkPractice, row.recording_id) if row.recording_id else None
    if carrier:
        carrier.answer_at, carrier.study_day = at, study_day(at)
    if not payload.transcription_job_id:
        return "typed"
    job = db.get(Job, payload.transcription_job_id)
    attempt = db.get(TrainingAttempt, carrier.attempt_id) if carrier else None
    if not (
        job
        and attempt
        and job.owner_id == current_owner()
        and job.kind == "transcription"
        and job.status == "succeeded"
        and job.attempt_id == attempt.id
        and attempt.transcription_job_id == job.id
    ):
        problem(422, "TRANSCRIPT_REQUIRED", "请使用本次录音的转写")
    meta = (job.result_json or {}).get("result") or {}
    if (
        meta.get("uncertain")
        or meta.get("confirmation_required")
        or job.result_text.strip() != payload.answer
    ):
        return "manual_correction"
    return "device" if meta.get("provider") == "ios_on_device" else "web"


@router.post("/{rid}/answer")
def answer(rid: str, payload: Answer, request: Request, db: Database):
    def save():
        row = get_round(db, rid)
        at = now()
        source = source_for(db, row, payload, at)
        results = []
        if not any(c.isascii() and c.isalpha() for c in payload.answer):
            problem(422, "ENGLISH_REQUIRED", "请用英语回答")
        for t, saved in targets(db, row):
            result = {"text": t.word, "meaning": t.gloss, "link_id": t.link.id}
            results.append(result)
            if not t.contains(payload.answer):
                continue
            p = practice(db, row, t, "direct")
            p.answer_at, p.study_day = at, study_day(at)
            result["practice_id"] = p.id
            exposed = saved["seen"] or review_routes.seen(db, t, at)
            data = {
                "story_id": rid,
                "answer": payload.answer,
                "mode": "free",
                "prior_exposure": exposed,
                "hints": [],
                "transcription_job_id": payload.transcription_job_id,
            }
            a = LinkAssessment(
                practice_id=p.id,
                link_id=p.link_id,
                owner_id=p.owner_id,
                version=1,
                evidence_source=source,
                chunk_result="matched",
                meaning_result="not_checked",
                outcome="feedback_only",
                evidence=data,
            )
            if source in ("web", "device") and len(tokens(payload.answer)) > 1:
                # Only the carrier owns the audio. Each assessment gets its own
                # attempt, job and revision, referencing the verified transcript.
                review_routes.media(db, p)
                attempt = db.get(TrainingAttempt, p.attempt_id)
                attempt.transcription_job_id = payload.transcription_job_id
                attempt.answer_text = payload.answer
                attempt.status = "succeeded"
                attempt.completed_at = at
                data["policy_version"] = VERSION
                enqueue(
                    db, request.state.settings, p, attempt, a, request.app.state.text_provider is not None
                )
            db.add(a)
            review_routes.log(db, p, "submit", p.client_request_id, story_id=rid)
        row.results = results
        db.flush()
        return {"id": rid}

    return review_routes.write(db, "story.answer", payload, rid, save)


@router.get("/{rid}")
def read(rid: str, db: Database):
    row = get_round(db, rid, False)
    if row.results is None:
        return {"id": rid, **row.snapshot["task"]}
    rows = []
    for item in row.results:
        info = {**item, "outcome": "unused", "settled": False}
        if item.get("practice_id"):
            p = db.get(LinkPractice, item["practice_id"])
            a = latest(db, p)
            day = db.get(LinkDailyResult, (p.owner_id, p.link_id, p.study_day))
            info.update(outcome=a.outcome, settled=bool(day and day.practice_id == p.id))
        rows.append(info)
    return {"id": rid, **row.snapshot["task"], "items": rows}
