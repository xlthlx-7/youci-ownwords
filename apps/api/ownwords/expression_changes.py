"""Atomic library edits that leave saved language and practice history intact."""

from sqlalchemy import func, select, update

from ownwords.models import Job, Scene, Tag, TrainingAttempt, TrainingUnit, now
from ownwords.ownership import current_owner
from ownwords.link_service import reconcile_examples
from ownwords.services import attach_named, problem
from ownwords.word_learning import remember_expression_learning


def soft_delete_expressions(db, expressions):
    active = [expression for expression in expressions if expression.deleted_at is None]
    if not active:
        return
    owner = current_owner()
    deleted_at = now()
    for expression in active:
        remember_expression_learning(db, expression)
        expression.deleted_at = deleted_at
    reconcile_examples(db, [expression.id for expression in active])
    attempts = select(TrainingAttempt.id).join(TrainingUnit, TrainingUnit.id == TrainingAttempt.unit_id).where(
        TrainingUnit.expression_id.in_([expression.id for expression in active]), TrainingAttempt.owner_id == owner,
    )
    db.execute(update(Job).where(Job.owner_id == owner, Job.attempt_id.in_(attempts), Job.status.in_(('queued', 'running'))).values(
        status='failed', error_code='MATERIAL_DELETED', error_message='这份表达已被删除', completed_at=deleted_at,
    ))


def adjust_expression_associations(db, expressions, relation, mode, names):
    requested = [name.casefold() for name in names]
    changes = []
    for expression in expressions:
        existing = {item.normalized_name: item for item in getattr(expression, relation)}
        if mode == 'add':
            desired = list(dict.fromkeys([*existing, *requested]))
        elif mode == 'remove':
            desired = [key for key in existing if key not in requested]
        else:
            desired = requested
        if len(desired) > 10:
            problem(422, 'BULK_ASSOCIATION_LIMIT', '每份表达最多可添加 10 个场景或 10 个标签')
        if set(desired) != set(existing):
            changes.append((expression, existing, desired))
    if not changes:
        return 0

    kind = Scene if relation == 'scenes' else Tag
    attached = {item.normalized_name: item for item in attach_named(db, names, kind)} if mode != 'remove' else {}
    owner, updated_at = current_owner(), now()
    for expression, existing, desired in changes:
        by_name = {**existing, **attached}
        setattr(expression, relation, [by_name[key] for key in desired])
        revision = expression.revision
        expression.revision = revision + 1
        expression.updated_at = updated_at
        # Metadata changed; existing content-bound questions remain valid on the new revision.
        db.execute(update(TrainingUnit).where(TrainingUnit.owner_id == owner, TrainingUnit.expression_id == expression.id,
            TrainingUnit.active.is_(True), TrainingUnit.cues['question_revision'].as_integer() == revision).values(
            cues=func.json_set(TrainingUnit.cues, '$.question_revision', expression.revision),
        ))
    if relation == 'scenes':
        reconcile_examples(db, [expression.id for expression, _, _ in changes])
    return len(changes)
