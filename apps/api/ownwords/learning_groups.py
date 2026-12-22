"""Fixed, resumable new-word groups. The selected scene is a prompt preference, not a filter."""

from sqlalchemy import func, select, tuple_

from ownwords import book_targets, review_groups
from ownwords.learning_metrics import spoken_links
from ownwords.link_routes import valid_examples
from ownwords.link_service import confirm_links, expression_links
from ownwords.models import (
    Expression,
    LinkExample,
    LinkPractice,
    WordBank,
)
from ownwords.models import (
    LearningGroup as Group,
)
from ownwords.models import (
    LearningGroupItem as Item,
)
from ownwords.models import (
    SceneChunkLink as Link,
)
from ownwords.ownership import current_owner
from ownwords.services import apply_fields, payload_hash, problem
from ownwords.wordbanks import PERSONAL_BANK, bank_version


def find(db, gid):
    group = db.scalar(select(Group).filter_by(owner_id=current_owner(), id=gid))
    if not group:
        problem(404, "LEARNING_NOT_FOUND", "没有找到这组新词")
    return group


def book(db, bid, *, version=False):
    if bid == PERSONAL_BANK:
        return "我的词汇", ""
    q = select(WordBank if version else WordBank.name).filter_by(id=bid, owner_id=current_owner())
    value = db.scalar(q)
    if not value:
        problem(404, "BANK_NOT_FOUND", "请重新选择词书")
    return (value.name, bank_version(value)) if version else (value, "")


def current(items):
    return min(
        (i for i in items if i.state in ("pending", "practice")),
        key=lambda i: (i.skips, i.position),
        default=None,
    )


def finish_if_ready(group, items, at):
    if not current(items) and group.status == "active":
        group.status = "completed"
        group.ended_at = at


def refresh(db, group, at):
    items = db.scalars(
        select(Item).filter_by(owner_id=current_owner(), group_id=group.id).order_by(Item.position)
    ).all()
    targets = {}
    if group.status != "active":
        return items, targets
    pending = [(i.term_key, i.gloss_key) for i in items if i.state == "pending"]
    if pending:
        t = book_targets.catalog(group.bank_id)
        q = select(t).where(tuple_(t.c.key, t.c.gloss_key).in_(pending), book_targets.unseen(t))
        targets = {(row.key, row.gloss_key): row for row in db.execute(q)}
    practicing = [i.link_id for i in items if i.state == "practice"]
    usable = set()
    if practicing:
        usable = set(
            db.scalars(
                valid_examples(practicing)
                .with_only_columns(LinkExample.id)
                .select_from(LinkExample)
                .where(Link.status.in_(("pending", "active")))
            )
        )
    changed = False
    for item in items:
        if item.state == "pending" and (item.term_key, item.gloss_key) not in targets:
            item.state = "invalid"
            changed = True
        elif item.state == "practice" and item.example_id not in usable:
            # The saved fact remains even if practice becomes unavailable.
            item.state = "done"
            changed = True
    if changed:
        group.revision += 1
        finish_if_ready(group, items, at)
        db.flush()
    return items, targets


def active(db, at):
    group = db.scalar(select(Group).filter_by(owner_id=current_owner(), status="active"))
    if group:
        refresh(db, group, at)
        if group.status == "active":
            return group


def snapshot(db, group, at, *, brief=False):
    items, targets = refresh(db, group, at)
    item = current(items) if group.status == "active" else None
    owner = current_owner()
    data = dict(
        id=group.id,
        bank_id=group.bank_id,
        book=book(db, group.bank_id)[0],
        scene=group.scene,
        order=group.ordering,
        status=group.status,
        group_size=group.group_size,
        revision=group.revision,
        total=sum(i.state != "invalid" for i in items),
        invalid=sum(i.state == "invalid" for i in items),
        confirmed=sum(i.link_id is not None for i in items),
        processed=sum(i.state == "done" for i in items),
        step=item.state if item else None,
    )
    if brief:
        return data
    now_item = None
    if item:
        now_item = dict(id=item.id, position=item.position, skips=item.skips, step=item.state)
        if item.state == "pending":
            target = targets[item.term_key, item.gloss_key]
            now_item.update(text=target.term, meaning=target.meaning, question=target.question)
        else:
            # Do not return the answer with a practice prompt, particularly after a day change.
            practice = db.scalar(
                select(LinkPractice.id)
                .filter_by(
                    owner_id=owner, link_id=item.link_id, example_id=item.example_id, practice_kind="direct"
                )
                .order_by(LinkPractice.created_at.desc())
                .limit(1)
            )
            now_item.update(link_id=item.link_id, example_id=item.example_id, practice_id=practice)
    ids = [i.link_id for i in items if i.link_id]
    pending_first = spoken = 0
    if ids:
        pending_first = db.scalar(
            select(func.count())
            .select_from(Link)
            .where(Link.owner_id == owner, Link.id.in_(ids), Link.status == "pending")
        )
        answered = spoken_links().where(
            LinkPractice.link_id.in_(ids), LinkPractice.answer_at >= group.created_at
        )
        if group.ended_at:
            answered = answered.where(LinkPractice.answer_at <= group.ended_at)
        spoken = db.scalar(select(func.count()).select_from(answered.subquery()))
    remaining = None
    if group.status != "active":
        t = book_targets.catalog(group.bank_id)
        remaining = db.scalar(select(func.count()).select_from(t).where(book_targets.unseen(t)))
    successor = db.scalar(select(Group.id).filter_by(owner_id=owner, previous_group_id=group.id))
    return dict(
        **data,
        draft_items=[i.id for i in items if i.state == "pending"],
        current=now_item,
        pending_first=pending_first,
        spoken=spoken,
        remaining=remaining,
        next_size=review_groups.size(db),
        successor_id=successor,
        all_skipped=bool(item and item.state == "pending" and item.skips > 0),
    )


