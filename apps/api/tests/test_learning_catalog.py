"""v3.1 book coverage comes from matching confirmed senses, never spelling alone."""

from uuid import uuid4

from sqlalchemy import delete, text
from test_accounts import client, register
from test_scene_links import URL, sample

from ownwords.models import LinkExample, SceneChunkLink, now
from ownwords.review_policy import study_day

BOOKS = "/api/v1/wordbanks"
HOME = "/api/v1/review/home"
GROUPS = "/api/v1/review/groups"


def req(**values):
    return dict(client_request_id=str(uuid4()), **values)


def create_book(web, name, entries):
    return (
        web.post(
            BOOKS, json=req(name=name, words=[dict(text=term, meaning=meaning) for term, meaning in entries])
        )
        .raise_for_status()
        .json()
    )


def books(web, **params):
    data = web.get(HOME, params=params).raise_for_status().json()
    return {b["name"]: b for b in data["banks"]}


def add_sense(web, word, meaning, scene="工作 / 周会", intent="推迟开会"):
    body = sample()
    body.update(
        scenes=[scene],
        words=[word],
        sentences=[dict(en="I use " + word + " today.", zh="我今天用到了这个词。")],
    )
    body["confirmed_links"] = [
        dict(
            body["confirmed_links"][0],
            scene=scene,
            word=word,
            gloss_zh=meaning,
            intent_zh=intent,
            quote=word,
            start_char=6,
            end_char=6 + len(word),
        )
    ]
    return web.post(URL, json=body).raise_for_status().json()


def counts(b):
    return tuple(b[f] for f in ("total", "covered", "unseen", "pending", "due", "unresolved"))


def test_only_removing_the_last_association_returns_a_sense_to_unseen(app, learner):
    create_book(learner, "常用", [("push back", "推迟")])
    first = add_sense(learner, "push back", "推迟")
    second = add_sense(learner, "push back", "推迟", "旅游 / 行程", "晚出发")
    learner.delete(URL + "/" + first["id"]).raise_for_status()
    assert counts(books(learner)["常用"]) == (1, 1, 0, 1, 0, 0)
    # Removing an association is a data invariant, not a material-delete UI action.
    for record, expected in ((second, (1, 1, 0, 0, 0, 0)), (first, (1, 0, 1, 0, 0, 0))):
        key = record["confirmed_links"][0]["link_id"]
        with app.state.session_factory.begin() as db:
            db.execute(delete(LinkExample).where(LinkExample.link_id == key))
            db.delete(db.get(SceneChunkLink, key))
        assert counts(books(learner)["常用"]) == expected


def test_same_word_two_senses_and_shared_coverage(app, learner):
    web = learner
    a = create_book(web, "甲", [("push back", "推迟"), ("bank", "银行")])
    b = create_book(web, "乙", [("PUSH BACK", "推迟"), ("bank", "河岸")])
    c = create_book(web, "丙", [("bank", "银行"), ("BANK", "河岸"), (" Bank ", "银行")])
    assert c["word_count"] == 2
    assert counts(books(web)["甲"]) == (2, 0, 2, 0, 0, 0)
    example = add_sense(web, "push back", "推迟")
    add_sense(web, "bank", "银行", "日常 / 办卡", "聊银行")
    before = books(web)
    assert counts(before["甲"]) == (2, 2, 0, 2, 0, 0)
    assert counts(before["乙"]) == counts(before["丙"]) == (2, 1, 1, 1, 0, 0)
    assert before["甲"]["id"] == a["id"] and before["乙"]["id"] == b["id"]
    add_sense(web, "push back", "推迟")
    add_sense(web, "push back", "推迟", "旅游 / 行程", "晚一天出发")
    assert counts(books(web)["乙"]) == (2, 1, 1, 2, 0, 0)
    url = BOOKS + "/" + c["id"]
    page = web.get(url + "/entries").raise_for_status().json()
    assert [(r["meaning"], r["link_count"]) for r in page["items"]] == [("银行", 1), ("河岸", 0)]
    assert web.get(url + "/entries?status=unlinked").json()["items"][0]["meaning"] == "河岸"
    assert (
        web.get(url + "/learning/detail", params={"word": "bank", "meaning": "河岸"}).json()["link_count"]
        == 0
    )
    with app.state.session_factory.begin() as db:
        first = db.get(SceneChunkLink, example["confirmed_links"][0]["link_id"])
        first.status = "paused"
    assert counts(books(web)["乙"]) == (2, 1, 1, 1, 0, 0)


