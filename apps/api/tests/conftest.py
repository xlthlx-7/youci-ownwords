from alembic import command
from alembic.config import Config
import pytest
from ownwords.config import Settings, ROOT
from ownwords.main import create_app

@pytest.fixture
def app(tmp_path):
    settings = Settings(_env_file=None, storage_root=tmp_path, database_url='', stt_base_url='', stt_model='', stt_api_key='', text_base_url='', text_model='', text_api_key='')
    config = Config(str(ROOT / 'apps/api/alembic.ini'))
    config.attributes['settings'] = settings
    command.upgrade(config, 'head')
    application = create_app(settings)
    yield application
    application.state.engine.dispose()

