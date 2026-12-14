"""Read-only, account-scoped v3.1 pilot checks. No enrollment or private text exports."""

from collections.abc import Iterable
from dataclasses import dataclass

from sqlalchemy import func, select

from ownwords.models import (
    LearningGroup,
    LearningGroupItem,
    LinkAssessment,
    LinkPractice,
    SceneChunkLink,
)
from ownwords.ownership import current_owner


def spoken_links():
    # An explicit "forgot", discarded recording or system error is not an oral response.
    return (
        select(LinkPractice.link_id)
        .join(LinkAssessment, LinkAssessment.practice_id == LinkPractice.id)
        .where(
            LinkPractice.owner_id == current_owner(),
            LinkAssessment.owner_id == current_owner(),
            LinkPractice.answer_at.is_not(None),
            LinkAssessment.evidence_source.in_(("device", "web")),
        )
        .distinct()
    )


def ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def learning_counts(db):
    """One account over its full local history. Only aggregate counts leave this function."""
    owner = current_owner()
    started = db.scalar(select(func.count()).select_from(LearningGroup).filter_by(owner_id=owner))
    first_confirmations, confirmed, spoken = db.execute(
        select(
            func.count(func.distinct(LearningGroupItem.group_id)),
            func.count(LearningGroupItem.id),
            func.count().filter(LearningGroupItem.link_id.in_(spoken_links())),
        ).where(LearningGroupItem.owner_id == owner, LearningGroupItem.link_id.is_not(None))
    ).one()
    pairs = (
        select(SceneChunkLink.sense_id, SceneChunkLink.scene_id)
        .where(SceneChunkLink.owner_id == owner)
        .distinct()
        .subquery()
    )
    usages, senses = db.execute(
        select(func.count(), func.count(func.distinct(pairs.c.sense_id))).select_from(pairs)
    ).one()
    return dict(
        started=started,
        groups_with_confirmation=first_confirmations,
        group_confirmation_rate=ratio(first_confirmations, started),
        confirmed=confirmed,
        spoken=spoken,
        first_practice_rate=ratio(spoken, confirmed),
        scene_extensions=usages - senses,
    )


@dataclass(frozen=True)
class PilotRow:
    """One de-identified participant after the observation window, never a normal review."""

    locked: int
    returned: bool
    passed: int = 0
    technical_failures: int = 0
    missing_questions: int = 0
    withdrew: bool = False

    def __post_init__(self):
        counts = [self.locked, self.passed, self.technical_failures, self.missing_questions]
        if (
            any(type(n) is not int or n < 0 for n in counts)
            or not 1 <= self.locked <= 3
            or sum(counts[1:]) > self.locked
            or (self.passed and not self.returned)
        ):
            raise ValueError("Invalid pilot counts")


def pilot_summary(participants: Iterable[PilotRow]):
    """Offline rehearsal only. Equal weight per person, including zero for a non-returner."""
    rows = list(participants)
    return dict(
        participants=len(rows),
        returned=sum(r.returned for r in rows),
        withdrawals=sum(r.withdrew for r in rows),
        technical_failures=sum(r.technical_failures for r in rows),
        missing_questions=sum(r.missing_questions for r in rows),
        day7_rate=ratio(sum(r.passed / r.locked for r in rows), len(rows)),
    )
