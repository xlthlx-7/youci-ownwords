"""Invite-only identities. Bootstrap and password reset secrets are never stored in plaintext."""
import argparse,hashlib,json,re,secrets,time
from pathlib import Path
from collections import defaultdict,deque
from threading import Lock
from argon2 import PasswordHasher,Type
from argon2.exceptions import VerificationError,InvalidHashError
from fastapi import APIRouter,Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse,RedirectResponse
from pydantic import BaseModel,Field,ConfigDict,field_validator
from sqlalchemy import select,update,delete,func,inspect
from sqlalchemy.exc import IntegrityError
from ownwords.config import get_settings,ROOT
from ownwords.db import make_engine,sessions,OWNER_ID
from ownwords.models import Account,LoginSession,RegistrationInvite,PasswordReset,Owner,WordBank,UsageDay
from ownwords.ownership import owner_context
from ownwords.services import problem
from ownwords import budget

router=APIRouter(prefix='/api/v1/auth',tags=['accounts'])
admin_router=APIRouter(prefix='/api/v1/admin',tags=['admin'])
PH=PasswordHasher(time_cost=2,memory_cost=19456,parallelism=1,type=Type.ID)
DUMMY=PH.hash('invalid-user-placeholder')
SESSION_SECONDS=30*86400
IOS_ORIGIN='capacitor://localhost'

def digest(token):return hashlib.sha256(token.encode()).hexdigest()
def cookie(request):return '__Host-ownwords_account' if request.url.scheme=='https' else 'ownwords_account'
def ios_session_hash(token):
    # Share expiry/revocation with browser sessions, but never accept either token in the other channel.
    return digest('ios-session\0' + token)


def request_session_hash(request):
    if request.state.ios_app:
        scheme, _, token = request.headers.get('authorization', '').partition(' ')
        if scheme.lower() == 'bearer' and re.fullmatch(r'[A-Za-z0-9_-]{43}', token):
            return ios_session_hash(token)
        return None
    token = request.cookies.get(cookie(request))
    return digest(token) if token else None


def public(user):return {'id':user.id,'username':user.username,'is_admin':user.is_admin,'active':user.active,'daily_limit':user.daily_limit,'legacy_data':user.owner_id==OWNER_ID}
def require_admin(request):
 if request.app.state.settings.auth_enabled and not getattr(request.state,'user',None):problem(401,'AUTH_REQUIRED','请先登录')
 if request.app.state.settings.auth_enabled and not request.state.user.is_admin:problem(403,'ADMIN_REQUIRED','此功能仅管理员可用')
def require_accounts(request):
 if not request.app.state.settings.auth_enabled:problem(404,'ACCOUNTS_DISABLED','账号功能尚未启用')
def new_session(db,user,request):
 token=secrets.token_urlsafe(32);now=int(time.time())
 token_hash=ios_session_hash(token) if request.state.ios_app else digest(token)
 db.execute(delete(LoginSession).where(LoginSession.expires_at<=now))
 db.add(LoginSession(token_hash=token_hash,account_id=user.id,expires_at=now+SESSION_SECONDS,created_at=now));db.commit()
 if request.state.ios_app:
  return JSONResponse({'user':public(user),'session_token':token})
 response=JSONResponse({'user':public(user)})
 response.set_cookie(cookie(request),token,max_age=SESSION_SECONDS,secure=request.url.scheme=='https',httponly=True,samesite='strict',path='/')
 return response

class Credentials(BaseModel):
 model_config=ConfigDict(extra='forbid')
 username:str=Field(min_length=3,max_length=32)
 password:str=Field(min_length=8,max_length=128)
 @field_validator('username')
 @classmethod
 def name(cls,v):
  if not re.fullmatch('[A-Za-z0-9_]{3,32}',v):raise ValueError('用户名使用 3–32 位字母、数字或下划线')
  return v.lower()
class Registration(Credentials):invite:str=Field(min_length=20,max_length=100)
class Reset(Credentials):token:str=Field(min_length=20,max_length=100)
class PasswordChange(BaseModel):
 model_config=ConfigDict(extra='forbid')
 old_password:str=Field(min_length=1,max_length=128)
 new_password:str=Field(min_length=8,max_length=128)
class InviteInput(BaseModel):days:int=Field(default=7,ge=1,le=30)
class UserChange(BaseModel):
 active:bool
 daily_limit:int=Field(ge=1,le=10000)

