"""Single-use practice with idempotent evidence submission and review."""

from typing import Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import Field
from sqlalchemy import select, text

from ownwords.keyword_feedback import tokens, related_form
from ownwords.link_assessment import enqueue, latest
from ownwords.review_policy import VERSION, study_day
from ownwords import review_groups
from ownwords.review_feedback import feedback, followup
from ownwords.review_settlement import replay, latest_query
from ownwords.link_questions import digest, prepare, resolve_target
from ownwords.link_routes import enabled, valid_examples
from ownwords.link_service import initialize_progress
from ownwords.models import (
    Job,
    LinkAssessment,
    LinkDailyResult,
    LinkEvent,
    LinkPractice,
    OperationReceipt,
    ReviewPreference,
    SceneChunkLink,
    SenseExposure,
    TrainingAttempt,
    now,
)
from ownwords.ownership import current_owner
from ownwords.services import problem
from ownwords.training_schemas import Prepare

router = APIRouter(prefix='/api/v1')


class Preference(Prepare):
    semantic_enabled: bool = Field(strict=True)
    expected_revision: int = Field(ge=0, strict=True)


def preferences(db, request):
    row = db.get(ReviewPreference, current_owner())
    settings = request.state.settings
    return dict(
        semantic_enabled=bool(row and row.semantic_enabled),
        revision=row.revision if row else 0,
        available=bool(
            settings.v3_review_enabled
            and settings.v3_semantic_enabled
            and (settings.text_configured or request.app.state.text_provider)
        ),
    )


@router.get('/review-preferences')
def get_preferences(request: Request, db=Depends(enabled)):
    return preferences(db, request)


@router.post('/review-preferences')
def set_preferences(payload: Preference, request: Request, db=Depends(enabled)):
    def save():
        current = preferences(db, request)
        if current['revision'] != payload.expected_revision:
            problem(409, 'REVISION_CONFLICT', '设置已变化，请刷新后再试')
        if payload.semantic_enabled and not current['available']:
            problem(409, 'SEMANTIC_UNAVAILABLE', '语义核验尚未开放')
        row = db.get(ReviewPreference, current_owner()) or ReviewPreference(owner_id=current_owner())
        row.semantic_enabled = payload.semantic_enabled
        db.add(row)
        db.flush()
        return preferences(db, request)

    return write(db, 'review.preference', payload, None, save)


class Selection(Prepare):
    example_id: str | None = Field(default=None, min_length=1, max_length=36)
    expected_revision: int | None = Field(default=None, ge=1, strict=True)


class Start(Selection):
    group_item_id: str | None = Field(default=None, min_length=1, max_length=36)
    replace_practice_id: str | None = Field(default=None, min_length=1, max_length=36)
    link_id: str = Field(min_length=1, max_length=36)
    mode: Literal['auto', 'recall', 'guided', 'free'] = 'auto'


class Event(Prepare):
    action: Literal[
        'hint', 'record', 'retry', 'submit', 'forgot', 'skip', 'respond', 'correct', 'manual_review'
    ]
    expected_version: int | None = Field(default=None, ge=1, strict=True)
    expected_revision: int | None = Field(default=None, ge=1, strict=True)
    choice: Literal['alternative', 'forgot', 'unsuitable', 'self_success', 'needs_practice'] | None = None
    hint: Literal['intent', 'anchor', 'target', 'sentence'] | None = None
    transcription_job_id: str | None = Field(default=None, max_length=36)
    answer: str | None = Field(default=None, min_length=1, max_length=10000)


class Display(Prepare):
    source: Literal['detail', 'sentence', 'saved', 'guided', 'feedback', 'target', 'anchor', 'intent']
    link_ids: list[str] = Field(min_length=1, max_length=100)


