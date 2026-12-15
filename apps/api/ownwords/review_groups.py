"""Account-scoped candidate order, fixed group membership and live progress."""

import re
from collections import defaultdict
from dataclasses import dataclass

from sqlalchemy import case, func, or_, select, update

from ownwords import book_targets
from ownwords.db import uses_learning
from ownwords.intent_resolution import require_intent, require_scene
from ownwords.link_routes import valid_examples
from ownwords.models import (
    ChunkSense,
    Expression,
    ExpressionScene,
    LinkAssessment,
    LinkDailyResult,
    LinkExample,
    LinkPractice,
    ReviewGroupIntentScope,
    ReviewPreference,
    Scene,
    SceneIntent,
    Word,
    WordBank,
)
from ownwords.models import (
    ReviewGroup as Group,
)
from ownwords.models import (
    ReviewGroupItem as Item,
)
from ownwords.models import (
    SceneChunkLink as Link,
)
from ownwords.ownership import current_owner
from ownwords.review_policy import study_day
from ownwords.scene_catalog import equivalents
from ownwords.services import problem
from ownwords.word_library import catalog_entries
from ownwords.wordbanks import PERSONAL_BANK, learning_catalog


def size(db):
    pref = db.get(ReviewPreference, current_owner())
    return pref.group_size if pref else 5


def scenes(db):
    owner = current_owner()
    rows = list(db.scalars(select(Scene).where(Scene.owner_id == owner, Scene.deleted_at.is_(None))))
    known = {s.normalized_name for s in rows}
    for scene in list(rows):
        parent, sep, _ = scene.name.partition(" / ")
        if sep and parent.casefold() not in known:
            root = Scene(owner_id=owner, name=parent, normalized_name=parent.casefold())
            db.add(root)
            rows.append(root)
            known.add(root.normalized_name)
    db.flush()
    return [{"id": s.id, "name": s.name} for s in sorted(rows, key=lambda x: x.normalized_name)]


@dataclass(frozen=True)
class BankScope:
    name: str
    catalog: object = None
    bank_id: str | None = None
    scene: Scene | None = None


@dataclass(frozen=True)
class IntentScope:
    name: str
    scene_id: str
    intent_id: str | None


def intent_for(db, group):
    row = db.get(ReviewGroupIntentScope, group.id)
    return row.intent_id if row else None


def for_group(db, group):
    return scope(db, group.scene_id, group.bank_id, existing=True,
                 iid=intent_for(db, group), direct=group.direct_only)


def scope(db, sid, bid=None, *, existing=False, iid=None, direct=False):
    if iid or direct:
        if not sid or bid or (iid and direct):
            problem(422, "INVALID_SCOPE", "请选择一个具体场景或其下的意图")
        if not existing:
            settings = db.info["settings"]
            if not settings.scene_library_enabled(current_owner()) or (
                iid and not settings.intent_practice_enabled(current_owner())
            ):
                problem(403, "INTENT_PRACTICE_DISABLED", "该范围的练习暂未开放")
        scene = require_scene(db, sid, historical=existing)
        if iid:
            require_intent(db, scene, iid)
        # A legacy label may contain the English answer. The group only needs its opaque ID.
        return IntentScope(scene.name, sid, iid)

    if bid:
        # A rollback stops new intersections. Allow existing groups to finish in their original scope.
        if uses_learning(db) or (existing and sid):
            name = ("我的词汇" if bid == PERSONAL_BANK else db.scalar(
                select(WordBank.name).filter_by(owner_id=current_owner(), id=bid)))
            if not name:
                problem(404, "BANK_NOT_FOUND", "词书不存在，请重新选择")
            selected = scope(db, sid, existing=existing)
            return BankScope(name + (" · " + selected.name if selected else ""), bank_id=bid, scene=selected)
        if sid:
            problem(422, "INVALID_SCOPE", "请选择一个词库或一个场景")
        bank, catalog = learning_catalog(db, bid)
        return BankScope(bank["name"], catalog)
    if not sid:
        return None
    return require_scene(db, sid, historical=existing)


