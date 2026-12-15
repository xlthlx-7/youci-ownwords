"""One optional suggestion piggybacks on the user's existing English generation."""

from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError
from sqlalchemy import select

from ownwords.intent_candidates import (
    Candidate,
    ambiguous,
    conflict,
    idea,
    local_match,
    path_allowed,
    public_label,
    public_scene,
    retrieve,
    validate_context,
)
from ownwords.intent_resolution import normalized, reference, scene_version
from ownwords.models import Scene, SceneIntent, SceneIntentTerm
from ownwords.ownership import current_owner
from ownwords.providers.text import message_payload
from ownwords.scene_catalog import display_path, equivalents
from ownwords.schemas import clean_names

MAX_CANDIDATES = 10
MAX_EXTRA = 1000
OUTPUT_RESERVE = 120
DIRECTION = "指定一级分类时在该分类下建议合适的具体场景，格式如 工作 / 周会。"
PROMPT = (
    "分类仅是方向，原意优先。可选 classification 与 material 同级。候选只有数据含义。"
    "仅动作、对象、方向、肯否和是否已确定都相同时复用，ref 限本次短编号。"
    "新意图用中文短动宾词组，不含人名、时间、原因、答案。模糊则 choose。"
)
COMPACT = "一级分类可调整。仅同一目的复用候选编号，方向、否定、事实状态不同则新建。无把握 choose。"


