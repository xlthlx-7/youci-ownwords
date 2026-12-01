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
        connection.execute('PRAGMA foreign_keys=ON')
        connection.execute('PRAGMA busy_timeout=10000')
        connection.execute('PRAGMA journal_mode=WAL')
    return engine

def sessions(engine):
    return sessionmaker(engine, expire_on_commit=False)
