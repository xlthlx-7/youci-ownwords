"""Runtime dependencies for practice services, independent of HTTP requests."""
from dataclasses import dataclass
from sqlalchemy.orm import Session, sessionmaker
from ownwords.config import Settings
from ownwords.providers.text import TextProvider


@dataclass(frozen=True)
class PracticeContext:
    session_factory: sessionmaker[Session]
    settings: Settings
    text_provider: TextProvider | None = None