def write(db, op, payload, entity, operation):
    with db.begin():
        db.execute(text('BEGIN IMMEDIATE'))
        owner = current_owner()
        initialize_progress(db, owner)
        key = payload.client_request_id
        fingerprint = digest([entity, payload.model_dump()])
        prior = db.get(OperationReceipt, (owner, op, key))
        if prior:
            if prior.request_hash != fingerprint:
                problem(409, 'REQUEST_CONFLICT', '同一请求的内容已变化')
            if op == 'practice.start':
                load(db, prior.result['practice_id'], allow_finished=True)
            if op == 'practice.event':
                practice, target = load(db, entity, allow_finished=True)
                if 'hint' in prior.result:
                    return {**prior.result, 'value': hints(target, practice.mode)[prior.result['hint']]}
            return prior.result
        result = operation()
        # A version-checked target can reconstruct the hint when replaying this request.
        receipt = ({k:v for k,v in result.items() if k != 'value'}
                   if op == 'practice.event' and 'hint' in result else result)
        db.add(
            OperationReceipt(
                owner_id=owner, operation=op, client_request_id=key, request_hash=fingerprint, result=receipt
            )
        )
        return result


def log(db, p, kind, key, **data):
    db.add(
        LinkEvent(
            owner_id=p.owner_id,
            link_id=p.link_id,
            practice_id=p.id,
            kind=kind,
            client_request_id=key,
            data=data,
        )
    )


def seen(db, t, at):
    return (
        db.scalar(
            select(SenseExposure.id)
            .where(
                SenseExposure.owner_id == current_owner(),
                SenseExposure.sense_id == t.link.sense_id,
                SenseExposure.study_day == study_day(at),
                SenseExposure.shown_at <= at,
            )
            .limit(1)
        )
        is not None
    )


@router.post('/sense-exposures')
def exposures(payload: Display, db=Depends(enabled)):
    def record():
        ids = set(payload.link_ids)
        rows = db.execute(
            select(SceneChunkLink.id, SceneChunkLink.sense_id).where(
                SceneChunkLink.owner_id == current_owner(), SceneChunkLink.id.in_(ids)
            )
        ).all()
        if len(rows) != len(ids):
            problem(404, 'LINK_NOT_FOUND', '未找到对应的用法')
        at = now()
        senses = {sense for _, sense in rows}
        for sense_id in senses:
            db.add(
                SenseExposure(
                    owner_id=current_owner(),
                    sense_id=sense_id,
                    source=payload.source,
                    study_day=study_day(at),
                    shown_at=at,
                    client_request_id=payload.client_request_id,
                )
            )
        return {'recorded': len(senses)}

    return write(db, 'sense.show', payload, None, record)


@router.get('/review-next')
def next_review(request: Request, db=Depends(enabled)):
    """A single blind entry point. Never serialize a link descriptor here."""
    if not request.state.settings.v3_review_enabled:
        problem(403, 'REVIEW_DISABLED', '复习排期尚未开启')
    from ownwords.link_service import ensure_initialized

    ensure_initialized(db)
    link = SceneChunkLink
    owner = current_owner()
    today = study_day(now())

    def select_one(status):
        candidates = select(link.id).where(link.owner_id == owner, link.status == status)
        if status == 'active':
            candidates = candidates.where(link.due_on <= today)
        return db.execute(
            valid_examples(candidates)
            .with_only_columns(link.id)
            .order_by(link.due_on, link.last_settled_at, link.id)
            .limit(1)
        ).scalar()

    lid = select_one('active') or select_one('pending')
    return dict(link_id=lid)


@router.get('/links/{link_id}/history')
def history(link_id: str, offset: int = Query(0, ge=0), db=Depends(enabled)):
    owner = current_owner()
    if not db.scalar(select(SceneChunkLink.id).filter_by(owner_id=owner, id=link_id)):
        problem(404, 'LINK_NOT_FOUND', '找不到用法')
    rows = db.execute(
        latest_query(owner, link_id)
        .order_by(LinkPractice.answer_at.desc(), LinkPractice.id.desc())
        .offset(offset)
        .limit(11)
    ).all()
    return dict(
        items=[
            dict(
                practice_id=p.id,
                example_id=p.example_id,
                study_day=p.study_day.isoformat(),
                mode=p.mode,
                outcome=a.outcome,
                version=a.version,
            )
            for p, a in rows[:10]
        ],
        more=len(rows) > 10,
    )


@router.post('/links/{link_id}/prepare')
def prepare_link(link_id: str, payload: Selection, request: Request, db=Depends(enabled)):
    return prepare(db, request, link_id, payload)


def hints(t, mode):
    values = {'intent': t.intent, 'anchor': t.anchor, 'target': t.word, 'sentence': t.en}
    return {
        name: value
        for name, value in values.items()
        if value and not (name == 'intent' and mode != 'free' or name == 'target' and mode == 'guided')
    }


