"""Contract tests for the word session and its handoff to first practice."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from fastapi.testclient import TestClient
from test_accounts import client, register
from test_learning_catalog import HOME, add_sense, books, create_book, req
from test_link_practice import start
from test_scene_links import count

from ownwords import review_routes
from ownwords.models import Expression, LearningGroup, SceneChunkLink

ROOT = "/api/v1/learning/groups"
PREF = "/api/v1/review/preferences"
TARGETS = [
    ("push back", "推迟"),
    ("bank", "银行"),
    ("bank", "河岸"),
    ("coffee", "咖啡"),
    ("book", "预订"),
    ("share", "分享"),
]


def new_group(web, **kw):
    return web.post(ROOT, json=req(**kw)).raise_for_status().json()["group"]


def path(g):
    return ROOT + "/" + g["id"]


def snapshot(web, g):
    return web.get(path(g)).raise_for_status().json()


def change(g, **kw):
    return req(item_id=g["current"]["id"], revision=g["revision"], **kw)


def confirm(g, practice=False, scene=None):
    t = g["current"]
    term, gloss = t["text"], t["meaning"]
    scene = scene or (g["scene"] or "日常") + " / 见面"
    sentence = f"We could {term} today."
    return change(
        g,
        practice_now=practice,
        expression=dict(
            title="今天见面",
            original_text="我想跟朋友见面",
            words=[term],
            scenes=[scene],
            sentences=[dict(en=sentence, zh="今天见面。")],
            confirmed_links=[
                dict(
                    word=term,
                    gloss_zh=gloss,
                    scene=scene,
                    quote=term,
                    start_char=9,
                    end_char=9 + len(term),
                    intent_zh="我的想法",
                    sentence_index=0,
                )
            ],
        ),
    )


def accept(web, g, **kw):
    payload = confirm(g, **kw)
    url = path(g) + "/confirm"
    response = web.post(url, json=payload)
    assert response.status_code == 200, response.text
    assert web.post(url, json=payload).json() == response.json()
    return response.json()


def test_five_then_one_with_replayed_confirmation(app, learner):
    web = learner
    book = create_book(web, "我的书", TARGETS)
    g = new_group(web, bank_id=book["id"], scene="工作")
    assert g["total"] == g["group_size"] == 5
    assert "coffee" not in str(g)
    for i in range(5):
        item = g["current"]
        assert (item["text"], item["meaning"]) == TARGETS[i] and g["confirmed"] == i
        g = accept(web, g, practice=i == 0, scene="旅游 / 行程" if i == 2 else None)
        assert g == snapshot(web, g)
        if i == 0:
            assert g["step"] == "practice" and "text" not in g["current"]
            assert web.get(HOME).json()["learning"]["step"] == "practice"
            p = start(web, g["current"])
            assert p["mode"] == "guided"
            assert snapshot(web, g)["current"]["practice_id"] == p["practice_id"]
            g = web.post(path(g) + "/step", json=change(g, action="next")).raise_for_status().json()
    assert g["status"] == "completed" and g["remaining"] == 1 and g["pending_first"] == 5
    assert g["scene"] == "工作" and g["spoken"] == 0
    home = web.get(HOME).json()
    assert home["learning"] is None
    assert {s["name"]: s["pending"] for s in home["scenes"]}["工作"] == 4
    with ThreadPoolExecutor(2) as pool:
        a, b = pool.map(lambda _: new_group(TestClient(app), previous_group_id=g["id"]), range(2))
    assert a == b and a["total"] == 1 and a["current"]["text"] == "share"
    assert snapshot(web, g)["successor_id"] == a["id"]
    end = accept(web, a)
    assert end["remaining"] == 0
    assert new_group(web, previous_group_id=end["id"]) is None
    before = books(web)["我的书"]
    assert before["pending"] == before["covered"] == 6 and before["unseen"] == 0
    with app.state.session_factory() as db:
        assert count(db, LearningGroup) == 2 and count(db, Expression) == count(db, SceneChunkLink) == 6


def test_random_group_persists_and_all_skipped_can_end(app, learner, monkeypatch):
    web = learner
    clock = datetime(2026, 12, 12, 15, 50, tzinfo=timezone.utc)
    monkeypatch.setattr(review_routes, "now", lambda: clock)
    book = create_book(web, "甲", TARGETS)
    add_sense(web, "bank", "银行")
    body = req(bank_id=book["id"], order="random", scene="旅游")
    with ThreadPoolExecutor(2) as pool:
        a, b = pool.map(
            lambda data: TestClient(app).post(ROOT, json=data).raise_for_status().json(),
            [body, req(bank_id=book["id"], order="random", scene="旅游")],
        )
    assert a == b
    assert web.post(ROOT, json=dict(body, scene="工作")).status_code == 409
    assert web.post(ROOT, json=req(bank_id=book["id"])).status_code == 409
    g = a["group"]
    for size in [2, 3, 11, 10]:
        assert web.put(PREF, json=req(group_size=size)).status_code == (200 if size in (3, 10) else 422)
    seen = []
    for i in range(5):
        assert not g["all_skipped"] and g["group_size"] == 5
        seen.append((g["current"]["text"], g["current"]["meaning"]))
        if i == 2:
            clock = clock.replace(hour=16)
            assert snapshot(TestClient(app), g) == g == web.post(ROOT, json=body).json()["group"]
        step = change(g, action="skip")
        g = web.post(path(g) + "/step", json=step).raise_for_status().json()
        assert web.post(path(g) + "/step", json=step).json() == g
        assert (
            web.post(
                path(g) + "/step", json=dict(step, client_request_id=req()["client_request_id"])
            ).status_code
            == 409
        )
    assert g["all_skipped"] and set(seen) == set(TARGETS) - {("bank", "银行")}
    g = web.post(path(g) + "/end", json=req(revision=g["revision"])).raise_for_status().json()
    assert g["status"] == "ended" and g["remaining"] == 5 and not g["confirmed"]
    assert new_group(web, bank_id=book["id"])["group_size"] == 10


def test_invalid_citation_and_external_learning_are_atomic(app, learner):
    web = learner
    book = create_book(web, "甲", TARGETS)
    g = new_group(web, bank_id=book["id"])
    for key, value in [("start_char", 0), ("gloss_zh", "另一个意思"), ("word", "wrong")]:
        data = confirm(g)
        data["expression"]["confirmed_links"][0][key] = value
        assert web.post(path(g) + "/confirm", json=data).status_code == 422
        assert g == snapshot(web, g)
    with app.state.session_factory() as db:
        assert count(db, Expression) == count(db, SceneChunkLink) == 0
    add_sense(web, *TARGETS[0])
    assert web.post(path(g) + "/confirm", json=confirm(g)).status_code == 409
    resumed = snapshot(web, g)
    assert resumed["invalid"] == 1 and resumed["total"] == 4
    assert resumed["current"]["meaning"] == "银行" and resumed["revision"] > g["revision"]
    assert g["id"] == resumed["id"]
    app.state.settings.v31_learning_enabled = False
    assert web.get(path(g)).status_code == 403 and web.get(HOME).json()["learning"] is None
    assert web.post(path(g) + "/confirm", json=confirm(resumed)).status_code == 403
    app.state.settings.v31_learning_enabled = True
    assert resumed == snapshot(web, g)


def test_cross_owner_session_denied(app, learner):
    app.state.settings.auth_enabled = True
    app.state.settings.app_allowed_origins = "https://testserver"
    a, b = client(app), client(app)
    register(app, a, "alpha", True)
    register(app, b, "beta")
    x = create_book(a, "甲", TARGETS)
    g = new_group(a, bank_id=x["id"])
    assert b.post(ROOT, json=req(bank_id=x["id"])).status_code == 404
    assert b.get(path(g)).status_code == 404
    assert b.post(path(g) + "/confirm", json=confirm(g)).status_code == 404
    assert b.get(HOME).json()["learning"] is None
    assert snapshot(a, g) == g
