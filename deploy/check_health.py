"""Local privileged-agent health probe; never prints credentials or creates a pairing code."""
import json,time,urllib.request
from ownwords.config import get_settings
from ownwords.mobile_access import read_access,issue_session,COOKIE
s=get_settings().model_copy(update={'mobile_access_profile':'server'})
a=read_access(s)
r=urllib.request.Request('http://127.0.0.1:8000/health/ready',headers={'Host':a['hosts'][0],'X-Forwarded-Proto':'https','Cookie':COOKIE+'='+issue_session(a['secret'],time.time())})
with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(r,timeout=8) as response:
 data=json.load(response)
 if data.get('database')!='ready' or not data.get('worker_running'):raise SystemExit('Database or worker not ready')
print('Database and worker ready')
