"""Word progress and linked sentence views, shared across all material sources."""

from collections import defaultdict
from itertools import batched

from sqlalchemy import select

from ownwords.keyword_feedback import phrase_position, tokens
from ownwords.models import Expression, TrainingUnit, Word, now
from ownwords.ownership import current_owner
from ownwords.practice_summary import completed_sentence_units
from ownwords.services import iso, serialize


def linked_word_expressions(db, words):
    result = defaultdict(list)
    for keys in batched(dict.fromkeys(words), 500):
        expressions = db.scalars(select(Expression).where(
            Expression.owner_id == current_owner(), Expression.deleted_at.is_(None),
            Expression.words.any(Word.normalized_text.in_(keys)),
        ).order_by(Expression.created_at.desc(), Expression.id))
        wanted = set(keys)
        for expression in expressions:
            for word in expression.words:
                if word.normalized_text in wanted:
                    result[word.normalized_text].append(expression)
    return result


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


def earned_word_keys(db, links):
    expressions = {expression.id: expression for group in links.values() for expression in group}
    grouped = sentence_units(db, expressions)
    completed = completed_sentence_units(db, (unit for units in grouped.values() for unit in units))
    return {key for key, group in links.items() if any(
        unit.id in completed and matches_word(unit, key, len(expression.sentences) == 1)
        for expression in group for unit in grouped[expression.id]
    )}


def remember_expression_learning(db, expression, unit=None):
    """Snapshot levels earned before deletion/edit, or just earned during evaluation."""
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


def learning_row(entry, word, expressions, earned):
    learned = bool((word and word.learned_at) or earned)
    started = bool(expressions or (word and word.learning_started_at) or learned)
    mastered = bool(word and word.mastered)
    return {**entry, 'id': word.id if word else None, 'learned': learned, 'mastered': mastered,
            'status': 'mastered' if mastered else 'learned' if learned else 'learning' if started else 'unlearned',
            'saved_count': len(expressions), 'collected_at': iso(word.learning_started_at) if word else None}


def linked_question_answers(db, expressions, key):
    grouped = sentence_units(db, (expression.id for expression in expressions))
    result = []
    for expression in expressions:
        item = serialize(expression, include_questions=True)
        by_sentence = {unit.sentence_ids[0]: unit for unit in grouped[expression.id] if len(unit.sentence_ids) == 1}
        matched = []
        for sentence in item['sentences']:
            unit = by_sentence.get(sentence['id'])
            if unit and matches_word(unit, key, len(expression.sentences) == 1):
                matched.append(sentence['id'])
        result.append({**item, 'matched_sentence_ids': matched})
    return result
