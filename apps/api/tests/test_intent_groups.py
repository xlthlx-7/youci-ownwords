from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from sqlalchemy import select
from test_intent_resolution import post
from test_link_practice import request
from test_review_groups import ROOT, G, finish, get, group
from test_scene_library import example

from ownwords import review_routes
from ownwords.models import ReviewGroupIntentScope, SceneChunkLink
from ownwords.review_policy import study_day


def scope(receipt):
    return {k: receipt[k] for k in ["scene_id", "intent_id"]}


def test_exact_intent_priority_and_next_group(app, v32):
    saved = [post(v32, example("工作", term=f"plan{i}"))["confirmation"] for i in range(7)]
    other = post(v32, example("工作", intent="通知会议延期"))["confirmation"]
    post(v32, example("工作 / 项目组"))
    first = saved[-1]
    with app.state.session_factory.begin() as db:
        link = db.get(SceneChunkLink, first["items"][0]["link_id"])
        link.status = "active"
        link.due_on = study_day(review_routes.now())
    data = scope(first)
    before = v32.get(ROOT + "/summary", params=data).json()
    assert (before["due"], before["pending"]) == (1, 6)
    g = group(v32, **data, mode="mixed")
    assert g["intent_id"] == first["intent_id"] and g["current"]["link_id"] == first["items"][0]["link_id"]
    assert g["remaining"] == 2 and "plan" not in str(g)
    detail = v32.get("/api/v1/scene-library/scenes/" + first["scene_id"]).json()
    assert detail["active"] == dict(id=g["id"], **data, mode="mixed", bank_id=None, direct_only=False)
    assert group(v32, **data) == g
    assert v32.post(G, json=request(**scope(other))).status_code == 409
    assert v32.post(G, json=request(scene_id=first["scene_id"])).status_code == 409
    app.state.settings.v32_intent_practice_enabled = False
    assert get(v32, g) == g
    finish(v32, g)
    assert v32.post(G, json=request(previous_group_id=g["id"])).status_code == 403
    app.state.settings.v32_intent_practice_enabled = True
    assert v32.post(G, json=request(previous_group_id=g["id"], **scope(other))).status_code == 409
    with ThreadPoolExecutor(2) as pool:
        a, b = list(pool.map(lambda _: group(v32, previous_group_id=g["id"]), range(2)))
    assert a == b and a["intent_id"] == first["intent_id"] and a["total"] == 2
    finish(v32, a)
    empty = v32.post(G, json=request(previous_group_id=a["id"])).json()
    assert empty["group"] is None and empty["intent_id"] == first["intent_id"] and empty["remaining"] == 0
    with app.state.session_factory() as db:
        assert len(db.scalars(select(ReviewGroupIntentScope)).all()) == 2
    assert group(v32, **scope(other))["total"] == 1


def test_no_early_or_silent_widening(app, v32):
    data = post(v32, example())["confirmation"]
    other = post(v32, example("社交"))["confirmation"]
    iid = data["intent_id"]
    for invalid in [
        {"intent_id": iid},
        dict(**scope(data), mode="new"),
        dict(**scope(data), mode="review"),
        dict(**scope(data), allow_early=True),
        dict(**scope(data), bank_id="b"),
        dict(**scope(data), direct_only=True),
    ]:
        assert v32.post(G, json=request(**invalid)).status_code == 422
    assert v32.post(G, json=request(scene_id=other["scene_id"], intent_id=iid)).status_code == 404
    with app.state.session_factory.begin() as db:
        link = db.get(SceneChunkLink, data["items"][0]["link_id"])
        link.status = "active"
        link.due_on = study_day(review_routes.now()) + timedelta(days=1)
    result = v32.post(G, json=request(**scope(data))).json()
    assert result["group"] is None and result["early"] == result["remaining"] == 0 and result["next_due_on"]


def test_travel_aliases_aggregate_only_for_a_root_review(app, v32):
    ids = [
        post(v32, example(scene, term=f"word{i}"))["confirmation"]
        for i, scene in enumerate(["旅游", "旅行", "旅行 / 酒店", "旅游 / 酒店"])
    ]
    with app.state.session_factory.begin() as db:
        for link in db.scalars(select(SceneChunkLink)):
            link.status = "active"
            link.due_on = study_day(review_routes.now())
    home = v32.get(ROOT + "/home").json()
    assert {s["name"]: s["due"] for s in home["scenes"]} == {
        "旅游": 4,
        "旅行": 4,
        "旅行 / 酒店": 1,
        "旅游 / 酒店": 1,
    }
    direct = group(v32, scene_id=ids[0]["scene_id"], direct_only=True, mode="review")
    assert direct["direct_only"] and direct["total"] == 1
    finish(v32, direct)
    assert not group(v32, previous_group_id=direct["id"])
    assert group(v32, scene_id=ids[1]["scene_id"], mode="review")["total"] == 3
