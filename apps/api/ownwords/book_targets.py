"""Exact book-to-sense joins. Membership has an order, never a learning status."""

from sqlalchemy import and_, delete, exists, func, insert, literal, or_, select

from ownwords.link_service import normalized
from ownwords.models import BookTarget as Target
from ownwords.models import ChunkSense, Expression, ExpressionWord, Word
from ownwords.models import SceneChunkLink as Link
from ownwords.ownership import current_owner
from ownwords.services import problem

PERSONAL_BANK = "unassigned"


def identity(term, meaning):
    # Match the respective normalization contracts used by attach_named and confirm_links.
    return term.strip().casefold(), normalized(meaning)


def index_book(db, bank, words=None):
    """Rebuild only the edited book, in the same transaction as its versioned JSON."""
    db.flush()
    db.execute(delete(Target).filter_by(owner_id=bank.owner_id, bank_id=bank.id))
    targets = {}
    for position, entry in enumerate(words if words is not None else bank.words):
        key = identity(entry["text"], entry.get("meaning", ""))
        targets.setdefault(
            key,
            dict(
                owner_id=bank.owner_id,
                bank_id=bank.id,
                term_key=key[0],
                gloss_key=key[1],
                term=entry["text"],
                meaning=entry.get("meaning", ""),
                question=entry.get("question", ""),
                position=position,
            ),
        )
    if targets:
        db.execute(insert(Target.__table__), list(targets.values()))


def membership():
    """Only resolved senses; a word without examples can still be an unseen target."""
    owner = current_owner()
    return (
        select(Target.bank_id, ChunkSense.id.label("sense_id"))
        .select_from(ChunkSense)
        .join(Word, Word.id == ChunkSense.word_id)
        .join(
            Target,
            and_(Target.term_key == Word.normalized_text, Target.gloss_key == ChunkSense.normalized_gloss),
        )
        .where(Target.owner_id == owner, ChunkSense.owner_id == owner, Word.owner_id == owner)
    )


def book_senses(bid):
    if bid == PERSONAL_BANK:
        return select(ChunkSense.id).where(
            ChunkSense.owner_id == current_owner(),
            ChunkSense.id.not_in(membership().with_only_columns(ChunkSense.id)),
        )
    return membership().with_only_columns(ChunkSense.id).where(Target.bank_id == bid)


def catalog(bid):
    """A projection common to listing, coverage and selection. Empty gloss = needs clarification."""
    owner = current_owner()
    if bid == PERSONAL_BANK:
        # Unassigned senses; also keep saved words with no known meaning visible for maintenance.
        saved = (
            select(ExpressionWord.word_id)
            .join(Expression, Expression.id == ExpressionWord.expression_id)
            .where(Expression.owner_id == owner, Expression.deleted_at.is_(None))
        )
        loose = or_(
            ChunkSense.id.in_(book_senses(bid)),
            and_(
                ChunkSense.id.is_(None),
                Word.id.in_(saved),
                Word.normalized_text.not_in(select(Target.term_key).where(Target.owner_id == owner)),
            ),
        )
        return (
            select(
                Word.normalized_text.label("key"),
                Word.text.label("term"),
                func.coalesce(ChunkSense.normalized_gloss, "").label("gloss_key"),
                func.coalesce(ChunkSense.gloss_zh, "").label("meaning"),
                Word.normalized_text.label("position"),
                literal("").label("question"),
                Word.id.label("word_id"),
                ChunkSense.id.label("sense_id"),
            )
            .select_from(Word)
            .outerjoin(ChunkSense, and_(ChunkSense.word_id == Word.id, ChunkSense.owner_id == owner))
            .where(Word.owner_id == owner, loose)
            .subquery()
        )
    return (
        select(
            Target.term_key.label("key"),
            Target.term,
            Target.gloss_key,
            Target.meaning,
            Target.position,
            Target.question,
            Word.id.label("word_id"),
            ChunkSense.id.label("sense_id"),
        )
        .select_from(Target)
        .outerjoin(Word, and_(Word.owner_id == owner, Word.normalized_text == Target.term_key))
        .outerjoin(
            ChunkSense,
            and_(
                ChunkSense.owner_id == owner,
                ChunkSense.word_id == Word.id,
                ChunkSense.normalized_gloss == Target.gloss_key,
            ),
        )
        .where(Target.owner_id == owner, Target.bank_id == bid)
        .subquery()
    )


def has_links(t, status=None):
    condition = [Link.owner_id == current_owner(), Link.sense_id == t.c.sense_id]
    if status:
        condition.append(Link.status == status)
    return exists().where(*condition)


def unseen(t):
    return and_(t.c.gloss_key != "", ~has_links(t))


def coverage(db, banks):
    owner = current_owner()
    # Count book sizes without joining a 10,000-row catalog to every example.
    for item in banks.values():
        item.update(total=0, covered=0, unseen=0, unresolved=0)
    for bid, total, unresolved in db.execute(
        select(Target.bank_id, func.count(), func.count().filter(Target.gloss_key == ""))
        .where(Target.owner_id == owner)
        .group_by(Target.bank_id)
    ):
        banks[bid].update(total=total - unresolved, unresolved=unresolved)
    matches = membership().subquery()
    covered = select(Link.sense_id).where(Link.owner_id == owner).distinct()
    for bid, count in db.execute(
        select(matches.c.bank_id, func.count())
        .where(matches.c.sense_id.in_(covered))
        .group_by(matches.c.bank_id)
    ):
        banks[bid]["covered"] = count
    for item in banks.values():
        item["unseen"] = item["total"] - item["covered"]
    personal = catalog(PERSONAL_BANK)
    total, known, unresolved = db.execute(
        select(
            func.count(),
            func.count().filter(has_links(personal)),
            func.count().filter(personal.c.gloss_key == ""),
        ).select_from(personal)
    ).one()
    if total:
        banks[PERSONAL_BANK] = dict(
            id=PERSONAL_BANK,
            name="我的词汇",
            due=0,
            pending=0,
            practiced=0,
            next_due_on=None,
            total=total - unresolved,
            covered=known,
            unseen=total - unresolved - known,
            unresolved=unresolved,
        )