def prompt(t, mode, q):
    # A free question must never reuse the general expression or attempt serializer.
    result = {'scene': t.scene if t.neutral(t.scene) else '个人经历', 'mode': mode}
    if mode == 'free':
        if not q:
            problem(409, 'QUESTION_REQUIRED', '暂无可用问题，请准备问题或换一种练法')
        return {**result, 'question': q}
    result['intent'] = (
        t.intent if mode == 'guided' or not t.contains(t.intent) else '回想这个场景中你想表达的意思'
    )
    if mode == 'guided':
        result.update(target=t.word, gloss=t.gloss)
    return result


def start(db, payload):
    item = None
    if payload.group_item_id:
        item, existing = review_groups.for_start(db, payload, now())
        if existing:
            if existing.attempt_id or existing.hint_flags or existing.answer_at:
                return read(existing.id, db)
            return {'practice_id': existing.id, **existing.prompt_snapshot}
    elif payload.replace_practice_id:
        problem(422, 'ITEM_REQUIRED', '请指定本组练习')
    t = resolve_target(db, payload.link_id, payload.example_id, payload.expected_revision)
    mode = payload.mode
    question = t.question(db)
    seen_at_start = seen(db, t, now())
    if mode == 'auto':
        recent = db.scalars(
            latest_query(current_owner(), t.link.id)
            .with_only_columns(LinkAssessment.outcome)
            .where(
                LinkAssessment.outcome.not_in(
                    ('skipped', 'withdrawn', 'invalidated', 'verifying', 'unsuitable')
                )
            )
            .order_by(LinkPractice.answer_at.desc(), LinkPractice.id.desc())
            .limit(2)
        ).all()
        last = recent[0] if recent else t.link.last_outcome
        preference = review_groups.preferred_mode(db, item)
        if (
            seen_at_start
            or last == 'needs_practice'
            or len(recent) == 2
            and all(outcome in ('recall_only', 'prompted_recall') for outcome in recent)
        ):
            mode = 'guided'
        elif preference == 'free' and question and last != 'forgot':
            mode = 'free'
        elif preference == 'recall' and last not in ('recall_only', 'independent'):
            # Successful unaided recall can graduate to a full question in the next review.
            mode = 'recall'
        elif question and last in (
            'recall_only',
            'prompted_recall',
            'independent',
            'assisted',
            'alternative',
            'self_success',
        ):
            mode = 'free'
        else:
            mode = 'recall'
    view = prompt(t, mode, question)
    if item and review_groups.intent_for(db, db.get(review_groups.Group,item.group_id)):
        if mode == 'recall' and t.cue():
            view['intent'] = t.cue()
    if (
        payload.mode == 'auto'
        and mode == 'recall'
        and not question
        and t.link.status == 'active'
        and t.link.last_outcome not in ('forgot', 'needs_practice')
    ):
        view['question_missing'] = True
    p = LinkPractice(
        owner_id=current_owner(),
        link_id=t.link.id,
        example_id=t.example.id,
        unit_id=t.example.unit_id,
        mode=mode,
        client_request_id=payload.client_request_id,
        content_version=t.version,
        prompt_snapshot=view,
        practice_kind=('early' if item.reason == 'early' else 'group') if item else 'direct',
    )
    db.add(p)
    db.flush()
    if item:
        item.practice_id = p.id
    log(db, p, 'start', payload.client_request_id, mode=mode, prior_exposure=seen_at_start)
    return {'practice_id': p.id, **view}


@router.post('/link-practices', status_code=201)
def create(payload: Start, db=Depends(enabled)):
    return write(db, 'practice.start', payload, payload.link_id, lambda: start(db, payload))


def load(db, pid, allow_finished=False):
    p = db.scalar(select(LinkPractice).filter_by(owner_id=current_owner(), id=pid))
    if not p:
        problem(404, 'PRACTICE_NOT_FOUND', '找不到练习')
    t = resolve_target(db, p.link_id, p.example_id, history=bool(p.answer_at and allow_finished))
    if p.content_version != t.version:
        problem(409, 'EXAMPLE_CHANGED', '材料已变化，请重新开始')
    if p.practice_kind in ('group', 'early') and not p.answer_at:
        review_groups.verify_practice(db, p, now())
    if p.answer_at and not allow_finished:
        problem(409, 'PRACTICE_FINISHED', '本轮已结束')
    return p, t


