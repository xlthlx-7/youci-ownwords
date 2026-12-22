from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ownwords.scene_catalog import is_mode
from ownwords.learning import LearningSupport, validate_support


def clean_names(field, values):
    limit = {'scenes': 40, 'words': 80, 'tags': 30}[field]
    cleaned, seen = [], set()
    for value in values:
        value = value.strip()
        if field == 'scenes':
            parts = [part.strip() for part in value.replace('／', '/').split('/')]
            if not all(parts) or len(parts) > 2:
                raise ValueError('场景最多两层，每级名称不能为空')
            value = ' / '.join(parts)
            if is_mode(value):
                raise ValueError('请选择实际场景')
        if not value or len(value) > limit:
            raise ValueError(f'每项必须非空，且不超过 {limit} 字符')
        key = value.casefold()
        if key not in seen:
            cleaned.append(value)
            seen.add(key)
    return cleaned


class SentenceInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra='forbid')
    en: str = Field(min_length=1, max_length=4000)
    zh: str = Field(min_length=1, max_length=4000)

class ExpressionFields(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra='forbid')
    title: str = Field(min_length=1, max_length=120)
    source: Literal['custom', 'word', 'scene'] = 'custom'
    task: str = Field(default='', max_length=300)
    original_text: str = Field(default='', max_length=5000)
    memory_anchor: str = Field(default='', max_length=300)
    word_bank_id: str = Field(default='', max_length=36)
    bank_word: str = Field(default='', max_length=80)
    scenes: list[str] = Field(default_factory=list, max_length=10)
    tags: list[str] = Field(default_factory=list, max_length=10)
    words: list[str] = Field(default_factory=list, max_length=20)
    sentences: list[SentenceInput] = Field(min_length=1, max_length=100)

    learning_support: LearningSupport | None = None

    @model_validator(mode='after')
    def check_support(self):
        validate_support(self.learning_support, self.sentences, self.words)
        return self

    @field_validator('scenes', 'words', 'tags')
    @classmethod
    def normalize_names(cls, values, info):
        return clean_names(info.field_name, values)

class ConfirmedLink(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra='forbid')
    scene: str = Field(min_length=1, max_length=40)
    word: str = Field(min_length=1, max_length=80)
    gloss_zh: str = Field(min_length=1, max_length=200)
    intent_zh: str = Field(min_length=1, max_length=300)
    sentence_index: int = Field(ge=0, le=99, strict=True)
    unit_id: str | None = Field(default=None, min_length=1, max_length=36)
    quote: str = Field(min_length=1, max_length=1000)
    start_char: int = Field(ge=0, lt=4000, strict=True)
    end_char: int = Field(gt=0, le=4000, strict=True)

    @field_validator('scene')
    @classmethod
    def normalize_scene(cls, name):
        return clean_names('scenes', [name])[0]


class IntentAssignment(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra='forbid')
    mode: Literal['create', 'reuse']
    scene_id: str | None = Field(default=None, min_length=1, max_length=36)
    scene_version: str | None = Field(default=None, pattern=r'^[a-f0-9]{64}$')
    intent_id: str | None = Field(default=None, min_length=1, max_length=36)
    ref_version: str | None = Field(default=None, pattern=r'^[a-f0-9]{64}$')
    matched_alias: str | None = Field(default=None, min_length=2, max_length=24)
    remember_alias: str | None = Field(default=None, min_length=2, max_length=24)

    @model_validator(mode="after")
    def references(self):
        if bool(self.scene_id) != bool(self.scene_version):
            raise ValueError("场景和版本须同时提供")
        if self.mode == "reuse":
            if not (self.scene_id and self.intent_id and self.ref_version):
                raise ValueError("请选择已有情景")
        elif self.intent_id or self.ref_version or self.matched_alias or self.remember_alias:
            raise ValueError("新建不能指定旧情景")
        return self


