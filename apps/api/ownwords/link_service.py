"""User-confirmed uses. The caller owns the transaction and the SQLite writer lock."""

from sqlalchemy import delete, exists, select, update
from sqlalchemy.orm import Session

from ownwords.intent_resolution import normalized, reference, resolve_intent
from ownwords.keyword_feedback import grounded_quote
from ownwords.models import (
    ChunkSense,
    Expression,
    ExpressionScene,
    ExpressionWord,
    LinkExample,
    NotebookPhrase,
    ProgressInitialization,
    Scene,
    SceneChunkLink,
    SceneIntent,
    TrainingUnit,
    Word,
)
from ownwords.ownership import current_owner
from ownwords.schemas import ConfirmedLink
from ownwords.services import problem

RELEASE = 'v3.0'


def initialize_progress(db: Session, owner: str) -> bool:
    """Once per account. Never interpret sentence/word scores as independent use."""
    if db.get(ProgressInitialization, (owner, RELEASE)):
        return False
    db.execute(
        update(SceneChunkLink)
        .where(SceneChunkLink.owner_id == owner)
        .values(
            status='pending',
            due_on=None,
            interval_days=None,
            independent_streak=0,
            last_outcome=None,
            last_settled_at=None,
            archived_at=None,
            revision=SceneChunkLink.revision + 1,
        )
    )
    db.add(ProgressInitialization(owner_id=owner, release=RELEASE))
    db.flush()
    return True


def resolve(db, model, key, **extra):
    row = db.scalar(select(model).filter_by(owner_id=current_owner(), **key))
    if row is not None:
        return row, False
    row = model(owner_id=current_owner(), **key, **extra)
    db.add(row)
    db.flush()
    return row, True


def confirm_links(
    db: Session, expression: Expression, choices: list[ConfirmedLink], existing_units=frozenset(), *, assignment=None
):
    owner = current_owner()
    initialize_progress(db, owner)
    units = {
        u.position: u
        for u in db.scalars(
            select(TrainingUnit).filter_by(
                owner_id=owner, expression_id=expression.id, active=True, kind='sentence'
            )
        )
    }
    scenes = {s.normalized_name: s.id for s in expression.scenes if s.owner_id == owner}
    words = {w.normalized_text: w for w in expression.words if w.owner_id == owner}
    created, reused, added = set(), set(), 0
    seen = set()
    confirmation = None
    for item in choices:
        unit = units.get(item.sentence_index)
        word = words.get(item.word.casefold())
        scene_id = scenes.get(item.scene.casefold())
        if not word or not scene_id:
            problem(422, 'LINK_TARGET_INVALID', '请从这份表达已有的场景和语块中选择')
        if not unit or (item.unit_id or unit.id in existing_units) and item.unit_id != unit.id:
            problem(422, 'LINK_UNIT_INVALID', '单句已变化，请重新选择原文')
        start, end = item.start_char, item.end_char
        if (
            end > len(unit.en)
            or unit.en[start:end] != item.quote
            or (start and unit.en[start - 1].isalnum() and item.quote[0].isalnum())
            or (end < len(unit.en) and unit.en[end].isalnum() and item.quote[-1].isalnum())
        ):
            problem(422, 'LINK_QUOTE_INVALID', '引用位置与英文不符，请重新选择原文')
        sense, _ = resolve(
            db,
            ChunkSense,
            dict(word_id=word.id, normalized_gloss=normalized(item.gloss_zh)),
            gloss_zh=item.gloss_zh,
        )
        if not any(grounded_quote(form, item.quote, unit.en) for form in [word.text, *sense.accepted_forms]):
            problem(422, 'LINK_FORM_INVALID', '请选中这个语块在英文中的实际词形')
        intent = resolve_intent(db, scene_id, item.intent_zh, assignment)
        link, new = resolve(
            db, SceneChunkLink, dict(scene_id=scene_id, intent_id=intent.id, sense_id=sense.id)
        )
        # A manual confirmation from the editor can also promote an existing notebook citation.
        db.execute(delete(NotebookPhrase).filter_by(owner_id=owner, intent_id=intent.id,
                   unit_id=unit.id, sense_id=sense.id))
        (created if new else reused).add(link.id)
        seen.add(sense.id)
        example, fresh = resolve(
            db,
            LinkExample,
            dict(link_id=link.id, unit_id=unit.id, start_char=start, end_char=end),
            quote=item.quote,
            verified_revision=expression.revision,
        )
        if assignment:
            if confirmation is None:
                confirmation = dict(scene_id=scene_id, intent_id=intent.id, items=[])
            confirmation["items"].append(dict(link_id=link.id, created=new, status=link.status,
                                              example_id=example.id, added=fresh or not example.active))
        if fresh or not example.active:
            added += 1
        example.active = True
        example.verified_revision = expression.revision
    from ownwords.db import uses_learning
    if seen and uses_learning(db):
        from ownwords import review_routes
        from ownwords.models import SenseExposure, uid
        from ownwords.review_policy import study_day
        at = review_routes.now()
        for sid in seen:
            db.add(SenseExposure(owner_id=owner, sense_id=sid, client_request_id=uid(), source="saved",
                                 shown_at=at, study_day=study_day(at)))
    db.flush()
    result = {'created': len(created), 'reused': len(reused - created), 'examples_added': added}
    if confirmation:
        result['confirmation'] = confirmation
    return result


