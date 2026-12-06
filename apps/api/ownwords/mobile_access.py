"""Personal HTTPS entry point: one-time pairing and signed HttpOnly sessions."""
from collections import defaultdict,deque
from contextlib import contextmanager
from pathlib import Path
from threading import Lock
import fcntl,hashlib,hmac,json,os,secrets,tempfile,time
from fastapi import Request
from fastapi.responses import FileResponse,JSONResponse,RedirectResponse
from ownwords.config import Settings

COOKIE='__Host-ownwords_session'
SESSION_SECONDS=30*24*3600

def directory(settings:Settings):return settings.storage_root/({'tailscale':'mobile-tailscale','server':'server-access'}.get(settings.mobile_access_profile,'mobile'))
def access_path(settings:Settings):return directory(settings)/'access.json'

def read_access(settings:Settings):
    data=json.loads(access_path(settings).read_text())
    if len(data['secret'])<40 or not data['origins'] or not data['hosts']:raise ValueError('Invalid mobile access configuration')
    return data

def write_access(settings:Settings,data):
    path=directory(settings);path.mkdir(parents=True,exist_ok=True);path.chmod(0o700)
    fd,name=tempfile.mkstemp(prefix='.access-',dir=path)
    try:
        with os.fdopen(fd,'w') as f:json.dump(data,f);f.flush();os.fsync(f.fileno())
        os.chmod(name,0o600);os.replace(name,access_path(settings))
    finally:Path(name).unlink(missing_ok=True)

@contextmanager
def access_lock(settings:Settings):
    path=directory(settings);path.mkdir(parents=True,exist_ok=True);path.chmod(0o700)
    fd=os.open(path/'.access.lock',os.O_RDWR|os.O_CREAT,0o600)
    with os.fdopen(fd,'a') as f:
        fcntl.flock(f,fcntl.LOCK_EX)
        yield

def code_hash(secret,code):return hmac.new(secret.encode(),code.encode(),hashlib.sha256).hexdigest()

def issue_pairing(settings:Settings,now=None):
    now=int(time.time() if now is None else now);code=f'{secrets.randbelow(100_000_000):08d}'
    with access_lock(settings):
        data=read_access(settings);data['pairing_hash']=code_hash(data['secret'],code);data['pairing_expires']=now+600
        write_access(settings,data)
    return code

def issue_session(secret,now):
    payload=f'{int(now)+SESSION_SECONDS}.{secrets.token_hex(16)}'
    return payload+'.'+hmac.new(secret.encode(),payload.encode(),hashlib.sha256).hexdigest()

def session_valid(secret,token,now):
    try:
        expiry,nonce,signature=token.split('.')
        payload=expiry+'.'+nonce
        return len(nonce)==32 and int(expiry)>now and int(expiry)<=now+SESSION_SECONDS+60 and hmac.compare_digest(signature,hmac.new(secret.encode(),payload.encode(),hashlib.sha256).hexdigest())
    except (ValueError,AttributeError):return False

class PairingLimiter:
    def __init__(self):self.attempts=defaultdict(deque);self.total=deque();self.lock=Lock()
    def allow(self,ip,now):
        with self.lock:
            for q in [self.total,*self.attempts.values()]:
                while q and q[0]<=now-60:q.popleft()
            self.attempts=defaultdict(deque,{k:v for k,v in self.attempts.items() if v})
            if len(self.total)>=30 or len(self.attempts[ip])>=5:return False
            self.total.append(now);self.attempts[ip].append(now);return True

def error(code,message,status):return JSONResponse({'detail':{'code':code,'message':message}},status_code=status,headers={'Cache-Control':'no-store'})

