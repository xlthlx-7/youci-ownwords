from datetime import date, datetime, timezone
from sqlalchemy import CheckConstraint, Date, ForeignKeyConstraint, Index, text as sql_text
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
    __table_args__ = (Index('ix_expression_words_word_expression', 'word_id', 'expression_id'),)
    expression_id: Mapped[str] = mapped_column(ForeignKey('expressions.id', ondelete='CASCADE'), primary_key=True)
    word_id: Mapped[str] = mapped_column(ForeignKey('words.id', ondelete='CASCADE'), primary_key=True)

class Scene(Base):
    folder_color: Mapped[int | None] = mapped_column(Integer)
    __tablename__ = 'scenes'
    __table_args__ = (UniqueConstraint('owner_id', 'normalized_name'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    owner_id: Mapped[str] = mapped_column(ForeignKey('owners.id'))
    name: Mapped[str] = mapped_column(String(40))
    normalized_name: Mapped[str] = mapped_column(String(80))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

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
    __table_args__ = (UniqueConstraint('owner_id','name'),UniqueConstraint('owner_id','client_request_id'),
                      Index('ux_bank_owner_id', 'owner_id', 'id', unique=True))
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    owner_id: Mapped[str] = mapped_column(ForeignKey('owners.id'))
    name: Mapped[str] = mapped_column(String(40))
    words: Mapped[list] = mapped_column(JSON)
    builtin: Mapped[bool] = mapped_column(default=False)
    client_request_id: Mapped[str] = mapped_column(String(80))

class BookTarget(Base):
    """A projection of WordBank.words. No word, sense or link is invented by an import."""
    __tablename__ = "book_targets"
    __table_args__ = (
        ForeignKeyConstraint(["owner_id", "bank_id"], ["word_banks.owner_id", "word_banks.id"], ondelete="CASCADE"),
        UniqueConstraint("bank_id", "position"),
        Index("ix_targets_sense", "owner_id", "term_key", "gloss_key"),
    )
    owner_id: Mapped[str] = mapped_column(String(36))
    bank_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    term_key: Mapped[str] = mapped_column(Text, primary_key=True)
    gloss_key: Mapped[str] = mapped_column(Text, primary_key=True)
    term: Mapped[str] = mapped_column(String(80))
    meaning: Mapped[str] = mapped_column(String(100))
    question: Mapped[str] = mapped_column(String(300))
    position: Mapped[int]


class Expression(Base):
    __tablename__ = 'expressions'
    __table_args__ = (UniqueConstraint('owner_id', 'client_request_id'),
                      Index('ix_expressions_library_order', 'owner_id', 'deleted_at', 'updated_at', 'id'))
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
    optional_chunks: Mapped[list | None] = mapped_column(JSON)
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
    __table_args__ = (UniqueConstraint('owner_id', 'client_request_id'),
        Index('ux_attempt_media_scope', 'owner_id', 'id', 'unit_id', 'practice_scope', unique=True))
    practice_scope: Mapped[str] = mapped_column(String(12), CheckConstraint("practice_scope IN ('sentence','link')"),
                                              default='sentence', server_default='sentence')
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
    __table_args__ = (Index('ix_practice_records_unit_eligible', 'unit_id', 'eligible'),)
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


# Composite parent keys keep references inside the same account, even for direct SQL writes.
Index('ux_words_owner_ref', Word.owner_id, Word.id, unique=True)
Index('ux_scenes_owner_ref', Scene.owner_id, Scene.id, unique=True)
Index('ux_units_owner_ref', TrainingUnit.owner_id, TrainingUnit.id, unique=True)


class ChunkSense(Base):
    __tablename__ = 'chunk_senses'
    __table_args__ = (
        UniqueConstraint('owner_id', 'id'),
        UniqueConstraint('owner_id', 'word_id', 'normalized_gloss'),
        ForeignKeyConstraint(['owner_id', 'word_id'], ['words.owner_id', 'words.id']),
        CheckConstraint('length(trim(gloss_zh)) > 0 AND length(trim(normalized_gloss)) > 0'),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    owner_id: Mapped[str] = mapped_column(ForeignKey('owners.id'))
    word_id: Mapped[str] = mapped_column(String(36))
    gloss_zh: Mapped[str] = mapped_column(Text)
    normalized_gloss: Mapped[str] = mapped_column(Text)
    accepted_forms: Mapped[list[str]] = mapped_column(JSON, default=list, server_default='[]')


class SceneIntent(Base):
    pinned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __tablename__ = 'scene_intents'
    __table_args__ = (
        UniqueConstraint('owner_id', 'scene_id', 'id'),
        UniqueConstraint('owner_id', 'scene_id', 'normalized_label'),
        ForeignKeyConstraint(['owner_id', 'scene_id'], ['scenes.owner_id', 'scenes.id']),
        CheckConstraint('length(trim(label_zh)) > 0 AND length(trim(normalized_label)) > 0'),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    owner_id: Mapped[str] = mapped_column(ForeignKey('owners.id'))
    scene_id: Mapped[str] = mapped_column(String(36))
    label_zh: Mapped[str] = mapped_column(Text)
    normalized_label: Mapped[str] = mapped_column(Text)


class SceneChunkLink(Base):
    __tablename__ = 'scene_chunk_links'
    __table_args__ = (
        UniqueConstraint('owner_id', 'id'),
        UniqueConstraint('owner_id', 'scene_id', 'intent_id', 'sense_id'),
        ForeignKeyConstraint(['owner_id', 'scene_id', 'intent_id'],
                             ['scene_intents.owner_id', 'scene_intents.scene_id', 'scene_intents.id']),
        ForeignKeyConstraint(['owner_id', 'sense_id'], ['chunk_senses.owner_id', 'chunk_senses.id']),
        CheckConstraint("status IN ('pending','active','paused','archived')"),
        CheckConstraint("status <> 'active' OR due_on IS NOT NULL"),
        CheckConstraint("status <> 'pending' OR due_on IS NULL"),
        CheckConstraint("(status = 'archived' AND due_on IS NULL AND archived_at IS NOT NULL) OR "
                        "(status <> 'archived' AND archived_at IS NULL)"),
        CheckConstraint('independent_streak >= 0 AND (interval_days IS NULL OR interval_days > 0)'),
        Index('ix_links_due', 'owner_id', 'status', 'due_on'),
        Index('ix_links_sense', 'owner_id', 'sense_id', 'scene_id'),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    owner_id: Mapped[str] = mapped_column(ForeignKey('owners.id'))
    scene_id: Mapped[str] = mapped_column(String(36))
    intent_id: Mapped[str] = mapped_column(String(36))
    sense_id: Mapped[str] = mapped_column(String(36))
    status: Mapped[str] = mapped_column(String(12), default='pending', server_default='pending')
    confirmed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    last_settled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_outcome: Mapped[str | None] = mapped_column(Text)
    independent_streak: Mapped[int] = mapped_column(default=0, server_default='0')
    due_on: Mapped[date | None] = mapped_column(Date)
    interval_days: Mapped[int | None]
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    policy_version: Mapped[int] = mapped_column(default=1, server_default='1')
    revision: Mapped[int] = mapped_column(default=1, server_default='1')
    __mapper_args__ = {'version_id_col': revision}


class LinkExample(Base):
    __tablename__ = 'link_examples'
    __table_args__ = (
        UniqueConstraint('owner_id', 'link_id', 'unit_id', 'start_char', 'end_char'),
        ForeignKeyConstraint(['owner_id', 'link_id'], ['scene_chunk_links.owner_id', 'scene_chunk_links.id']),
        ForeignKeyConstraint(['owner_id', 'unit_id'], ['training_units.owner_id', 'training_units.id']),
        CheckConstraint('verified_revision > 0 AND length(trim(quote)) > 0'),
        CheckConstraint('start_char >= 0 AND end_char > start_char AND active IN (0,1)'),
        Index('ux_link_example_ref', 'owner_id', 'link_id', 'id', 'unit_id', unique=True),
        Index('ix_examples_unit', 'owner_id', 'unit_id', 'active'),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    owner_id: Mapped[str] = mapped_column(ForeignKey('owners.id'))
    link_id: Mapped[str] = mapped_column(String(36))
    unit_id: Mapped[str] = mapped_column(String(36))
    verified_revision: Mapped[int]
    quote: Mapped[str] = mapped_column(Text)
    start_char: Mapped[int]
    end_char: Mapped[int]
    active: Mapped[bool] = mapped_column(default=True, server_default=true())


class ProgressInitialization(Base):
    __tablename__ = 'progress_initializations'
    owner_id: Mapped[str] = mapped_column(ForeignKey('owners.id'), primary_key=True)
    release: Mapped[str] = mapped_column(String(20), primary_key=True)
    initialized_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class OperationReceipt(Base):
    __tablename__ = 'operation_receipts'
    owner_id: Mapped[str] = mapped_column(ForeignKey('owners.id'), primary_key=True)
    operation: Mapped[str] = mapped_column(String(32), primary_key=True)
    client_request_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    request_hash: Mapped[str] = mapped_column(String(64))
    result: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class LinkPractice(Base):
    __tablename__ = 'link_practices'
    __table_args__ = (
        UniqueConstraint('owner_id', 'client_request_id'),
        UniqueConstraint('owner_id', 'link_id', 'id'),
        UniqueConstraint('attempt_id'),
        ForeignKeyConstraint(['owner_id','link_id','example_id','unit_id'],
            ['link_examples.owner_id','link_examples.link_id','link_examples.id','link_examples.unit_id']),
        ForeignKeyConstraint(['owner_id','attempt_id','unit_id','practice_scope'],
            ['training_attempts.owner_id','training_attempts.id','training_attempts.unit_id','training_attempts.practice_scope']),
        CheckConstraint("practice_scope='link' AND mode IN ('recall','guided','free')"),
        CheckConstraint("(answer_at IS NULL) = (study_day IS NULL)"),
        Index('ix_link_answers','owner_id','link_id','study_day','answer_at'),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    owner_id: Mapped[str] = mapped_column(String(36))
    link_id: Mapped[str] = mapped_column(String(36))
    example_id: Mapped[str] = mapped_column(String(36))
    unit_id: Mapped[str] = mapped_column(String(36))
    practice_scope: Mapped[str] = mapped_column(String(12), default='link')
    attempt_id: Mapped[str | None] = mapped_column(String(36))
    client_request_id: Mapped[str] = mapped_column(String(80))
    mode: Mapped[str] = mapped_column(String(12))
    practice_kind: Mapped[str] = mapped_column(String(16), default='direct')
    prompt_snapshot: Mapped[dict] = mapped_column(JSON)
    content_version: Mapped[str] = mapped_column(String(64))
    hint_flags: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    answer_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    study_day: Mapped[date | None] = mapped_column(Date)


class LinkAssessment(Base):
    __tablename__ = 'link_assessments'
    __table_args__ = (
        ForeignKeyConstraint(['owner_id','link_id','practice_id'],
            ['link_practices.owner_id','link_practices.link_id','link_practices.id']),
        UniqueConstraint('owner_id','link_id','practice_id','version'),
        CheckConstraint('version > 0'),
    )
    practice_id: Mapped[str] = mapped_column(String(36),primary_key=True)
    version: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[str] = mapped_column(String(36))
    link_id: Mapped[str] = mapped_column(String(36))
    meaning_result: Mapped[str] = mapped_column(String(32))
    chunk_result: Mapped[str] = mapped_column(String(32))
    evidence_source: Mapped[str] = mapped_column(String(32))
    outcome: Mapped[str] = mapped_column(String(32))
    evidence: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class LinkDailyResult(Base):
    __tablename__ = 'link_daily_results'
    __table_args__ = (
        ForeignKeyConstraint(['owner_id','link_id','practice_id','assessment_version'],
            ['link_assessments.owner_id','link_assessments.link_id','link_assessments.practice_id','link_assessments.version']),
    )
    owner_id: Mapped[str] = mapped_column(String(36),primary_key=True)
    link_id: Mapped[str] = mapped_column(String(36),primary_key=True)
    study_day: Mapped[date] = mapped_column(Date,primary_key=True)
    practice_id: Mapped[str] = mapped_column(String(36))
    assessment_version: Mapped[int]
    policy_version: Mapped[int]
    before: Mapped[dict] = mapped_column(JSON)
    after: Mapped[dict] = mapped_column(JSON)


class SenseExposure(Base):
    __tablename__ = 'sense_exposures'
    __table_args__ = (
        ForeignKeyConstraint(['owner_id','sense_id'],['chunk_senses.owner_id','chunk_senses.id']),
        UniqueConstraint('owner_id','client_request_id','sense_id'),
        Index('ix_sense_day','owner_id','sense_id','study_day','shown_at'),
    )
    id: Mapped[str] = mapped_column(String(36),primary_key=True,default=uid)
    owner_id: Mapped[str] = mapped_column(String(36))
    sense_id: Mapped[str] = mapped_column(String(36))
    client_request_id: Mapped[str] = mapped_column(String(100))
    source: Mapped[str] = mapped_column(String(32))
    shown_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),default=now)
    study_day: Mapped[date] = mapped_column(Date)


class LinkQuestion(Base):
    __tablename__ = 'link_questions'
    __table_args__ = (
        ForeignKeyConstraint(['owner_id','link_id','example_id','unit_id'],
            ['link_examples.owner_id','link_examples.link_id','link_examples.id','link_examples.unit_id']),
    )
    owner_id: Mapped[str] = mapped_column(String(36),primary_key=True)
    link_id: Mapped[str] = mapped_column(String(36),primary_key=True)
    example_id: Mapped[str] = mapped_column(String(36),primary_key=True)
    content_version: Mapped[str] = mapped_column(String(64),primary_key=True)
    prompt_version: Mapped[int] = mapped_column(primary_key=True)
    unit_id: Mapped[str] = mapped_column(String(36))
    question: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),default=now)


class LinkEvent(Base):
    """Append-only practice and manual lifecycle facts for future policy replay."""
    __tablename__ = 'link_events'
    __table_args__ = (
        ForeignKeyConstraint(['owner_id','link_id'],['scene_chunk_links.owner_id','scene_chunk_links.id']),
        ForeignKeyConstraint(['owner_id','link_id','practice_id'],
            ['link_practices.owner_id','link_practices.link_id','link_practices.id']),
        UniqueConstraint('owner_id','kind','client_request_id'),
        Index('ix_link_event_time','owner_id','link_id','created_at'),
    )
    id: Mapped[str] = mapped_column(String(36),primary_key=True,default=uid)
    owner_id: Mapped[str] = mapped_column(String(36))
    link_id: Mapped[str] = mapped_column(String(36))
    practice_id: Mapped[str | None] = mapped_column(String(36))
    kind: Mapped[str] = mapped_column(String(32))
    client_request_id: Mapped[str] = mapped_column(String(80))
    data: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),default=now)

class ReviewPreference(Base):
    __tablename__ = 'review_preferences'
    owner_id: Mapped[str] = mapped_column(ForeignKey('owners.id'), primary_key=True)
    semantic_enabled: Mapped[bool] = mapped_column(default=False)
    group_size: Mapped[int] = mapped_column(Integer, CheckConstraint("typeof(group_size)='integer' AND group_size BETWEEN 3 AND 10"), default=5, server_default='5')
    revision: Mapped[int] = mapped_column(default=1)
    __mapper_args__ = {'version_id_col': revision}


class ReviewGroup(Base):
    __tablename__ = 'review_groups'
    __table_args__ = (
        UniqueConstraint('owner_id', 'id'),
        UniqueConstraint('owner_id', 'client_request_id'),
        ForeignKeyConstraint(['owner_id','scene_id'],['scenes.owner_id','scenes.id']),
        ForeignKeyConstraint(['owner_id','previous_group_id'],['review_groups.owner_id','review_groups.id']),
        CheckConstraint("typeof(group_size)='integer' AND group_size BETWEEN 3 AND 10"),
        CheckConstraint("status IN ('active','completed','ended','expired')"),
        CheckConstraint("previous_group_id IS NULL OR previous_group_id<>id"),
        Index("ux_review_group_exact_scene", "owner_id", "scene_id", "id", unique=True),
        Index('ux_review_active', 'owner_id', unique=True, sqlite_where=sql_text("status='active'")),
        Index('ux_review_successor','previous_group_id',unique=True,sqlite_where=sql_text('previous_group_id IS NOT NULL')),
        Index('ix_review_day','owner_id','study_day'),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    owner_id: Mapped[str] = mapped_column(ForeignKey('owners.id'))
    client_request_id: Mapped[str] = mapped_column(String(80))
    scene_id: Mapped[str | None] = mapped_column(String(36))
    direct_only: Mapped[bool] = mapped_column(default=False, server_default="0")
    bank_id: Mapped[str | None] = mapped_column(String(36))
    mode: Mapped[str] = mapped_column(String(8), default='mixed', server_default='mixed')
    previous_group_id: Mapped[str | None] = mapped_column(String(36))
    study_day: Mapped[date] = mapped_column(Date)
    group_size: Mapped[int]
    status: Mapped[str] = mapped_column(String(12), default='active')
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),default=now)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ReviewGroupItem(Base):
    __tablename__ = 'review_group_items'
    __table_args__ = (
        UniqueConstraint('group_id','position'),
        UniqueConstraint('group_id','link_id'),
        UniqueConstraint('group_id','unit_id'),
        UniqueConstraint('practice_id'),
        ForeignKeyConstraint(['owner_id','group_id'],['review_groups.owner_id','review_groups.id']),
        ForeignKeyConstraint(['owner_id','link_id','example_id','unit_id'],
            ['link_examples.owner_id','link_examples.link_id','link_examples.id','link_examples.unit_id']),
        ForeignKeyConstraint(['owner_id','link_id','practice_id'],
            ['link_practices.owner_id','link_practices.link_id','link_practices.id']),
        CheckConstraint("reason IN ('due','first','early')"),
        CheckConstraint("state IN ('pending','spoken','forgot','invalid')"),
        CheckConstraint("position BETWEEN 1 AND 10 AND skips>=0"),
        Index('ix_review_item_link','owner_id','link_id','state'),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    owner_id: Mapped[str] = mapped_column(String(36))
    group_id: Mapped[str] = mapped_column(String(36))
    link_id: Mapped[str] = mapped_column(String(36))
    example_id: Mapped[str] = mapped_column(String(36))
    unit_id: Mapped[str] = mapped_column(String(36))
    practice_id: Mapped[str | None] = mapped_column(String(36))
    position: Mapped[int]
    reason: Mapped[str] = mapped_column(String(12))
    state: Mapped[str] = mapped_column(String(12),default='pending')
    skips: Mapped[int] = mapped_column(default=0)


class LearningGroup(Base):
    """A fixed set of unlearned senses, independent of a dated review session."""
    __tablename__ = "learning_groups"
    __table_args__ = (
        UniqueConstraint("owner_id", "id"),
        UniqueConstraint("owner_id", "client_request_id"),
        UniqueConstraint("previous_group_id"),
        ForeignKeyConstraint(["owner_id", "previous_group_id"], ["learning_groups.owner_id", "learning_groups.id"]),
        CheckConstraint("status IN ('active','completed','ended')"),
        CheckConstraint("ordering IN ('ordered','random')"),
        CheckConstraint("typeof(group_size)='integer' AND group_size BETWEEN 3 AND 10"),
        CheckConstraint("previous_group_id IS NULL OR previous_group_id<>id"),
        Index("ux_learning_active", "owner_id", unique=True, sqlite_where=sql_text("status='active'")),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    owner_id: Mapped[str] = mapped_column(ForeignKey("owners.id"))
    bank_id: Mapped[str] = mapped_column(String(36))
    bank_version: Mapped[str] = mapped_column(String(64))
    scene: Mapped[str] = mapped_column(String(40))
    ordering: Mapped[str] = mapped_column(String(8))
    group_size: Mapped[int]
    previous_group_id: Mapped[str | None] = mapped_column(String(36))
    client_request_id: Mapped[str] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(12), default="active")
    revision: Mapped[int] = mapped_column(default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class LearningGroupItem(Base):
    __tablename__ = "learning_group_items"
    __table_args__ = (
        UniqueConstraint("group_id", "term_key", "gloss_key"),
        UniqueConstraint("group_id", "position"),
        ForeignKeyConstraint(["owner_id", "group_id"], ["learning_groups.owner_id", "learning_groups.id"]),
        ForeignKeyConstraint(["owner_id", "link_id", "example_id", "unit_id"],
            ["link_examples.owner_id", "link_examples.link_id", "link_examples.id", "link_examples.unit_id"]),
        CheckConstraint("position BETWEEN 1 AND 10 AND skips>=0"),
        CheckConstraint("state IN ('pending','practice','done','invalid')"),
        CheckConstraint("(state IN ('practice','done') AND link_id IS NOT NULL AND example_id IS NOT NULL AND unit_id IS NOT NULL) OR "
                        "(state IN ('pending','invalid') AND link_id IS NULL AND example_id IS NULL AND unit_id IS NULL)"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    owner_id: Mapped[str] = mapped_column(String(36))
    group_id: Mapped[str] = mapped_column(String(36))
    position: Mapped[int]
    term_key: Mapped[str] = mapped_column(Text)
    gloss_key: Mapped[str] = mapped_column(Text)
    skips: Mapped[int] = mapped_column(default=0)
    state: Mapped[str] = mapped_column(String(12), default="pending")
    link_id: Mapped[str | None] = mapped_column(String(36))
    example_id: Mapped[str | None] = mapped_column(String(36))
    unit_id: Mapped[str | None] = mapped_column(String(36))


class SceneIntentTerm(Base):
    __tablename__ = "scene_intent_terms"
    __table_args__ = (
        ForeignKeyConstraint(["owner_id", "scene_id", "intent_id"],
                             ["scene_intents.owner_id", "scene_intents.scene_id", "scene_intents.id"]),
        CheckConstraint("length(trim(normalized_term)) > 0"),
        CheckConstraint("length(trim(raw_term)) > 0"),
        CheckConstraint("kind IN ('title', 'alias')"),
        Index("ux_intent_term_title", "owner_id", "scene_id", "intent_id",
              unique=True, sqlite_where=sql_text("kind = 'title'")),
        Index("ix_intent_term_lookup", "owner_id", "scene_id", "intent_id"),
    )
    owner_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    scene_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    normalized_term: Mapped[str] = mapped_column(Text, primary_key=True)
    intent_id: Mapped[str] = mapped_column(String(36))
    raw_term: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text)
    confirmed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class ReviewGroupIntentScope(Base):
    __tablename__ = "review_group_intent_scopes"
    __table_args__ = (
        ForeignKeyConstraint(["owner_id", "scene_id", "group_id"],
                             ["review_groups.owner_id", "review_groups.scene_id", "review_groups.id"]),
        ForeignKeyConstraint(["owner_id", "scene_id", "intent_id"],
                             ["scene_intents.owner_id", "scene_intents.scene_id", "scene_intents.id"]),
        Index("ix_group_scope_intent", "owner_id", "scene_id", "intent_id"),
    )
    group_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    owner_id: Mapped[str] = mapped_column(String(36))
    scene_id: Mapped[str] = mapped_column(String(36))
    intent_id: Mapped[str] = mapped_column(String(36))


class ParagraphPreference(Base):
    __tablename__ = 'paragraph_preferences'
    owner_id: Mapped[str] = mapped_column(ForeignKey('owners.id'), primary_key=True)
    max_sentences: Mapped[int] = mapped_column(Integer, CheckConstraint('max_sentences BETWEEN 1 AND 5'))
    difficulty: Mapped[int] = mapped_column(Integer, CheckConstraint('difficulty BETWEEN 1 AND 3'))
    revision: Mapped[int] = mapped_column(default=1)
    __mapper_args__ = {'version_id_col': revision}


class StoryRound(Base):
    __tablename__ = 'story_rounds'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    owner_id: Mapped[str] = mapped_column(ForeignKey('owners.id'))
    snapshot: Mapped[dict] = mapped_column(JSON)
    results: Mapped[list | None] = mapped_column(JSON)
    recording_id: Mapped[str | None] = mapped_column(String(36))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class NotebookPhrase(Base):
    """A grounded citation, independent of both scheduling and practice evidence."""
    __tablename__ = "notebook_phrases"
    __table_args__ = (
        ForeignKeyConstraint(["owner_id", "scene_id", "intent_id"],
                             ["scene_intents.owner_id", "scene_intents.scene_id", "scene_intents.id"]),
        ForeignKeyConstraint(["owner_id", "unit_id"], ["training_units.owner_id", "training_units.id"]),
        ForeignKeyConstraint(["owner_id", "sense_id"], ["chunk_senses.owner_id", "chunk_senses.id"]),
        UniqueConstraint("owner_id", "intent_id", "unit_id", "sense_id"),
        Index("ix_notebook_scene", "owner_id", "scene_id", "intent_id"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    owner_id: Mapped[str] = mapped_column(String(36))
    scene_id: Mapped[str] = mapped_column(String(36))
    intent_id: Mapped[str] = mapped_column(String(36))
    unit_id: Mapped[str] = mapped_column(String(36))
    sense_id: Mapped[str] = mapped_column(String(36))
    quote: Mapped[str] = mapped_column(Text)
    start_char: Mapped[int] = mapped_column(Integer)


class NotebookJob(Base):
    __tablename__ = "notebook_jobs"
    __table_args__ = (
        ForeignKeyConstraint(["expression_id", "scene_id"],
                             ["expression_scenes.expression_id", "expression_scenes.scene_id"], ondelete="CASCADE"),
        CheckConstraint("state in ('queued','running','failed','done','skipped')"),
        Index("ix_notebook_queue", "state", "updated_at"),
    )
    owner_id: Mapped[str] = mapped_column(ForeignKey("owners.id"), primary_key=True)
    expression_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    scene_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    revision: Mapped[int] = mapped_column(Integer)
    preset: Mapped[str | None] = mapped_column(String(36))
    history: Mapped[bool] = mapped_column(default=False)
    state: Mapped[str] = mapped_column(String(12), default="queued")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)
