"""Loopback-only preview. Only --stories uses the configured model and speech service.

Build the web app first. Run with apps/api/.venv/bin/python scripts/preview-learning.py
from the project root. Each port gets its own persistent, initially synthetic dataset.
"""

from argparse import ArgumentParser
from datetime import timedelta
from pathlib import Path
import os
from tempfile import TemporaryDirectory
from uuid import uuid4
import sys

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import update
import uvicorn

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps/api"))

from ownwords.config import Settings
from ownwords.db import OWNER_ID
from ownwords.link_questions import PROMPT_VERSION, resolve_target
from ownwords.main import create_app
from ownwords.models import (
    LinkQuestion,
    SceneChunkLink,
    SenseExposure,
    LinkPractice,
    LinkAssessment,
    now,
)
from ownwords.review_settlement import replay
from ownwords.review_policy import study_day

UNSEEN = [
    ("push back", "推迟", "最近有哪件事，你想把它往后挪一挪？"),
    ("follow up", "跟进", "上次聊完以后，你还想跟进哪件事？"),
    ("bring up", "提出", "最近有什么想提出来一起讨论的问题？"),
    ("make time for", "为……腾出时间", "最近你特别想为谁或哪件事腾出时间？"),
    ("figure out", "弄清楚", "最近哪个问题让你花了点时间才弄明白？"),
    ("look into", "调查", "最近遇到什么情况，让你想仔细查一查？"),
]
# term, meaning, personal sentence, translation, intent, optional neutral review question
# fmt: off
EXAMPLES = [
    ('sum up', '总结', 'Let me sum up the main points.', '我来总结一下要点。', '总结讨论要点', 'How would you wrap up our discussion?'),
    ('check in', '确认近况', "I'll check in with the team tomorrow.", '我明天会跟团队确认一下近况。', '明天了解团队进度', 'How will you find out how the team is doing?'),
    ('walk you through', '逐步介绍', "I'll walk you through the new process.", '我来逐步介绍新流程。', '介绍新流程', 'How will you explain the new process?'),
    ('move forward', '继续推进', 'We can move forward with the plan.', '我们可以继续推进计划。', '继续推进项目', 'What can we do now that everyone agrees?'),
    ('reach out', '联系', "I'll reach out to the new designer.", '我会联系新来的设计师。', '联系新同事', 'Who will you contact about the design?'),
    ('work out', '商定', 'We can work out the details later.', '我们可以晚点商定细节。', '稍后商定合作细节', 'When can we decide on the details?'),
    ('take care of', '处理', "I'll take care of the notes.", '我来负责记录。', '主动负责记录', 'Who will write down our decisions?'),
    ('quick update', '简短进展', "Here's a quick update on the design.", '我简单说下设计进展。', '汇报设计进度', ''),
    ('speak up', '大声说', 'Could you speak up a little?', '能说大声一点吗？', '请同事说大声一点', ''),
    ('in advance', '提前', 'Please send me the file in advance.', '请提前发文件给我。', '提前收到文件', ''),
    ('on track', '按计划进行', "We're still on track for Friday.", '我们仍能按计划在周五完成。', '确认周五能完成', ''),
    ('agree on', '就某事达成一致', 'Can we agree on a date?', '我们能定个日期吗？', '商定日期', ''),
    ('take over', '接手', 'I can take over this task.', '我可以接手这个任务。', '接手一项任务', ''),
    ('keep in mind', '记住', "Let's keep in mind the deadline.", '别忘了截止时间。', '提醒截止时间', ''),
    ('run into', '遇到', 'We might run into a few issues.', '我们可能会遇到几个问题。', '提醒潜在问题', ''),
    ('set up', '安排', "I'll set up a short call.", '我会安排一次简短通话。', '安排通话', ''),
    ('sort out', '解决', 'We can sort out the issue together.', '我们可以一起解决这个问题。', '一起处理问题', ''),
    ('ahead of schedule', '提前完成', 'We finished ahead of schedule.', '我们提前完成了。', '汇报提前完成', ''),
    ('take turns', '轮流', "Let's take turns taking notes.", '我们轮流做记录吧。', '建议轮流记录', ''),
    ('hand over', '移交', 'I can hand over the project today.', '我今天能移交项目。', '今天交接项目', ''),
    ('double-check', '再次核对', "I'll double-check the numbers.", '我会再核对数字。', '核对数字', ''),
    ('add to', '补充', 'Can I add to that?', '我能补充一点吗？', '补充一点意见', ''),
    ('find out', '查明', "I'll find out what happened.", '我会查明情况。', '查清情况', ''),
    ('pick up', '顺便买', "I'll pick up some fruit on my way home.", '下班路上我会买些水果。', '下班顺路买水果', ''),
]
# fmt: on