def in_scope(scene):
    if not scene:
        return True
    if isinstance(scene, IntentScope):
        exact = Link.scene_id == scene.scene_id
        return exact & (Link.intent_id == scene.intent_id) if scene.intent_id else exact
    if isinstance(scene, BankScope):
        if scene.bank_id:
            return Link.sense_id.in_(book_targets.book_senses(scene.bank_id)) & in_scope(scene.scene)
        senses = (
            select(ChunkSense.id)
            .join(Word, Word.id == ChunkSense.word_id)
            .where(
                ChunkSense.owner_id == current_owner(),
                Word.owner_id == current_owner(),
                Word.normalized_text.in_(select(scene.catalog.c.key)),
            )
        )
        return Link.sense_id.in_(senses)
    # A historical group must not count a newly created root with the same name.
    if scene.deleted_at:
        return False
    if " / " in scene.name:
        return Link.scene_id == scene.id
    return Link.scene_id.in_(
        select(Scene.id).where(
            Scene.owner_id == current_owner(), Scene.deleted_at.is_(None),
            or_(
                Scene.normalized_name.in_([key.casefold() for key in equivalents(scene.name)]),
                *(Scene.normalized_name.startswith(key.casefold() + " / ", autoescape=True)
                  for key in equivalents(scene.name)),
            ),
        )
    )


def completed_today(day):
    owner = current_owner()
    processed = (
        select(Item.link_id)
        .join(Group, Group.id == Item.group_id)
        .where(Group.owner_id == owner, Group.study_day == day, Item.state.in_(("spoken", "forgot")))
    )
    return processed.union(select(LinkDailyResult.link_id).filter_by(owner_id=owner, study_day=day))


def recent_expressions(db):
    # Do not preload reference sentences, target words or English titles before recall.
    query = (
        select(Expression.id, Expression.title, Expression.updated_at)
        .where(Expression.owner_id == current_owner(), Expression.deleted_at.is_(None))
        .order_by(Expression.updated_at.desc(), Expression.id.desc())
        .limit(2)
    )
    recent = []
    for eid, title, updated in db.execute(query):
        intent = db.execute(
            valid_examples(select(Link.id).where(Link.owner_id == current_owner()))
            .join(SceneIntent, SceneIntent.id == Link.intent_id)
            .join(Scene, Scene.id == Link.scene_id)
            .where(Expression.id == eid)
            .order_by(LinkExample.id)
            .with_only_columns(SceneIntent.label_zh, Scene.name)
            .select_from(LinkExample)
            .limit(1)
        ).first()
        scene = (
            intent.name
            if intent
            else db.scalar(
                select(Scene.name)
                .join(ExpressionScene, Scene.id == ExpressionScene.scene_id)
                .where(ExpressionScene.expression_id == eid, Scene.owner_id == current_owner(), Scene.deleted_at.is_(None))
                .order_by(Scene.name)
                .limit(1)
            )
        )
        labels = (title, intent.label_zh if intent else None)
        label = next((s for s in labels if s and not re.search("[a-zA-Z]", s)), "个人表达")
        recent.append(
            {
                "id": eid,
                "title": label,
                "scene": scene if scene and not re.search("[a-zA-Z]", scene) else None,
                "day": study_day(updated),
            }
        )
    return recent


