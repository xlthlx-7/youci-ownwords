"""Resolve a confirmed intent under the caller's existing SQLite writer lock."""

import hashlib
import json

from sqlalchemy import select

from ownwords.models import Scene, SceneIntent, SceneIntentTerm
from ownwords.ownership import current_owner
from ownwords.services import problem


def normalized(value: str) -> str:
    return " ".join(value.casefold().split())


def fingerprint(*values) -> str:
    return hashlib.sha256(json.dumps(values, ensure_ascii=False).encode()).hexdigest()


def scene_version(scene):
    return fingerprint(scene.owner_id, scene.id, scene.name)


def reference(scene, intent, matched_alias=None):
    return dict(
        mode="reuse",
        scene_id=scene.id,
        scene_version=scene_version(scene),
        intent_id=intent.id,
        ref_version=fingerprint(
            scene_version(scene),
            intent.id,
            intent.label_zh,
            normalized(matched_alias) if matched_alias else None,
        ),
        **({"matched_alias": matched_alias} if matched_alias else {}),
    )


def require_scene(db, sid, *, historical=False):
    scene = db.scalar(select(Scene).filter_by(owner_id=current_owner(), id=sid))
    if not scene or (scene.deleted_at and not historical):
        problem(404, "SCENE_NOT_FOUND", "场景不存在，请重新选择")
    return scene


def require_intent(db, scene, iid):
    intent = db.scalar(select(SceneIntent).filter_by(owner_id=current_owner(), scene_id=scene.id, id=iid))
    if not intent:
        problem(404, "INTENT_NOT_FOUND", "该场景下没有这个情景，请重新选择")
    return intent


def conflict():
    problem(409, "INTENT_TERM_CONFLICT", "同一场景已有这个标题或别名，请选择对应情景或换一个名称")


def named(db, sid, key):
    return db.scalar(
        select(SceneIntent).filter_by(owner_id=current_owner(), scene_id=sid, normalized_label=key)
    )


def register(db, intent, term, kind):
    owner, sid, key = current_owner(), intent.scene_id, normalized(term)
    canonical = named(db, sid, key)
    if canonical and (canonical.id != intent.id or kind != "title"):
        conflict()
    old = db.get(SceneIntentTerm, (owner, sid, key))
    if old:
        if old.intent_id != intent.id or old.kind != kind:
            conflict()
        return
    db.add(
        SceneIntentTerm(
            owner_id=owner, scene_id=sid, normalized_term=key, raw_term=term, kind=kind, intent_id=intent.id
        )
    )
    db.flush()


def resolve_intent(db, scene_id, label, assignment=None):
    owner, key = current_owner(), normalized(label)
    if assignment:
        if not db.info["settings"].intent_confirmation_enabled(owner):
            problem(403, "INTENT_DISABLED", "情景确认暂未开放，请保留草稿")
        if assignment.scene_id:
            scene = require_scene(db, assignment.scene_id)
            if scene.id != scene_id or scene_version(scene) != assignment.scene_version:
                problem(409, "SCENE_CHANGED", "场景已变化，请重新确认")
        if assignment.mode == "reuse":
            intent = require_intent(db, scene, assignment.intent_id)
            alias = assignment.matched_alias
            if alias:
                term = db.get(SceneIntentTerm, (owner, scene.id, normalized(alias)))
                if not term or term.kind != "alias" or term.intent_id != intent.id:
                    problem(409, "INTENT_STALE", "别名已变化，请重新选择")
            if (
                reference(scene, intent, alias)["ref_version"] != assignment.ref_version
                or label != intent.label_zh
            ):
                problem(409, "INTENT_STALE", "情景名称已变化，请重新选择")
            if assignment.remember_alias:
                register(db, intent, assignment.remember_alias, "alias")
            return intent

    # Old clients and bulk writes cannot create a canonical title which shadows a confirmed alias.
    intent = named(db, scene_id, key)
    term = db.get(SceneIntentTerm, (owner, scene_id, key))
    if term and (term.kind != "title" or not intent or term.intent_id != intent.id):
        conflict()
    if not intent:
        intent = SceneIntent(owner_id=owner, scene_id=scene_id, normalized_label=key, label_zh=label)
        db.add(intent)
        db.flush()
    if assignment:
        register(db, intent, intent.label_zh, "title")
    return intent