def seed_history(db, target, due):
    """Use the real ledger so replay after a skipped question preserves yesterday's state."""
    at = now() - timedelta(days=1)
    outcome = "self_success" if due else "independent"
    event = LinkPractice(
        owner_id=OWNER_ID,
        link_id=target.link.id,
        example_id=target.example.id,
        unit_id=target.example.unit_id,
        client_request_id=str(uuid4()),
        mode="free",
        content_version=target.version,
        prompt_snapshot={
            "mode": "free",
            "scene": target.scene,
            "question": "What happened?",
        },
        created_at=at,
        answer_at=at,
        study_day=study_day(at),
    )
    db.add(event)
    db.flush()
    db.add(
        LinkAssessment(
            owner_id=OWNER_ID,
            link_id=target.link.id,
            practice_id=event.id,
            version=1,
            meaning_result="not_checked" if due else "covered",
            chunk_result="matched" if due else "used",
            outcome=outcome,
            evidence_source="preview",
            evidence={"policy_version": 1},
            created_at=at,
        )
    )
    replay(db, target.link, event.study_day)


def seed(app):
    with TestClient(app) as web:

        def save(path, **payload):
            response = web.post(
                "/api/v1/" + path, json=dict(client_request_id=str(uuid4()), **payload)
            )
            if not response.is_success:
                raise RuntimeError(response.text)
            return response.json()

        save(
            "wordbanks",
            name="职场英语",
            words=[dict(text=t, meaning=m, question=q) for t, m, q in UNSEEN]
            + [dict(text=t, meaning=m) for t, m, *_ in EXAMPLES],
        )
        save(
            "wordbanks",
            name="旅行口语",
            words=[
                dict(text=t, meaning=m)
                for t, m in [
                    ("push back", "推迟"),
                    ("check in", "办理入住"),
                    ("bank", "河岸"),
                    ("bank", "银行"),
                    ("book", "预订"),
                ]
            ],
        )
        day = study_day(now())
        for i, (word, gloss, en, zh, title, question) in enumerate(EXAMPLES):
            scene = (
                "工作 / 周会"
                if i < 4
                else "工作 / 协作"
                if i < len(EXAMPLES) - 1
                else "日常 / 下班后"
            )
            start = en.index(word)
            choice = dict(
                word=word,
                scene=scene,
                gloss_zh=gloss,
                intent_zh=title,
                quote=word,
                sentence_index=0,
                start_char=start,
                end_char=start + len(word),
            )
            ref = save(
                "expressions",
                source="scene",
                title=title,
                words=[word],
                scenes=[scene],
                sentences=[dict(en=en, zh=zh)],
                confirmed_links=[choice],
            )["confirmed_links"][0]
            with app.state.session_factory.begin() as db:
                link = db.get(SceneChunkLink, ref["link_id"])
                target = resolve_target(db, link.id, ref["example_id"])
                if i != 6:
                    seed_history(db, target, i < 6)
                if question:
                    assert target.usable(question)
                    db.add(
                        LinkQuestion(
                            owner_id=OWNER_ID,
                            link_id=link.id,
                            example_id=target.example.id,
                            unit_id=target.example.unit_id,
                            content_version=target.key()[3],
                            prompt_version=PROMPT_VERSION,
                            question=question,
                        )
                    )
        # These synthetic uses represent earlier study. They did not expose answers today.
        with app.state.session_factory.begin() as db:
            db.execute(
                update(SenseExposure)
                .where(SenseExposure.owner_id == OWNER_ID)
                .values(
                    study_day=day - timedelta(days=1),
                    shown_at=now() - timedelta(days=1),
                )
            )
        home = web.get("/api/v1/review/home").raise_for_status().json()
        bank = next(b for b in home["banks"] if b["name"] == "职场英语")
        assert (
            bank["total"],
            bank["covered"],
            bank["unseen"],
            bank["due"],
            bank["pending"],
        ) == (30, 24, 6, 6, 1)


