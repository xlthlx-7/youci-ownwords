from datetime import datetime, timezone
from uuid import uuid4
from sqlalchemy import ForeignKey, String, Text, Integer, UniqueConstraint, DateTime, JSON, true
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

def uid() -> str:
    return str(uuid4())

def now() -> datetime:
    return datetime.now(timezone.utc)

class Base(DeclarativeBase):
    pass

class Owner(Base):
    __tablename__ = 'owners'
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    name: Mapped[str] = mapped_column(String(80))

class ExpressionScene(Base):
    __tablename__ = 'expression_scenes'
    expression_id: Mapped[str] = mapped_column(ForeignKey('expressions.id', ondelete='CASCADE'), primary_key=True)
    scene_id: Mapped[str] = mapped_column(ForeignKey('scenes.id', ondelete='CASCADE'), primary_key=True)

class ExpressionWord(Base):
    __tablename__ = 'expression_words'
    expression_id: Mapped[str] = mapped_column(ForeignKey('expressions.id', ondelete='CASCADE'), primary_key=True)
    word_id: Mapped[str] = mapped_column(ForeignKey('words.id', ondelete='CASCADE'), primary_key=True)

class Scene(Base):
    __tablename__ = 'scenes'
    __table_args__ = (UniqueConstraint('owner_id', 'normalized_name'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    owner_id: Mapped[str] = mapped_column(ForeignKey('owners.id'))
    name: Mapped[str] = mapped_column(String(40))
    normalized_name: Mapped[str] = mapped_column(String(80))

class Word(Base):
    __tablename__ = 'words'
    __table_args__ = (UniqueConstraint('owner_id', 'normalized_text'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    owner_id: Mapped[str] = mapped_column(ForeignKey('owners.id'))
    text: Mapped[str] = mapped_column(String(80))
    normalized_text: Mapped[str] = mapped_column(String(160))
    learning_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    learned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    mastered: Mapped[bool] = mapped_column(default=False, server_default='0')

class ExpressionTag(Base):
    __tablename__ = 'expression_tags'
    expression_id: Mapped[str] = mapped_column(ForeignKey('expressions.id', ondelete='CASCADE'), primary_key=True)
    tag_id: Mapped[str] = mapped_column(ForeignKey('tags.id', ondelete='CASCADE'), primary_key=True, index=True)

class Tag(Base):
    __tablename__ = 'tags'
    __table_args__ = (UniqueConstraint('owner_id', 'normalized_name'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    owner_id: Mapped[str] = mapped_column(ForeignKey('owners.id'))
    name: Mapped[str] = mapped_column(String(30))
    normalized_name: Mapped[str] = mapped_column(String(60))

class WordBank(Base):
    __tablename__ = 'word_banks'
    __table_args__ = (UniqueConstraint('owner_id','name'),UniqueConstraint('owner_id','client_request_id'))
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    owner_id: Mapped[str] = mapped_column(ForeignKey('owners.id'))
    name: Mapped[str] = mapped_column(String(40))
    words: Mapped[list] = mapped_column(JSON)
    builtin: Mapped[bool] = mapped_column(default=False)
    client_request_id: Mapped[str] = mapped_column(String(80))

class Expression(Base):
    __tablename__ = 'expressions'
    __table_args__ = (UniqueConstraint('owner_id', 'client_request_id'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    owner_id: Mapped[str] = mapped_column(ForeignKey('owners.id'), index=True)
    client_request_id: Mapped[str] = mapped_column(String(80))
    request_hash: Mapped[str] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(String(120))
    source: Mapped[str] = mapped_column(String(12))
    memory_anchor: Mapped[str] = mapped_column(Text, default='', server_default='')
    word_bank_id: Mapped[str | None] = mapped_column(ForeignKey('word_banks.id'), nullable=True)
    bank_word: Mapped[str] = mapped_column(String(80), default='', server_default='')
    task: Mapped[str] = mapped_column(String(300), default='')
    original_text: Mapped[str] = mapped_column(Text, default='')
    learning_support: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    revision: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    tags: Mapped[list[Tag]] = relationship(secondary='expression_tags', lazy='selectin')
    scenes: Mapped[list[Scene]] = relationship(secondary='expression_scenes', lazy='selectin')
    words: Mapped[list[Word]] = relationship(secondary='expression_words', lazy='selectin')
    sentences: Mapped[list['Sentence']] = relationship(cascade='all, delete-orphan', lazy='selectin', order_by='Sentence.position')
    __mapper_args__ = {'version_id_col': revision}

class Sentence(Base):
    __tablename__ = 'sentences'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    expression_id: Mapped[str] = mapped_column(ForeignKey('expressions.id', ondelete='CASCADE'), index=True)
    position: Mapped[int] = mapped_column(Integer)
    en: Mapped[str] = mapped_column(Text)
    zh: Mapped[str] = mapped_column(Text)

class AudioAsset(Base):
    __tablename__ = 'audio_assets'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    owner_id: Mapped[str] = mapped_column(ForeignKey('owners.id'), index=True)
    filename: Mapped[str] = mapped_column(String(100))
    storage_key: Mapped[str] = mapped_column(String(100), unique=True)
    mime_type: Mapped[str] = mapped_column(String(80))
    size_bytes: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

class Job(Base):
    __tablename__ = 'jobs'
    __table_args__ = (UniqueConstraint('owner_id', 'client_request_id'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    owner_id: Mapped[str] = mapped_column(ForeignKey('owners.id'), index=True)
    kind: Mapped[str] = mapped_column(String(30), default='transcription')
    audio_id: Mapped[str | None] = mapped_column(ForeignKey('audio_assets.id'), nullable=True)
    attempt_id: Mapped[str | None] = mapped_column(ForeignKey('training_attempts.id'), nullable=True)
    client_request_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    result_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default='queued', index=True)
    result_text: Mapped[str] = mapped_column(Text, default='')
    error_code: Mapped[str] = mapped_column(String(50), default='')
    error_message: Mapped[str] = mapped_column(String(300), default='')
    elapsed_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AiRequest(Base):
    __tablename__ = 'ai_requests'
    __table_args__ = (UniqueConstraint('owner_id', 'client_request_id'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    owner_id: Mapped[str] = mapped_column(ForeignKey('owners.id'), index=True)
    client_request_id: Mapped[str] = mapped_column(String(80))
    request_hash: Mapped[str] = mapped_column(String(64))
    operation: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), default='running')
    result: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    error_code: Mapped[str] = mapped_column(String(50), default='')
    error_message: Mapped[str] = mapped_column(String(300), default='')
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class TrainingUnit(Base):
    __tablename__ = 'training_units'
    __table_args__ = (UniqueConstraint('expression_id', 'kind', 'content_hash'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    owner_id: Mapped[str] = mapped_column(ForeignKey('owners.id'), index=True)
    expression_id: Mapped[str] = mapped_column(ForeignKey('expressions.id'), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    position: Mapped[int] = mapped_column(Integer)
    content_hash: Mapped[str] = mapped_column(String(64))
    sentence_ids: Mapped[list] = mapped_column(JSON)
    en: Mapped[str] = mapped_column(Text)
    zh: Mapped[str] = mapped_column(Text)
    cues: Mapped[dict] = mapped_column(JSON)
    active: Mapped[bool] = mapped_column(default=True)


class TrainingAttempt(Base):
    __tablename__ = 'training_attempts'
    __table_args__ = (UniqueConstraint('owner_id', 'client_request_id'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    owner_id: Mapped[str] = mapped_column(ForeignKey('owners.id'), index=True)
    client_request_id: Mapped[str] = mapped_column(String(80))
    unit_id: Mapped[str] = mapped_column(ForeignKey('training_units.id'), index=True)
    stage: Mapped[int] = mapped_column(Integer)
    focus: Mapped[str] = mapped_column(String(12))
    target: Mapped[str] = mapped_column(String(80), default='')
    status: Mapped[str] = mapped_column(String(24), default='draft')
    hint_events: Mapped[list] = mapped_column(JSON, default=list)
    transcription_job_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    evaluation_job_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    raw_transcript: Mapped[str] = mapped_column(Text, default='')
    answer_text: Mapped[str] = mapped_column(Text, default='')
    feedback: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    mastery: Mapped[str | None] = mapped_column(String(30), nullable=True)
    drills: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PracticeRecord(Base):
    __tablename__ = 'practice_records'
    attempt_id: Mapped[str] = mapped_column(ForeignKey('training_attempts.id'), primary_key=True)
    expression_id: Mapped[str] = mapped_column(ForeignKey('expressions.id'), index=True)
    unit_id: Mapped[str] = mapped_column(ForeignKey('training_units.id'))
    stage: Mapped[int] = mapped_column(Integer)
    counts_toward_practice: Mapped[bool] = mapped_column(default=True, server_default=true())
    eligible: Mapped[bool] = mapped_column(default=False)
    completed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class TrainingProgress(Base):
    __tablename__ = 'training_progress'
    __table_args__ = (UniqueConstraint('unit_id', 'stage', 'focus', 'target'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    unit_id: Mapped[str] = mapped_column(ForeignKey('training_units.id'), index=True)
    stage: Mapped[int] = mapped_column(Integer)
    focus: Mapped[str] = mapped_column(String(12))
    target: Mapped[str] = mapped_column(String(80), default='')
    mastery: Mapped[str] = mapped_column(String(30))
    latest_attempt_id: Mapped[str] = mapped_column(ForeignKey('training_attempts.id'))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

class Account(Base):
    __tablename__='accounts'
    id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    owner_id:Mapped[str]=mapped_column(ForeignKey('owners.id'),unique=True)
    username:Mapped[str]=mapped_column(String(32),unique=True)
    password_hash:Mapped[str]=mapped_column(String(512))
    is_admin:Mapped[bool]=mapped_column(default=False)
    active:Mapped[bool]=mapped_column(default=True)
    daily_limit:Mapped[int]=mapped_column(Integer,default=30)
    created_at:Mapped[int]=mapped_column(Integer)

class LoginSession(Base):
    __tablename__='login_sessions'
    token_hash:Mapped[str]=mapped_column(String(64),primary_key=True)
    account_id:Mapped[str]=mapped_column(ForeignKey('accounts.id'),index=True)
    expires_at:Mapped[int]=mapped_column(Integer)
    created_at:Mapped[int]=mapped_column(Integer)

class RegistrationInvite(Base):
    __tablename__='registration_invites'
    id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    token_hash:Mapped[str]=mapped_column(String(64),unique=True)
    is_admin:Mapped[bool]=mapped_column(default=False)
    bind_owner_id:Mapped[str|None]=mapped_column(ForeignKey('owners.id'),nullable=True)
    expires_at:Mapped[int]=mapped_column(Integer)
    used_at:Mapped[int|None]=mapped_column(Integer,nullable=True)
    used_by:Mapped[str|None]=mapped_column(ForeignKey('accounts.id'),nullable=True)
    revoked:Mapped[bool]=mapped_column(default=False)
    created_at:Mapped[int]=mapped_column(Integer)

class PasswordReset(Base):
    __tablename__='password_resets'
    token_hash:Mapped[str]=mapped_column(String(64),primary_key=True)
    account_id:Mapped[str]=mapped_column(ForeignKey('accounts.id'))
    expires_at:Mapped[int]=mapped_column(Integer)
    used:Mapped[bool]=mapped_column(default=False)

class UsageDay(Base):
    __tablename__='usage_days'
    scope:Mapped[str]=mapped_column(String(40),primary_key=True)
    day:Mapped[str]=mapped_column(String(10),primary_key=True)
    calls:Mapped[int]=mapped_column(Integer,default=0)
    tokens:Mapped[int]=mapped_column(Integer,default=0)

class TextUsage(Base):
    __tablename__='text_usage'
    id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    owner_id:Mapped[str]=mapped_column(ForeignKey('owners.id'),index=True)
    day:Mapped[str]=mapped_column(String(10))
    reserved:Mapped[int]=mapped_column(Integer)
    charged:Mapped[int]=mapped_column(Integer)
    status:Mapped[str]=mapped_column(String(16),default='reserved')
    created_at:Mapped[int]=mapped_column(Integer)