def create(db, payload, at):
    owner = current_owner()
    previous = payload.previous_group_id
    bid, order, scene = payload.bank_id, payload.order, payload.scene
    if previous:
        prior = find(db, previous)
        if bid and bid != prior.bank_id:
            problem(409, "BOOK_CHANGED", "下一组须沿用原词书")
        successor = db.scalar(select(Group.id).filter_by(owner_id=owner, previous_group_id=previous))
        if successor:
            return {"id": successor}
        refresh(db, prior, at)
        if prior.status != "completed":
            problem(409, "LEARNING_UNFINISHED", "请先完成当前组")
        bid = prior.bank_id
        order = order or prior.ordering
        scene = prior.scene if scene is None else scene
    if not bid:
        problem(422, "BOOK_REQUIRED", "请选择一本词书")
    scene, order = scene or "", order or "ordered"
    running = active(db, at)
    if running:
        if previous or (running.bank_id, running.ordering, running.scene) != (bid, order, scene):
            problem(409, "LEARNING_ACTIVE", "有一组新词尚未完成。请先继续或结束原组。")
        return {"id": running.id}
    _, version = book(db, bid, version=True)
    limit = review_groups.size(db)
    t = book_targets.catalog(bid)
    q = select(t.c.key, t.c.gloss_key).where(book_targets.unseen(t))
    q = q.order_by(func.random()) if order == "random" else q.order_by(t.c.position, t.c.key, t.c.gloss_key)
    selected = db.execute(q.limit(limit)).all()
    if not selected:
        return {"id": None}
    group = Group(
        owner_id=owner,
        bank_id=bid,
        bank_version=version,
        ordering=order,
        scene=scene,
        group_size=limit,
        client_request_id=payload.client_request_id,
        previous_group_id=previous,
        created_at=at,
    )
    db.add(group)
    db.flush()
    db.add_all(
        Item(group_id=group.id, owner_id=owner, position=i, term_key=term, gloss_key=meaning)
        for i, (term, meaning) in enumerate(selected, 1)
    )
    db.flush()
    return {"id": group.id}


def advance(db, group, payload, at):
    items, targets = refresh(db, group, at)
    item = current(items)
    result = {"id": group.id}
    if group.status != "active" or group.revision != payload.revision or not item:
        problem(409, "LEARNING_CHANGED", "这组新词已更新，请同步进度后继续")
    if payload.action == "end":
        group.status = "ended"
        group.ended_at = at
    else:
        if item.id != payload.item_id:
            problem(409, "LEARNING_ITEM_CHANGED", "当前词已变化，请同步进度")
        if payload.action == "skip" and item.state == "pending":
            item.skips += 1
        elif payload.action == "next" and item.state == "practice":
            item.state = "done"
        elif payload.action == "confirm" and item.state == "pending":
            summary = confirm(db, group, item, targets[item.term_key, item.gloss_key], payload)
            if "confirmation" in summary:
                result["confirmation"] = summary["confirmation"]
        else:
            problem(409, "LEARNING_STEP_CHANGED", "当前步骤已变化，请同步进度")
    group.revision += 1
    finish_if_ready(group, items, at)
    db.flush()
    return result


def confirm(db, group, item, target, payload):
    """Save the material, validate its cited phrase and advance the cursor in one transaction."""
    data = payload.expression
    choices = data.confirmed_links
    if not choices or len({c.word.casefold() for c in choices}) != len(choices) or len(
        {(c.scene, c.intent_zh) for c in choices}) != 1:
        problem(422, "ONE_SENSE_REQUIRED", "请确认同一情景下的目标词及不重复的延伸语块")
    if (item.term_key, item.gloss_key) not in {book_targets.identity(c.word, c.gloss_zh) for c in choices}:
        problem(422, "SENSE_CHANGED", "请使用本组指定的词义")
    personal = group.bank_id == PERSONAL_BANK
    material = data.model_copy(
        update=dict(
            source="word",
            word_bank_id="" if personal else group.bank_id,
            bank_word="" if personal else target.term,
        )
    )
    expression = Expression(
        owner_id=group.owner_id,
        client_request_id=payload.client_request_id,
        request_hash=payload_hash(material),
    )
    db.add(expression)
    with db.no_autoflush:
        apply_fields(db, expression, material)
    db.flush()
    summary = confirm_links(db, expression, material.confirmed_links, assignment=material.classification)
    reference = next(row for row in expression_links(db, expression.id)
                     if book_targets.identity(row["word"], row["gloss_zh"]) == (item.term_key, item.gloss_key))
    if "confirmation" in summary:
        summary["confirmation"]["items"].sort(key=lambda r: r["link_id"] != reference["link_id"])
    item.link_id = reference["link_id"]
    item.example_id = reference["example_id"]
    item.unit_id = reference["unit_id"]
    item.state = "practice" if payload.practice_now and reference["status"] in ("active", "pending") else "done"
    return summary