def reconcile_examples(db: Session, expression_ids: list[str], *, replaced=frozenset()):
    """Recheck only touched materials, including metadata-only edits and bulk removals.

    A changed bilingual sentence gets a new unit. Never move evidence to guessed text.
    Check for remaining examples across ALL materials before pausing the link.
    """
    if not expression_ids:
        return
    owner = current_owner()
    db.flush()
    from ownwords.notebook import prune
    prune(db,expression_ids)
    rows = db.execute(
        select(
            LinkExample,
            TrainingUnit,
            Expression.revision,
            Expression.deleted_at,
            ExpressionScene.scene_id,
            ExpressionWord.word_id,
        )
        .join(TrainingUnit, TrainingUnit.id == LinkExample.unit_id)
        .join(Expression, Expression.id == TrainingUnit.expression_id)
        .join(SceneChunkLink, SceneChunkLink.id == LinkExample.link_id)
        .join(ChunkSense, ChunkSense.id == SceneChunkLink.sense_id)
        .outerjoin(
            ExpressionScene,
            (ExpressionScene.expression_id == Expression.id)
            & (ExpressionScene.scene_id == SceneChunkLink.scene_id),
        )
        .outerjoin(
            ExpressionWord,
            (ExpressionWord.expression_id == Expression.id) & (ExpressionWord.word_id == ChunkSense.word_id),
        )
        .where(
            Expression.owner_id == owner,
            LinkExample.owner_id == owner,
            LinkExample.active.is_(True),
            TrainingUnit.expression_id.in_(expression_ids),
        )
    )
    affected = set()
    invalid = set()
    for example, unit, revision, deleted, scene, word in rows:
        if (
            example.id not in replaced
            and not deleted
            and scene
            and word
            and unit.active
            and unit.kind == 'sentence'
            and unit.en[example.start_char : example.end_char] == example.quote
        ):
            example.verified_revision = revision
        else:
            example.active = False
            affected.add(example.link_id)
            invalid.add(example.id)
    if affected:
        db.flush()
        from ownwords.review_groups import invalid_items
        invalid_items(db,affected,invalid)
        remaining = exists().where(
            LinkExample.owner_id == owner,
            LinkExample.link_id == SceneChunkLink.id,
            LinkExample.active.is_(True),
        )
        db.execute(
            update(SceneChunkLink)
            .where(
                SceneChunkLink.owner_id == owner,
                SceneChunkLink.id.in_(affected),
                SceneChunkLink.status.in_(('pending', 'active')),
                ~remaining,
            )
            .values(status='paused', revision=SceneChunkLink.revision + 1)
            .execution_options(synchronize_session=False)
        )


def expression_links(db: Session, expression_id: str):
    show_reference = db.info["settings"].intent_confirmation_enabled(current_owner())
    rows = db.execute(
        select(
            LinkExample,
            SceneChunkLink,
            Scene,
            Word.text,
            ChunkSense.gloss_zh,
            SceneIntent,
            TrainingUnit.position,
        )
        .join(TrainingUnit, TrainingUnit.id == LinkExample.unit_id)
        .join(SceneChunkLink, SceneChunkLink.id == LinkExample.link_id)
        .join(ChunkSense, ChunkSense.id == SceneChunkLink.sense_id)
        .join(Word, Word.id == ChunkSense.word_id)
        .join(SceneIntent, SceneIntent.id == SceneChunkLink.intent_id)
        .join(Scene, Scene.id == SceneChunkLink.scene_id)
        .where(
            LinkExample.owner_id == current_owner(),
            LinkExample.active.is_(True),
            TrainingUnit.expression_id == expression_id,
            TrainingUnit.active.is_(True),
        )
        .order_by(TrainingUnit.position, LinkExample.start_char, LinkExample.id)
    )
    return [
        dict(
            link_id=link.id,
            scene=scene.name,
            word=word,
            gloss_zh=gloss,
            intent_zh=intent.label_zh,
            **({"classification": reference(scene, intent)} if show_reference else {}),
            example_id=example.id,
            unit_id=example.unit_id,
            sentence_index=position,
            start_char=example.start_char,
            end_char=example.end_char,
            quote=example.quote,
            status=link.status,
            due_on=link.due_on,
        )
        for example, link, scene, word, gloss, intent, position in rows
    ]


def ensure_initialized(db: Session):
    """Fast read for returning accounts. Recheck under the writer lock on first use."""
    from sqlalchemy import text
    owner = current_owner()
    if db.get(ProgressInitialization, (owner, RELEASE)) is not None:
        return
    db.rollback()
    with db.begin():
        db.execute(text('BEGIN IMMEDIATE'))
        initialize_progress(db, owner)
