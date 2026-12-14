"""V1 scheduling. Dates are Beijing learning days, durations use UTC instants."""

from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

BEIJING = ZoneInfo('Asia/Shanghai')
VERSION = 1
INTERVALS = (3, 7, 14, 30)
REVIEW_TOMORROW = frozenset(
    {
        'forgot',
        'recall_only',
        'prompted_recall',
        'assisted',
        'alternative',
        'needs_practice',
        'self_success',
    }
)


def utc(at: datetime):
    return at.astimezone(timezone.utc) if at.tzinfo else at.replace(tzinfo=timezone.utc)


def study_day(at: datetime):
    return utc(at).astimezone(BEIJING).date()


@dataclass(frozen=True)
class Schedule:
    due_on: date | None = None
    last_settled_at: datetime | None = None
    last_outcome: str | None = None
    independent_streak: int = 0
    interval_days: int | None = None
    repeated: int = 0
    can_archive: bool = False
    reason: str = 'pending'

    def snapshot(self):
        return {
            key: value.isoformat() if isinstance(value, date) else value
            for key, value in asdict(self).items()
        }

    @classmethod
    def restore(cls, data):
        fields = dict(data)
        if fields.get('due_on'):
            fields['due_on'] = date.fromisoformat(fields['due_on'])
        if fields.get('last_settled_at'):
            fields['last_settled_at'] = datetime.fromisoformat(fields['last_settled_at'])
        return cls(**fields)


def settle(previous: Schedule, at: datetime, outcome: str, kind='direct', version=VERSION) -> Schedule | None:
    """None means no daily slot consumed. Earlier evidence remains immutable."""
    if version != 1:
        raise ValueError('Unknown review policy')
    day = study_day(at)
    last = previous.last_settled_at
    if kind not in ('direct', 'group') or (previous.due_on and day < previous.due_on):
        return None
    if last and study_day(last) >= day:
        return None
    streak, interval, archive, reason = 0, 1, False, outcome
    if outcome == 'independent':
        if last and utc(at) - utc(last) < timedelta(hours=12):
            streak, reason = previous.independent_streak, 'under_12h'
        else:
            streak = previous.independent_streak + 1
            interval = INTERVALS[min(streak, len(INTERVALS)) - 1]
            archive = previous.interval_days == 30 and previous.due_on is not None
    elif outcome not in REVIEW_TOMORROW:
        return None
    repeats = previous.repeated + 1 if previous.last_outcome == outcome else 1
    return Schedule(
        day + timedelta(days=interval), utc(at), outcome, streak, interval, repeats, archive, reason
    )
