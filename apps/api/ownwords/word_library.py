"""Browse vocabulary by the bank recorded on each linked expression."""
from collections import defaultdict

from sqlalchemy import case, func, select, true

from ownwords.models import Expression, ExpressionTag, ExpressionWord, Tag, Word, WordBank
from ownwords.ownership import current_owner
from ownwords.db import uses_links
from ownwords.services import iso, problem


def catalog_entries():
    """Expose the owner's JSON entries as rows without changing the storage format."""
    entry = func.json_each(WordBank.words).table_valued('key', 'value')
    return select(
        WordBank.id.label('bank_id'), WordBank.name.label('name'),
        entry.c.key.label('position'), entry.c.value.label('entry'),
        func.casefold(func.json_extract(entry.c.value, '$.text')).label('key'),
    ).select_from(WordBank).join(entry, true()).where(WordBank.owner_id == current_owner())


def _sources():
    return select(
        ExpressionWord.word_id, WordBank.id.label('bank_id'), WordBank.name,
    ).select_from(ExpressionWord).join(
        Expression, Expression.id == ExpressionWord.expression_id
    ).join(WordBank, WordBank.id == Expression.word_bank_id).where(
        Expression.owner_id == current_owner(), Expression.deleted_at.is_(None),
        WordBank.owner_id == current_owner(),
    ).distinct()


def _collected(bank_id='', word_id=None):
    # Group links before joining words. Otherwise SQLite can pair every owned
    # expression with every owned word before probing the association key.
    links = select(
        ExpressionWord.word_id, func.count().label('expression_count'),
        func.min(Expression.created_at).label('collected_at'),
    ).select_from(ExpressionWord).join(
        Expression, Expression.id == ExpressionWord.expression_id
    ).where(Expression.owner_id == current_owner(), Expression.deleted_at.is_(None))
    if word_id is not None:
        links = links.where(ExpressionWord.word_id == word_id)
    stats = links.group_by(ExpressionWord.word_id).subquery()
    query = select(Word.id, Word.text, Word.normalized_text, stats.c.expression_count,
                   stats.c.collected_at).join(stats, stats.c.word_id == Word.id).where(
                       Word.owner_id == current_owner())
    # Restrict membership, not the count/date of expressions from other sources.
    if bank_id:
        sources = _sources().with_only_columns(ExpressionWord.word_id)
        if bank_id == 'unassigned':
            query = query.where(Word.id.not_in(sources))
        else:
            query = query.where(Word.id.in_(sources.where(WordBank.id == bank_id)))
    return query


def _with_meaning(query):
    # Prefer the first source bank (by id), then the first catalog (by name).
    # Rank only entries for the requested words, not every word/bank combination.
    # A shared CTE keeps SQLite from expanding every bank's JSON for each word.
    words = query.cte().prefix_with('MATERIALIZED', dialect='sqlite')
    entries = catalog_entries().subquery()
    sources = _sources().subquery()
    ranked = select(
        words.c.id, func.json_extract(entries.c.entry, '$.meaning').label('meaning'),
        func.row_number().over(partition_by=words.c.id, order_by=(
            sources.c.bank_id.is_(None), sources.c.bank_id, entries.c.name,
        )).label('rank'),
    ).select_from(entries).join(words, words.c.normalized_text == entries.c.key).outerjoin(
        sources, (sources.c.word_id == words.c.id) & (sources.c.bank_id == entries.c.bank_id)
    ).subquery()
    return select(words, func.coalesce(ranked.c.meaning, '').label('meaning')).outerjoin(
        ranked, (words.c.id == ranked.c.id) & (ranked.c.rank == 1)
    )


def _items(db, rows):
    if not rows:
        return []
    sources = defaultdict(list)
    for word_id, bank_id, name in db.execute(_sources().where(
        ExpressionWord.word_id.in_([row.id for row in rows])
    ).order_by(WordBank.id)):
        sources[word_id].append({'id': bank_id, 'name': name})
    return [{'id': row.id, 'text': row.text, 'meaning': row.meaning,
             'expression_count': row.expression_count, 'collected_at': iso(row.collected_at),
             'banks': sources[row.id]} for row in rows]


def _ordering(columns, sort):
    key = {'newest': columns.collected_at.desc(), 'oldest': columns.collected_at,
           'az': columns.normalized_text, 'za': columns.normalized_text.desc()}[sort]
    return key, columns.normalized_text, columns.id


def list_words(db, sort, limit, offset, bank_id, q):
    query = _collected(bank_id)
    needle = q.strip().casefold()
    if needle:
        # Search the actual displayed meaning, including literal % and _ characters.
        query = _with_meaning(query)
        cols = query.selected_columns
        query = query.where(func.instr(func.casefold(cols.text + ' ' + cols.meaning), needle) > 0)
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    page = query.order_by(*_ordering(query.selected_columns, sort)).limit(limit).offset(offset)
    if not needle:
        page = _with_meaning(page)
        page = page.order_by(*_ordering(page.selected_columns, sort))
    items = _items(db, db.execute(page).all()) if offset < total else []
    return {'items': items, 'total': total, 'limit': limit, 'offset': offset}


def word_detail(db, word_id):
    stored = db.scalar(select(Word).where(Word.id == word_id, Word.owner_id == current_owner()))
    if not stored:
        problem(404, 'WORD_NOT_FOUND', '词汇不存在')
    rows = db.execute(_collected(word_id=word_id)).all()
    if not rows and uses_links(db):
        from ownwords.models import ChunkSense
        if not db.scalar(select(ChunkSense.id).filter_by(owner_id=current_owner(), word_id=word_id)):
            problem(404, 'WORD_NOT_FOUND', '词汇不存在或尚未关联表达')
    elif not rows and not (stored.learning_started_at or stored.mastered or stored.learned_at):
        problem(404, 'WORD_NOT_FOUND', '词汇不存在或尚未关联表达')
    sources = db.execute(_sources().where(ExpressionWord.word_id == word_id).order_by(WordBank.id)).all()
    source_ids = [row.bank_id for row in sources]
    entries = catalog_entries().subquery()
    match = db.execute(select(entries.c.bank_id, func.json_extract(entries.c.entry, '$.meaning')).where(
        entries.c.key == stored.normalized_text
    ).order_by(case((entries.c.bank_id.in_(source_ids), entries.c.bank_id), else_=None).nulls_last(),
               entries.c.name).limit(1)).first()
    date = rows[0].collected_at if rows else (None if uses_links(db) else stored.learning_started_at)
    tags = db.execute(select(Tag.id, Tag.name).join(ExpressionTag, ExpressionTag.tag_id == Tag.id)
        .join(Expression, Expression.id == ExpressionTag.expression_id)
        .join(ExpressionWord, ExpressionWord.expression_id == Expression.id)
        .where(Tag.owner_id == current_owner(), Expression.owner_id == current_owner(),
               Expression.deleted_at.is_(None), ExpressionWord.word_id == word_id)
        .distinct().order_by(Tag.name))
    return {'id': stored.id, 'text': stored.text, 'meaning': match[1] if match else '',
            'expression_count': rows[0].expression_count if rows else 0, 'collected_at': iso(date) if date else None,
            'banks': [{'id': row.bank_id, 'name': row.name} for row in sources],
            'learning_bank_id': match[0] if match else 'unassigned',
            'tags': [{'id': tag.id, 'name': tag.name} for tag in tags]}
