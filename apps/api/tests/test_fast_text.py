import json
import httpx
import pytest
from pydantic import SecretStr
from ownwords.providers.text import CloudTextProvider

@pytest.mark.parametrize('operation',['complete','question','material'])
@pytest.mark.parametrize('url,model,effort,thinking',[
 ('https://api.deepseek.com','deepseek-flash',None,{'type':'disabled'}),
 ('https://api.deepseek.com/v1','deepseek-v4-pro',None,{'type':'disabled'}),
 ('https://api.openai.com/v1','gpt-6-luna','none',None),
 ('https://api.openai.com/v1','gpt-6-luna-2026-09-01','none',None),
 ('https://api.openai.com/v1','gpt-6-sol','none',None),
 ('https://api.openai.com/v1','gpt-6.1-terra','none',None),
 ('https://api.openai.com/v1','gpt-5.5','none',None),
 ('https://api.openai.com/v1','gpt-6-astra','low',None),
 ('https://api.openai.com/v1','gpt-6.1-sol','low',None),
 ('https://api.openai.com/v1','gpt-6.2-sol','low',None),
 ('https://api.openai.com/v1','gpt-4o-mini',None,None),
 ('https://api.openai.com/v1','gpt-5.5-pro',None,None),
 ('https://custom.invalid/v1','deepseek-flash',None,None),
 ('https://api.deepseek.com.custom.invalid/v1','deepseek-flash',None,None),
])
def test_fast_policy_covers_each_request_path_without_breaking_other_providers(app,operation,url,model,effort,thinking):
 settings=app.state.settings.model_copy(update={'text_base_url':url,'text_model':model,'text_api_key':SecretStr('test-only')})
 calls=[]
 def handler(request):
  calls.append(1);payload=json.loads(request.content)
  assert payload['model']==model # Never silently replace a user's selected model.
  assert payload.get('reasoning_effort')==effort and payload.get('thinking')==thinking
  assert 'service_tier' not in payload
  assert payload.get('max_completion_tokens' if 'api.openai.com' in url else 'max_tokens')==(1000 if operation=='question' else 6000)
  if operation=='complete':
   return httpx.Response(200,json={'choices':[{'finish_reason':'stop','message':{'content':'{"ok":true}'}}]})
  frames=[{'choices':[{'delta':{'content':'done'},'finish_reason':None}]},{'choices':[{'delta':{},'finish_reason':'stop'}]}]
  return httpx.Response(200,text=''.join('data: '+json.dumps(f)+'\n\n' for f in frames)+'data: [DONE]\n\n')
 provider=CloudTextProvider(settings,httpx.MockTransport(handler))
 if operation=='complete':assert provider.complete('system',{}, {})=={'ok':True}
 elif operation=='question':assert ''.join(provider.stream_question('system',{}))=='done'
 else:assert ''.join(provider.stream_material('system',{},{}))=='done'
 assert len(calls)==1 # No billable fallback request to negotiate unsupported parameters.
