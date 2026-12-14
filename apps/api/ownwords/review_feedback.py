"""Client-safe feedback and version-checked user decisions."""

from sqlalchemy import select

from ownwords.link_assessment import latest, revise
from ownwords.models import Job, TrainingAttempt
from ownwords.review_policy import study_day
from ownwords.review_settlement import defer, replay, status
from ownwords.services import problem

ACTIONS = {
    'ask_alternative_reason': ('alternative', 'forgot', 'unsuitable'),
    'check_intent': ('needs_practice', 'unsuitable'),
    'self_check': ('self_success', 'needs_practice', 'unsuitable'),
}
HIDDEN = {'verifying', 'ask_alternative_reason', 'skipped', 'unsuitable', 'withdrawn', 'invalidated'}


def feedback(db, p, t, a, at):
    data = dict(
        outcome=a.outcome,
        version=a.version,
        source=a.evidence_source,
        chunk_result=a.chunk_result,
        meaning_result=a.meaning_result,
        study_day=p.study_day.isoformat(),
        link_id=p.link_id,
        settled=False,
    )
    if a.outcome not in HIDDEN:
        data.update(target=t.word, reference=t.en)
    if not a.evidence.get('policy_version'):
        return data
    data.update(status(db, p, a, t.link))
    data['can_defer'] = data['can_defer'] and p.study_day == study_day(at)
    data['actions'] = list(ACTIONS.get(a.outcome, ()))
    data['prompted'] = bool(p.hint_flags or p.mode == 'guided' or a.evidence['prior_exposure'])
    data['can_correct'] = a.outcome not in (
        'skipped',
        'withdrawn',
        'unsuitable',
        'invalidated',
        'feedback_only',
    )
    if a.outcome == 'verifying':
        data['evaluation_job_id'] = a.evidence['evaluation_job_id']
    if a.outcome == 'self_check':
        data['unavailable_reason'] = a.evidence.get('reason')
    if a.outcome == 'withdrawn':
        data['previous_due_on'] = a.evidence['previous_due_on']
    if a.outcome not in HIDDEN and a.evidence.get('verdict') and a.meaning_result != 'uncertain':
        verdict = a.evidence['verdict']
        data.update(comment=verdict['feedback'], quote=verdict['meaning_quote'])
    data['archived'] = t.link.status == 'archived'
    data['can_archive'] = bool(data['can_archive'] and t.link.due_on and study_day(at) < t.link.due_on)
    if t.link.status in ('paused', 'archived'):
        data.update(actions=[], can_correct=False, can_defer=False)
    return data


def followup(db, p, t, event, at):
    a = latest(db, p)
    if not a or not a.evidence.get('policy_version') or a.version != event.expected_version:
        problem(409, 'ASSESSMENT_CHANGED', '判定已变化，请刷新后再操作')
    view = feedback(db, p, t, a, at)
    if event.action == 'manual_review':
        if not view['can_defer'] or view['revision'] != event.expected_revision:
            problem(409, 'DATE_CHANGED', '本次排期已更新或不满足手动调整条件')
        defer(db, p, a, t.link, event.client_request_id)
        return feedback(db, p, t, a, at)
    if event.action == 'correct' and view['can_correct']:
        if a.outcome == 'verifying':
            job = db.scalar(select(Job).filter_by(owner_id=p.owner_id, id=a.evidence['evaluation_job_id']))
            if job and job.status in ('queued', 'running'):
                job.status = 'failed'
                job.error_code = 'WITHDRAWN'
                job.completed_at = at
                db.get(TrainingAttempt, p.attempt_id).status = 'succeeded'
        new = revise(db, p, a, 'withdrawn', source='correction', previous_due_on=view['due_on'])
    elif event.action == 'respond' and event.choice in view['actions']:
        new = revise(db, p, a, event.choice, source='self_report')
        if event.choice in ('unsuitable', 'alternative'):
            t.retire_question(db, p)
    else:
        problem(409, 'INVALID_DECISION', '这项操作不适用于当前判定')
    if p.practice_kind != 'early':
        replay(db, t.link, p.study_day)
    return feedback(db, p, t, new, at)