def validate_media(db, attempt):
    p = db.scalar(select(LinkPractice).filter_by(owner_id=attempt.owner_id, attempt_id=attempt.id))
    if not p:
        problem(404, 'PRACTICE_NOT_FOUND', '找不到练习')
    load(db, p.id)


def take_hint(p, t, requested):
    choices = hints(t, p.mode)
    next_hint = next((name for name in choices if name not in p.hint_flags), None)
    if not next_hint or requested and requested != next_hint:
        problem(409, 'HINT_ORDER', '请按顺序查看提示')
    p.hint_flags = [*p.hint_flags, next_hint]
    return {
        'hint': next_hint,
        'value': choices[next_hint],
        'last': len(choices) == len(p.hint_flags),
        'shows_target': next_hint in ('target', 'sentence') or t.contains(choices[next_hint]),
    }


def media(db, p):
    if not p.attempt_id:
        a = TrainingAttempt(
            owner_id=p.owner_id,
            unit_id=p.unit_id,
            practice_scope='link',
            stage=1,
            focus='sentence',
            client_request_id='link:' + p.id,
        )
        db.add(a)
        db.flush()
        p.attempt_id = a.id
    return {'attempt_id': p.attempt_id}


def finish(db, p, t, event, request):
    at = now()
    opening = db.scalar(select(LinkEvent.data).filter_by(owner_id=p.owner_id, kind="start",
        practice_id=p.id, client_request_id=p.client_request_id))
    exposed = bool((opening or {}).get("prior_exposure")) or seen(db, t, at)
    action = event.action
    source = 'self_report'
    answer = ''
    chunk = 'not_checked'
    outcome = {'forgot': 'forgot', 'skip': 'skipped'}.get(action, 'feedback_only')
    if action == 'submit':
        job = db.get(Job, event.transcription_job_id) if event.transcription_job_id else None
        a = db.get(TrainingAttempt, p.attempt_id) if p.attempt_id else None
        if (
            not a
            or not job
            or job.owner_id != p.owner_id
            or job.kind != 'transcription'
            or job.attempt_id != a.id
            or a.transcription_job_id != job.id
            or job.status != 'succeeded'
            or not tokens(job.result_text)
        ):
            problem(422, 'TRANSCRIPT_REQUIRED', '请完成本次录音识别后核对文字')
        metadata = (job.result_json or {}).get('result') or {}
        answer = event.answer or job.result_text
        if not tokens(answer):
            problem(422, 'EMPTY_ANSWER', '请核对识别文字')
        source = 'device' if metadata.get('provider') == 'ios_on_device' else 'web'
        if metadata.get('confirmation_required') or metadata.get('uncertain'):
            if not event.answer:
                problem(422, 'CONFIRM_REQUIRED', '请先核对识别文字')
            source = 'uncertain'
        if answer.strip() != job.result_text.strip():
            source = 'manual_correction'
        chunk = 'matched' if t.contains(answer) else 'not_detected'
        only_chunk = chunk == 'matched' and any(
            len(tokens(answer)) == len(tokens(form))
            and all(related_form(w, x) for w, x in zip(tokens(form), tokens(answer)))
            for form in t.forms
        )
        if source in ('web', 'device') and chunk == 'matched' and (only_chunk or p.mode == 'recall'):
            outcome = (
                'recall_only'
                if not exposed and not p.hint_flags and p.mode != 'guided'
                else 'prompted_recall'
            )
        a.answer_text = answer
        a.status = 'succeeded'
        a.completed_at = at
    p.answer_at = at
    p.study_day = study_day(at)
    evidence = dict(
        answer=answer,
        hints=list(p.hint_flags),
        mode=p.mode,
        prior_exposure=exposed,
        transcription_job_id=event.transcription_job_id,
    )
    assessment = LinkAssessment(
        practice_id=p.id,
        owner_id=p.owner_id,
        link_id=p.link_id,
        version=1,
        meaning_result='not_applicable' if p.mode == 'recall' else 'not_checked',
        chunk_result=chunk,
        evidence_source=source,
        outcome=outcome,
        evidence=evidence,
    )
    settings = request.state.settings
    if settings.v3_review_enabled:
        evidence['policy_version'] = VERSION
        if action == 'submit' and source in ('device', 'web') and outcome == 'feedback_only':
            if p.mode == 'recall' or len(tokens(answer)) < 2:
                assessment.outcome = 'self_check'
                evidence['reason'] = 'short'
            else:
                enqueue(db, settings, p, a, assessment, request.app.state.text_provider is not None)
    db.add(assessment)
    if settings.v3_review_enabled and p.practice_kind != 'early':
        replay(db, t.link, p.study_day)
    return feedback(db, p, t, assessment, at)


