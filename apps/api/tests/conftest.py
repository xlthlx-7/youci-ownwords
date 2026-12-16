from alembic import command
from alembic.config import Config
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from ownwords.config import Settings, ROOT
from ownwords.main import create_app

@pytest.fixture
def app(tmp_path):
    # Stage-specific contract tests turn on each layer in order. The release
    # upgrade test exercises the production defaults without these overrides.
    settings = Settings(
        _env_file=None, storage_root=tmp_path, database_url='',
        stt_base_url='', stt_model='', stt_api_key='', text_base_url='', text_model='', text_api_key='',
        v3_links_enabled=False, v3_review_enabled=False, v3_groups_enabled=False,
        v31_learning_enabled=False, v32_scene_library_enabled=False,
        v32_intent_confirmation_enabled=False, v32_intent_assist_enabled=False, v32_intent_practice_enabled=False,
    )
    config = Config(str(ROOT / 'apps/api/alembic.ini'))
    config.attributes['settings'] = settings
    command.upgrade(config, 'head')
    application = create_app(settings)
    yield application
    application.state.engine.dispose()


@pytest.fixture
def ios_server(app):
    settings = app.state.settings.model_copy(update={
        'auth_enabled': True,
        'ios_app_enabled': True,
        'app_allowed_origins': 'https://testserver',
        'stt_base_url': 'https://test.invalid',
        'stt_model': 'test',
        'stt_api_key': SecretStr('test'),
    })
    server = create_app(settings)
    yield server
    server.state.engine.dispose()


@pytest.fixture
def learner(app):
    settings = app.state.settings
    settings.v3_links_enabled = settings.v3_review_enabled = settings.v3_groups_enabled = True
    settings.v31_learning_enabled = True
    return TestClient(app)

@pytest.fixture
def v32(app, learner):
    settings = app.state.settings
    settings.v32_scene_library_enabled = True
    settings.v32_intent_confirmation_enabled = True
    settings.v32_intent_practice_enabled = True
    return learner
