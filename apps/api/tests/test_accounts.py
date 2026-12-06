import json,time
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4
import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select,func
from ownwords.accounts import issue_invite,digest
from ownwords.models import Account,LoginSession,RegistrationInvite,UsageDay,TextUsage,Owner,WordBank,Job,AudioAsset
from ownwords.ownership import owner_context
from ownwords import budget
from ownwords.providers.text import CloudTextProvider
from ownwords.providers.transcription import ProviderError,TranscriptionResult
from ownwords.worker import process_next
from test_foundation import payload

PASSWORD='correct horse battery'
@pytest.fixture
def secure(app):
 app.state.settings.auth_enabled=True;app.state.settings.app_allowed_origins='https://testserver'
 return app

def client(app):return TestClient(app,base_url='https://testserver',headers={'Origin':'https://testserver'})
def register(app,c,name,bootstrap=False):
 with app.state.session_factory() as db:invite=issue_invite(db,bootstrap=bootstrap)['token']
 r=c.post('/api/v1/auth/register',json={'username':name,'password':PASSWORD,'invite':invite})
 assert r.status_code==200,r.text
 return r.json()['user']

def test_bootstrap_claims_only_legacy_data_and_blocks_pairing(app):
 old=TestClient(app).post('/api/v1/expressions',json=payload()).json()
 app.state.settings.auth_enabled=True;app.state.settings.app_allowed_origins='https://testserver'
 a=client(app);assert a.get('/api/v1/expressions').status_code==401
 a.cookies.set('__Host-ownwords_session','old-pair-cookie')
 assert a.get('/api/v1/expressions').status_code==401
 assert a.post('/mobile/pair',json={'code':'00000000'}).status_code==401
 assert a.get('/mobile/login',follow_redirects=False).headers['location']=='/#home'
 user=register(app,a,'admin',True);assert user['is_admin'] and user['legacy_data']
 assert a.get('/api/v1/expressions/'+old['id']).status_code==200
 b=client(app);member=register(app,b,'learner')
 assert not member['is_admin'] and b.get('/api/v1/expressions').json()['total']==0
 assert b.get('/api/v1/expressions/'+old['id']).status_code==404
 assert b.get('/api/v1/service-settings').status_code==403
 assert b.post('/api/v1/service-settings/test-text').status_code==403
 assert b.get('/api/v1/admin/users').status_code==403
 assert a.get('/api/v1/service-settings').status_code==200
 assert a.get('/api/v1/admin/users').status_code==200
 # Existing accounts must fail closed if a later deployment accidentally disables auth.
 app.state.settings.auth_enabled=False
 assert a.get('/api/v1/expressions').status_code==503

def test_invite_atomic_consumption_and_secret_hashing(secure):
 a=client(secure);register(secure,a,'admin',True)
 with secure.state.session_factory() as db:invite=issue_invite(db)['token']
 def join(name):return client(secure).post('/api/v1/auth/register',json={'username':name,'password':PASSWORD,'invite':invite})
 with ThreadPoolExecutor(2) as pool:results=list(pool.map(join,['user_one','user_two']))
 assert sorted(r.status_code for r in results)==[200,400]
 with secure.state.session_factory() as db:
  assert db.scalar(select(func.count()).select_from(Account))==2
  assert all(u.password_hash.startswith('$argon2id$') and PASSWORD not in u.password_hash for u in db.scalars(select(Account)))
  assert invite not in [i.token_hash for i in db.scalars(select(RegistrationInvite))]
 cookie=a.cookies.get('__Host-ownwords_account')
 with secure.state.session_factory() as db:assert db.get(LoginSession,digest(cookie)) and db.get(LoginSession,cookie) is None