class Throttle:
 def __init__(self):self.rows=defaultdict(deque);self.total=deque();self.lock=Lock()
 def allow(self,ip):
  now=time.monotonic()
  with self.lock:
   for q in [self.total,*self.rows.values()]:
    while q and q[0]<now-60:q.popleft()
   self.rows=defaultdict(deque,{k:v for k,v in self.rows.items() if v})
   if len(self.total)>=60 or len(self.rows[ip])>=10:return False
   self.rows[ip].append(now);self.total.append(now);return True

def install_auth(app,settings):
 limiter=Throttle()
 @app.middleware('http')
 async def authenticate(request,call_next):
  request.state.user=None
  path=request.url.path
  origin=request.headers.get('origin')
  request.state.ios_app=(settings.auth_enabled and settings.ios_app_enabled and origin==IOS_ORIGIN and path.startswith('/api/v1/'))
  if not settings.auth_enabled:
   # A configuration mistake must never reopen the legacy account after accounts exist.
   with app.state.session_factory() as db:
    if inspect(db.bind).has_table('accounts') and db.scalar(select(Account.id).limit(1)):
     return JSONResponse({'detail':{'code':'AUTH_CONFIGURATION','message':'已有账号，请启用 AUTH_ENABLED 后重启服务'}},503)
   with owner_context(OWNER_ID):return await call_next(request)
  now=int(time.time())
  if path=='/mobile/login' and request.method in ('GET','HEAD'):return RedirectResponse('/#home',status_code=303)
  def denied(status,code,message):return JSONResponse({'detail':{'code':code,'message':message}},status,headers={'Cache-Control':'no-store'})
  if request.url.scheme!='https' and (request.state.ios_app or request.url.hostname not in ('localhost','127.0.0.1','::1')):
   return denied(400,'HTTPS_REQUIRED','请通过 HTTPS 访问')
  if request.method not in ('GET','HEAD','OPTIONS') and not request.state.ios_app:
   if origin not in [v.strip() for v in settings.app_allowed_origins.split(',')]:return denied(403,'ORIGIN_REJECTED','页面来源无效，请刷新后重试')
  if path in ('/api/v1/auth/login','/api/v1/auth/register','/api/v1/auth/reset','/api/v1/auth/password') and request.method=='POST':
   if not limiter.allow(request.client.host if request.client else 'unknown'):return denied(429,'AUTH_RATE_LIMIT','尝试较多，请一分钟后再试')
   raw=bytearray()
   async for chunk in request.stream():
    raw.extend(chunk)
    if len(raw)>4096:return denied(413,'AUTH_INPUT_TOO_LARGE','输入内容过长')
   # Starlette's cached middleware request forwards this bounded body to FastAPI.
   request._body=bytes(raw)
  # Existing health agent remains usable only over loopback, never through a public proxy IP.
  internal=False
  if path=='/health/ready' and request.client and request.client.host in ('127.0.0.1','::1'):
   from ownwords.mobile_access import read_access,session_valid,COOKIE
   try:internal=session_valid(read_access(settings.model_copy(update={'mobile_access_profile':'server'}))['secret'],request.cookies.get(COOKIE,''),now)
   except (OSError,ValueError,KeyError):pass
  session_hash=request_session_hash(request)
  if session_hash:
   with app.state.session_factory() as db:
    session=db.get(LoginSession,session_hash)
    if session and session.expires_at>now:
     user=db.get(Account,session.account_id)
     if user and user.active:request.state.user=user
  public_path=path.startswith('/api/v1/auth/') and path in ('/api/v1/auth/me','/api/v1/auth/login','/api/v1/auth/register','/api/v1/auth/reset')
  if not request.state.user and not public_path and not internal and (path.startswith(('/api/','/health/','/mobile/'))):
   # Legacy pairing cookies deliberately never grant access to an account.
   return denied(401,'AUTH_REQUIRED','请登录后继续')
  with owner_context(request.state.user.owner_id if request.state.user else '__anonymous__'):
   response=await call_next(request)
  response.headers['Cache-Control']='no-store';response.headers['X-Content-Type-Options']='nosniff'
  response.headers['Content-Security-Policy']="frame-ancestors 'none'"
  response.headers['Permissions-Policy']='microphone=(self), camera=(), geolocation=()'
  return response

 # Preflight must be handled before auth. Cookie credentials are reserved for the same-origin web app.
 if settings.auth_enabled and settings.ios_app_enabled:
  app.add_middleware(
   CORSMiddleware,
   allow_origins=[IOS_ORIGIN],
   allow_methods=['GET','HEAD','POST','PUT','PATCH','DELETE'],
   allow_headers=['Authorization','Content-Type','Range'],
  )