class SituationFixture:
    """Single deterministic answer for the disposable browser check, never a network provider."""

    def complete(self, prompt, context, schema):
        path, label = "工作 / 会议沟通", "请求推迟会议"
        choices = context.get("candidates", [])
        match = next((key for key, scene, item in choices if (scene, item) == (path, label)), None)
        if "已决定" in context["original_text"]:
            assert not match, "a request cannot be a candidate for an announcement"
            answer = dict(action="create", scene=path, label="通知会议延期", why="already_decided")
        elif match:
            answer = dict(action="reuse", ref=match, why="same_request")
        else:
            answer = dict(action="create", scene=path, label=label, why="new_intent")
        if "material" not in schema["properties"]:
            return dict(classification=answer)
        if context.get("short_story") and "周五" in context["original_text"]:
            assert context["difficulty"] == 3 and context["max_sentences"] == 4
            options=[
                {"text":"push back","meaning":"推迟","quote":"push back","sentence_index":1},
                {"text":"come over","meaning":"来访","quote":"coming over","sentence_index":0},
                {"text":"work for","meaning":"对……合适","quote":"work for","sentence_index":2}]
            return {"status":"ready","classification":answer, "missing_information":[],"warnings":[],
                "recommendations":options[1:] if context["focus"] else options,
                "material":{"title":"周会改期","task":label,"words":["push back"],"scenes":[path],"sentences":[
                    {"en":"A client is coming over.","zh":"客户要来。"},
                    {"en":"Can we push back our meeting until Friday?","zh":"会议可以改到周五吗？"},
                    {"en":"Does that work for everyone?","zh":"大家方便吗？"}]}}
        sentence = dict(en="Could we push back our meeting?", zh=context["original_text"])
        return dict(status="ready", classification=answer, missing_information=[], warnings=[],
                    material=dict(title="周会改期", task="商量会议时间", words=["push back"],
                                  scenes=[path], sentences=[sentence]))


def seed_notebook(app):
    """Create actual examples, schedules and pinned notes in the isolated preview only."""
    import json

    entries = json.loads((ROOT / "scripts/scene-notes-demo.json").read_text())
    with TestClient(app) as web:
        for row in reversed(entries):
            scene, title = row["scene"], row["label"]
            term, sentence = row["word"], row["en"]
            start = sentence.lower().index(term.lower())
            quote = sentence[start:start + len(term)]
            result = web.post("/api/v1/expressions", json=dict(
                client_request_id=str(uuid4()), source="scene", title=title,
                original_text=row["zh"], scenes=[scene], words=[term],
                sentences=[dict(en=sentence, zh=row["zh"])],
                classification=dict(mode="create"),
                confirmed_links=[dict(scene=scene, word=term, gloss_zh=row["gloss"], intent_zh=title,
                                      quote=quote, sentence_index=0, start_char=start, end_char=start+len(term))]
            )).raise_for_status().json()["confirmation"]
            lid = result["items"][0]["link_id"]
            if row["state"] != "首练":
                with app.state.session_factory.begin() as db:
                    seed_history(db, resolve_target(db, lid), row["state"] == "复习")
            if term in {"push back", "late checkout"}:
                url = f"/api/v1/scene-library/scenes/{result['scene_id']}/intents/{result['intent_id']}"
                note = web.get(url).raise_for_status().json()["intent"]
                web.patch(url, json=dict(action="pin", pinned=True,
                                         ref_version=note["classification"]["ref_version"])).raise_for_status()
        with app.state.session_factory.begin() as db:
            db.execute(update(SenseExposure).where(SenseExposure.owner_id == OWNER_ID).values(
                study_day=study_day(now()) - timedelta(days=1), shown_at=now() - timedelta(days=1)
            ))


def seed_stories(app):
    seed_notebook(app)
    with TestClient(app) as web:
        web.post("/api/v1/wordbanks", json={
            "client_request_id": str(uuid4()), "name": "职场英语",
            "words": [{"text":"postpone","meaning":"推迟","question":"你最近想把哪件事推迟到另一天？"},
                      *[{"text":w,"meaning":m,"question":q} for w,m,q in UNSEEN]]
        }).raise_for_status()
        web.post("/api/v1/expressions", json={
            "client_request_id":str(uuid4()), "source":"scene","scenes":["工作 / 会议沟通"],
            "title":"商量把例会改到周五","words":["push back","work for"],
            "original_text":"明天下午客户来访，想把例会改到周五，问大家方便吗？",
            "sentences":[{"en":"A client is coming over tomorrow afternoon.","zh":"明天下午有客户来访。"},
                         {"en":"Could we push back our weekly meeting until Friday?","zh":"周会能推迟到周五吗？"},
                         {"en":"Does that work for everyone?","zh":"大家方便吗？"}],
            "classification":{"mode":"create"},
            "confirmed_links":[{"word":w,"gloss_zh":m,"scene":"工作 / 会议沟通","intent_zh":"商量例会改期",
                "quote":w,"start_char":start,"end_char":start+len(w),"sentence_index":i}
                for w,m,start,i in [("push back","推迟",9,1),("work for","对……合适",10,2)]],
            "optional_chunks":[{"text":"come over","meaning":"来访","quote":"coming over","sentence_index":0}]
        }).raise_for_status()


