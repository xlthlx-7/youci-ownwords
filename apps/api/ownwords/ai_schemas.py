from typing import Literal
from pydantic import Field, model_validator
from ownwords.learning import StrictModel
from ownwords.schemas import SentenceInput, IntentAssignment, clean_names


class Message(StrictModel):
    role: Literal['user', 'assistant']
    content: str = Field(min_length=1, max_length=2000)


class Focus(StrictModel):
    text: str = Field(min_length=1, max_length=80)
    meaning: str = Field(min_length=1, max_length=200)


class IntentContext(StrictModel):
    scope: Literal["auto","category","scene"]
    scene_id: str|None=Field(default=None,min_length=1,max_length=36)
    selected: IntentAssignment|None=None


class AiInput(StrictModel):
    short_story: bool | None = Field(default=None, strict=True)
    intent_context: IntentContext|None=None
    focus: list[Focus] | None = Field(default=None, max_length=3)
    avoid: list[str] | None = Field(default=None, max_length=12)
    client_request_id: str = Field(min_length=8, max_length=80)
    source: Literal['word', 'scene', 'custom']
    scene: str = Field(default='', max_length=40)
    task: str = Field(default='', max_length=300)
    target: str = Field(default='', max_length=80)
    length: Literal['sentence', 'paragraph'] = 'paragraph'
    original_text: str = Field(default='', max_length=5000)
    messages: list[Message] = Field(default_factory=list, max_length=40)

    @model_validator(mode='after')
    def bounded_conversation(self):
        # Includes role prefixes in the source text that will be saved with a proposal.
        if self.intent_context:
            scope=self.intent_context
            # A pasted or edited expression already contains the evidence.
            # Guided learning only assigns a purpose to selected senses.
            if self.source != "custom" and not self.focus and not (self.short_story and self.source == "scene"):
                raise ValueError("归类建议需要 1 到 3 个语块")
            if self.source == "custom" and (not self.original_text or self.messages or scope.selected):
                raise ValueError("请提供本次要归纳的表达")
            if scope.selected and (scope.selected.mode!="reuse" or scope.selected.remember_alias):
                raise ValueError("只允许预填已有情景")
            if scope.scope=="auto":
                if self.scene or scope.scene_id or scope.selected:
                    raise ValueError("智能匹配无需指定场景")
            else:
                self.scene=clean_names("scenes",[self.scene])[0]
                if scope.scope=="category" and (" / " in self.scene or scope.scene_id or scope.selected):
                    raise ValueError("请选择一级分类")
        if any(len(term)>80 for term in self.avoid or []):
            raise ValueError('语块过长')
        if len(self.transcript()) > 5000:
            raise ValueError('对话依据超过 5000 字符，请基于已有信息生成或精简')
        for i, message in enumerate(self.messages):
            if message.role != ('assistant' if i % 2 == 0 else 'user'):
                raise ValueError('对话必须从 Agent 提问开始并交替进行')
        return self

    def request_data(self):
        # The streaming and JSON endpoints share receipts, including pre-v3.1 requests.
        return self.model_dump(exclude={'client_request_id'}, exclude_none=True)

    def transcript(self):
        return '\n'.join(('我：' if m.role == 'user' else 'Agent：') + m.content for m in self.messages)


class Tasks(StrictModel):
    tasks: list[str] = Field(min_length=3, max_length=3)

    @model_validator(mode='after')
    def valid_tasks(self):
        if any(not x.strip() or len(x) > 300 for x in self.tasks) or len(set(self.tasks)) != 3:
            raise ValueError('需要三个不同的非空任务')
        return self


class WordRecommendation(StrictModel):
    text: str = Field(min_length=1, max_length=80)
    meaning_zh: str = Field(min_length=1, max_length=200)
    reason_zh: str = Field(min_length=1, max_length=300)


class Words(StrictModel):
    words: list[WordRecommendation] = Field(min_length=3, max_length=3)

    @model_validator(mode='after')
    def distinct_words(self):
        if len({w.text.casefold() for w in self.words}) != len(self.words):
            raise ValueError('词组推荐不能重复')
        return self


class Suggestions(Words):
    words: list[WordRecommendation] = Field(max_length=3)


class ChatReply(StrictModel):
    reply: str = Field(min_length=1, max_length=1000)
    ready_to_generate: bool
    missing_information: list[str] = Field(max_length=5)


class GeneratedMaterial(StrictModel):
    memory_anchor: str = Field(default='', max_length=300)
    title: str = Field(min_length=1, max_length=120)
    task: str = Field(min_length=1, max_length=300)
    scenes: list[str] = Field(min_length=1, max_length=10)
    tags: list[str] = Field(default_factory=list, max_length=10)
    words: list[str] = Field(max_length=20)
    sentences: list[SentenceInput] = Field(min_length=1, max_length=30)

    @model_validator(mode='before')
    @classmethod
    def discard_legacy_practice_data(cls, value):
        # Older providers may still return this field. It is not part of generation.
        if isinstance(value, dict):
            return {k: v for k, v in value.items() if k != 'learning_support'}
        return value

    @model_validator(mode='after')
    def valid_material(self):
        from ownwords.schemas import ExpressionFields
        ExpressionFields(title=self.title, task=self.task, scenes=self.scenes, words=self.words, tags=self.tags,
                         sentences=self.sentences)
        return self


class Proposal(StrictModel):
    status: Literal['ready', 'needs_input']
    missing_information: list[str] = Field(max_length=8)
    warnings: list[str] = Field(max_length=8)
    material: GeneratedMaterial | None

    @model_validator(mode='after')
    def consistent_status(self):
        if self.status == 'ready' and self.material is None:
            raise ValueError('成功结果必须包含材料')
        if self.status == 'needs_input' and (self.material is not None or not self.missing_information):
            raise ValueError('信息不足时必须明确追问，不得生成替代故事')
        if any(not x.strip() or len(x) > 500 for x in self.missing_information + self.warnings):
            raise ValueError('补充说明过长或为空')
        return self


OUTPUTS = {'suggest': Suggestions, 'tasks': Tasks, 'words': Words, 'chat': ChatReply, 'generate': Proposal, 'complete': Proposal, 'anchor': Proposal}