def home_scopes(db, day, bank_scene_id=None):
    """Count once per link in each matching scope, regardless of example count."""
    owner = current_owner()

    def entry(id, name):
        return {"id": id, "name": name, "pending": 0, "due": 0, "practiced": 0, "next_due_on": None}

    by_scene = {s["id"]: entry(**s) for s in scenes(db)}
    by_name = {s["name"].casefold(): s for s in by_scene.values()}
    banks = {
        bid: entry(bid, name)
        for bid, name in db.execute(
            select(WordBank.id, WordBank.name)
            .where(WordBank.owner_id == owner)
            .order_by(WordBank.builtin.desc(), WordBank.name)
        )
    }
    by_sense = uses_learning(db)
    membership = defaultdict(set)
    if bank_scene_id and (not by_sense or bank_scene_id not in by_scene):
        problem(404, "SCENE_NOT_FOUND", "找不到这个场景，请重新选择")
    if by_sense:
        book_targets.coverage(db, banks)
        for bid, sense_id in db.execute(book_targets.membership()):
            membership[sense_id].add(bid)
    else:
        catalog = catalog_entries().subquery()
        for word_id, bank_id in db.execute(
            select(Word.id, catalog.c.bank_id)
            .select_from(catalog)
            .join(Word, Word.normalized_text == catalog.c.key)
            .where(Word.owner_id == owner)
        ):
            membership[word_id].add(bank_id)

    ids = select(Link.id).where(Link.owner_id == owner, Link.status.in_(("active", "pending")))
    if by_sense:
        ids = ids.where(Link.id.not_in(reserved(day)))
    rows = (
        valid_examples(ids)
        .with_only_columns(
            Link.scene_id,
            Link.sense_id if by_sense else ChunkSense.word_id,
            Link.due_on,
            Link.id,
            Link.id.in_(completed_today(day)).label("done"),
        )
        .select_from(LinkExample)
        .distinct()
    )
    for sid, wid, due, _, done in db.execute(rows):
        current_scene = by_scene[sid]
        targets = [current_scene]
        parent, _, _ = current_scene["name"].partition(" / ")
        for name in equivalents(parent):
            root = by_name.get(name.casefold())
            if root and root["id"] != sid:
                targets.append(root)
        if not bank_scene_id or any(s["id"] == bank_scene_id for s in targets):
            if wid in membership:
                targets.extend(banks[bid] for bid in membership[wid])
            else:
                targets.append(banks.setdefault(PERSONAL_BANK, entry(PERSONAL_BANK, "我的词汇")))
        for target in targets:
            if done:
                target["practiced"] += 1
            elif due is None:
                target["pending"] += 1
            elif due <= day:
                target["due"] += 1
            if due and due > day and (not target["next_due_on"] or due < target["next_due_on"]):
                target["next_due_on"] = due
    return {"scenes": list(by_scene.values()), "banks": list(banks.values()), "study_day": day}


def reserved(day):
    owner = current_owner()
    return (
        select(Item.link_id)
        .join(Group, Group.id == Item.group_id)
        .where(
            Group.owner_id == owner,
            Group.study_day == day,
            Group.status == "active",
            Item.state == "pending",
        )
    )


def candidates(scene, day, mode="mixed"):
    owner = current_owner()
    occupied = reserved(day)
    settled = completed_today(day)
    links = select(Link.id).where(
        Link.owner_id == owner,
        Link.status.in_(("active", "pending")),
        in_scope(scene),
        Link.id.not_in(settled),
        Link.id.not_in(occupied),
    )
    if mode == "new":
        links = links.where(Link.due_on.is_(None))
    elif mode == "review":
        links = links.where(Link.due_on.is_not(None))
    # Only ids pass through the scheduler. Resolve actual language when opening the current item.
    return (
        valid_examples(links)
        .with_only_columns(
            Link.id,
            Link.sense_id,
            LinkExample.id.label("example_id"),
            LinkExample.unit_id,
            Link.due_on,
            Link.last_settled_at,
            Link.last_outcome,
        )
        .select_from(LinkExample)
    )


def summary(db, scene, day, mode="mixed"):
    pool = candidates(scene, day, mode).subquery()
    due, pending, early = db.execute(
        select(
            func.count(func.distinct(pool.c.id)).filter(pool.c.due_on <= day),
            func.count(func.distinct(pool.c.id)).filter(pool.c.due_on.is_(None)),
            func.count(func.distinct(pool.c.id)).filter(pool.c.due_on > day),
        )
    ).one()
    # The next due date includes items settled today, even though they cannot re-enter a group.
    upcoming = select(Link.id).where(
        Link.owner_id == current_owner(), Link.status == "active", Link.due_on > day, in_scope(scene)
    )
    next_date = db.scalar(
        valid_examples(upcoming).with_only_columns(func.min(Link.due_on)).select_from(LinkExample)
    )
    return {
        "remaining": due + pending,
        "due": due,
        "pending": pending,
        "early": early if isinstance(scene, Scene) else 0,
        "next_due_on": next_date.isoformat() if next_date else None,
    }