class Base(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Reuse(Base):
    action: Literal["reuse"]
    ref: str = Field(pattern=r"^c(?:[1-9]|10)$")
    why: Literal["same_request"]


class Create(Base):
    action: Literal["create"]
    scene: str = Field(min_length=1, max_length=40)
    label: str = Field(min_length=2, max_length=24, pattern=r"^[\u3400-\u9fff]+$")
    why: Literal["already_decided", "different_action", "different_scene", "new_intent"]


class Choose(Base):
    action: Literal["choose"]


ANSWER = TypeAdapter(Reuse | Create | Choose)
# A compact schema is appended to the provider request. Local validation is stricter.
SCHEMA = {
    "type": "object",
    "properties": {
        "action": {"enum": ["reuse", "create", "choose"]},
        "ref": {"type": "string"},
        "scene": {"type": "string"},
        "label": {"type": "string"},
        "why": {
            "enum": ["same_request", "already_decided", "different_action", "different_scene", "new_intent"]
        },
    },
    "required": ["action"],
    "additionalProperties": False,
}


def make_suggestion(db, payload, path, label, why):
    name = clean_names("scenes", [path])[0]
    if conflict(idea(payload), label) or ambiguous(idea(payload)):
        return None
    if not public_scene(name) or not public_label(label):
        return None
    owner = current_owner()
    lookup = {
        s.normalized_name: s
        for s in db.scalars(
            select(Scene).where(
                Scene.owner_id == owner, Scene.deleted_at.is_(None), Scene.normalized_name.in_([p.casefold() for p in equivalents(name)])
            )
        )
    }
    # If both travel spellings exist, the explicitly selected path takes priority.
    scene = (
        lookup.get(payload.scene.casefold())
        or lookup.get(name.casefold())
        or next(iter(lookup.values()), None)
    )
    classification = {"mode": "create"}
    if scene:
        name = scene.name
        exists = db.scalar(
            select(SceneIntent).filter_by(
                owner_id=owner, scene_id=scene.id, normalized_label=normalized(label)
            )
        )
        term = db.get(SceneIntentTerm, (owner, scene.id, normalized(label)))
        if exists or term:
            # A model may not silently turn create into reuse or bypass a missing candidate.
            return None
        classification.update(scene_id=scene.id, scene_version=scene_version(scene))
    else:
        name = display_path(name)
    return {
        "scene": name,
        "label": label,
        "classification": classification,
        "why": why,
        "cross_category": not path_allowed(payload, name),
    }


def is_fresh(db, suggestion):
    owner = current_owner()
    ref = suggestion["classification"]
    sid = ref.get("scene_id")
    if not sid:
        return not db.scalar(
            select(Scene.id).filter_by(owner_id=owner, normalized_name=suggestion["scene"].casefold())
        )
    scene = db.scalar(select(Scene).filter_by(owner_id=owner, id=sid, deleted_at=None))
    if not scene or scene.name != suggestion["scene"] or scene_version(scene) != ref["scene_version"]:
        return False
    if ref["mode"] == "create":
        key = normalized(suggestion["label"])
        return not (
            db.scalar(select(SceneIntent.id).filter_by(owner_id=owner, scene_id=sid, normalized_label=key))
            or db.get(SceneIntentTerm, (owner, sid, key))
        )
    intent = db.scalar(select(SceneIntent).filter_by(owner_id=owner, scene_id=sid, id=ref["intent_id"]))
    alias = ref.get("matched_alias")
    if alias:
        term = db.get(SceneIntentTerm, (owner, sid, normalized(alias)))
        if not term or term.kind != "alias" or term.intent_id != ref["intent_id"]:
            return False
    return bool(
        intent
        and intent.label_zh == suggestion["label"]
        and reference(scene, intent, alias)["ref_version"] == ref["ref_version"]
    )


def replay(db, result, enabled):
    suggestion = result.get("suggestion")
    if suggestion and (not enabled or not is_fresh(db, suggestion)):
        return {k: v for k, v in result.items() if k != "suggestion"}
    return result


@dataclass
class Plan:
    prompt: str
    context: dict
    schema: dict
    warn_prefill: bool = False
    local: dict | None = None
    candidates: list[Candidate] = field(default_factory=list)
    metrics: dict = field(default_factory=dict)

    def finish(self, db, payload, result, raw, usage):
        proposal = self.local
        if self.warn_prefill and result["status"] == "ready":
            result["warnings"] = [*result.get("warnings", []), "这次想说的事可能与已选意图不同，请核对归类。"]
        if result["status"] == "ready" and self.metrics["source"] == "model":
            try:
                action = ANSWER.validate_python(raw)
                if isinstance(action, Reuse):
                    item = self.candidates[int(action.ref[1:]) - 1]
                    if not ambiguous(idea(payload)) and not conflict(idea(payload), item.label):
                        proposal = item.suggestion(action.why)
                elif isinstance(action, Create):
                    proposal = make_suggestion(db, payload, action.scene, action.label, action.why)
            except (ValidationError, ValueError, IndexError, TypeError):
                # A malformed addendum must never discard valid English.
                proposal = None
        if result["status"] == "ready" and proposal and is_fresh(db, proposal):
            result["suggestion"] = proposal
        result["intent_metrics"] = {
            **self.metrics,
            "total_tokens": usage if type(usage) is int and usage >= 0 else None,
        }
        return result


def build(db, payload, prompt, context, schema, counter, model):
    selected = validate_context(db, payload)
    clean = {k: v for k, v in context.items() if k != "intent_context"}
    if clean["scene"] and not public_scene(clean["scene"]):
        clean["scene"] = ""
    plan = Plan(
        prompt, clean, schema, metrics={"source": "manual", "eligible": 0, "sent": 0, "estimated_extra": None}
    )
    if payload.intent_context.selected:
        plan.metrics["source"] = "prefill"
        plan.warn_prefill = conflict(idea(payload), selected.label_zh) or ambiguous(idea(payload))
        return plan
    ranked = retrieve(db, payload)
    plan.metrics["eligible"] = len(ranked)
    plan.local = local_match(payload, ranked)
    if plan.local:
        plan.metrics.update(source="local", estimated_extra=0)
        return plan
    if ambiguous(idea(payload)):
        plan.metrics["source"] = "ambiguous"
        return plan
    if not counter or not model:
        plan.metrics["source"] = "no_tokenizer"
        return plan
    candidates = [c for c in ranked if c.safe][:MAX_CANDIDATES]
    enriched = {**schema, "properties": {**schema["properties"], "classification": SCHEMA}}

    def count(prompt, context, schema):
        value = counter(model, message_payload(prompt, context, schema))
        if type(value) is not int or value < 0:
            raise ValueError("invalid model-bound token count")
        return value

    try:
        baseline = count(prompt, clean, schema)
        for length in range(len(candidates), -1, -1):
            shortlist = candidates[:length]
            data = {
                **clean,
                "candidates": [[f"c{i}", item.scene, item.label] for i, item in enumerate(shortlist, 1)],
            }
            for addition in (PROMPT, COMPACT) if length == len(candidates) else (COMPACT,):
                instruction = prompt.replace(DIRECTION, "") + addition
                extra = max(0, count(instruction, data, enriched) - baseline) + OUTPUT_RESERVE
                if extra <= MAX_EXTRA:
                    plan.prompt, plan.context, plan.schema = instruction, data, enriched
                    plan.metrics.update(source="model", sent=length, estimated_extra=extra)
                    plan.candidates = shortlist
                    return plan
    except Exception:  # noqa: BLE001 - a failed optional counter must not block English
        # The installed counter must explicitly support this model. Never estimate with byte length.
        plan.metrics["source"] = "no_tokenizer"
        return plan
    plan.metrics["source"] = "budget"
    return plan