@router.get('/me')
def me(request:Request):
 s=request.app.state.settings;user=request.state.user
 if not s.auth_enabled:return {'enabled':False,'user':None}
 with request.app.state.session_factory() as db:
  return {'enabled':True,'user':public(user) if user else None,'initialized':bool(db.scalar(select(Account.id).limit(1))), 'usage':budget.status(db,user,s) if user else None}

@router.post('/register')
def register(payload:Registration,request:Request):
 require_accounts(request);factory=request.app.state.session_factory;now=int(time.time())
 with factory() as db:
  invite=db.scalar(select(RegistrationInvite).where(RegistrationInvite.token_hash==digest(payload.invite.strip())))
  if not invite or invite.revoked or invite.used_at or invite.expires_at<=now:problem(400,'INVITE_INVALID','邀请码无效或已使用，请联系管理员')
  password_hash=PH.hash(payload.password)
  consumed=db.execute(update(RegistrationInvite).where(RegistrationInvite.id==invite.id,RegistrationInvite.used_at.is_(None),RegistrationInvite.revoked.is_(False),RegistrationInvite.expires_at>now).values(used_at=now))
  if not consumed.rowcount:problem(400,'INVITE_INVALID','邀请码无效或已使用，请联系管理员')
  if invite.is_admin and db.scalar(select(Account.id).limit(1)):problem(400,'INVITE_INVALID','管理员初始化已完成')
  owner=invite.bind_owner_id
  if not owner:
   record=Owner(id=secrets.token_hex(16),name=payload.username);db.add(record);db.flush();owner=record.id
   # Immutable shipped templates, never another person's possibly edited word banks.
   from ownwords.book_targets import index_book
   for bank in json.loads((ROOT/'apps/api/migrations/data/0006_wordbanks.json').read_text()):
    book=WordBank(owner_id=owner,name=bank['name'],words=bank['words'],builtin=True,client_request_id=bank['id'])
    db.add(book)
    index_book(db,book)
  user=Account(owner_id=owner,username=payload.username,password_hash=password_hash,is_admin=invite.is_admin,active=True,daily_limit=request.app.state.settings.auth_daily_ai_calls,created_at=now)
  db.add(user)
  try:db.flush()
  except IntegrityError:
   db.rollback();problem(409,'USERNAME_UNAVAILABLE','用户名已被使用，请换一个')
  invite.used_by=user.id
  return new_session(db,user,request)

@router.post('/login')
def login(payload:Credentials,request:Request):
 require_accounts(request)
 with request.app.state.session_factory() as db:
  user=db.scalar(select(Account).where(Account.username==payload.username))
  try:valid=PH.verify(user.password_hash if user else DUMMY,payload.password)
  except (VerificationError,InvalidHashError):valid=False
  if not valid or not user or not user.active:problem(401,'LOGIN_FAILED','用户名或密码不正确')
  if PH.check_needs_rehash(user.password_hash):user.password_hash=PH.hash(payload.password)
  return new_session(db,user,request)

@router.post('/logout')
def logout(request:Request):
 require_accounts(request)
 with request.app.state.session_factory() as db:
  db.execute(delete(LoginSession).where(LoginSession.token_hash==request_session_hash(request)));db.commit()
 if request.state.ios_app:return {'ok':True}
 response=JSONResponse({'ok':True});response.delete_cookie(cookie(request),path='/',secure=request.url.scheme=='https',httponly=True,samesite='strict');return response

@router.post('/password')
def change_password(payload:PasswordChange,request:Request):
 require_accounts(request)
 with request.app.state.session_factory() as db:
  user=db.get(Account,request.state.user.id)
  try:valid=PH.verify(user.password_hash,payload.old_password)
  except (VerificationError,InvalidHashError):valid=False
  if not valid:problem(400,'PASSWORD_INCORRECT','当前密码不正确')
  user.password_hash=PH.hash(payload.new_password)
  db.execute(delete(LoginSession).where(LoginSession.account_id==user.id))
  db.execute(delete(PasswordReset).where(PasswordReset.account_id==user.id))
  return new_session(db,user,request)

@router.post('/reset')
def reset(payload:Reset,request:Request):
 require_accounts(request);now=int(time.time())
 with request.app.state.session_factory() as db:
  changed=db.execute(update(PasswordReset).where(PasswordReset.token_hash==digest(payload.token.strip()),PasswordReset.used.is_(False),PasswordReset.expires_at>now).values(used=True))
  token=db.get(PasswordReset,digest(payload.token.strip()))
  user=db.get(Account,token.account_id) if token else None
  if not changed.rowcount or not user or user.username!=payload.username or not user.active:problem(400,'RESET_INVALID','重置码无效或已过期')
  user.password_hash=PH.hash(payload.password);db.execute(delete(LoginSession).where(LoginSession.account_id==user.id));db.commit()
 return {'ok':True}

