"""Rebuild just the affected suffix of one use, inside the caller's write transaction."""

from dataclasses import replace
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import aliased

from ownwords.models import Job, LinkAssessment, LinkDailyResult as Daily, LinkEvent, LinkPractice
from ownwords.review_policy import Schedule, settle, utc


def latest_query(owner, lid):
    newer = aliased(LinkAssessment)
    return (
        select(LinkPractice, LinkAssessment)
        .join(LinkAssessment, LinkAssessment.practice_id == LinkPractice.id)
        .where(
            LinkPractice.owner_id == owner,
            LinkPractice.link_id == lid,
            ~select(newer.practice_id)
            .where(newer.practice_id == LinkPractice.id, newer.version > LinkAssessment.version)
            .exists(),
        )
    )


def daily_query(link):
    return select(Daily).filter_by(owner_id=link.owner_id, link_id=link.id)


def replay(db, link, since):
    db.flush()
    owner, lid = link.owner_id, link.id
    days = daily_query(link)
    prior = db.scalar(days.where(Daily.study_day < since).order_by(Daily.study_day.desc()).limit(1))
    state = Schedule.restore(prior.after) if prior else Schedule()
    existing = {row.study_day: row for row in db.scalars(days.where(Daily.study_day >= since))}
    manual = select(LinkEvent.data).filter_by(owner_id=owner, link_id=lid, kind='manual_review')
    if prior:
        manual = manual.where(LinkEvent.data['day'].as_string() > prior.study_day.isoformat())
    overrides = {date.fromisoformat(m['day']): date.fromisoformat(m['due_on']) for m in db.scalars(manual)}
    answers = (
        latest_query(owner, lid)
        .where(LinkPractice.study_day >= since)
        .order_by(LinkPractice.answer_at, LinkPractice.id)
    )
    grouped = {}
    for p, a in db.execute(answers):
        if a.evidence.get('policy_version'):
            grouped.setdefault(p.study_day, []).append((p, a))
    for day in sorted(grouped.keys() | overrides.keys()):
        row = existing.get(day)
        for p, a in grouped.get(day, []):
            version = a.evidence['policy_version']
            after = settle(state, p.answer_at, a.outcome, p.practice_kind, version)
            if not after:
                continue
            if row is None:
                row = Daily(owner_id=owner, link_id=lid, study_day=day)
                db.add(row)
            existing.pop(day, None)
            row.practice_id, row.assessment_version = p.id, a.version
            row.policy_version, row.before = version, state.snapshot()
            state = after
            break
        if day in overrides:
            state = replace(
                state, due_on=overrides[day], interval_days=3, can_archive=False, reason='manual_review'
            )
        if row is not None and day not in existing:
            row.after = state.snapshot()
    for row in existing.values():
        db.delete(row)
    # SQLite returns UTC timestamps without an offset. A replay of the same
    # instant must not invalidate a still-current link revision.
    if (utc(link.last_settled_at) if link.last_settled_at else None) != state.last_settled_at:
        link.last_settled_at = state.last_settled_at
    link.last_outcome = state.last_outcome
    link.independent_streak, link.interval_days = state.independent_streak, state.interval_days
    link.due_on = None if link.status == 'archived' else state.due_on
    if link.status in ('active', 'pending'):
        link.status = 'active' if link.due_on else 'pending'
    db.flush()


def status(db, p, a, link):
    day = db.get(Daily, (link.owner_id, link.id, p.study_day))
    settled = bool(day and day.practice_id == p.id and day.assessment_version == a.version)
    current = settled and not db.scalar(daily_query(link).where(Daily.study_day > p.study_day).limit(1))
    pending = (
        db.scalar(
            latest_query(link.owner_id, link.id)
            .join(Job, Job.id == LinkAssessment.evidence['evaluation_job_id'].as_string())
            .where(
                LinkAssessment.outcome == 'verifying',
                LinkPractice.answer_at <= p.answer_at,
                Job.owner_id == link.owner_id,
                Job.status.in_(('queued', 'running')),
            )
            .limit(1)
        )
        is not None
    )
    snapshot = day.after if settled else {}
    available = current and not pending and link.status == 'active'
    return dict(
        settled=settled,
        due_on=link.due_on.isoformat() if link.due_on else None,
        interval_days=link.interval_days,
        independent_streak=link.independent_streak,
        revision=link.revision,
        pending_earlier=pending and a.outcome != 'verifying',
        reason=snapshot.get('reason')
        or ('same_day' if day else 'early' if link.due_on and p.study_day < link.due_on else 'unsettled'),
        can_archive=bool(available and snapshot.get('can_archive')),
        can_defer=bool(
            available
            and a.outcome == 'self_success'
            and snapshot.get('repeated', 0) >= 2
            and snapshot.get('reason') != 'manual_review'
        ),
        suggest_pause=bool(available and a.outcome == 'alternative' and snapshot.get('repeated', 0) >= 2),
    )


def defer(db, p, a, link, key):
    due = p.study_day + timedelta(days=3)
    db.add(
        LinkEvent(
            owner_id=p.owner_id,
            link_id=p.link_id,
            practice_id=p.id,
            kind='manual_review',
            client_request_id=key,
            data=dict(day=p.study_day.isoformat(), due_on=due.isoformat()),
        )
    )
    replay(db, link, p.study_day)


def archive(db, link, payload, at):
    """The composite daily key plus the winning practice/version protect stale dialogs."""
    from ownwords.models import LinkAssessment
    from ownwords.review_policy import study_day
    from ownwords.services import problem

    if not (payload.practice_id and payload.study_day and payload.assessment_version):
        problem(422, 'ARCHIVE_BASIS_REQUIRED', '请提供本次复习的判定依据')
    row = db.get(Daily, (link.owner_id, link.id, payload.study_day))
    if (
        not row
        or row.practice_id != payload.practice_id
        or row.assessment_version != payload.assessment_version
        or link.status != 'active'
        or link.interval_days != 30
        or not link.due_on
        or not payload.study_day <= study_day(at) < link.due_on
        or row.before.get('interval_days') != 30
        or not row.before.get('due_on')
        or row.before['due_on'] > payload.study_day.isoformat()
    ):
        problem(409, 'ARCHIVE_CHANGED', '归档资格已变化，请刷新后再试')
    p = db.get(LinkPractice, row.practice_id)
    a = db.get(LinkAssessment, (p.id, row.assessment_version))
    if a.outcome != 'independent' or not status(db, p, a, link)['can_archive']:
        problem(409, 'ARCHIVE_CHANGED', '当前判定不可归档，请刷新后再试')
    link.status = 'archived'
    link.archived_at = at
    link.due_on = None
