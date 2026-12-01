import json
from uuid import uuid4
import httpx
from fastapi.testclient import TestClient
from ownwords.providers.text import CloudTextProvider
from ownwords.providers.transcription import ProviderError


def body(**changes):
    return {'client_request_id':str(uuid4()),'bank_id':'builtin-cet6','target':'accommodate','scene':'工作 / 项目讨论','previous_question':'',**changes}


class StreamingFixture:
    def __init__(self): self.calls=0;self.context=None
    def stream_question(self,prompt,context):
        self.calls+=1;self.context=context
        assert '不捏造' in prompt and 'previous_question' in prompt
        yield '项目讨论中，'
        yield '你有没有调整安排，'
        yield '来兼顾不同同事需求的经历？'


def events(response):return [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith('data: ')]


def test_question_stream_context_regenerate_and_replay(app):
    fixture=StreamingFixture();app.state.text_provider=fixture
    with TestClient(app) as c:
        request=body()
        response=c.post('/api/v1/questions/stream',json=request)
        assert response.status_code==200
        frames=events(response)
        assert [f['type'] for f in frames]==['start','delta','delta','delta','done']
        assert fixture.context['scene']=='工作 / 项目讨论'
        assert fixture.context['meaning']=='容纳；适应'
        assert frames[-1]['question']==''.join(f['text'] for f in frames if f['type']=='delta')
        assert events(c.post('/api/v1/questions/stream',json=request))==[frames[-1]]
        assert fixture.calls==1
        previous=frames[-1]['question']
        c.post('/api/v1/questions/stream',json=body(previous_question=previous))
        assert fixture.calls==2 and fixture.context['previous_question']==previous
        assert c.post('/api/v1/questions/stream',json={**request,'scene':'生活'}).status_code==409
        assert c.post('/api/v1/questions/stream',json=body(target='missing')).status_code==422


def test_failed_partial_question_is_not_replayed_as_complete(app):
    class Broken:
        def stream_question(self,*args):
            yield '半句'
            raise ProviderError('TEXT_TIMEOUT','超时')
    app.state.text_provider=Broken()
    with TestClient(app) as c:
        request=body(scene='')
        result=events(c.post('/api/v1/questions/stream',json=request))
        assert result[-1]['type']=='error' and not any(f['type']=='done' for f in result)
        assert c.post('/api/v1/questions/stream',json=request).status_code==502


def test_cloud_question_requests_real_stream_and_checks_completion(app):
    settings=app.state.settings.model_copy(update={'text_base_url':'https://example.com/v1','text_model':'test','text_api_key':'test-only'})
    # Settings copies retain SecretStr only when supplied as SecretStr.
    from pydantic import SecretStr
    settings=settings.model_copy(update={'text_api_key':SecretStr('test-only')})
    def handler(request):
        payload=json.loads(request.content)
        assert payload['stream'] is True and 'response_format' not in payload
        assert payload['messages'][1]['content']=='{"target": "accommodate"}'
        return httpx.Response(200,content='data: '+json.dumps({'choices':[{'delta':{'content':'你怎样兼顾需求？'},'finish_reason':None}]})+'\n\ndata: '+json.dumps({'choices':[{'delta':{},'finish_reason':'stop'}]})+'\n\ndata: [DONE]\n\n')
    assert ''.join(CloudTextProvider(settings,httpx.MockTransport(handler)).stream_question('prompt',{'target':'accommodate'}))=='你怎样兼顾需求？'