def test_sessions_password_change_reset_and_disable(secure):
 a=client(secure);admin=register(secure,a,'admin',True);b=client(secure);user=register(secure,b,'learner')
 other=client(secure);assert other.post('/api/v1/auth/login',json={'username':'LEARNER','password':PASSWORD}).status_code==200
 assert other.post('/api/v1/auth/password',json={'old_password':PASSWORD,'new_password':'another long password'}).status_code==200
 assert b.get('/api/v1/expressions').status_code==401
 assert other.get('/api/v1/expressions').status_code==200
 code=a.post('/api/v1/admin/users/'+user['id']+'/reset').json()['token']
 empty=client(secure)
 assert empty.post('/api/v1/auth/reset',json={'username':'admin','password':'new reset password','token':code}).status_code==400
 assert empty.post('/api/v1/auth/reset',json={'username':'learner','password':'new reset password','token':code}).status_code==200
 assert other.get('/api/v1/expressions').status_code==401
 assert empty.post('/api/v1/auth/reset',json={'username':'learner','password':'new reset password','token':code}).status_code==400
 assert empty.post('/api/v1/auth/login',json={'username':'learner','password':'new reset password'}).status_code==200
 assert a.put('/api/v1/admin/users/'+user['id'],json={'active':False,'daily_limit':10}).status_code==200
 assert empty.get('/api/v1/expressions').status_code==401
 assert a.put('/api/v1/admin/users/'+admin['id'],json={'active':False,'daily_limit':30}).status_code==409


def test_origin_body_limit_rate_and_expiry(secure):
 c=client(secure);register(secure,c,'admin',True)
 assert c.post('/api/v1/auth/login',json={'username':'admin','password':PASSWORD},headers={'Origin':'https://evil.test'}).status_code==403
 assert c.post('/api/v1/auth/login',content=b'0'*5000).status_code==413
 with secure.state.session_factory() as db:
  row=db.get(LoginSession,digest(c.cookies.get('__Host-ownwords_account')));row.expires_at=int(time.time())-1;db.commit()
 assert c.get('/api/v1/expressions').status_code==401
 for _ in range(9):c.post('/api/v1/auth/login',json={'username':'admin','password':'wrong password long'})
 assert c.post('/api/v1/auth/login',json={'username':'admin','password':PASSWORD}).status_code==429


def test_cross_account_materials_wordbanks_scenes_recordings_and_jobs(secure):
 a,b=client(secure),client(secure);register(secure,a,'admin',True);register(secure,b,'learner')
 one=a.post('/api/v1/expressions',json=payload()).json();two=b.post('/api/v1/expressions',json=payload()).json()
 assert one['id']!=two['id']
 for c,foreign in [(a,two),(b,one)]:
  assert c.get('/api/v1/expressions/'+foreign['id']).status_code==404
  assert c.get('/api/v1/expressions/'+foreign['id']+'/training').status_code==404
  assert c.get('/api/v1/words/'+foreign['words'][0]['id']).status_code==404
  own=c.get('/api/v1/expressions').json();assert own['total']==1 and own['items'][0]['id']!=foreign['id']
 bank=a.get('/api/v1/wordbanks').json()['items'][0]
 assert b.get('/api/v1/wordbanks/'+bank['id']).status_code==404
 ownbank=b.get('/api/v1/wordbanks').json()['items'][0];assert ownbank['id']!=bank['id']
 s=secure.state.settings;s.stt_base_url='https://test.invalid';s.stt_model='test';s.stt_api_key=SecretStr('test')
 r=b.post('/api/v1/transcriptions',files={'audio':('test.wav',b'RIFF'+b'\0'*4+b'WAVE'+b'\0'*40,'audio/wav')}).json()
 assert a.get('/api/v1/jobs/'+r['job_id']).status_code==404 and a.get('/api/v1/audio/'+r['audio_id']).status_code==404
 class Speech:
  def transcribe(self,*args):return TranscriptionResult('member recording')
 assert process_next(secure.state.session_factory,s,Speech())
 assert b.get('/api/v1/jobs/'+r['job_id']).json()['text']=='member recording'
 assert a.get('/api/v1/jobs/'+r['job_id']).status_code==404


def test_atomic_shared_budget_and_nonstream_usage_settlement(secure):
 c=client(secure);register(secure,client(secure),'admin',True);user=register(secure,c,'learner');s=secure.state.settings
 with secure.state.session_factory() as db:account=db.get(Account,user['id']);owner=account.owner_id;account.daily_limit=1;db.commit()
 def attempt(_):
  try:return budget.reserve(s,owner,100)
  except ProviderError:return None
 with ThreadPoolExecutor(8) as pool:tickets=list(pool.map(attempt,range(8)))
 assert sum(t is not None for t in tickets)==1
 ticket=next(t for t in tickets if t);budget.settle(s,ticket,20);budget.settle(s,ticket,0)
 with secure.state.session_factory() as db:
  assert db.get(UsageDay,('site',budget.today())).tokens==20
  assert db.get(UsageDay,(owner,budget.today())).calls==1
  account=db.get(Account,user['id']);account.daily_limit=30;db.commit()
 s.text_base_url='https://api.deepseek.com';s.text_model='deepseek-flash';s.text_api_key=SecretStr('test')
 def complete(request):return httpx.Response(200,json={'choices':[{'message':{'content':'{"ok":true}'},'finish_reason':'stop'}],'usage':{'total_tokens':12}})
 with owner_context(owner):assert CloudTextProvider(s,httpx.MockTransport(complete)).complete('JSON',{}, {})=={'ok':True}
 with secure.state.session_factory() as db:assert db.get(UsageDay,('site',budget.today())).tokens==32


