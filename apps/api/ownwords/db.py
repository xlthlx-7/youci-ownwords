from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from ownwords.config import Settings

OWNER_ID = 'local-owner'

def make_engine(settings: Settings):
    if not settings.db_url.startswith('sqlite:'):
        raise RuntimeError('M1 supports a local SQLite database only.')
    settings.storage_root.mkdir(parents=True, exist_ok=True)
    engine = create_engine(settings.db_url, connect_args={'check_same_thread': False, 'timeout': 10})

    @event.listens_for(engine, 'connect')
    def configure(connection, _):
        # Match Word.normalized_text even for non-ASCII terms in JSON word banks.
        connection.create_function('casefold', 1, str.casefold, deterministic=True)
        connection.execute('PRAGMA foreign_keys=ON')
        connection.execute('PRAGMA busy_timeout=10000')
        connection.execute('PRAGMA journal_mode=WAL')
    return engine

def sessions(engine, settings=None):
    return sessionmaker(engine, expire_on_commit=False, info={'settings': settings})


def uses_links(db, owner=None):
    """HTTP and worker sessions must use the same account-scoped rollout."""
    from ownwords.ownership import current_owner
    settings = db.info.get('settings')
    return bool(settings and settings.links_enabled(owner or current_owner()))


def uses_learning(db):
    from ownwords.ownership import current_owner
    settings = db.info.get("settings")
    return bool(settings and settings.learning_enabled(current_owner()))
