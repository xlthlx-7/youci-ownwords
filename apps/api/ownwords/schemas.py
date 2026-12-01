from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ownwords.learning import LearningSupport, validate_support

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
    def clean_names(cls, values, info):
        limit = {'scenes': 40, 'words': 80, 'tags': 30}[info.field_name]
        cleaned, seen = [], set()
        for value in values:
            value = value.strip()
            if info.field_name == 'scenes':
                parts = [part.strip() for part in value.replace('／', '/').split('/')]
                if not all(parts) or len(parts) > 2:
                    raise ValueError('场景最多两层，每级名称不能为空')
                value = ' / '.join(parts)
            if not value or len(value) > limit:
                raise ValueError(f'每项必须非空，且不超过 {limit} 字符')
            key = value.casefold()
            if key not in seen:
                cleaned.append(value)
                seen.add(key)
        return cleaned

class ExpressionCreate(ExpressionFields):
    client_request_id: str = Field(min_length=8, max_length=80)

class ExpressionUpdate(ExpressionFields):
    expected_revision: int = Field(ge=1)
