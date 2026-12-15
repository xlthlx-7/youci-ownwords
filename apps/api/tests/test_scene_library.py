from datetime import timedelta
from uuid import uuid4

from test_accounts import client, register
from test_intent_resolution import FROZEN, post, ref
from test_scene_links import URL, count

from ownwords import review_routes
from ownwords.models import Scene, SceneChunkLink, SceneIntentTerm, now
from ownwords.review_policy import study_day

LIB = "/api/v1/scene-library"
MEETING = "工作 / 会议沟通"


def get(web, path="/overview", **params):
    response = web.get(LIB + path, params=params)
    assert response.status_code == 200, response.text
    return response.json()


def search(web, q, **params):
    return web.post(LIB + "/search", json=dict(q=q, **params)).raise_for_status().json()


def example(
    scene=MEETING,
    intent="请求推迟会议",
    term="push back",
    meaning="推迟",
    idea="把周会推迟半小时",
    saved=False,
):
    start = len("🌇 Let's ")
    return dict(
        client_request_id=str(uuid4()),
        title=idea,
        original_text=idea,
        source="scene",
        scenes=[scene] if scene else [],
        words=[term],
        sentences=[{"en": f"🌇 Let's {term} the meeting.", "zh": idea}],
        **(
            {}
            if saved
            else {
                "classification": {"mode": "create"},
                "confirmed_links": [
                    {
                        "scene": scene,
                        "word": term,
                        "gloss_zh": meaning,
                        "intent_zh": intent,
                        "sentence_index": 0,
                        "quote": term,
                        "start_char": start,
                        "end_char": start + len(term),
                    }
                ],
            }
        ),
    )


def test_p23_real_api_and_stable_pagination(app, v32):
    assert get(v32)["categories"] == []
    rows = [
        example(),
        example(idea="客户电话要延长"),
        example(term="postpone"),
        example(intent="通知会议延期"),
        example(saved=True),
    ]
    expected = [(1, 1, 1, 1), (1, 1, 1, 2), (1, 2, 2, 3), (2, 2, 3, 4), (2, 2, 3, 5)]
    ids = []
    for item, expected_counts in zip(rows, expected, strict=True):
        result = post(v32, item)
        ids.append(result["id"])
        info = get(v32)
        stats = info["items"][0]["counts"]
        assert tuple(stats[k] for k in ("intents", "senses", "links", "expressions")) == expected_counts
        assert info["categories"][0]["counts"] == stats
        assert stats["pending"] == stats["links"]
    sid = info["items"][0]["id"]
    url = f"/scenes/{sid}"
    first = get(v32, url, limit=1)
    end = get(v32, url, cursor=first["next_cursor"])
    assert len(end["items"]) == 1 and end["next_cursor"] is None
    cards = first["items"] + end["items"]
    a = next(card for card in cards if card["label"] == "请求推迟会议")
    assert len(a["preview"]) == 2
    assert get(v32, url + "/saved")["items"][0]["id"] == ids[-1]
    detail = get(v32, url + "/intents/" + a["id"])
    assert detail["counts"]["links"] == 2
    original = next(link for link in detail["items"] if link["text"] == "push back")
    assert original["example_count"] == 2
    ex = original["example"]
    assert (
        ex["original_text"] == "客户电话要延长" and ex["en"][ex["start_char"] : ex["end_char"]] == "push back"
    )
    path = "/links/" + original["link_id"] + "/examples"
    one = get(v32, path, limit=1)
    two = get(v32, path, cursor=one["next_cursor"])
    assert [r["expression_id"] for r in one["items"] + two["items"]] == [ids[1], ids[0]]
    assert v32.get(LIB + path, params={"cursor": first["next_cursor"]}).status_code == 422
    assert v32.delete(URL + "/" + ids[1]).status_code == 204
    assert get(v32, path)["items"][0]["expression_id"] == ids[0]
    assert len(get(v32, path)["items"]) == 1
    assert v32.delete(URL + "/" + ids[0]).status_code == 204
    assert v32.get(LIB + path).status_code == 404
    assert get(v32, url)["counts"]["links"] == 2


def test_no_parents_written_direct_and_virtual_categories(app, v32):
    data = example("旅行 / 酒店")
    data["scenes"].extend(["旅游 / 酒店", "旅行 / 机票"])
    post(v32, data)
    post(v32, example("旅游", saved=True))
    post(v32, example("社交 / 聚会", saved=True))
    post(v32, example(None, saved=True))
    with app.state.session_factory.begin() as db:
        db.add(Scene(owner_id="local-owner", name="健康", normalized_name="健康"))
        n = count(db, Scene)
    info = get(v32)
    assert info["unclassified"] == 1
    assert [c["name"] for c in info["categories"]] == ["旅行", "社交"]
    stats = info["selected"]["counts"]
    assert stats["expressions"] == 2 and stats["saved"] == 1
    assert [s["display_name"] for s in get(v32, category="旅游")["items"]] == [
        "旅行",
        "旅行 / 机票",
        "旅行 / 酒店",
        "旅行 / 酒店（原旅游）",
    ]
    assert get(v32, category="社交")["items"][0]["name"] == "社交 / 聚会"
    assert len(search(v32, "旅游", kind="scene")["items"]) == 4
    assert len(search(v32, "旅游   ／   酒店", kind="scene")["items"]) == 2
    assert get(v32, category_id=info["categories"][1]["id"])["selected"]["name"] == "社交"
    assert get(v32, limit=1)["scene_count"] == 4
    with app.state.session_factory() as db:
        assert count(db, Scene) == n
        assert count(db, SceneIntentTerm) == 1


