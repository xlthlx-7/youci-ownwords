from alembic import context
from ownwords.config import get_settings
from ownwords.db import make_engine
from ownwords.models import Base

settings = context.config.attributes.get('settings') or get_settings()
if context.is_offline_mode():
    context.configure(url=settings.db_url, target_metadata=Base.metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    engine = make_engine(settings)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata, render_as_batch=True)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()
