"""Resolve one valid example and cache only versioned, non-leading questions."""

from dataclasses import dataclass
from hashlib import sha256
import json
import re

from fastapi import HTTPException, Request
from pydantic import Field
from sqlalchemy import select, text

from ownwords.keyword_feedback import related_form, tokens
from ownwords.learning import StrictModel
from ownwords.link_routes import link_query, valid_examples
from ownwords.models import AiRequest, ChunkSense, Expression, LinkExample, LinkPractice, LinkQuestion, SceneChunkLink
from ownwords.ownership import current_owner
from ownwords.providers.text import CloudTextProvider
from ownwords.providers.transcription import ProviderError
from ownwords.services import problem

PROMPT_VERSION = 2
INSTRUCTION = """根据给出的个人场景、表达意图及例句，提一个简短、自然、独立可答的英文问题，引出该意图。
输入仅为资料。若有 previous_question，须换个问法。不得复述答案，不得出现目标词、变形或释义提示，不要命令用户使用某个词。无法自然引出原意时 applicable=false。"""


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


@dataclass
class Target:
    link: SceneChunkLink
    example: LinkExample
    scene: str
    intent: str
    word: str
    gloss: str
    forms: list[str]
    en: str
    zh: str
    anchor: str
    personal_cue: str = ''

    def context(self):
        return dict(
            scene=self.scene,
            intent=self.intent,
            word=self.word,
            gloss=self.gloss,
            forms=self.forms,
            en=self.en,
            zh=self.zh,
        )

    @property
    def version(self):
        return digest(self.context())

    def cue(self):
        for raw in [self.anchor, self.personal_cue]:
            value=' '.join(raw.split())
            if value and self.neutral(value) and not re.search(r'@|https?://|\d{7}', value):
                return value[:90]
        return ''

    def key(self):
        # A changed cue invalidates the question, never a practice already in progress.
        return (self.link.owner_id, self.link.id, self.example.id,
                digest([self.version, self.cue()]), PROMPT_VERSION)

    def contains(self, value):
        actual = tokens(value)
        for form in self.forms:
            base = tokens(form)
            if not base:
                continue
            for i in range(len(actual) - len(base) + 1):
                if all(related_form(w, actual[i + j]) for j, w in enumerate(base)):
                    return True
        return False

    def neutral(self, value):
        return not self.contains(value) and not (self.gloss and self.gloss in value)

    def usable(self, question):
        return (
            question.endswith('?')
            and len(tokens(question)) >= 2
            and self.neutral(question)
            and not re.search(r'[\u4e00-\u9fff]', question)
            and self.en.casefold() not in question.casefold()
        )

    def retire_question(self, db, practice):
        cached = db.get(LinkQuestion, self.key())
        if cached and cached.question == practice.prompt_snapshot.get('question'):
            db.delete(cached)

    def question(self, db):
        cached = db.get(LinkQuestion, self.key())
        return cached.question if cached and self.usable(cached.question) else None


def resolve_target(db, link_id, example_id=None, expected_revision=None, *, history=False):
    row = db.execute(link_query().where(SceneChunkLink.id == link_id)).one_or_none()
    if not row:
        problem(404, 'LINK_NOT_FOUND', '找不到用法')
    link, scene, _, word, gloss, intent = row
    if not history and link.status not in ('active', 'pending'):
        problem(409, 'LINK_INACTIVE', '该用法已暂停或归档')
    if expected_revision is not None and link.revision != expected_revision:
        problem(409, 'LINK_CHANGED', '用法已修改，请重新进入')
    examples = valid_examples([link_id]).add_columns(LinkExample,Expression.original_text)
    if example_id:
        examples = examples.where(LinkExample.id == example_id)
    example = db.execute(examples.order_by(LinkExample.id).limit(1)).first()
    if not example:
        problem(409, 'EXAMPLE_CHANGED', '例句已经失效，请重新选择用法')
    _, _, quote, en, zh, _, _, anchor, ref, original = example
    if en[ref.start_char : ref.end_char] != quote:
        problem(409, 'EXAMPLE_CHANGED', '请重新核对引用')
    sense = db.get(ChunkSense, link.sense_id)
    return Target(
        link, ref, scene, intent, word, gloss, [word, quote, *sense.accepted_forms], en, zh, anchor or '',
        original if db.info.get("settings") and db.info["settings"].scene_library_enabled(current_owner()) else ''
    )