def pick(db, scene, day, limit, early, mode="mixed"):
    query = candidates(scene, day, mode)
    if not early:
        query = query.where(or_(Link.due_on <= day, Link.due_on.is_(None)))
    recent = (
        select(LinkPractice.example_id, func.max(LinkPractice.answer_at).label("last_used"))
        .where(LinkPractice.owner_id == current_owner(), LinkPractice.answer_at.is_not(None))
        .group_by(LinkPractice.example_id)
        .subquery()
    )
    ordered = query.outerjoin(recent, recent.c.example_id == LinkExample.id).order_by(
        case((Link.due_on <= day, 0), (Link.due_on.is_(None), 1), else_=2),
        Link.due_on,
        case((Link.last_outcome.in_(("forgot", "needs_practice")), 0), else_=1),
        Link.last_settled_at,
        Link.id,
        recent.c.last_used,
        LinkExample.id,
    )
    senses, units = set(), set()
    selected = []
    # Stream beyond collisions; try alternate examples before advancing to the next link.
    for row in db.execute(ordered.execution_options(yield_per=64)):
        if row.sense_id in senses or row.unit_id in units:
            continue
        senses.add(row.sense_id)
        units.add(row.unit_id)
        reason = "first" if row.due_on is None else "early" if row.due_on > day else "due"
        selected.append(
            {
                "link_id": row.id,
                "example_id": row.example_id,
                "unit_id": row.unit_id,
                "position": len(selected) + 1,
                "reason": reason,
            }
        )
        if len(selected) == limit:
            break
    return selected


def find(db, gid):
    g = db.scalar(select(Group).filter_by(owner_id=current_owner(), id=gid))
    if not g:
        problem(404, "GROUP_NOT_FOUND", "找不到复习组")
    return g


def invalid_items(db, link_ids, example_ids=None):
    query = update(Item).where(
        Item.owner_id == current_owner(),
        Item.link_id.in_(link_ids),
        Item.state == "pending",
        Item.group_id.in_(select(Group.id).filter_by(owner_id=current_owner(), status="active")),
    )
    if example_ids is not None:
        query = query.where(Item.example_id.in_(example_ids))
    return db.execute(query.values(state="invalid")).rowcount


def refresh(db, g, at):
    items = db.scalars(
        select(Item).filter_by(owner_id=g.owner_id, group_id=g.id).order_by(Item.position)
    ).all()
    if g.status == "completed" and g.study_day != study_day(at):
        g.status = "expired"
        db.flush()
    if g.status == "active":
        if g.study_day != study_day(at):
            g.status = "expired"
        else:
            ids = [i.link_id for i in items if i.state == "pending"]
            if ids:
                valid = set(
                    db.scalars(
                        valid_examples(ids)
                        .with_only_columns(LinkExample.id)
                        .select_from(LinkExample)
                        .where(
                            Link.status.in_(("pending", "active")),
                            in_scope(for_group(db, g)),
                            # Late evidence can move a due date after selection.
                            or_(
                                Link.due_on.is_(None),
                                Link.due_on <= g.study_day,
                                LinkExample.id.in_([i.example_id for i in items if i.reason == "early"]),
                            ),
                            Link.id.not_in(
                                select(LinkDailyResult.link_id).filter_by(
                                    owner_id=g.owner_id, study_day=g.study_day
                                )
                            ),
                        )
                    )
                )
                for item in items:
                    if item.state == "pending" and item.example_id not in valid:
                        item.state = "invalid"
            # A path rename keeps scene ids but changes the question context.
            # Detach only a stale, unanswered prompt; the original evidence stays intact.
            item = current(items)
            if item and item.practice_id:
                from ownwords.link_questions import resolve_target

                p = db.get(LinkPractice, item.practice_id)
                if (
                    not p.answer_at
                    and p.content_version != resolve_target(db, item.link_id, item.example_id).version
                ):
                    item.practice_id = None
            if not any(i.state == "pending" for i in items):
                g.status = "completed"
        if g.status != "active":
            g.ended_at = at
        db.flush()
    return items


def active(db, at):
    g = db.scalar(select(Group).filter_by(owner_id=current_owner(), status="active"))
    if g:
        refresh(db, g, at)
        if g.status == "active":
            return g


def current(items):
    return min((i for i in items if i.state == "pending"), key=lambda i: (i.skips, i.position), default=None)


