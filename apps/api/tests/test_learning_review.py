"""Review contracts that must hold across the two v3.1 entry points."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from pydantic import SecretStr
from sqlalchemy import select
from test_learning_catalog import BOOKS, GROUPS, HOME, add_sense, books, create_book, req
from test_link_practice import L, Provider, action, start
from test_link_review import BASE, submit
from test_review_groups import begin, finish, get, group
from test_scene_links import count

from ownwords import review_routes
from ownwords.models import LinkDailyResult, SceneChunkLink
from ownwords.review_policy import study_day


@pytest.fixture
def due(app, learner, monkeypatch):
    web = learner
    settings = app.state.settings
    settings.stt_base_url = "https://test.invalid/v1"
    settings.stt_api_key = SecretStr("testing")
    settings.stt_model = "test"
    clock = [BASE - timedelta(days=2)]
    monkeypatch.setattr(review_routes, "now", lambda: clock[0])
    b = create_book(web, "甲", [("unwind", "放松"), ("bank", "河岸")])
    ref = add_sense(web, "unwind", "放松", "工作 / 下班", "忙完后怎么放松")["confirmed_links"][0]
    travel = add_sense(web, "unwind", "放松", "旅游 / 假期", "假期怎么放松")["confirmed_links"][0]
    extra = add_sense(web, "bank", "银行", "工作 / 下班", "去银行")["confirmed_links"][0]
    clock[0] = BASE
    with app.state.session_factory.begin() as db:
        for item in (ref, travel, extra):
            link = db.get(SceneChunkLink, item["link_id"])
            link.status, link.due_on = "active", study_day(BASE)
    app.state.text_provider = Provider()
    web.post(L + ref["link_id"] + "/prepare", json=req()).raise_for_status()
    scenes = {s["name"]: s["id"] for s in web.get(HOME).json()["scenes"]}
    return web, b, ref, travel, scenes, clock


def test_vocabulary_and_scene_have_distinct_default_modes_and_share_a_daily_result(app, due):
    web, b, ref, travel, scenes, clock = due
    sid = scenes["工作"]
    g = group(web, bank_id=b["id"], scene_id=sid, mode="review")
    assert g["total"] == 1 and g["current"]["link_id"] == ref["link_id"]
    first = begin(web, g)
    assert first["mode"] == "recall" and "target" not in first and "question" not in first
    assert books(web, scene_id=sid)["甲"]["due"] == 0
    assert web.post(GROUPS, json=req(scene_id=sid, mode="review")).status_code == 409
    web.post(GROUPS + "/" + g["id"] + "/end", json=req()).raise_for_status()
    scene_group = group(web, scene_id=scenes["工作 / 下班"], mode="review")
    assert scene_group["total"] == 2
    if scene_group["current"]["link_id"] != ref["link_id"]:
        action(web, begin(web, scene_group), "skip").raise_for_status()
        scene_group = get(web, scene_group)
    p = begin(web, scene_group)
    assert p["mode"] == "free" and "unwind" not in str(p) and "intent" not in p
    reply = submit(app, web, p, "Unwind.")
    assert reply["outcome"] == "recall_only" and reply["settled"]
    direct = start(web, ref, "guided")
    retry = submit(app, web, direct, "I like to unwind after work.")
    assert not retry["settled"]
    assert action(web, first, "forgot").status_code == 409
    with app.state.session_factory() as db:
        assert count(db, LinkDailyResult) == 1
        assert db.get(SceneChunkLink, ref["link_id"]).due_on == study_day(BASE) + timedelta(days=1)
        assert db.get(SceneChunkLink, travel["link_id"]).due_on == study_day(BASE)
    assert books(web, scene_id=sid)["甲"]["due"] == 0 and books(web)["甲"]["due"] == 1


def test_roll_back_during_intersection_and_continue_old_review(app, due):
    web, b, ref, _, scenes, _ = due
    scope = dict(bank_id=b["id"], scene_id=scenes["工作"], mode="review")
    g = group(web, **scope)
    app.state.settings.v31_learning_enabled = False
    assert web.get(HOME).raise_for_status().json()["active"]["id"] == g["id"]
    assert web.post(GROUPS, json=req(**scope)).status_code == 422
    finish(web, g)
    assert group(web, bank_id=b["id"], mode="review")["total"] >= 1


def test_review_traces_membership_changes_and_preserves_intersection(app, due):
    web, b, ref, _, scenes, _ = due
    sid = scenes["工作"]
    g = group(web, bank_id=b["id"], scene_id=sid, mode="review")
    body = req(version=b["version"], name="甲", words=[dict(text="bank", meaning="河岸")])
    web.put(BOOKS + "/" + b["id"], json=body).raise_for_status()
    g = get(web, g)
    assert g["status"] == "completed" and g["total"] == 0 and g["invalid"] == 1
    assert group(web, previous_group_id=g["id"]) is None
    assert books(web)["我的词汇"]["due"] == 3
    assert group(web, bank_id="unassigned", scene_id=sid, mode="review")["total"] == 2


def test_successor_uses_both_filters_even_when_only_one_matches(app, due):
    web, _, _, _, scenes, _ = due
    words = [("term" + str(i), "义项" + str(i)) for i in range(6)]
    book = create_book(web, "周报", words)
    inside = {
        add_sense(web, term, gloss, "工作 / 周报", "提交周报")["confirmed_links"][0]["link_id"]
        for term, gloss in words
    }
    outside = add_sense(web, *words[0], "旅游 / 假期", "准备出发")["confirmed_links"][0]["link_id"]
    with app.state.session_factory.begin() as db:
        for key in inside | {outside}:
            link = db.get(SceneChunkLink, key)
            link.status, link.due_on = "active", study_day(BASE)
    sid = scenes["工作"]
    assert books(web)["周报"]["due"] == 7
    assert books(web, scene_id=sid)["周报"]["due"] == 6
    g = group(web, bank_id=book["id"], scene_id=sid, mode="review")
    assert g["total"] == 5
    g = finish(web, g)
    assert books(web, scene_id=sid)["周报"]["due"] == 1
    last = group(web, previous_group_id=g["id"])
    assert last["total"] == 1 and last["current"]["link_id"] in inside
    assert last["bank_id"] == book["id"] and last["scene_id"] == sid
    finish(web, last)
    assert group(web, previous_group_id=last["id"]) is None
    assert books(web)["周报"]["due"] == 1 and books(web, scene_id=sid)["周报"]["due"] == 0


def test_parallel_entry_points_only_settle_once(app, due):
    web, b, ref, _, scenes, _ = due
    g = group(web, bank_id=b["id"], scene_id=scenes["工作"], mode="review")
    p = begin(web, g)
    q = start(web, ref, "free")
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda task: action(web, task, "forgot"), [p, q]))
    assert sorted(r.status_code for r in results) in ([200, 200], [200, 409])
    with app.state.session_factory() as db:
        assert len(db.scalars(select(LinkDailyResult).filter_by(link_id=ref["link_id"])).all()) == 1
    assert not get(web, g)["current"]


def test_hint_event_privacy_and_exact_replay(due, app):
    from ownwords.models import LinkEvent, OperationReceipt
    from test_link_practice import P

    web, _, ref, _, _, _ = due
    p = start(web, ref, "free")
    path = P + "/" + p["practice_id"]
    hints = []
    for _ in range(5):
        result = action(web, p, "hint").raise_for_status().json()
        hints.append(result)
        if result["last"]:
            break
    assert hints[-1]["hint"] == "sentence" and "unwind" in hints[-1]["value"]
    assert web.get(path).raise_for_status().json()["hints"] == hints
    with app.state.session_factory() as db:
        rows = db.scalars(select(LinkEvent).filter_by(practice_id=p["practice_id"], kind="hint")).all()
        assert len(rows) == len(hints)
        for row in rows:
            assert set(row.data) == {"hint", "last", "shows_target"}
            receipt = db.get(OperationReceipt, (row.owner_id, "practice.event", row.client_request_id))
            assert receipt.result == row.data