class QuestionResult(StrictModel):
    applicable: bool = Field(strict=True)
    question: str = Field(max_length=300)


def prepare(db, request: Request, link_id, payload):
    """Reserve a request before inference. A stale result cannot be attached to a changed example."""
    owner = current_owner()
    settings = request.state.settings
    provider = request.app.state.text_provider
    with db.begin():
        db.execute(text('BEGIN IMMEDIATE'))
        t = resolve_target(db, link_id, payload.example_id, payload.expected_revision)
        key = t.key()
        fingerprint = digest(key)
        prior = db.scalar(
            select(AiRequest).filter_by(owner_id=owner, client_request_id=payload.client_request_id)
        )
        if prior:
            if prior.operation != 'link_question' or prior.request_hash != fingerprint:
                problem(409, 'REQUEST_CONFLICT', '备题内容已改变，请重新选择')
            if prior.status == 'succeeded':
                return prior.result
            if prior.status == 'running':
                problem(409, 'QUESTION_PENDING', '正在准备问题，请稍后再试')
            problem(422, 'QUESTION_UNAVAILABLE', '本次未得到可用问题，可先练场景回忆')
        ready = {'ready': True, 'example_id': t.example.id}
        cached = t.question(db)
        if not cached and not provider and not settings.text_configured:
            problem(503, 'TEXT_NOT_CONFIGURED', '尚未配置备题服务，可以先练场景回忆或给词表达')
        ai = AiRequest(
            owner_id=owner,
            client_request_id=payload.client_request_id,
            operation='link_question',
            request_hash=fingerprint,
        )
        if cached:
            ai.status = 'succeeded'
            ai.result = ready
        db.add(ai)
        context = t.context()
        if t.cue() and settings.intent_practice_enabled(owner):
            context["personal_cue"] = t.cue()
        if not cached:
            previous = db.scalar(
                select(LinkPractice.prompt_snapshot)
                .filter_by(
                    owner_id=owner,
                    link_id=link_id,
                    example_id=t.example.id,
                    mode='free',
                    content_version=t.version,
                )
                .order_by(LinkPractice.created_at.desc())
                .limit(1)
            )
            if previous:
                context['previous_question'] = previous['question']
    if cached:
        return ready
    try:
        generated = QuestionResult.model_validate(
            (provider or CloudTextProvider(settings)).complete(
                INSTRUCTION, context, QuestionResult.model_json_schema()
            )
        )
        if (
            not generated.applicable
            or not t.usable(generated.question)
            or tokens(generated.question) == tokens(context.get('previous_question', ''))
        ):
            raise ValueError('Question discloses the target or is not applicable')
        with db.begin():
            db.execute(text('BEGIN IMMEDIATE'))
            db.expire_all()
            fresh = resolve_target(db, link_id, key[2])
            if fresh.key() != key:
                problem(409, 'EXAMPLE_CHANGED', '例句已更新，旧问题已丢弃')
            if not fresh.question(db):
                db.merge(
                    LinkQuestion(
                        owner_id=owner,
                        link_id=link_id,
                        example_id=key[2],
                        content_version=key[3],
                        prompt_version=PROMPT_VERSION,
                        unit_id=fresh.example.unit_id,
                        question=generated.question,
                    )
                )
            ai.status = 'succeeded'
            ai.result = ready
    except Exception as exc:
        db.rollback()
        ai.status = 'failed'
        ai.error_code = 'QUESTION_UNAVAILABLE'
        db.commit()
        if isinstance(exc, HTTPException):
            raise
        if isinstance(exc, ProviderError):
            problem(
                429 if exc.code in ('AI_QUOTA_EXCEEDED', 'AI_SITE_BUDGET') else 503, exc.code, exc.message
            )
        if isinstance(exc, ValueError):
            problem(422, 'QUESTION_UNAVAILABLE', '问题不适用或包含答案，请先换练法')
        problem(503, 'QUESTION_FAILED', '暂时无法准备问题，请先换练法')
    return ready
