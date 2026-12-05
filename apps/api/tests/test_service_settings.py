import json
import os
from uuid import uuid4
from fastapi.testclient import TestClient
from ownwords.main import create_app
from ownwords.service_settings import config_path,load_service_settings
from ownwords.providers.transcription import ProviderError

def update(view,**changes):
    return {'expected_revision':view['revision'],
        'text':{'base_url':'https://text.example/v1','model':'text-test','api_key':'text-test-secret','timeout_seconds':30,'json_mode':True},
        'transcription':{'provider':'cloud','base_url':'https://speech.example/v1','model':'speech-test','api_key':'speech-test-secret','timeout_seconds':45},**changes}

def test_persists_redacted_credentials_and_reloads_across_process_settings(app):
    with TestClient(app) as c:
        initial=c.get('/api/v1/service-settings').json()
        response=c.put('/api/v1/service-settings',json=update(initial))
        assert response.status_code==200,response.text
        assert response.headers['cache-control']=='no-store'
        saved=response.json()
        assert saved['text']['has_api_key'] and saved['text']['configured']
        assert 'text-test-secret' not in response.text and 'speech-test-secret' not in response.text
        assert 'api_key' not in saved['text']
        assert os.stat(config_path(app.state.settings)).st_mode&0o777==0o600
        # API and worker use independently loaded settings, not in-memory mutation.
        active=load_service_settings(app.state.settings)
        assert active.text_api_key.get_secret_value()=='text-test-secret'
        assert active.stt_model=='speech-test'
        assert app.state.settings.text_model==''
        assert c.get('/api/v1/system').json()['text_ai']['configured']
    with TestClient(create_app(app.state.settings)) as reopened:
        assert reopened.get('/api/v1/service-settings').json()==saved
        assert reopened.get('/api/v1/system').json()['transcription']['configured']

def test_preserve_clear_keys_and_reject_stale_update(app):
    with TestClient(app) as c:
        initial=c.get('/api/v1/service-settings').json();payload=update(initial)
        saved=c.put('/api/v1/service-settings',json=payload).json()
        assert c.put('/api/v1/service-settings',json=payload).status_code==409
        payload=update(saved);payload['text'].update(api_key=None,model='another-model');payload['transcription']['api_key']=None
        saved=c.put('/api/v1/service-settings',json=payload).json()
        assert load_service_settings(app.state.settings).text_api_key.get_secret_value()=='text-test-secret'
        payload['expected_revision']=saved['revision'];payload['text']['clear_api_key']=True
        result=c.put('/api/v1/service-settings',json=payload)
        assert result.status_code==200
        assert not result.json()['text']['has_api_key'] and not result.json()['text']['configured']
        assert result.json()['transcription']['has_api_key']

def test_new_url_does_not_inherit_previous_credentials_and_bad_input_is_redacted(app):
    with TestClient(app) as c:
        view=c.put('/api/v1/service-settings',json=update(c.get('/api/v1/service-settings').json())).json()
        payload=update(view);payload['text'].update(base_url='https://different.example/v1',api_key=None)
        assert c.put('/api/v1/service-settings',json=payload).status_code==422
        assert load_service_settings(app.state.settings).text_base_url=='https://text.example/v1'
        payload['text']['api_key']='replacement-secret'
        assert c.put('/api/v1/service-settings',json=payload).status_code==200
        for url in ('http://example.com','https://user:private@host/v1','https://host/v1?key=private','https://host/v1/chat/completions'):
            payload=update(c.get('/api/v1/service-settings').json());payload['text']['base_url']=url
            rejected=c.put('/api/v1/service-settings',json=payload)
            assert rejected.status_code==422
            assert url not in rejected.text and 'text-test-secret' not in rejected.text

def test_cross_origin_write_rejected_and_invalid_file_fails_closed(app):
    with TestClient(app) as c:
        payload=update(c.get('/api/v1/service-settings').json())
        assert c.put('/api/v1/service-settings',json=payload,headers={'Origin':'https://untrusted.example'}).status_code==403
        assert not config_path(app.state.settings).exists()
        config_path(app.state.settings).write_text('{"secret":"do-not-return"}')
        response=c.get('/api/v1/system')
        assert response.status_code==503 and 'do-not-return' not in response.text

def test_connection_test_uses_saved_config_without_returning_provider_content(app,monkeypatch):
    captured=[]
    class Provider:
        def __init__(self,settings):captured.append(settings)
        def complete(self,*args):return {'ok':True,'extra':'not-returned'}
    monkeypatch.setattr('ownwords.providers.text.CloudTextProvider',Provider)
    with TestClient(app) as c:
        assert c.post('/api/v1/service-settings/test-text').status_code==422
        c.put('/api/v1/service-settings',json=update(c.get('/api/v1/service-settings').json()))
        response=c.post('/api/v1/service-settings/test-text')
        assert response.json()=={'ok':True,'message':'文本 AI 连接正常'}
        assert captured[-1].text_model=='text-test' and captured[-1].text_timeout_seconds==20

def test_transcription_upload_uses_new_settings_without_restart(app):
    with TestClient(app) as c:
        c.put('/api/v1/service-settings',json=update(c.get('/api/v1/service-settings').json()))
        wav=b'RIFF'+b'\x00'*4+b'WAVE'+b'\x00'*100
        response=c.post('/api/v1/transcriptions',files={'audio':('sample.wav',wav,'audio/wav')})
        assert response.status_code==202,response.text

def test_failed_atomic_replace_preserves_previous_file(app,monkeypatch):
    with TestClient(app) as c:
        saved=c.put('/api/v1/service-settings',json=update(c.get('/api/v1/service-settings').json())).json()
        before=config_path(app.state.settings).read_bytes()
        def fail(*args):raise OSError('disk error')
        monkeypatch.setattr('ownwords.service_settings.os.replace',fail)
        response=c.put('/api/v1/service-settings',json=update(saved))
        assert response.status_code==503
        assert config_path(app.state.settings).read_bytes()==before
        assert not list(app.state.settings.storage_root.glob('.service-settings-*'))

def test_generation_requests_take_independent_live_configuration_snapshots(app,monkeypatch):
    captured=[]
    class Provider:
        def __init__(self,settings):captured.append(settings)
        def stream_question(self,*args):yield '你常迁就别人的时间吗？'
    monkeypatch.setattr('ownwords.questions.CloudTextProvider',Provider)
    with TestClient(app) as c:
        saved=c.put('/api/v1/service-settings',json=update(c.get('/api/v1/service-settings').json())).json()
        def question():return c.post('/api/v1/questions/stream',json={'client_request_id':str(uuid4()),'bank_id':'builtin-cet6','target':'accommodate'})
        assert '你常迁就' in question().text
        payload=update(saved);payload['text'].update(model='second-model',api_key=None)
        assert c.put('/api/v1/service-settings',json=payload).status_code==200
        assert '你常迁就' in question().text
        assert [s.text_model for s in captured]==['text-test','second-model']
        assert app.state.settings.text_model==''
