"""Word progress and linked sentence views, shared across all material sources."""

from collections import defaultdict
from itertools import batched

from sqlalchemy import func, select

from ownwords.keyword_feedback import phrase_position, tokens
from ownwords.models import Expression, ExpressionWord, PracticeRecord, Sentence, TrainingUnit, Word, now
from ownwords.ownership import current_owner
from ownwords.db import uses_links
from ownwords.practice_summary import completed_sentence_units
from ownwords.services import iso, serialize_many


def sentence_units(db, expressions):
    grouped = defaultdict(list)
    for ids in batched(dict.fromkeys(expressions), 500):
        units = db.scalars(select(TrainingUnit).where(
            TrainingUnit.owner_id == current_owner(), TrainingUnit.expression_id.in_(ids),
            TrainingUnit.kind == 'sentence', TrainingUnit.active.is_(True),
        ).order_by(TrainingUnit.position))
        for unit in units:
            grouped[unit.expression_id].append(unit)
    return grouped


def matches_word(unit, key, single_sentence):
    # A word attached to a single-sentence material is associated with that sentence.
    return single_sentence or any(
        usage['word'].casefold() == key for usage in unit.cues.get('target_usages', [])
    ) or phrase_position(tokens(unit.en), tokens(key)) >= 0


def remember_expression_learning(db, expression, unit=None):
    """Snapshot levels earned before deletion/edit, or just earned during evaluation."""
    if uses_links(db):
        return
    for word in expression.words:
        if word.learning_started_at is None:
            word.learning_started_at = expression.created_at
    pending = [word for word in expression.words if word.learned_at is None]
    if not pending:
        return
    units = [unit] if unit is not None else sentence_units(db, [expression.id])[expression.id]
    completed = completed_sentence_units(db, units)
    if not completed:
        return
    for word in pending:
        if any(candidate.id in completed and matches_word(candidate, word.normalized_text, len(expression.sentences) == 1)
               for candidate in units):
            word.learned_at = now()


def saved_counts(ids=None):
    query = select(ExpressionWord.word_id, func.count()).join(
        Expression, Expression.id == ExpressionWord.expression_id
    ).where(Expression.owner_id == current_owner(), Expression.deleted_at.is_(None))
    if ids is not None:
        query = query.where(ExpressionWord.word_id.in_(ids))
    return query.group_by(ExpressionWord.word_id)


def legacy_learned_ids(db, candidates):
    """Check unsnapshotted achievements without hydrating every linked expression."""
    single = select(func.count(Sentence.id)).where(
        Sentence.expression_id == Expression.id
    ).correlate(Expression).scalar_subquery() == 1
    eligible = select(PracticeRecord.unit_id).where(
        PracticeRecord.expression_id == Expression.id, PracticeRecord.eligible.is_(True)
    ).correlate(Expression)
    rows = db.execute(select(Word.id, Word.normalized_text, TrainingUnit, single)
        .select_from(Word).join(ExpressionWord, ExpressionWord.word_id == Word.id)
        .join(Expression, Expression.id == ExpressionWord.expression_id)
        .join(TrainingUnit, TrainingUnit.expression_id == Expression.id)
        .where(Word.owner_id == current_owner(), Word.id.in_(candidates),
               Expression.owner_id == current_owner(), Expression.deleted_at.is_(None),
               TrainingUnit.owner_id == current_owner(), TrainingUnit.active.is_(True),
               TrainingUnit.kind == 'sentence', TrainingUnit.id.in_(eligible)))
    matches = defaultdict(set)
    units = {}
    for word_id, key, unit, is_single in rows:
        if matches_word(unit, key, is_single):
            matches[unit.id].add(word_id)
            units[unit.id] = unit
    return {word_id for uid in completed_sentence_units(db, units.values()) for word_id in matches[uid]}


def learning_row(entry, word, saved_count, earned):
    learned = bool((word and word.learned_at) or earned)
    started = bool(saved_count or (word and word.learning_started_at) or learned)
    mastered = bool(word and word.mastered)
    return {**entry, 'id': word.id if word else None, 'learned': learned, 'mastered': mastered,
            'status': 'mastered' if mastered else 'learned' if learned else 'learning' if started else 'unlearned',
            'saved_count': saved_count, 'collected_at': iso(word.learning_started_at) if word and word.learning_started_at else None}


def linked_question_answers(db, expressions, key):
    grouped = sentence_units(db, (expression.id for expression in expressions))
    result = []
    for expression, item in zip(expressions, serialize_many(db, expressions, include_questions=True)):
        by_sentence = {unit.sentence_ids[0]: unit for unit in grouped[expression.id] if len(unit.sentence_ids) == 1}
        matched = []
        for sentence in item['sentences']:
            unit = by_sentence.get(sentence['id'])
            if unit and matches_word(unit, key, len(expression.sentences) == 1):
                matched.append(sentence['id'])
        result.append({**item, 'matched_sentence_ids': matched})
    return result