@router.post('/link-practices/{practice_id}/events')
def events(practice_id: str, payload: Event, request: Request, response: Response, db=Depends(enabled)):
    if payload.action == 'retry' and request.state.ios_app:
        problem(403, 'DEVICE_ONLY', '请在手机上重新录音')

    def apply():
        decision = payload.action in ('correct', 'respond', 'manual_review')
        p, t = load(db, practice_id, allow_finished=decision)
        if p.practice_kind == 'story_audio':
            problem(409, 'STORY_ONLY', '请在情景整合练习中提交')
        if (
            (payload.action == 'respond') != (payload.choice is not None)
            or decision != (payload.expected_version is not None)
            or (payload.action == 'manual_review') != (payload.expected_revision is not None)
            or payload.action != 'submit'
            and (payload.transcription_job_id or payload.answer)
            or payload.hint
            and payload.action != 'hint'
        ):
            problem(422, 'INVALID_EVENT', '操作字段不匹配')
        if decision:
            if t.link.status not in ('pending', 'active'):
                problem(409, 'LINK_INACTIVE', '已暂停或归档的用法仅支持查看')
            if not request.state.settings.v3_review_enabled:
                problem(409, 'REVIEW_DISABLED', '复习排期尚未开启')
            result = followup(db, p, t, payload, now())
            if payload.action == 'manual_review':
                return result
        elif payload.action == 'hint':
            result = take_hint(p, t, payload.hint)
        elif payload.action == 'retry':
            from ownwords.training_submissions import retry_web_job

            if not p.attempt_id:
                problem(409, 'NO_RECORDING', '请先录音')
            a = db.get(TrainingAttempt, p.attempt_id)
            job = retry_web_job(
                db, a, 'retry:' + digest([p.id, payload.client_request_id]), request.state.settings
            )
            result = dict(job_id=job.id)
        elif payload.action == 'record':
            result = media(db, p)
        else:
            result = finish(db, p, t, payload, request)
        if 'outcome' in result and p.practice_kind in ('group', 'early'):
            review_groups.record_result(db, p, latest(db, p))
        # Event history carries classifications, never hint text, private answers or audio.
        fields = ('outcome', 'version', 'settled', 'due_on', 'hint', 'last', 'shows_target')
        details = {k:v for k,v in result.items() if k in fields}
        log(db, p, payload.action, payload.client_request_id, **details)
        return result

    result = write(db, 'practice.event', payload, practice_id, apply)
    if result.get('outcome') == 'verifying':
        response.status_code = 202
    return result


@router.get('/link-practices/{practice_id}')
def read(practice_id: str, db=Depends(enabled)):
    p, t = load(db, practice_id, allow_finished=True)
    attempt = db.get(TrainingAttempt, p.attempt_id) if p.attempt_id else None
    choices = hints(t, p.mode)
    revealed = [
        dict(hint=kind, value=choices[kind], last=index==len(choices),
             shows_target=kind in ('target','sentence') or t.contains(choices[kind]))
        for index,kind in enumerate(p.hint_flags,1) if kind in choices
    ]
    assessment = latest(db, p)
    day = db.get(LinkDailyResult, (p.owner_id, p.link_id, p.study_day)) if p.study_day else None
    return dict(
        practice_id=p.id,
        **p.prompt_snapshot,
        attempt_id=p.attempt_id,
        transcription_job_id=attempt.transcription_job_id if attempt else None,
        hints=revealed,
        assessment=feedback(db, p, t, assessment, now()) if assessment else None,
        daily_result=dict(practice_id=day.practice_id, version=day.assessment_version) if day else None,
    )