class ChunkOption(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    text: str = Field(min_length=1, max_length=80)
    meaning: str = Field(min_length=1, max_length=200)
    quote: str = Field(min_length=1, max_length=200)
    sentence_index: int = Field(ge=0, le=99, strict=True)


class NotebookInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    scene: str = Field(min_length=1, max_length=40)
    label: str = Field(default="", max_length=300)
    classification: IntentAssignment | None = None
    chunks: list[ChunkOption] = Field(default_factory=list, max_length=3)

    @model_validator(mode="after")
    def check_label(self):
        if self.classification and (not self.label or self.classification.mode=="create" and not 2<=len(self.label)<=24):
            raise ValueError("请核对情景标题")
        return self


class SingleExpressionFields(ExpressionFields):
    notebook: NotebookInput | None = Field(default=None, exclude_if=lambda value: value is None)
    optional_chunks: list[ChunkOption] = Field(default_factory=list, max_length=3, exclude_if=lambda v: not v)
    # Omission keeps pre-v3.2 nested receipts byte-for-byte compatible.
    classification: IntentAssignment | None = Field(default=None, exclude_if=lambda value: value is None)
    confirmed_links: list[ConfirmedLink] = Field(default_factory=list, max_length=3)


    @model_validator(mode="after")
    def one_assignment(self):
        if self.notebook and (self.confirmed_links or self.classification):
            raise ValueError("请分别保存笔记或确认复习")
        if self.classification:
            choices = {(c.scene, c.intent_zh) for c in self.confirmed_links}
            if len(choices) != 1:
                raise ValueError("一次只能确认同一场景和情景的用法")
            if self.classification.mode == "create" and not 2 <= len(self.confirmed_links[0].intent_zh) <= 24:
                raise ValueError("新情景使用 2 至 24 个字")
        return self


class ExpressionCreate(SingleExpressionFields):
    client_request_id: str = Field(min_length=8, max_length=80)

class CustomExpressionFields(SingleExpressionFields):
    source: Literal['custom'] = 'custom'

class ExpressionBatchCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra='forbid')
    client_request_id: str = Field(min_length=8, max_length=80)
    items: list[CustomExpressionFields] = Field(min_length=1, max_length=50)

    @model_validator(mode='after')
    def limit_batch_size(self):
        if any(item.classification for item in self.items):
            raise ValueError("批量导入请在保存后逐条确认归类")
        if sum(len(item.sentences) for item in self.items) > 200:
            raise ValueError('每次最多保存 200 个句子')
        if len(self.model_dump_json(exclude={'items': {'__all__': {'confirmed_links'}}})) > 100_000:
            raise ValueError('本批材料过长，请分批保存')
        return self

class ExpressionUpdate(SingleExpressionFields):
    client_request_id: str | None = Field(default=None, min_length=8, max_length=80)
    expected_revision: int = Field(ge=1)
    replace_example_ids: list[str] = Field(default_factory=list, max_length=3, exclude_if=lambda ids: not ids)

    @model_validator(mode="after")
    def check_replacements(self):
        ids = self.replace_example_ids
        if ids and (not self.classification or len(ids) > len(self.confirmed_links)
                    or len(set(ids)) != len(ids) or any(not i or len(i) > 36 for i in ids)):
            raise ValueError("请核对要改归类的原句")
        return self


class ExpressionSelection(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra='forbid')
    id: str = Field(min_length=1, max_length=36)
    revision: int = Field(ge=1, strict=True)


class ExpressionBulkChange(BaseModel):
    model_config = ConfigDict(extra='forbid')
    items: list[ExpressionSelection] = Field(min_length=1, max_length=100)
    operation: Literal['delete', 'scenes', 'tags']
    mode: Literal['add', 'remove', 'replace'] | None = None
    names: list[str] | None = Field(default=None, max_length=100)

    @model_validator(mode='after')
    def check_selection(self):
        if len({item.id for item in self.items}) != len(self.items):
            raise ValueError('不能重复选择同一份表达')
        if self.operation == 'delete':
            if self.mode is not None or self.names is not None:
                raise ValueError('批量删除只接受材料和版本')
        else:
            if self.mode is None or self.names is None or (self.mode != 'replace' and not self.names):
                raise ValueError('请选择调整方式和名称。只有替换可以清空')
            self.names = clean_names(self.operation, self.names)
        return self