def test_coverage_survives_archive_and_membership_changes(app, learner):
    b = create_book(learner, "甲", [("bank", "河岸")])
    material = add_sense(learner, "bank", "银行")
    assert counts(books(learner)["我的词汇"]) == (1, 1, 0, 1, 0, 0)
    url = BOOKS + "/" + b["id"]
    data = req(
        version=b["version"], words=[dict(text="bank", meaning="银行"), dict(text="BANK", meaning="河岸")]
    )
    preview = learner.post(url + "/import", json=dict(data, preview=True)).raise_for_status().json()
    assert preview["added"] == preview["duplicate"] == 1
    assert counts(books(learner)["甲"]) == (1, 0, 1, 0, 0, 0)
    for _ in range(2):
        saved = learner.post(url + "/import", json=data).raise_for_status().json()
    assert counts(books(learner)["甲"]) == (2, 1, 1, 1, 0, 0)
    with app.state.session_factory.begin() as db:
        link = db.get(SceneChunkLink, material["confirmed_links"][0]["link_id"])
        link.status, link.archived_at = "archived", now()
    assert counts(books(learner)["甲"]) == (2, 1, 1, 0, 0, 0)
    updated = (
        learner.put(url, json=req(name="甲", words=[], version=saved["version"])).raise_for_status().json()
    )
    assert counts(books(learner)["甲"]) == (0, 0, 0, 0, 0, 0)
    assert counts(books(learner)["我的词汇"]) == (1, 1, 0, 0, 0, 0)
    learner.put(
        url, json=req(name="甲", words=[dict(text="BANK", meaning="银行")], version=updated["version"])
    ).raise_for_status()
    assert counts(books(learner)["甲"]) == (1, 1, 0, 0, 0, 0)
    with app.state.session_factory() as db:
        assert not db.execute(text("PRAGMA foreign_key_check")).all()


def test_catalog_owner_isolation(app, learner):
    app.state.settings.auth_enabled = True
    app.state.settings.app_allowed_origins = "https://testserver"
    a, b = client(app), client(app)
    register(app, a, "admin", True)
    register(app, b, "learner")
    for web in [a, b]:
        create_book(web, "同一本", [("bank", "银行")])
    add_sense(a, "bank", "银行")
    assert books(a)["同一本"]["covered"] == 1
    assert books(b)["同一本"]["covered"] == 0
    assert any(v["total"] == 100 for v in books(b).values())


def test_thirty_words_example_and_due_intersection(app, learner):
    web = learner
    entries = (
        [(f"item{i}", "常用") for i in range(24)]
        + [("push back", "推迟")]
        + [(f"other{i}", "其他") for i in range(5)]
    )
    b = create_book(web, "职场英语", entries)
    for term, meaning in entries[:24]:
        add_sense(web, term, meaning, scene="日常")
    assert counts(books(web)["职场英语"]) == (30, 24, 6, 24, 0, 0)
    draft = sample()
    draft.update(words=["push back"], confirmed_links=[])
    web.post(URL, json=draft).raise_for_status()
    assert counts(books(web)["职场英语"]) == (30, 24, 6, 24, 0, 0)
    work = add_sense(web, "push back", "推迟")
    assert counts(books(web)["职场英语"]) == (30, 25, 5, 25, 0, 0)
    travel = add_sense(web, "push back", "推迟", scene="旅游 / 行程", intent="推迟出发")
    add_sense(web, "push back", "推迟", scene="旅游 / 行程", intent="推迟出发")
    elsewhere = add_sense(web, "outside", "外面", scene="工作 / 周会")
    ids = [m["confirmed_links"][0]["link_id"] for m in [work, travel, elsewhere]]
    day = study_day(now())
    with app.state.session_factory.begin() as db:
        for lid in ids:
            link = db.get(SceneChunkLink, lid)
            link.status, link.due_on = "active", day
    assert counts(books(web)["职场英语"]) == (30, 25, 5, 24, 2, 0)
    scenes = {s["name"]: s for s in web.get(HOME).json()["scenes"]}
    assert scenes["工作"]["due"] == 2
    for scope in ["工作", "工作 / 周会", "旅游"]:
        assert counts(books(web, scene_id=scenes[scope]["id"])["职场英语"]) == (30, 25, 5, 0, 1, 0)
    sid = scenes["工作"]["id"]
    g = (
        web.post(GROUPS, json=req(bank_id=b["id"], scene_id=sid, mode="review"))
        .raise_for_status()
        .json()["group"]
    )
    assert g["total"] == 1 and g["current"]["link_id"] == ids[0]
    assert g["remaining"] == 0
    from test_review_groups import finish

    finish(web, g)
    assert books(web, scene_id=sid)["职场英语"]["due"] == 0
    assert books(web)["职场英语"]["due"] == 1
    assert web.post(GROUPS, json=req(previous_group_id=g["id"])).json()["group"] is None
    with app.state.session_factory() as db:
        assert db.get(SceneChunkLink, ids[1]).due_on == day


def test_full_book_by_sense_preview_and_atomic_limit(app, learner):
    web = learner
    entries = [dict(text=f"item{i}", meaning="用法") for i in range(9998)]
    entries.extend([dict(text="bank", meaning=m) for m in ["银行", "河岸", "银行"]])
    preview = web.post(BOOKS + "/import/preview", json=dict(words=entries)).raise_for_status().json()
    assert preview["total"] == 10000 and preview["duplicate"] == 1
    b = web.post(BOOKS, json=req(name="万词", words=entries)).raise_for_status().json()
    path = BOOKS + "/" + b["id"]
    extra = [dict(text="bank", meaning="倾斜")]
    assert web.post(path + "/import", json=req(words=extra, version=b["version"])).status_code == 422
    assert (
        web.put(path, json=req(name="万词", words=entries[:-1] + extra, version=b["version"])).status_code
        == 422
    )
    assert counts(books(web)["万词"]) == (10000, 0, 10000, 0, 0, 0)
    assert len(web.get(HOME).content) < 51200
    assert web.get(path + "/entries", params=dict(q="bank")).json()["total"] == 2
