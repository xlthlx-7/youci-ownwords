import json,secrets,time,plistlib,subprocess
from fastapi.testclient import TestClient
from ownwords.mobile_access import install_mobile_access,write_access,read_access,issue_pairing,COOKIE,issue_session,session_valid
from ownwords.mobile import prepare

def setup(app):
 s=app.state.settings
 write_access(s,{'secret':secrets.token_urlsafe(48),'hosts':['testserver'],'origins':['https://testserver']})
 install_mobile_access(app,s)
 return s,TestClient(app,base_url='https://testserver')

def test_pair_gate_and_revoke(app):
 s,c=setup(app)
 assert c.get('/',follow_redirects=False).status_code==303
 assert c.get('/api/v1/service-settings').status_code==401
 assert c.get('/health/live').status_code==401
 code=issue_pairing(s)
 assert code not in (s.storage_root/'mobile/access.json').read_text()
 assert c.post('/mobile/pair',json={'code':code}).status_code==403
 r=c.post('/mobile/pair',json={'code':code},headers={'Origin':'https://testserver'})
 assert r.status_code==200
 assert all(x in r.headers['set-cookie'] for x in ('Secure','HttpOnly','SameSite=strict','Path=/'))
 assert c.get('/api/v1/system').status_code==200
 assert c.post('/mobile/pair',json={'code':code},headers={'Origin':'https://testserver'}).status_code==401
 data=read_access(s);data['secret']=secrets.token_urlsafe(48);write_access(s,data)
 assert c.get('/api/v1/system').status_code==401

def test_host_transport_throttle_and_payload(app):
 s,c=setup(app)
 assert c.get('http://testserver/api/v1/system').status_code==400
 assert c.get('https://evil.test/api/v1/system').status_code==403
 for _ in range(5):assert c.post('/mobile/pair',json={'code':'00000000'},headers={'Origin':'https://testserver'}).status_code==401
 assert c.post('/mobile/pair',json={'code':'00000000'},headers={'Origin':'https://testserver'}).status_code==429

def test_expiry_tamper_and_logout(app):
 s,c=setup(app);secret=read_access(s)['secret'];now=time.time()
 token=issue_session(secret,now)
 assert session_valid(secret,token,now)
 assert not session_valid(secret,token+'a',now)
 assert not session_valid(secret,token,now+31*86400)
 code=issue_pairing(s,now=now-601)
 assert c.post('/mobile/pair',json={'code':code},headers={'Origin':'https://testserver'}).status_code==401
 c.cookies.set(COOKIE,token)
 assert c.post('/mobile/logout',headers={'Origin':'https://testserver'}).status_code==200

def test_local_certificate_and_profile(app,tmp_path):
 s=app.state.settings;r=prepare(s,'192.168.1.20',8443,tmp_path/'export')
 pki=s.storage_root/'mobile/pki'
 subprocess.run(['openssl','verify','-CAfile',str(pki/'ca-cert.pem'),r['cert']],check=True,capture_output=True)
 cert=subprocess.run(['openssl','x509','-in',r['cert'],'-text','-noout'],check=True,capture_output=True,text=True).stdout
 assert 'IP Address:192.168.1.20' in cert and 'DNS:localhost' in cert
 profile=plistlib.loads(open(r['profile'],'rb').read())
 assert len(profile['PayloadContent'])==1
 assert profile['PayloadContent'][0]['PayloadType']=='com.apple.security.root'
 assert (pki/'ca-key.pem').stat().st_mode&0o777==0o600
 assert 'PRIVATE KEY' not in open(r['profile']).read()

def test_payload_limit_and_public_asset_boundary(app):
 s,c=setup(app)
 r=c.post('/mobile/pair',content=b'0'*257,headers={'Origin':'https://testserver'})
 assert r.status_code==401 and r.headers['cache-control']=='no-store'
 assert c.get('/data/mobile/access.json',follow_redirects=False).status_code==303
 assert c.get('/mobile/pki/ca-key.pem',follow_redirects=False).status_code==303
 assert c.get('/manifest.webmanifest').status_code in (200,404)
 assert c.get('/icon-192.png/../api/v1/system').status_code!=200
