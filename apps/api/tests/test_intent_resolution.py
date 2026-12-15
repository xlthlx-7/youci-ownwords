"""Real requests against isolated SQLite files, including writer races and replay."""

import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import event, select
from test_accounts import client, register
from test_learning_groups import TARGETS, confirm, create_book, new_group, path, snapshot
from test_scene_links import URL, count, sample

from ownwords.ai_schemas import AiInput
from ownwords.config import ROOT
from ownwords.group_routes import StartGroup
from ownwords.intent_resolution import reference
from ownwords.learning_routes import Confirm
from ownwords.link_questions import digest
from ownwords.models import (
    Expression,
    LinkExample,
    OperationReceipt,
    Scene,
    SceneChunkLink,
    SceneIntent,
    SceneIntentTerm,
)
from ownwords.scene_catalog import CATALOG
from ownwords.schemas import CustomExpressionFields, ExpressionCreate
from ownwords.services import payload_hash

FROZEN = json.loads((ROOT / "docs/contracts/scene-library-v32.json").read_text())


def material(scene="社交 / 聚会", intent="说说怎样放松", **extra):
    data = sample()
    data.update(scenes=[scene], classification={"mode": "create"})
    data.update(extra)
    data["confirmed_links"][0].update(scene=scene, intent_zh=intent)
    return data


def post(web, data):
    return web.post(URL, json=data).raise_for_status().json()


def ref(app, receipt, alias=None):
    with app.state.session_factory() as db:
        return reference(db.get(Scene, receipt["scene_id"]), db.get(SceneIntent, receipt["intent_id"]), alias)


def race(web, url, first, second):
    barrier = Barrier(2)

    def send(payload):
        barrier.wait(timeout=8)
        return web.post(url, json=payload)

    with ThreadPoolExecutor(2) as pool:
        return list(pool.map(send, [first, second]))


def test_frozen_contract():
    data = FROZEN["input"]
    assert FROZEN["hash"] == {
        "single": payload_hash(ExpressionCreate(**data["single"])),
        "batch_item": payload_hash(CustomExpressionFields(**data["batch_item"])),
        "learn": digest(["g1", Confirm(**data["learn"]).model_dump()]),
        "next": digest([None, StartGroup(**data["next"]).model_dump()]),
        "generate": digest(["generate", AiInput(**data["generate"]).request_data()]),
    }
    assert all(CATALOG[k] == FROZEN["catalog"][k] for k in ["core", "extra"])
    assert CATALOG["aliases"] == FROZEN["catalog"]["alias"]


def test_opt_in_and_old_writers(app, learner):
    def flags():
        return learner.get("/api/v1/system").json()["capabilities"]

    assert not flags()["scene_library_v32"]
    assert learner.post(URL, json=material()).status_code == 403
    app.state.settings.v32_intent_confirmation_enabled = True
    assert not flags()["intent_confirmation"]
    assert learner.post(URL, json=material()).status_code == 403
    post(learner, material(classification=None))
    with app.state.session_factory() as db:
        assert count(db, SceneIntentTerm) == 0 and count(db, Expression) == 1
    app.state.settings.v32_scene_library_enabled = True
    assert flags()["intent_confirmation"] and not flags()["intent_assist"]
    result = post(learner, material())["confirmation"]
    assert not result["items"][0]["created"]
    with app.state.session_factory() as db:
        assert count(db, SceneIntentTerm) == count(db, SceneIntent) == 1


@pytest.mark.parametrize("same", [True, False])
def test_same_title_two_clients(app, v32, same):
    first = material()
    responses = race(v32, URL, first, first if same else material())
    assert all(r.status_code == 201 for r in responses)
    a, b = [r.json()["confirmation"] for r in responses]
    assert a["intent_id"] == b["intent_id"]
    assert a["items"][0]["link_id"] == b["items"][0]["link_id"]
    assert (a == b) == same
    assert post(v32, first)["confirmation"] == a
    with app.state.session_factory() as db:
        assert count(db, SceneChunkLink) == count(db, SceneIntentTerm) == 1
        assert count(db, LinkExample) == count(db, Expression) == (1 if same else 2)