def test_stream_unknown_usage_holds_budget_and_preserves_owner(secure):
 a,b=client(secure),client(secure);register(secure,a,'admin',True);user=register(secure,b,'learner')
 s=secure.state.settings;s.text_base_url='https://api.deepseek.com';s.text_model='deepseek-flash';s.text_api_key=SecretStr('test')
 with secure.state.session_factory() as db:owner=db.get(Account,user['id']).owner_id
 def stream(request):
  assert json.loads(request.content)['thinking']=={'type':'disabled'}
  return httpx.Response(200,text='data: '+json.dumps({'choices':[{'delta':{'content':'hello'},'finish_reason':None}]})+'\n\n')
 with owner_context(owner):
  with pytest.raises(ProviderError):list(CloudTextProvider(s,httpx.MockTransport(stream)).stream_question('prompt',{}))
 with secure.state.session_factory() as db:
  usage=db.scalar(select(TextUsage).where(TextUsage.owner_id==owner));assert usage.charged==usage.reserved and usage.status=='settled'
  assert db.get(UsageDay,(owner,budget.today())).calls==1
 s.ai_daily_token_budget=usage.reserved
 with owner_context(owner):
  with pytest.raises(ProviderError,match='公共 AI'):budget.reserve(s,owner,1)

def test_stream_requests_isolate_idempotency_and_usage_per_account(secure,monkeypatch):
 a,b=client(secure),client(secure);register(secure,a,'admin',True);register(secure,b,'learner')
 s=secure.state.settings;s.text_base_url='https://api.deepseek.com';s.text_model='deepseek-flash';s.text_api_key=SecretStr('test')
 def stream(request):
  return httpx.Response(200,text='data: '+json.dumps({'choices':[{'delta':{'content':'你为谁做过调整？'},'finish_reason':None}]})+'\n\ndata: '+json.dumps({'choices':[{'delta':{},'finish_reason':'stop'}]})+'\n\ndata: '+json.dumps({'choices':[],'usage':{'total_tokens':10}})+'\n\ndata: [DONE]\n\n')
 monkeypatch.setattr('ownwords.questions.CloudTextProvider',lambda settings:CloudTextProvider(settings,httpx.MockTransport(stream)))
 for c in (a,b):
  bank=c.get('/api/v1/wordbanks').json()['items'][0]['id'];word=c.get('/api/v1/wordbanks/'+bank).json()['words'][0]['text']
  body={'bank_id':bank,'target':word,'client_request_id':'same-client-request-id','scene':''}
  response=c.post('/api/v1/questions/stream',json=body)
  assert response.status_code==200 and '"type": "done"' in response.text,response.text
  assert c.get('/api/v1/auth/me').json()['usage']['used']==1
  assert '"type": "done"' in c.post('/api/v1/questions/stream',json=body).text
  assert c.get('/api/v1/auth/me').json()['usage']['used']==1 # cache hit costs nothing
 with secure.state.session_factory() as db:assert db.get(UsageDay,('site',budget.today())).tokens==20

def test_global_budget_reservation_and_settlement_across_day_boundary(secure,monkeypatch):
 a,b=client(secure),client(secure);u=register(secure,a,'admin',True);v=register(secure,b,'learner');s=secure.state.settings;s.ai_daily_token_budget=1000
 with secure.state.session_factory() as db:owners=[db.get(Account,i['id']).owner_id for i in (u,v)]
 monkeypatch.setattr(budget,'today',lambda:'2026-12-06')
 def charge(owner):
  try:return budget.reserve(s,owner,700)
  except ProviderError:return None
 with ThreadPoolExecutor(2) as pool:tickets=list(pool.map(charge,owners))
 assert sum(t is not None for t in tickets)==1
 monkeypatch.setattr(budget,'today',lambda:'2026-12-07')
 budget.settle(s,next(t for t in tickets if t),10)
 new=budget.reserve(s,owners[0],700)
 with secure.state.session_factory() as db:
  assert db.get(UsageDay,('site','2026-12-06')).tokens==10
  assert db.get(UsageDay,('site','2026-12-07')).tokens==700

