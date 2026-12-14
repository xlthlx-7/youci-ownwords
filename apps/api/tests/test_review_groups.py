from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from test_link_practice import L, P, Provider, action, request, save, start
from test_link_review import BASE, consent, submit, verify
from test_scene_links import URL, count, sample

from ownwords import review_routes
from ownwords.models import (
    LinkDailyResult,
    LinkEvent,
    ReviewGroup,
    SceneChunkLink,
)

pytest_plugins = ["test_link_practice"]
ROOT = "/api/v1/review"
G = ROOT + "/groups"


@pytest.fixture
def clock(app, web, monkeypatch):
    app.state.settings.v3_review_enabled = True
    app.state.settings.v3_groups_enabled = True
    time = [BASE]
    monkeypatch.setattr(review_routes, "now", lambda: time[0])
    return time


def add(web, i, scene="工作 / 周会", word=None):
    body = sample()
    word = word or "word" + str(i)
    body.update(
        title="材料" + str(i),
        scenes=[scene],
        words=[word],
        sentences=[{"en": "I use " + word + " every day.", "zh": "个人表达"}],
    )
    body["confirmed_links"] = [
        dict(
            body["confirmed_links"][0],
            word=word,
            scene=scene,
            quote=word,
            intent_zh="说明情况" + str(i),
            start_char=6,
            end_char=6 + len(word),
        )
    ]
    return web.post(URL, json=body).raise_for_status().json()["confirmed_links"][0]


def summary(web, sid=None):
    return web.get(ROOT + "/summary", params={"scene_id": sid} if sid else {}).raise_for_status().json()


def group(web, **kw):
    return web.post(G, json=request(**kw)).raise_for_status().json()["group"]


def get(web, g):
    return web.get(G + "/" + g["id"]).raise_for_status().json()


def begin(web, g, mode="auto"):
    c = g["current"]
    return (
        web.post(
            P,
            json=request(mode=mode, link_id=c["link_id"], example_id=c["example_id"], group_item_id=c["id"]),
        )
        .raise_for_status()
        .json()
    )


def finish(web, g):
    for _ in range(g["total"] - g["processed"]):
        action(web, begin(web, g), "forgot").raise_for_status()
        g = get(web, g)
    assert g["processed"] == g["total"] and g["status"] == "completed" and not g["current"]
    return g


def test_18_with_concurrent_replays(app, web, clock):
    for i in range(18):
        add(web, i)
    with app.state.session_factory.begin() as db:
        for link in db.scalars(select(SceneChunkLink)):
            link.status = "active"
            link.due_on = BASE.date()
    assert summary(web)["remaining"] == 18
    with ThreadPoolExecutor(2) as pool:
        first, other = pool.map(lambda _: group(web), range(2))
    assert first == other and first["total"] == 5 and first["remaining"] == 13
    assert web.put(ROOT + "/preferences", json=request(group_size=8)).status_code == 200
    assert get(web, first)["group_size"] == 5
    first = finish(web, first)
    assert not first["spoken"] and not first["successor_id"]
    with ThreadPoolExecutor(2) as pool:
        second, repeat = pool.map(lambda _: group(web, previous_group_id=first["id"]), range(2))
    assert second == repeat and second["total"] == 8
    finish(web, second)
    third = finish(web, group(web, previous_group_id=second["id"]))
    assert third["total"] == 5 and third["remaining"] == 0
    assert not group(web, previous_group_id=third["id"])
    assert not group(web)
    with app.state.session_factory() as db:
        assert count(db, ReviewGroup) == 3 and count(db, LinkDailyResult) == 18
        assert not db.execute(text("PRAGMA foreign_key_check")).all()


@pytest.mark.parametrize("value", [2, 11, 3.5, 5.0, "5", True, None])
def test_size_rejected(web, clock, value):
    assert web.put(ROOT + "/preferences", json=request(group_size=value)).status_code == 422
    assert summary(web)["group_size"] == 5


def test_size_storage_and_replays(app, web, clock):
    for size in range(3, 11):
        data = request(group_size=size)
        for _ in range(2):
            assert web.put(ROOT + "/preferences", json=data).json() == {"group_size": size}
        assert summary(web)["group_size"] == size
        assert (
            web.put(ROOT + "/preferences", json=dict(data, group_size=4 if size == 5 else 5)).status_code
            == 409
        )
    with pytest.raises(IntegrityError), app.state.session_factory.begin() as db:
        db.execute(text("UPDATE review_preferences SET group_size=4.5"))