def test_explicit_alias_no_cross_path_merge_or_legacy_collision(app, v32):
    receipt = post(v32, material())["confirmation"]
    alias = "聊聊放松方式"
    assignment = ref(app, receipt)
    post(v32, material(classification=dict(assignment, remember_alias=alias)))
    matched = ref(app, receipt, alias)
    assert not post(v32, material(classification=matched))["confirmation"]["items"][0]["created"]
    for assignment in [None, {"mode": "create"}]:
        assert v32.post(URL, json=material(intent=alias, classification=assignment)).status_code == 409
    assert post(v32, material("工作", alias))["confirmation"]["intent_id"] != receipt["intent_id"]
    post(v32, material(intent="朋友聚会", classification=None))
    invalid = dict(ref(app, receipt), remember_alias="朋友聚会")
    assert v32.post(URL, json=material(classification=invalid)).status_code == 409
    with app.state.session_factory.begin() as db:
        term = db.scalar(select(SceneIntentTerm).filter_by(kind="alias"))
        db.delete(term)
    assert v32.post(URL, json=material(classification=matched)).status_code == 409
    with app.state.session_factory() as db:
        assert count(db, Expression) == 5


def test_cross_owner_and_stale_path_no_phantom_scene(app, v32):
    app.state.settings.auth_enabled = True
    app.state.settings.app_allowed_origins = "https://testserver"
    a, b = client(app), client(app)
    register(app, a, "admin", True)
    register(app, b, "member")
    old = post(a, material())["confirmation"]
    assignment = ref(app, old)
    assert b.post(URL, json=material(classification=assignment)).status_code == 404
    assert post(b, material())["confirmation"]["intent_id"] != old["intent_id"]
    assert a.post(URL, json=material("工作", classification=assignment)).status_code == 409
    with app.state.session_factory.begin() as db:
        row = db.get(Scene, old["scene_id"])
        row.name = row.normalized_name = "社交 / 邀请"
    assert a.post(URL, json=material(classification=assignment)).status_code == 409
    with app.state.session_factory() as db:
        assert count(db, Expression) == 2
        assert not db.scalar(select(Scene).filter_by(owner_id=row.owner_id, name="社交 / 聚会"))


def test_one_word_one_receipt_and_no_auto_scene(app, v32):
    book = create_book(v32, "我的书", TARGETS[:2])
    g = new_group(v32, bank_id=book["id"], scene="智能匹配")
    assert not g["scene"]
    payload = confirm(g)
    payload["expression"]["classification"] = {"mode": "create"}
    url = path(g) + "/confirm"
    a, b = race(v32, url, payload, dict(payload, client_request_id=str(uuid4())))
    assert sorted([a.status_code, b.status_code]) == [200, 409]
    result = (a if a.status_code == 200 else b).json()
    assert result["confirmation"]["items"][0]["created"]
    with app.state.session_factory() as db:
        assert count(db, Expression) == count(db, SceneIntentTerm) == 1
        assert not db.scalar(select(Scene).where(Scene.name.in_(["默认", "智能匹配"])))


@pytest.mark.parametrize(
    "stage",
    [
        "insert into expressions",
        "insert into link_examples",
        "update learning_group_items",
        "insert into operation_receipts",
    ],
)
def test_group_fault_rolls_back_at_every_stage(app, v32, stage):
    book = create_book(v32, "我的书", TARGETS[:2])
    g = new_group(v32, bank_id=book["id"], scene="社交")
    payload = confirm(g)
    payload["expression"]["classification"] = {"mode": "create"}
    url = path(g) + "/confirm"

    def stop_after_sql(conn, cursor, statement, params, context, many):
        if statement.lower().startswith(stage):
            raise RuntimeError("rollback probe")

    engine = app.state.engine
    event.listen(engine, "after_cursor_execute", stop_after_sql)
    try:
        with pytest.raises(RuntimeError, match="rollback probe"):
            v32.post(url, json=payload)
    finally:
        event.remove(engine, "after_cursor_execute", stop_after_sql)
    assert snapshot(v32, g) == g
    with app.state.session_factory() as db:
        for model in [Expression, LinkExample, SceneIntentTerm, SceneIntent, SceneChunkLink]:
            assert not count(db, model)
        assert not db.scalar(
            select(OperationReceipt).filter_by(client_request_id=payload["client_request_id"])
        )
    assert v32.post(url, json=payload).json()["confirmation"]["items"][0]["created"]