def test_invite_expiry_revocation_and_changed_username_does_not_consume(secure):
 a=client(secure);register(secure,a,'admin',True)
 r=a.post('/api/v1/admin/invites',json={'days':1}).json()
 assert a.delete('/api/v1/admin/invites/'+r['id']).status_code==200
 assert client(secure).post('/api/v1/auth/register',json={'username':'member','password':PASSWORD,'invite':r['token']}).status_code==400
 with secure.state.session_factory() as db:
  r=issue_invite(db);row=db.get(RegistrationInvite,r['id']);row.expires_at=int(time.time())-1;db.commit()
 assert client(secure).post('/api/v1/auth/register',json={'username':'member','password':PASSWORD,'invite':r['token']}).status_code==400
 with secure.state.session_factory() as db:r=issue_invite(db)
 assert client(secure).post('/api/v1/auth/register',json={'username':'admin','password':PASSWORD,'invite':r['token']}).status_code==409
 assert client(secure).post('/api/v1/auth/register',json={'username':'new_member','password':PASSWORD,'invite':r['token']}).status_code==200


def test_probe_signature_cannot_authorize_data_or_public_proxy(secure):
 from ownwords.mobile_access import write_access,issue_session,COOKIE
 settings=secure.state.settings.model_copy(update={'mobile_access_profile':'server'})
 secret='probe-test-secret-'*4
 write_access(settings,{'secret':secret,'origins':['https://testserver'],'hosts':['testserver']})
 token=issue_session(secret,int(time.time()))
 local=TestClient(secure,base_url='https://testserver',client=('127.0.0.1',12345))
 assert local.get('/health/ready').status_code==401
 local.cookies.set(COOKIE,token)
 assert local.get('/health/ready').status_code==200
 assert local.get('/api/v1/expressions').status_code==401
 proxy=client(secure);proxy.cookies.set(COOKIE,token)
 assert proxy.get('/health/ready').status_code==401


def test_chunked_auth_input_has_same_bounded_limit(secure):
 c=client(secure)
 def chunks():
  for _ in range(5):yield b'x'*1000
 assert c.post('/api/v1/auth/register',content=chunks()).status_code==413
 assert c.post('/api/v1/auth/password',json={'old_password':PASSWORD,'new_password':'new long password'}).status_code==401


def test_admin_has_unlimited_calls_but_records_usage(secure):
 c=client(secure);user=register(secure,c,'admin',True)
 with secure.state.session_factory() as db:
  account=db.get(Account,user['id']);account.daily_limit=1;owner=account.owner_id;db.commit()
 for _ in range(3):budget.settle(secure.state.settings,budget.reserve(secure.state.settings,owner,100),10)
 usage=c.get('/api/v1/auth/me').json()['usage']
 assert usage['used']==3 and usage['unlimited'] and usage['remaining'] is None


def test_eight_character_password_lifecycle_and_shorter_rejected(secure):
 a=client(secure);register(secure,a,'admin',True)
 with secure.state.session_factory() as db:token=issue_invite(db)['token']
 b=client(secure)
 data={'username':'eightchar','password':'abcdefg','invite':token}
 assert b.post('/api/v1/auth/register',json=data).status_code==422
 assert b.post('/api/v1/auth/register',json={**data,'password':'abcdefgh'}).status_code==200
 assert b.post('/api/v1/auth/login',json={'username':'eightchar','password':'abcdefgh'}).status_code==200
 assert b.post('/api/v1/auth/password',json={'old_password':'abcdefgh','new_password':'1234567'}).status_code==422
 assert b.post('/api/v1/auth/password',json={'old_password':'abcdefgh','new_password':'newpass8'}).status_code==200
 user_id=b.get('/api/v1/auth/me').json()['user']['id']
 reset=a.post('/api/v1/admin/users/'+user_id+'/reset').json()['token']
 assert b.post('/api/v1/auth/reset',json={'username':'eightchar','password':'1234567','token':reset}).status_code==422
 assert b.post('/api/v1/auth/reset',json={'username':'eightchar','password':'reset888','token':reset}).status_code==200
 assert b.post('/api/v1/auth/login',json={'username':'eightchar','password':'reset888'}).status_code==200
