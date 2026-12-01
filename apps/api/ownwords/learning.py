"""Learning cues refer to the current sentence order, never to a guessed substring match."""
from pydantic import BaseModel, ConfigDict, Field, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class PhraseChunk(StrictModel):
    sentence_index: int = Field(ge=0)
    text: str = Field(min_length=1, max_length=1000)
    meaning_zh: str = Field(min_length=1, max_length=1000)


class TargetUsage(StrictModel):
    word: str = Field(min_length=1, max_length=80)
    sentence_index: int = Field(ge=0)
    quote: str = Field(min_length=1, max_length=1000)


class LearningSupport(StrictModel):
    outline_zh: list[str] = Field(min_length=1, max_length=30)
    keywords_en: list[str] = Field(min_length=1, max_length=40)
    question_en: str = Field(min_length=1, max_length=500)
    paragraphs: list[list[int]] = Field(min_length=1, max_length=30)
    chunks: list[PhraseChunk] = Field(min_length=1, max_length=200)
    target_usages: list[TargetUsage] = Field(default_factory=list, max_length=40)

    @model_validator(mode='after')
    def bounded_cues(self):
        if any(not x.strip() or len(x) > 500 for x in self.outline_zh + self.keywords_en):
            raise ValueError('提示必须非空且不超过 500 字符')
        return self


def validate_support(support, sentences, words):
    if support is None:
        return
    indices = [i for paragraph in support.paragraphs for i in paragraph]
    if any(not p for p in support.paragraphs) or indices != list(range(len(sentences))):
        raise ValueError('段落必须依次完整覆盖句子，不得重复或遗漏')
    for chunk in support.chunks:
        if chunk.sentence_index >= len(sentences) or chunk.text not in sentences[chunk.sentence_index].en:
            raise ValueError('短语分块必须对应实际句子')
    for usage in support.target_usages:
        if usage.word.casefold() not in {w.casefold() for w in words}:
            raise ValueError('目标词使用片段必须关联词组')
        if usage.sentence_index >= len(sentences) or usage.quote not in sentences[usage.sentence_index].en:
            raise ValueError('目标词使用片段必须来自实际句子')
