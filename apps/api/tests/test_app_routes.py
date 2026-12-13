"""Routers must use the current application's database and storage, not a global app."""
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from ownwords.config import ROOT
from ownwords.db import OWNER_ID
from ownwords.main import create_app
from ownwords.models import AudioAsset
from test_foundation import payload


def test_extracted_routes_keep_application_instances_isolated(app,tmp_path):
    settings=app.state.settings.model_copy(update={'storage_root':tmp_path/'other','database_url':''})
    config=Config(str(ROOT/'apps/api/alembic.ini'))
    config.attributes['settings']=settings
    command.upgrade(config,'head')
    other=create_app(settings)
    try:
        first,second=TestClient(app),TestClient(other)
        first_material=first.post('/api/v1/expressions',json=payload()).json()
        second_material=second.post('/api/v1/expressions',json=payload()).json()
        assert first_material['id']!=second_material['id']
        for client,foreign in [(first,second_material),(second,first_material)]:
            assert client.get('/api/v1/expressions').json()['total']==1
            assert client.get('/api/v1/expressions/'+foreign['id']).status_code==404
            assert client.get('/api/v1/library/stats').json()['expressions']==1
            assert client.get('/api/v1/system').status_code==200
            assert client.get('/health/ready').json()['database']=='ready'
        for instance,client,content in [(app,first,b'first recording'),(other,second,b'second recording')]:
            path=instance.state.settings.storage_root/'audio'/'sample.wav'
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(content)
            with instance.state.session_factory() as db:
                audio=AudioAsset(owner_id=OWNER_ID,filename='sample.wav',storage_key='audio/sample.wav',mime_type='audio/wav',size_bytes=len(content))
                db.add(audio);db.commit();audio_id=audio.id
            response=client.get('/api/v1/audio/'+audio_id)
            assert response.status_code==200 and response.content==content
            assert response.headers['X-Request-ID']
        assert first.delete('/api/v1/expressions/'+first_material['id']).status_code==204
        assert second.get('/api/v1/expressions').json()['total']==1
    finally:
        other.state.engine.dispose()