def test_scope_dedupe_skip_and_release(app, web, clock):
    for i in range(8):
        add(web, i, word="repeat")
    for i in range(8, 11):
        add(web, i, scene="工作 / 汇报")
    add(web, 11, "工作室")
    roots = {s["name"]: s["id"] for s in summary(web)["scenes"]}
    root = roots["工作"]
    assert summary(web, root)["remaining"] == 11 and summary(web, roots["工作 / 周会"])["remaining"] == 8
    g = group(web, scene_id=root)
    assert g["total"] == 4 and g["remaining"] == 7
    first = begin(web, g)
    assert begin(web, g) == first
    action(web, first, "skip").raise_for_status()
    other = group(web, scene_id=root)
    assert other["id"] == g["id"] and other["processed"] == 0 and other["current"]["id"] != g["current"]["id"]
    assert web.post(G, json=request()).status_code == 409
    running = begin(web, other)
    data = request()
    for _ in range(2):
        assert web.post(G + "/" + g["id"] + "/end", json=data).json()["status"] == "ended"
    assert action(web, running, "forgot").status_code == 409
    assert summary(web, root)["remaining"] == 11
    single = finish(web, group(web, scene_id=roots["工作室"]))
    assert single["total"] == 1 and not group(web, previous_group_id=single["id"])
    assert not group(web, scene_id=roots["工作室"])
    assert summary(web)["remaining"] == 11


def test_same_unit_two_targets_alternate_example(app, web, clock):
    data = sample()
    en = data["sentences"][0]["en"]
    pos = en.index("take a walk")
    data["confirmed_links"].append(
        dict(
            data["confirmed_links"][0],
            word="take a walk",
            quote="take a walk",
            start_char=pos,
            end_char=pos + 11,
            intent_zh="做什么",
            gloss_zh="散步",
        )
    )
    web.post(URL, json=data).raise_for_status()
    first = group(web)
    assert first["total"] == 1 and first["remaining"] == 1
    web.post(G + "/" + first["id"] + "/end", json=request()).raise_for_status()
    # Both candidates now have alternate examples on separate units.
    for i in (0, 1):
        d = sample()
        d["confirmed_links"] = [data["confirmed_links"][i]]
        d["sentences"][0]["en"] += " Again."
        web.post(URL, json=d).raise_for_status()
    assert group(web)["total"] == 2


def test_scene_early_once_unchanged_schedule(app, web, clock):
    _, link = save(web)
    p = start(web, link)
    r = action(web, p, "forgot").json()
    # Another day before the next due date, with an actual M4 snapshot.
    clock[0] += timedelta(days=1)
    app.state.text_provider = Provider()
    app.state.settings.v3_semantic_enabled = True
    consent(web, True)
    web.post(L + link["link_id"] + "/prepare", json=request()).raise_for_status()
    p = start(web, link, "free")
    submit(app, web, p)
    r = verify(app, web, p)
    clock[0] += timedelta(days=1)
    sid = web.get(L + link["link_id"]).json()["scene_id"]
    assert summary(web, sid)["early"] == 1 and summary(web)["early"] == 0
    assert not group(web, scene_id=sid)
    assert web.post(G, json=request(allow_early=True)).status_code == 422
    early = group(web, scene_id=sid, allow_early=True)
    assert early["current"]["reason"] == "early"
    assert finish(web, early)["early"] == 0
    assert not group(web, scene_id=sid, allow_early=True, previous_group_id=early["id"])
    assert web.get(L + link["link_id"]).json()["due_on"] == r["due_on"]
    with app.state.session_factory() as db:
        assert count(db, LinkDailyResult) == 2


def test_expired_group_releases_untouched_and_blocks_late_answers(web, clock):
    for i in range(3):
        add(web, i)
    g = group(web)
    action(web, begin(web, g), "forgot").raise_for_status()
    p = begin(web, get(web, g))
    clock[0] = BASE.replace(hour=16)
    assert action(web, p, "forgot").status_code == 409
    expired = get(web, g)
    assert expired["status"] == "expired" and expired["processed"] == 1 and not expired["current"]
    assert web.post(G, json=request(previous_group_id=g["id"])).status_code == 409
    assert group(web)["total"] == 3


