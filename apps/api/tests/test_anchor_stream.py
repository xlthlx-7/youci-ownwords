import json
from fastapi.testclient import TestClient
from test_ai import body,material
from test_questions import events
from ownwords.json_preview import anchor_preview


def proposal():
    result=material();result['material']={'memory_anchor':'那次主动整理的交接。',**result['material']}
    return result


class StreamingMaterial:
    def __init__(self,result):self.result=result;self.calls=0
    def stream_material(self,prompt,context,schema):
        self.calls+=1
        assert context['target']=='take ownership' and schema['type']=='object'
        raw=json.dumps(self.result,ensure_ascii=False)
        for i in range(0,len(raw),7):yield raw[i:i+7]


def test_streamed_preview_then_validated_result_replay_and_legacy_recovery(app):
    result=proposal();provider=StreamingMaterial(result);app.state.text_provider=provider
    with TestClient(app) as c:
        payload=body('word',scene='',task='')
        response=c.post('/api/v1/anchors/stream',json=payload)
        frames=events(response)
        previews=[f['preview'] for f in frames if f['type']=='preview']
        assert len(previews)>3
        assert any(0<len(p['memory_anchor'])<len(result['material']['memory_anchor']) for p in previews)
        assert any(any(s['en'] for s in p['sentences']) for p in previews)
        assert frames[-1]['type']=='done' and frames[-1]['result']['status']=='ready'
        assert c.get('/api/v1/expressions').json()['total']==0
        assert events(c.post('/api/v1/anchors/stream',json=payload))==[frames[-1]]
        assert c.post('/api/v1/ai/anchor',json=payload).json()==frames[-1]['result']
        assert provider.calls==1
        assert c.post('/api/v1/anchors/stream',json={**payload,'target':'other'}).status_code==409


def test_invalid_or_interrupted_preview_never_completes(app):
    result=proposal();result['material']['learning_support']['target_usages'][0]['quote']='not in sentence'
    app.state.text_provider=StreamingMaterial(result)
    with TestClient(app) as c:
        payload=body('word')
        frames=events(c.post('/api/v1/anchors/stream',json=payload))
        assert any(f['type']=='preview' for f in frames)
        assert frames[-1]['type']=='error' and not any(f['type']=='done' for f in frames)
        assert c.post('/api/v1/anchors/stream',json=payload).status_code==502
        assert c.get('/api/v1/expressions').json()['total']==0


def test_json_prefix_handles_escapes_and_only_exposes_display_fields():
    raw=json.dumps({'status':'ready','material':{'memory_anchor':'中文与"引号"和换行\n','sentences':[{'en':'I said "hello".','zh':'我说了你好。'}],'secret':'not previewed'}},ensure_ascii=True)
    for end in range(1,len(raw)):
        preview=anchor_preview(raw[:end])
        if preview:assert set(preview)=={'memory_anchor','sentences'}
    assert anchor_preview(raw)['sentences'][0]['en']=='I said "hello".'


def test_followup_context_does_not_count_the_initial_question():
    from ownwords.ai import anchor_context
    from ownwords.ai_schemas import AiInput
    initial=[{'role':'assistant','content':'Which small task would you take responsibility for?'},{'role':'user','content':'Being responsible matters.'}]
    first=AiInput(client_request_id='followup-context-test',source='word',target='take ownership',messages=initial)
    assert anchor_context(first)['enhancement_followup_available'] is True
    second=first.model_copy(update={'messages':AiInput(**{**first.model_dump(),'messages':initial+[{'role':'assistant','content':'Which specific task?'},{'role':'user','content':'I still just mean being responsible.'}]}).messages})
    assert anchor_context(second)['enhancement_followup_available'] is False
    assert 'client_request_id' not in anchor_context(first)