def install_mobile_access(app,settings:Settings):
    limiter=PairingLimiter()
    @app.middleware('http')
    async def protect(request:Request,call_next):
        try:data=read_access(settings)
        except (OSError,ValueError,KeyError,TypeError):return error('MOBILE_NOT_READY','手机入口尚未准备好，请在电脑上重新运行手机启动命令。',503)
        if settings.mobile_access_profile=='tailscale' and request.headers.get('tailscale-funnel-request'):
            return error('PRIVATE_NETWORK_REQUIRED','此入口仅供 Tailscale 私有网络访问。',403)
        if request.url.scheme!='https':return error('HTTPS_REQUIRED','手机入口仅接受 HTTPS。',400)
        if request.url.hostname not in data['hosts']:return error('HOST_REJECTED','此访问地址未获授权。',403)
        origin=request.headers.get('origin')
        if request.method not in ('GET','HEAD','OPTIONS') and origin not in data['origins']:
            return error('ORIGIN_REJECTED','此页面来源未获准访问手机服务。',403)
        path=request.url.path
        authenticated=session_valid(data['secret'],request.cookies.get(COOKIE,''),time.time())
        if path=='/mobile/login' and request.method=='GET':
            if settings.mobile_access_profile in ('tailscale','server'):
                from fastapi.responses import HTMLResponse
                text=Path(__file__).with_name('mobile_login.html').read_text()
                text=text.replace('npm run mobile:pair','npm run remote:pair').replace('手机与电脑连接同一 Wi-Fi','两端 Tailscale 保持连接')
                if settings.mobile_access_profile=='server':
                    text=text.replace('npm run remote:pair','sudo ownwords-admin pair').replace('连接你的电脑','连接你的有词').replace('在电脑上生成','在服务器上生成').replace('在电脑终端运行','在服务器终端运行').replace('电脑需保持开机，两端 Tailscale 保持连接。','通过个人服务器继续练习。').replace('配对码不正确','配对码不正确')
                response=HTMLResponse(text)
            else:response=FileResponse(Path(__file__).with_name('mobile_login.html'),media_type='text/html')
        elif path=='/mobile/pair' and request.method=='POST':
            if not limiter.allow(request.client.host if request.client else 'unknown',time.monotonic()):
                response=error('PAIRING_RATE_LIMIT','尝试次数较多，请一分钟后再试。',429);response.headers['Retry-After']='60'
            else:
                try:
                    raw=b''
                    async for chunk in request.stream():
                        raw+=chunk
                        if len(raw)>256:raise ValueError()
                    payload=json.loads(raw);code=payload['code'].replace(' ','').replace('-','')
                    if len(code)!=8 or not code.isascii() or not code.isdigit():raise ValueError()
                except (ValueError,KeyError,TypeError,AttributeError):return error('PAIRING_FAILED','配对码不正确或已过期，请在电脑上生成新配对码。',401)
                with access_lock(settings):
                    current=read_access(settings)
                    if current.get('pairing_expires',0)<=time.time() or not current.get('pairing_hash') or not hmac.compare_digest(current['pairing_hash'],code_hash(current['secret'],code)):
                        return error('PAIRING_FAILED','配对码不正确或已过期，请在电脑上生成新配对码。',401)
                    current['pairing_hash']='';current['pairing_expires']=0;write_access(settings,current)
                    token=issue_session(current['secret'],time.time())
                response=JSONResponse({'ok':True,'redirect':'/'})
                response.set_cookie(COOKIE,token,max_age=SESSION_SECONDS,path='/',secure=True,httponly=True,samesite='strict')
        elif path=='/mobile/logout' and request.method=='POST' and authenticated:
            response=JSONResponse({'ok':True});response.delete_cookie(COOKIE,path='/',secure=True,httponly=True,samesite='strict')
        elif path in ('/manifest.webmanifest','/youci.svg','/icon-192.png','/icon-512.png','/apple-touch-icon.png') and request.method in ('GET','HEAD'):
            public=Path(__file__).resolve().parents[2]/'web'/'dist'/path.lstrip('/')
            response=FileResponse(public) if public.is_file() else error('NOT_FOUND','文件不存在。',404)
        elif not authenticated:
            if path.startswith(('/api/','/health/')) or request.method not in ('GET','HEAD'):
                response=error('AUTH_REQUIRED','请先使用电脑上的一次性配对码登录。',401)
            else:response=RedirectResponse('/mobile/login',status_code=303)
        else:
            response=await call_next(request)
        response.headers['Cache-Control']='no-store'
        response.headers['X-Content-Type-Options']='nosniff'
        response.headers['Referrer-Policy']='same-origin'
        response.headers['Permissions-Policy']='microphone=(self), camera=(), geolocation=()'
        response.headers['Content-Security-Policy']="frame-ancestors 'none'"
        return response

def create_mobile_app(profile='lan'):
    from ownwords.config import get_settings
    from ownwords.main import create_app
    base=get_settings().model_copy(update={'mobile_access_profile':profile});data=read_access(base)
    settings=base.model_copy(update={'app_allowed_origins':','.join(data['origins'])})
    app=create_app(settings);app.state.mobile_access_enabled=True
    if not settings.auth_enabled:install_mobile_access(app,settings)
    return app

def create_tailscale_app():
    return create_mobile_app('tailscale')

def create_server_app():
    return create_mobile_app('server')
