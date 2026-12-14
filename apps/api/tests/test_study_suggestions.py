from test_accounts import client, register
from test_learning_catalog import add_sense, books, create_book, req
from test_questions import StreamingFixture, body, events

URL = "/api/v1/learning/suggestions"
AI = "/api/v1/ai/"


def test_relevant_local_senses_are_not_new_links(app, learner):
    web = learner
    create_book(web, "书", [("push back", "推迟"), ("delay", "推迟"), ("bank", "河岸")])
    add_sense(web, "push back", "推迟")
    add_sense(web, "postpone", "推迟", "旅游 / 行程", "推迟出发")
    before = books(web)
    payload = dict(scene="旅游／行程", text="我想推迟出发时间")
    rows = web.post(URL, json=payload).raise_for_status().json()["items"]
    assert [row["text"] for row in rows] == ["push back", "postpone", "delay"]
    assert rows[0]["learned"] and not rows[0]["in_scene"] and rows[0]["link_id"]
    assert rows[1]["in_scene"] and not rows[2]["learned"]
    assert not web.post(URL, json=dict(payload, text="我想去看电影")).json()["items"]
    assert books(web) == before
    assert (
        web.post(AI + "suggest", json=req(source="scene", scene="旅游", original_text="推迟")).status_code
        == 503
    )
    assert books(web) == before


def test_same_spelling_question_routing_and_replay(app, learner):
    b = create_book(learner, "书", [("bank", "银行"), ("bank", "河岸")])
    provider = StreamingFixture()
    app.state.text_provider = provider
    url = "/api/v1/questions/stream"
    payload = body(bank_id=b["id"], target="bank")
    assert learner.post(url, json=payload).status_code == 422
    data = dict(payload, meaning="河岸")
    response = learner.post(url, json=data).raise_for_status()
    assert events(response)[-1]["type"] == "done"
    assert provider.context["meaning"] == "河岸"
    assert learner.post(url, json=dict(payload, meaning="银行")).status_code == 409
    assert provider.calls == 1


def test_suggestions_respect_account_and_do_not_send_personal_history(app, learner):
    app.state.settings.auth_enabled = True
    app.state.settings.app_allowed_origins = "https://testserver"
    a, b = client(app), client(app)
    register(app, a, "alpha", True)
    register(app, b, "beta")
    add_sense(a, "push back", "推迟", "工作 / 私人周会")
    payload = dict(scene="旅游", text="推迟行程")
    assert a.post(URL, json=payload).json()["items"]
    other = b.post(URL, json=payload).raise_for_status().json()["items"]
    # Both accounts own the default book with "提出异议；推迟", but only A confirmed "推迟".
    assert all(not row["learned"] and not row["link_id"] and row["meaning"] != "推迟" for row in other)

    class Provider:
        calls = 0

        def complete(self, prompt, context, schema):
            self.calls += 1
            assert "私人周会" not in str(context)
            if context.get("focus"):
                assert context["focus"] == [{"text": "push back", "meaning": "推迟"}]
                return dict(
                    status="needs_input", missing_information=["想推迟多久？"], warnings=[], material=None
                )
            return dict(
                words=[dict(text="push back", meaning_zh="推迟", reason_zh="口语里可以表示把时间往后调")]
            )

    app.state.text_provider = Provider()
    before = books(a)
    request = req(source="scene", scene="旅游", original_text="推迟行程")
    for _ in range(2):
        result = a.post(AI + "suggest", json=request).raise_for_status().json()
        assert len(result["words"]) == 1
    response = a.post(
        AI + "generate",
        json=req(
            source="word",
            task="推迟行程",
            target="push back",
            focus=[dict(text="push back", meaning="推迟")],
            messages=[dict(role="assistant", content="想说点什么"), dict(role="user", content="推迟行程")],
        ),
    )
    assert response.raise_for_status().json()["status"] == "needs_input"
    assert app.state.text_provider.calls == 2 and books(a) == before


def test_delaying_a_trip_does_not_return_every_time_related_phrase(learner):
    create_book(learner, "时间", [("lead time", "前置时间"), ("make time for", "为某人腾出时间")])
    add_sense(learner, "push back", "推迟")
    for utterance in ["想晚一天出发", "我想推迟出发时间", "Could we push back the trip?"]:
        payload = dict(text=utterance, scene="旅游 / 行程调整")
        choices = learner.post(URL, json=payload).raise_for_status().json()["items"]
        assert [row["text"] for row in choices] == ["push back"]