def snapshot(db, g, at, brief=False):
    scene = for_group(db, g)
    items = refresh(db, g, at)
    visible = [i for i in items if i.state != "invalid"]
    item = current(visible) if g.status == "active" else None
    data = {
        "id": g.id,
        "status": g.status,
        "scene_id": g.scene_id,
        "bank_id": g.bank_id,
        "mode": g.mode,
        "scene": scene.name if scene else "全部场景",
        "study_day": g.study_day.isoformat(),
        "group_size": g.group_size,
        "total": len(visible),
        "processed": sum(i.state in ("spoken", "forgot") for i in visible),
        "spoken": sum(i.state == "spoken" for i in visible),
        "invalid": len(items) - len(visible),
    }
    if isinstance(scene, IntentScope):
        if scene.intent_id:
            data["intent_id"] = scene.intent_id
        else:
            data["direct_only"] = True
    if brief:
        return data
    independent = db.scalar(
        select(func.count())
        .select_from(LinkDailyResult)
        .join(
            LinkAssessment,
            (LinkAssessment.practice_id == LinkDailyResult.practice_id)
            & (LinkAssessment.version == LinkDailyResult.assessment_version),
        )
        .where(
            LinkDailyResult.owner_id == g.owner_id,
            LinkDailyResult.study_day == g.study_day,
            LinkDailyResult.practice_id.in_([i.practice_id for i in visible if i.state == "spoken"]),
            LinkAssessment.outcome == "independent",
        )
    )
    successor = db.scalar(select(Group.id).filter_by(owner_id=g.owner_id, previous_group_id=g.id))
    return dict(
        **data,
        **summary(db, scene, study_day(at), g.mode),
        next_size=size(db),
        independent=independent,
        successor_id=successor,
        current={
            "id": item.id,
            "link_id": item.link_id,
            "example_id": item.example_id,
            "practice_id": item.practice_id,
            "reason": item.reason,
        }
        if item
        else None,
        items=[{"id": i.id, "position": i.position, "state": i.state, "reason": i.reason} for i in visible],
    )


def create_group(db, payload, at):
    owner = current_owner()
    day = study_day(at)
    sid = payload.scene_id
    bid = payload.bank_id
    iid = payload.intent_id
    direct = payload.direct_only
    mode = payload.mode or "mixed"
    prev = payload.previous_group_id
    if prev:
        prior = find(db, prev)
        if prior.study_day != day:
            problem(409, "GROUP_EXPIRED", "已跨学习日，请返回首页重新开始")
        previous_intent = intent_for(db, prior)
        if (iid and iid != previous_intent) or (direct and not prior.direct_only):
            problem(409, "SCOPE_CHANGED", "下一组须沿用原意图和场景")
        iid, direct = previous_intent, prior.direct_only
        if payload.allow_early and (iid or direct):
            problem(422, "INVALID_SCOPE", "当前范围不支持提前练习")
        if sid and sid != prior.scene_id:
            problem(409, "SCENE_CHANGED", "下一组须沿用原场景")
        if (bid and bid != prior.bank_id) or (payload.mode and mode != prior.mode):
            problem(409, "SCOPE_CHANGED", "下一组须沿用原范围和练习类型")
        sid, bid, mode = prior.scene_id, prior.bank_id, prior.mode
        successor = db.scalar(select(Group).filter_by(owner_id=owner, previous_group_id=prev))
        if successor:
            return {"id": successor.id}
        refresh(db, prior, at)
        if prior.status != "completed":
            problem(409, "GROUP_NOT_COMPLETE", "请先完成本组，已结束的组请从首页重新开始")
    if (mode != "mixed" and not (sid or bid)) or (bid and mode == "mixed"):
        problem(422, "INVALID_SCOPE", "请选择学习范围和练习类型")
    if (iid and mode != "mixed") or (direct and mode != "review") or ((iid or direct) and payload.allow_early):
        problem(422, "INVALID_SCOPE", "意图组只练到期和待首练，直属场景组只练到期")
    scene = scope(db, sid, bid, iid=iid, direct=direct)
    if payload.allow_early and (not sid or bid or mode == "new"):
        problem(422, "SCENE_REQUIRED", "提前练习仅适用于选定场景")
    running = active(db, at)
    if running:
        if (running.scene_id, running.bank_id, running.mode, intent_for(db, running), running.direct_only) != (
            sid, bid, mode, iid, direct
        ) or prev:
            problem(409, "GROUP_IN_PROGRESS", "已有其他复习组，请继续或先结束原组")
        return {"id": running.id}
    limit = size(db)
    chosen = pick(db, scene, day, limit, payload.allow_early, mode)
    if not chosen:
        return {"id": None, "scene_id": sid, "bank_id": bid, "mode": mode,
                "intent_id": iid, "direct_only": direct}
    g = Group(
        owner_id=owner,
        client_request_id=payload.client_request_id,
        scene_id=sid,
        bank_id=bid,
        direct_only=direct,
        mode=mode,
        study_day=day,
        previous_group_id=prev,
        group_size=limit,
        created_at=at,
    )
    db.add(g)
    db.flush()
    if iid:
        db.add(ReviewGroupIntentScope(owner_id=owner,scene_id=sid,group_id=g.id,intent_id=iid))
    db.add_all(Item(owner_id=owner, group_id=g.id, **item) for item in chosen)
    return {"id": g.id}