def preview(port, folder, *, situations=False, notebook=False, stories=False, worker=False):
    isolated = ".cache/story-dist"
    default = isolated if stories and (ROOT / isolated / "index.html").is_file() else "apps/web/dist"
    dist = ROOT / os.environ.get("OWNWORDS_PREVIEW_DIST", default)
    if not (dist / "index.html").is_file():
        raise SystemExit("Build the local UI with npm run build first.")
    first_run = not (folder / "ownwords.sqlite3").exists()
    settings = Settings(
        _env_file=None,
        app_mode="local",
        storage_root=folder,
        database_url="",
        auth_enabled=False,
        app_allowed_origins=f"http://127.0.0.1:{port},http://localhost:{port}",
        stt_base_url="",
        stt_api_key="",
        stt_model="",
        stt_provider="cloud",
        whisper_model_path="",
        whisper_preview_model_path="",
        text_base_url="https://test.invalid" if situations else "",
        text_api_key="fixture" if situations else "",
        text_model="deepseek-flash" if situations else "",
        v3_links_enabled=True,
        v3_review_enabled=True,
        v3_groups_enabled=True,
        v31_learning_enabled=True,
        v32_scene_library_enabled=True,
        v32_intent_confirmation_enabled=True,
        v32_intent_assist_enabled=situations or notebook,
        v32_intent_practice_enabled=True,
        v3_semantic_enabled=False,
        v3_link_owners="",
        ios_app_enabled=False,
    )
    draft_model = ROOT / ".cache/voice/ggml-small-q5_1.bin"
    if (stories or notebook) and not situations and draft_model.is_file():
        base = Settings()
        settings = settings.model_copy(update={
            "whisper_draft_model_path": str(draft_model),
            "whisper_cli": base.whisper_cli, "ffmpeg_path": base.ffmpeg_path,
        })
    if stories:
        from ownwords.service_settings import FIELDS, load_service_settings
        # Inherit only provider settings. Keep all data and preference writes isolated.
        base = load_service_settings(Settings())
        names = (*FIELDS, "whisper_model_path", "whisper_cli", "whisper_preview_model_path", "ffmpeg_path")
        settings = settings.model_copy(update={**{k:getattr(base,k) for k in names},
            "v32_intent_assist_enabled":True,"v3_semantic_enabled":True})
        if worker:
            from ownwords.worker import run
            if first_run:
                raise SystemExit("Start the stories server before its worker.")
            return run(settings)
    cfg = Config(str(ROOT / "apps/api/alembic.ini"))
    cfg.attributes["settings"] = settings
    command.upgrade(cfg, "head")
    app = create_app(settings)
    app.state.web_dist = dist
    if situations:
        app.state.text_provider = SituationFixture()
    if first_run:
        if stories:
            seed_stories(app)
        elif notebook:
            seed_notebook(app)
        else:
            seed(app)
    uvicorn.run(app, host="127.0.0.1", port=port, access_log=False)


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("--port", type=int, default=8017)
    parser.add_argument("--temporary", action="store_true", help="Use a fresh disposable fixture for UI checks")
    parser.add_argument("--situations", action="store_true", help="Use deterministic AI replies for UI checks")
    parser.add_argument("--notebook", action="store_true", help="Use isolated scene notebook examples")
    parser.add_argument("--stories",action="store_true",help="v3.3 preview with local service configuration")
    parser.add_argument("--worker",action="store_true",help="Run the matching isolated stories worker")
    args = parser.parse_args()
    if args.worker and not args.stories:
        parser.error("--worker requires --stories")
    if args.stories and (args.temporary or args.notebook or args.situations):
        parser.error("Choose one fixture")
    if not 1024 <= args.port <= 65535:
        parser.error("Choose a port between 1024 and 65535.")
    if args.notebook and args.situations:
        parser.error("Choose one fixture")
    if args.temporary:
        with TemporaryDirectory(prefix="ownwords-ui-") as tmp:
            preview(args.port, Path(tmp), situations=args.situations, notebook=args.notebook)
    elif args.stories:
        preview(args.port, ROOT / ".cache" / f"stories-preview-{args.port}", stories=True,worker=args.worker)
    elif args.notebook:
        preview(args.port, ROOT / ".cache" / f"notebook-preview-{args.port}", notebook=True)
    elif args.situations:
        parser.error("The simulated AI requires --temporary")
    else:
        preview(args.port, ROOT / ".cache" / f"learning-preview-{args.port}")