def test_pause_delete_and_completed_facts(app, web, clock):
    for i in range(6):
        add(web, i)
    g = group(web)
    action(web, begin(web, g), "forgot").raise_for_status()
    item = get(web, g)["current"]
    url = L + item["link_id"]
    link = web.get(url).json()
    paused = web.post(
        url + "/actions", json=request(action="pause", expected_revision=link["revision"])
    ).json()
    assert paused["affected_items"] == 1
    web.post(
        url + "/actions", json=request(action="resume", expected_revision=paused["revision"])
    ).raise_for_status()
    g = get(web, g)
    assert g["total"] == 4 and g["processed"] == 1
    target = web.get(L + g["current"]["link_id"]).json()
    web.delete(URL + "/" + target["examples"][0]["expression_id"]).raise_for_status()
    updated = get(web, g)
    assert updated["total"] == 3 and updated["invalid"] == 2 and updated["processed"] == 1
    assert updated["remaining"] == 2


def test_group_voice_switch_and_stale_submit(app, web, clock):
    save(web)
    g = group(web)
    first = begin(web, g)
    c = g["current"]
    switch = request(
        mode="guided",
        link_id=c["link_id"],
        example_id=c["example_id"],
        group_item_id=c["id"],
        replace_practice_id=first["practice_id"],
    )
    second = web.post(P, json=switch).raise_for_status().json()
    assert action(web, first, "forgot").status_code == 409
    assert get(web, g)["current"]["practice_id"] == second["practice_id"]
    r = submit(app, web, second, "Unwind.")
    assert r["settled"]
    assert get(web, g)["spoken"] == 1 and get(web, g)["status"] == "completed"
    assert action(web, second, "correct", expected_version=1).json()["due_on"] is None
    assert get(web, g)["spoken"] == 1


def test_archive_basis_history_stale_recheck_and_sibling(app, web, clock):
    app.state.settings.v3_semantic_enabled = True
    app.state.text_provider = Provider()
    consent(web, True)
    data = sample()
    data["confirmed_links"].append(dict(data["confirmed_links"][0], scene="周末"))
    links = web.post(URL, json=data).raise_for_status().json()["confirmed_links"]
    link = links[0]
    url = L + link["link_id"]
    sid = web.get(url).json()["scene_id"]
    web.post(url + "/prepare", json=request()).raise_for_status()

    def basis(r, p):
        return request(
            action="archive",
            expected_revision=r["revision"],
            study_day=r["study_day"],
            practice_id=p["practice_id"],
            assessment_version=r["version"],
        )

    for days in [3, 7, 14, 30, 0]:
        g = group(web, scene_id=sid)
        p = begin(web, g, "free")
        submit(app, web, p)
        r = verify(app, web, p)
        assert get(web, g)["spoken"] == 1 and get(web, g)["independent"] == 1
        if days:
            assert web.post(url + "/actions", json=basis(r, p)).status_code == 409
            clock[0] += timedelta(days=days)
    assert r["can_archive"]
    payload = basis(r, p)
    clock[0] += timedelta(days=30)
    assert not web.get(P + "/" + p["practice_id"]).json()["assessment"]["can_archive"]
    assert web.post(url + "/actions", json=payload).status_code == 409
    clock[0] -= timedelta(days=30)
    for bad in [{"assessment_version": 1}, {"expected_revision": 1}, {"practice_id": "stale"}]:
        assert web.post(url + "/actions", json=dict(payload, **bad)).status_code == 409
    for _ in range(2):
        receipt = web.post(url + "/actions", json=payload).raise_for_status().json()
        assert receipt["status"] == "archived" and not receipt["due_on"]
    assert len(web.get(url + "/history").json()["items"]) == 5
    view = web.get(P + "/" + p["practice_id"]).json()["assessment"]
    assert view["archived"] and not view["can_correct"] and not view["can_archive"]
    assert action(web, p, "correct", expected_version=r["version"]).status_code == 409
    assert web.post(P, json=request(link_id=link["link_id"])).status_code == 409
    assert web.get("/api/v1/links?status=archived").json()["total"] == 1
    assert web.get("/api/v1/links").json()["total"] == 1
    assert group(web)["current"]["link_id"] == links[1]["link_id"]
    with app.state.session_factory() as db:
        assert len(db.scalars(select(LinkEvent).filter_by(kind="archive")).all()) == 1


