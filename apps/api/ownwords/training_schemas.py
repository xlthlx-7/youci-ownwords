from typing import Literal
from pydantic import Field
from ownwords.learning import StrictModel, TargetUsage


class AttemptCreate(StrictModel):
    client_request_id: str = Field(min_length=8,max_length=80)
    unit_id: str
    stage: int = Field(ge=1,le=4)
    focus: Literal['scene','word'] = 'scene'
    target: str = Field(default='',max_length=80)


class AnswerCheck(StrictModel):
    client_request_id: str = Field(min_length=8,max_length=80)
    answer: str = Field(min_length=1,max_length=10000)
    transcription_job_id: str
    automatic: bool = False
    replace_job_id: str = Field(default='',max_length=36)


class PointFeedback(StrictModel):
    point_zh: str = Field(min_length=1,max_length=500)
    status: Literal['covered','missing','changed','uncertain']
    evidence: str = Field(max_length=1000)


class WordFeedback(StrictModel):
    status: Literal['used','missing','not_applicable','uncertain']
    quote: str = Field(max_length=1000)
    explanation_zh: str = Field(min_length=1,max_length=500)


class WeakSpot(StrictModel):
    sentence_index: int = Field(ge=0)
    quote: str = Field(min_length=1,max_length=1000)
    reason_zh: str = Field(min_length=1,max_length=500)


class Evaluation(StrictModel):
    content: Literal['complete','incomplete','uncertain']
    summary_zh: str = Field(min_length=1,max_length=1000)
    points: list[PointFeedback] = Field(min_length=1,max_length=30)
    target: WordFeedback
    recognition_note_zh: str = Field(min_length=1,max_length=500)
    weak_spots: list[WeakSpot] = Field(max_length=12)


class Cue(StrictModel):
    target_usages: list[TargetUsage] = Field(default_factory=list,max_length=40)
    unit_id: str
    outline_zh: list[str] = Field(min_length=1,max_length=20)
    keywords_en: list[str] = Field(min_length=1,max_length=20)
    question_en: str = Field(min_length=1,max_length=500)


class CueResult(StrictModel):
    units: list[Cue] = Field(min_length=1,max_length=100)


class Prepare(StrictModel):
    client_request_id: str = Field(min_length=8,max_length=80)


class ServerTranscription(Prepare):
    transcription_job_id: str = Field(min_length=1, max_length=36)


class DrillAnswer(StrictModel):
    answer: str = Field(min_length=1,max_length=1000)