def entry_query(t):
    return select(t.c.term, t.c.meaning, t.c.question, t.c.word_id, t.c.sense_id)


def linked_materials(sense_ids):
    from ownwords.models import LinkExample, TrainingUnit

    return (
        select(Link.sense_id, TrainingUnit.expression_id)
        .select_from(Link)
        .join(LinkExample, LinkExample.link_id == Link.id)
        .join(TrainingUnit, TrainingUnit.id == LinkExample.unit_id)
        .join(Expression, Expression.id == TrainingUnit.expression_id)
        .where(
            Link.owner_id == current_owner(),
            Link.sense_id.in_(sense_ids),
            LinkExample.active.is_(True),
            TrainingUnit.active.is_(True),
            Expression.deleted_at.is_(None),
        )
        .distinct()
    )


def usage_items(db, rows, status="all"):
    from ownwords.word_learning import saved_counts

    words = [r.word_id for r in rows if r.word_id and not r.meaning]
    senses = [r.sense_id for r in rows if r.sense_id]
    saved = dict(db.execute(saved_counts(words)).all()) if words else {}
    counts = {}
    saved_by_sense = {}
    if senses:
        materials = linked_materials(senses).subquery()
        saved_by_sense = dict(
            db.execute(select(materials.c.sense_id, func.count()).group_by(materials.c.sense_id)).all()
        )
        q = (
            select(Link.sense_id, Link.status, func.count())
            .where(Link.owner_id == current_owner(), Link.sense_id.in_(senses))
            .group_by(Link.sense_id, Link.status)
        )
        if status != "all":
            q = q.where(Link.status == status)
        for sid, state, n in db.execute(q):
            counts.setdefault(sid, {})[state] = n
    return [
        dict(
            text=r.term,
            meaning=r.meaning,
            question=r.question,
            id=r.word_id,
            sense_id=r.sense_id,
            saved_count=saved_by_sense.get(r.sense_id, 0) if r.meaning else saved.get(r.word_id, 0),
            link_counts=counts.get(r.sense_id, {}),
            link_count=sum(counts.get(r.sense_id, {}).values()),
        )
        for r in rows
    ]


def entries(db, bank, status, sort, needle, limit, offset):
    t = catalog(bank["id"])
    q = entry_query(t)
    if status == "unlinked":
        q = q.where(~has_links(t))
    elif status != "all":
        q = q.where(has_links(t, status))
    if needle:
        q = q.where(or_(func.instr(t.c.key, needle) > 0, func.instr(func.casefold(t.c.meaning), needle) > 0))
    total = db.scalar(q.with_only_columns(func.count(), maintain_column_froms=True))
    position = t.c.position
    if bank["id"] == PERSONAL_BANK:
        bank["word_count"] = db.scalar(select(func.count()).select_from(t))
        if sort in ("new", "newest", "oldest"):
            position = (
                select(func.min(Expression.created_at))
                .join(ExpressionWord)
                .where(
                    ExpressionWord.word_id == t.c.word_id,
                    Expression.owner_id == current_owner(),
                    Expression.deleted_at.is_(None),
                )
                .correlate(t)
                .scalar_subquery()
            )
    order = {"az": t.c.key, "za": t.c.key.desc(), "new": position.desc(), "newest": position.desc()}.get(
        sort, position
    )
    rows = (
        db.execute(q.order_by(order, t.c.key, t.c.gloss_key).limit(limit).offset(offset)).all()
        if total > offset
        else []
    )
    return {
        **bank,
        "items": usage_items(db, rows, status),
        "total": total,
        "limit": limit,
        "offset": offset,
        "link_mode": True,
        "sense_mode": True,
    }


def one_entry(db, bid, word, meaning):
    t = catalog(bid)
    q = entry_query(t).where(t.c.key == word.casefold().strip())
    if meaning is not None:
        q = q.where(t.c.gloss_key == normalized(meaning))
    rows = db.execute(q.order_by(t.c.position).limit(2)).all()
    if not rows:
        problem(404, "WORD_NOT_FOUND", "词书中没有这个词义")
    if len(rows) > 1:
        return dict(
            text=word,
            meaning="",
            question="",
            saved_count=0,
            meaning_choices=list(db.scalars(q.with_only_columns(t.c.meaning).order_by(t.c.position))),
        )
    return usage_items(db, rows)[0]


def meanings(db, term):
    owner = current_owner()
    term_key = term.strip().casefold()
    linked = (
        select(ChunkSense.gloss_zh)
        .join(Word, Word.id == ChunkSense.word_id)
        .where(Word.owner_id == owner, ChunkSense.owner_id == owner, Word.normalized_text == term_key)
    )
    entries = select(Target.meaning).where(
        Target.owner_id == owner, Target.term_key == term_key, Target.gloss_key != ""
    )
    return list(db.scalars(linked.union(entries).limit(30)))