def test_search_and_alias_reference_are_reusable_and_private(app, v32):
    out = post(v32, example())["confirmation"]
    data = example()
    data["classification"] = dict(ref(app, out), remember_alias="请求改晚")
    post(v32, data)
    post(v32, example(None, idea="我想保留 5%_折扣", saved=True))
    sid = out["scene_id"]
    for q, kind in [("工作", "scene"), ("改晚", "intent"), ("PUSH", "sense"), ("折扣", "expression")]:
        found = search(v32, q, kind=kind)
        assert len(found["items"]) == 1 and found["items"][0]["kind"] == kind
    assert search(v32, "%_")["items"][0]["display_name"] == "未归类"
    assert search(v32, "%_", scene_id=sid)["items"] == []
    assert search(v32, "meeting")["items"][0]["snippet"] == "英文例句命中，打开查看"
    assert v32.post(LIB + "/search", json={"q": "  "}).status_code == 422
    first = search(v32, "周会", limit=1)
    assert "周会" not in first["next_cursor"]
    assert search(v32, "周会", cursor=first["next_cursor"])["items"][0]["id"] != first["items"][0]["id"]
    assert v32.post(LIB + "/search", json={"q": "会议", "cursor": first["next_cursor"]}).status_code == 422
    choice = v32.post(LIB + "/choices", json={"scene_id": sid, "q": "改晚"}).json()["items"][0]
    assert choice["classification"] == ref(app, out, "请求改晚")
    assert (
        post(v32, dict(example(), classification=choice["classification"]))["confirmation"]["intent_id"]
        == out["intent_id"]
    )


def test_three_turn_down_uses_remain_separate_and_archived_can_be_browsed(app, v32):
    items = [post(v32, example(**case)) for case in FROZEN["cases"]]
    results = search(v32, "turn down", kind="sense")["items"]
    assert len(results) == 3 and len({r["id"] for r in results}) == 2
    assert len({r["link_id"] for r in results}) == 3
    with app.state.session_factory.begin() as db:
        for i, entry in enumerate(items):
            link = db.get(SceneChunkLink, entry["confirmation"]["items"][0]["link_id"])
            link.status = ["active", "paused", "archived"][i]
            if i == 0:
                link.due_on = study_day(review_routes.now()) - timedelta(days=1)
            if i == 2:
                link.archived_at = now()
    categories = get(v32)["categories"]
    assert sum(c["counts"]["links"] for c in categories) == 3
    assert sum(c["counts"]["due"] for c in categories) == 1
    assert sum(c["counts"]["pending"] for c in categories) == 0
    assert len(search(v32, "turn down")["items"]) >= 3
    v32.delete(URL + "/" + items[0]["id"]).raise_for_status()
    assert "工作" not in [c["name"] for c in get(v32)["categories"]]


def test_no_foreign_material_or_references(app, v32):
    app.state.settings.auth_enabled = True
    app.state.settings.app_allowed_origins = "https://testserver"
    a, b = client(app), client(app)
    register(app, a, "admin", True)
    register(app, b, "member")
    out = post(a, example())["confirmation"]
    sid = out["scene_id"]
    path = "/scenes/" + sid
    for p in [
        path,
        path + "/intents/" + out["intent_id"],
        path + "/saved",
        "/links/" + out["items"][0]["link_id"] + "/examples",
    ]:
        assert b.get(LIB + p).status_code == 404
    assert not get(b)["categories"] and not search(b, "周会")["items"]
    assert b.post(LIB + "/choices", json={"scene_id": sid}).status_code == 404
    assert b.post(LIB + "/search", json={"scene_id": sid, "q": "周会"}).status_code == 404
    app.state.settings.v32_scene_library_enabled = False
    assert a.get(LIB + "/overview").status_code == 403


def test_shared_sentence_includes_exact_visible_citations_on_every_page(v32):
    data = example()
    word = "meeting"
    en = data["sentences"][0]["en"]
    start = en.index(word)
    data["words"].append(word)
    data["confirmed_links"].append(
        dict(
            data["confirmed_links"][0],
            word=word,
            quote=word,
            gloss_zh="会议",
            start_char=start,
            end_char=start + len(word),
        )
    )
    result = post(v32, data)["confirmation"]
    sid, iid = result["scene_id"], result["intent_id"]
    path = f"/scenes/{sid}/intents/{iid}"
    page = get(v32, path, limit=1)
    second = get(v32, path, limit=1, cursor=page["next_cursor"])
    for item in [page["items"][0], second["items"][0]]:
        citations = item["example"]["citations"]
        assert [en[c["start_char"] : c["end_char"]] for c in citations] == ["push back", "meeting"]
        assert {c["link_id"] for c in citations} == {i["link_id"] for i in result["items"]}
        assert get(v32, "/links/" + item["link_id"] + "/examples")["items"][0]["citations"] == citations