def test_scope_is_private(app, web, clock):
    from test_accounts import client, register

    app.state.settings.auth_enabled = True
    app.state.settings.app_allowed_origins = "https://testserver"
    a, b = client(app), client(app)
    register(app, a, "admin", True)
    register(app, b, "learner")
    save(a)
    bid = make_bank(a, "私人词库", "unwind")
    assert not home(b)["recent"]
    assert bid not in {s["id"] for s in home(b)["banks"]}
    assert b.post(G, json=request(bank_id=bid, mode="new")).status_code == 404
    sid = summary(a)["scenes"][0]["id"]
    g = group(a)
    assert b.get(G + "/" + g["id"]).status_code == 404
    assert b.post(G + "/" + g["id"] + "/end", json=request()).status_code == 404
    assert b.post(G, json=request(scene_id=sid)).status_code == 404
    assert not group(b)
    assert not summary(b)["active"]


def test_evaluation_crosses_midnight_and_prevents_accidental_early_review(app, web, clock):
    app.state.settings.v3_semantic_enabled = True
    app.state.text_provider = Provider()
    consent(web, True)
    _, link = save(web)
    web.post(L + link["link_id"] + "/prepare", json=request()).raise_for_status()
    clock[0] = BASE.replace(hour=15, minute=59)
    first = group(web)
    p = begin(web, first, "free")
    result = submit(app, web, p)
    assert result["outcome"] == "verifying" and get(web, first)["processed"] == 0
    # Changing next-group size is independent of the user's semantic consent version.
    web.put(ROOT + "/preferences", json=request(group_size=7)).raise_for_status()
    clock[0] = BASE.replace(hour=16, minute=1)
    new = group(web)
    assert new["id"] != first["id"] and new["group_size"] == 7
    assert verify(app, web, p)["due_on"] == "2026-12-04"
    old = get(web, first)
    assert old["status"] == "expired" and old["spoken"] == 1
    assert get(web, new)["invalid"] == 1 and not get(web, new)["current"]
    with app.state.session_factory() as db:
        assert count(db, LinkDailyResult) == 1


def test_technical_issue_is_pending_and_early_cannot_override_existing_dates(app, web, clock):
    _, link = save(web)
    url = L + link["link_id"]
    with app.state.session_factory.begin() as db:
        row = db.get(SceneChunkLink, link["link_id"])
        row.status = "active"
        row.due_on = BASE.date() + timedelta(days=6)
        row.interval_days = 7
        row.independent_streak = 2
    sid = web.get(url).json()["scene_id"]
    g = group(web, scene_id=sid, allow_early=True)
    p = begin(web, g)
    r = submit(app, web, p, "Unwind.", answer="Unwind!")
    assert r["outcome"] == "feedback_only"
    assert get(web, g)["processed"] == 0 and not get(web, g)["current"]["practice_id"]
    finish(web, g)
    with app.state.session_factory() as db:
        row = db.get(SceneChunkLink, link["link_id"])
        assert row.due_on.isoformat() == "2026-12-07" and row.independent_streak == 2


def test_feature_gate_and_unknown_group(app, web, clock):
    assert web.get(G + "/missing").status_code == 404
    assert web.get("/api/v1/system").json()["capabilities"]["review_groups"]
    app.state.settings.v3_groups_enabled = False
    assert web.get(ROOT + "/home").status_code == 403
    assert web.get(ROOT + "/summary").status_code == 403
    assert web.post(G, json=request()).status_code == 403
    assert web.put(ROOT + "/preferences", json=request(group_size=5)).status_code == 403
    assert not web.get("/api/v1/system").json()["capabilities"]["review_groups"]


def test_rename_preserves_scope_and_retitles_stale_unanswered_prompt(app, web, clock):
    from ownwords.models import Scene

    _, link = save(web)
    sid = web.get(L + link["link_id"]).json()["scene_id"]
    g = group(web, scene_id=sid)
    p = begin(web, g)
    with app.state.session_factory.begin() as db:
        scene = db.get(Scene, sid)
        scene.name = scene.normalized_name = "下班 / 生活"
    fresh = get(web, g)
    assert fresh["id"] == g["id"] and fresh["scene"] == "下班 / 生活"
    assert not fresh["current"]["practice_id"]
    assert action(web, p, "forgot").status_code == 409
    assert begin(web, fresh)["practice_id"] != p["practice_id"]


def home(web):
    return web.get(ROOT + "/home").raise_for_status().json()