def issue_invite(db,days=7,bootstrap=False):
 token=secrets.token_urlsafe(32);now=int(time.time())
 if bootstrap:
  if db.scalar(select(Account.id).limit(1)):raise ValueError('管理员已初始化')
  db.execute(update(RegistrationInvite).where(RegistrationInvite.is_admin.is_(True)).values(revoked=True))
 item=RegistrationInvite(token_hash=digest(token),is_admin=bootstrap,bind_owner_id=OWNER_ID if bootstrap else None,expires_at=now+days*86400,revoked=False,created_at=now)
 db.add(item);db.commit();return {'id':item.id,'token':token,'expires_at':item.expires_at}

def reset_token(db,user):
 db.execute(delete(PasswordReset).where(PasswordReset.account_id==user.id));token=secrets.token_urlsafe(32)
 db.add(PasswordReset(token_hash=digest(token),account_id=user.id,expires_at=int(time.time())+600,used=False));db.commit();return {'token':token,'expires_in':600}

@admin_router.get('/users')
def users(request:Request):
 require_admin(request);require_accounts(request)
 with request.app.state.session_factory() as db:
  return {'items':[{**public(u),'usage':budget.status(db,u,request.app.state.settings)} for u in db.scalars(select(Account).order_by(Account.created_at))], 'site':{'day':budget.today(),'tokens':(row.tokens if (row:=db.get(UsageDay,('site',budget.today()))) else 0),'limit':request.app.state.settings.ai_daily_token_budget}}

@admin_router.post('/invites')
def invite(payload:InviteInput,request:Request):
 require_admin(request);require_accounts(request)
 with request.app.state.session_factory() as db:return issue_invite(db,payload.days)

@admin_router.get('/invites')
def invites(request:Request):
 require_admin(request);require_accounts(request)
 with request.app.state.session_factory() as db:
  return {'items':[{'id':i.id,'expires_at':i.expires_at,'used':i.used_at is not None,'revoked':i.revoked} for i in db.scalars(select(RegistrationInvite).order_by(RegistrationInvite.created_at.desc()).limit(100))]}

@admin_router.delete('/invites/{id}')
def revoke_invite(id:str,request:Request):
 require_admin(request);require_accounts(request)
 with request.app.state.session_factory() as db:
  db.execute(update(RegistrationInvite).where(RegistrationInvite.id==id).values(revoked=True));db.commit()
 return {'ok':True}

@admin_router.put('/users/{id}')
def change_user(id:str,payload:UserChange,request:Request):
 require_admin(request);require_accounts(request)
 with request.app.state.session_factory() as db:
  user=db.get(Account,id)
  if not user:problem(404,'NOT_FOUND','账号不存在')
  if id==request.state.user.id and not payload.active:problem(409,'ADMIN_REQUIRED','不能停用当前管理员')
  user.active=payload.active;user.daily_limit=payload.daily_limit
  if not user.active:db.execute(delete(LoginSession).where(LoginSession.account_id==id))
  db.commit();return public(user)

@admin_router.post('/users/{id}/reset')
def admin_reset(id:str,request:Request):
 require_admin(request);require_accounts(request)
 with request.app.state.session_factory() as db:
  user=db.get(Account,id)
  if not user:problem(404,'NOT_FOUND','账号不存在')
  return reset_token(db,user)

def main():
 parser=argparse.ArgumentParser();parser.add_argument('action',choices=['bootstrap-invite','invite','reset-token','revoke-sessions']);parser.add_argument('--username');args=parser.parse_args()
 settings=get_settings()
 if not settings.auth_enabled:raise SystemExit('请先设置 AUTH_ENABLED=true，并在迁移后重启服务；该命令不会修改当前运行配置。')
 engine=make_engine(settings)
 try:
  with sessions(engine)() as db:
   if args.action=='revoke-sessions':
    db.execute(delete(LoginSession));db.commit();print('全部账号会话已撤销');return
   if args.action=='reset-token':
    user=db.scalar(select(Account).where(Account.username==(args.username or '').lower()))
    if not user:raise SystemExit('账号不存在')
    result=reset_token(db,user)
   else:result=issue_invite(db,bootstrap=args.action=='bootstrap-invite')
   print(json.dumps(result,ensure_ascii=False))
 finally:engine.dispose()
if __name__=='__main__':main()