def verify_current(db, item, at):
    if not db.info["settings"].groups_enabled(current_owner()):
        problem(403, "GROUPS_DISABLED", "分组复习暂未开放")
    g = find(db, item.group_id)
    items = refresh(db, g, at)
    if g.status != "active" or current(items) != item:
        problem(409, "GROUP_CHANGED", "本组进度已变化，请刷新复习组")


def preferred_mode(db, item):
    if not item or not uses_learning(db):
        return None
    group = db.get(Group, item.group_id)
    if item.reason == "due" and intent_for(db, group):
        return "free"
    if group.mode != "review":
        return None
    return "recall" if group.bank_id else "free"


def for_start(db, payload, at):
    item = db.scalar(
        select(Item).filter_by(
            owner_id=current_owner(),
            id=payload.group_item_id,
            link_id=payload.link_id,
            example_id=payload.example_id,
        )
    )
    if not item:
        problem(404, "ITEM_NOT_FOUND", "找不到本组练习")
    verify_current(db, item, at)
    if item.practice_id != payload.replace_practice_id:
        if item.practice_id and not payload.replace_practice_id and payload.mode == "auto":
            return item, db.get(LinkPractice, item.practice_id)
        problem(409, "PRACTICE_CHANGED", "另一台设备已切换练习，请刷新本组")
    if item.practice_id and db.get(LinkPractice, item.practice_id).answer_at:
        problem(409, "PRACTICE_FINISHED", "已经提交，请先确认判定或同步本组进度")
    return item, None


def verify_practice(db, p, at):
    item = db.scalar(select(Item).filter_by(owner_id=p.owner_id, practice_id=p.id, state="pending"))
    if not item:
        problem(409, "GROUP_CHANGED", "此题已处理或已切换，请刷新本组")
    verify_current(db, item, at)
    if item.practice_id != p.id:
        problem(409, "PRACTICE_CHANGED", "题目已更新，请同步本组进度")


def record_result(db, p, a):
    """Count a confirmed response once. Technical uncertainty cannot complete the item."""
    if p.practice_kind not in ("group", "early"):
        return
    item = db.scalar(select(Item).filter_by(owner_id=p.owner_id, practice_id=p.id, state="pending"))
    if not item:
        return
    g = db.get(Group, item.group_id)
    # Finish evidence submitted before expiry without reopening an ended group.
    if g.study_day != p.study_day:
        return
    if a.outcome == "skipped":
        item.skips += 1
        item.practice_id = None
    elif a.outcome in ("feedback_only", "unsuitable", "withdrawn", "invalidated"):
        item.practice_id = None
    elif a.outcome in (
        "independent",
        "assisted",
        "recall_only",
        "prompted_recall",
        "forgot",
        "alternative",
        "self_success",
        "needs_practice",
    ):
        item.state = "spoken" if p.attempt_id and a.evidence.get("answer") else "forgot"
    db.flush()
    if g.status == "active" and not db.scalar(
        select(Item.id).filter_by(group_id=g.id, state="pending").limit(1)
    ):
        g.status = "completed"
        g.ended_at = p.answer_at
        db.flush()