def make_bank(web, name, *words):
    return (
        web.post(
            "/api/v1/wordbanks",
            json=request(name=name, words=[{"text": w, "meaning": "测试"} for w in words]),
        )
        .raise_for_status()
        .json()["id"]
    )


def test_home_separate_queues_and_shared_credit(app, web, clock):
    bid = make_bank(web, "周会", "WORD1", "word2")
    other = make_bank(web, "跨库", "word1")
    add(web, 1)
    add(web, 2, "工作 / 客户")
    add(web, 3)
    with app.state.session_factory.begin() as db:
        from ownwords.models import ChunkSense, Word

        link = db.scalar(
            select(SceneChunkLink)
            .join(ChunkSense, ChunkSense.id == SceneChunkLink.sense_id)
            .join(Word, Word.id == ChunkSense.word_id)
            .where(Word.text == "word2")
        )
        link.status, link.due_on = "active", BASE.date()
    data = home(web)
    scopes = {s["name"]: s for s in data["scenes"]}
    books = {b["id"]: b for b in data["banks"]}
    assert books[bid]["due"] == books[bid]["pending"] == books["unassigned"]["pending"] == 1
    assert scopes["工作"]["pending"] == 2 and scopes["工作"]["due"] == 1
    sid = scopes["工作 / 周会"]["id"]
    g = group(web, bank_id=bid, mode="new")
    assert g["total"] == 1 and g["current"]["reason"] == "first"
    assert home(web)["active"]["bank_id"] == bid
    assert web.post(G, json=request(bank_id=bid, mode="review")).status_code == 409
    assert web.post(G, json=request(scene_id=sid, mode="new")).status_code == 409
    g = finish(web, g)
    assert g["remaining"] == 0 and group(web, previous_group_id=g["id"]) is None
    data = home(web)
    assert all(b["practiced"] == 1 and b["pending"] == 0 for b in data["banks"] if b["id"] in (bid, other))
    assert next(s for s in data["scenes"] if s["id"] == sid)["practiced"] == 1
    assert group(web, scene_id=sid, mode="review") is None
    g = group(web, bank_id=bid, mode="review")
    assert g["current"]["reason"] == "due" and g["total"] == 1
    finish(web, g)
    assert group(web, scene_id=scopes["工作"]["id"], mode="review") is None
    g = group(web, scene_id=sid, mode="new")
    assert g["total"] == 1 and g["current"]["reason"] == "first"


def test_bank_successor_and_invalid_scope(web, clock):
    bid = make_bank(web, "测试", *["word" + str(i) for i in range(6)])
    for i in range(7):
        add(web, i)
    sid = home(web)["scenes"][0]["id"]
    for args in (
        {"scene_id": sid, "bank_id": bid, "mode": "new"},
        {"mode": "review"},
        {"bank_id": bid, "mode": "review", "allow_early": True},
        {"scene_id": sid, "mode": "new", "allow_early": True},
    ):
        assert web.post(G, json=request(**args)).status_code == 422
    assert web.post(G, json=request(bank_id="missing", mode="new")).status_code == 404
    g = finish(web, group(web, bank_id=bid, mode="new"))
    assert g["remaining"] == 1
    assert web.post(G, json=request(previous_group_id=g["id"], mode="review")).status_code == 409
    next_group = group(web, previous_group_id=g["id"])
    assert next_group["bank_id"] == bid and next_group["mode"] == "new" and next_group["total"] == 1
    finish(web, next_group)
    assert group(web, bank_id="unassigned", mode="new")["total"] == 1


def test_home_hidden_answers_and_future_items(web, clock):
    body = sample()
    body["title"] = "unwind after work"
    web.post(URL, json=body).raise_for_status()
    data = home(web)
    assert data["recent"][0]["title"] == body["confirmed_links"][0]["intent_zh"]
    assert "unwind" not in str(data["recent"])
    bid = make_bank(web, "日常用语", "unwind")
    g = finish(web, group(web, bank_id=bid, mode="new"))
    assert g["next_due_on"]
    assert group(web, bank_id=bid, mode="review") is None
    book = next(s for s in home(web)["banks"] if s["id"] == bid)
    assert book["practiced"] == 1 and book["next_due_on"] == g["next_due_on"]
    clock[0] += timedelta(days=2)
    assert group(web, bank_id=bid, mode="new") is None
    assert group(web, bank_id=bid, mode="review")["current"]["reason"] == "due"

