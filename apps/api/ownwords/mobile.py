"""Local-only phone setup. Never installs a root into an OS trust store."""
import argparse,hashlib,ipaddress,json,os,plistlib,re,secrets,shutil,socket,subprocess,sys
from pathlib import Path
from uuid import uuid4
from ownwords.config import get_settings,ROOT
from ownwords.mobile_access import directory,access_lock,read_access,write_access,issue_pairing

def lan_address():
    if sys.platform=='darwin':
        for name in ('en0','en1'):
            result=subprocess.run(['/usr/sbin/ipconfig','getifaddr',name],capture_output=True,text=True)
            if result.returncode==0 and result.stdout.strip():return result.stdout.strip()
    for result in socket.getaddrinfo(socket.gethostname(),None,socket.AF_INET):
        ip=result[4][0]
        if ipaddress.ip_address(ip).is_private and not ip.startswith('127.'):return ip
    raise ValueError('没有找到 Wi-Fi 地址，请指定 --host 电脑的局域网 IPv4 地址。')

def prepare(settings,host,port,export_root=None):
    ip=ipaddress.ip_address(host)
    networks=('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16')
    if ip.version!=4 or not any(ip in ipaddress.ip_network(n) for n in networks):
        raise ValueError('第一阶段仅支持局域网私有 IPv4 地址。')
    if not 1024<=port<=65535:raise ValueError('手机端口应在 1024～65535 之间。')
    openssl=shutil.which('openssl')
    if not openssl:raise ValueError('请先安装 OpenSSL。')
    root=directory(settings);root.mkdir(parents=True,exist_ok=True);root.chmod(0o700)
    pki=root/'pki';pki.mkdir(exist_ok=True);pki.chmod(0o700)
    ca_key=pki/'ca-key.pem';ca_cert=pki/'ca-cert.pem'
    def run(*args):subprocess.run([openssl,*map(str,args)],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    old_mask=os.umask(0o077)
    try:
        if ca_key.exists()!=ca_cert.exists():raise ValueError('本地根证书与私钥不完整，请先检查 mobile/pki；不会自动覆盖。')
        if not ca_key.exists():
            cfg=pki/'ca.cnf';cfg.write_text('[req]\ndistinguished_name=dn\nx509_extensions=ext\nprompt=no\n[dn]\nCN=Youci Personal Local CA\n[ext]\nbasicConstraints=critical,CA:TRUE,pathlen:0\nkeyUsage=critical,keyCertSign,cRLSign\nsubjectKeyIdentifier=hash\n')
            run('genrsa','-out',ca_key,'3072')
            run('req','-new','-x509','-sha256','-days','3650','-key',ca_key,'-out',ca_cert,'-config',cfg)
        server_key=pki/'server-key.pem';server_cert=pki/'server-cert.pem';csr=pki/'server.csr'
        cfg=pki/'server.cnf';cfg.write_text(f'[req]\ndistinguished_name=dn\nprompt=no\n[dn]\nCN={host}\n[ext]\nbasicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature,keyEncipherment\nextendedKeyUsage=serverAuth\nsubjectAltName=IP:{host},IP:127.0.0.1,DNS:localhost\n')
        if not server_key.exists():run('genrsa','-out',server_key,'2048')
        run('req','-new','-sha256','-key',server_key,'-out',csr,'-config',cfg)
        run('x509','-req','-sha256','-days','365','-in',csr,'-CA',ca_cert,'-CAkey',ca_key,'-set_serial','0x'+secrets.token_hex(16),'-out',server_cert,'-extfile',cfg,'-extensions','ext')
        der=pki/'youci-local-ca.cer';run('x509','-in',ca_cert,'-outform','DER','-out',der)
        for path in pki.iterdir():path.chmod(0o600)
        origins=[f'https://{h}:{port}' for h in (host,'127.0.0.1','localhost')]
        with access_lock(settings):
            try:data=read_access(settings)
            except FileNotFoundError:data={'secret':secrets.token_urlsafe(48),'pairing_hash':'','pairing_expires':0}
            data.update(hosts=[host,'127.0.0.1','localhost'],origins=origins,port=port,address=origins[0])
            write_access(settings,data)
        export=Path(export_root) if export_root else ROOT/'outputs/mobile-setup'
        export.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(der,export/der.name)
        profile={'PayloadType':'Configuration','PayloadVersion':1,'PayloadIdentifier':'com.youci.local-ca',
            'PayloadUUID':str(uuid4()),'PayloadDisplayName':'有词 · 个人局域网证书',
            'PayloadDescription':'用于信任这台电脑的有词 HTTPS。仅在确认来源为自己的电脑后安装。',
            'PayloadContent':[{'PayloadType':'com.apple.security.root','PayloadVersion':1,
                'PayloadIdentifier':'com.youci.local-ca.root','PayloadUUID':str(uuid4()),
                'PayloadDisplayName':'Youci Personal Local CA','PayloadContent':der.read_bytes()}]}
        profile_path=export/'youci-local-ca.mobileconfig';profile_path.write_bytes(plistlib.dumps(profile))
    finally:os.umask(old_mask)
    return {'address':origins[0],'port':port,'cert':str(server_cert),'key':str(server_key),
        'profile':str(profile_path),'ca_sha256':hashlib.sha256(der.read_bytes()).hexdigest()}

def prepare_tailscale(settings,host,port):
    # Accept a single fully-qualified Tailscale hostname, never a URL or arbitrary proxy host.
    host=host.lower().rstrip('.')
    labels=host.split('.')
    if len(host)>253 or len(labels)<4 or labels[-2:]!=['ts','net'] or any(not re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?',label) for label in labels):
        raise ValueError('需要本机的完整 .ts.net 域名。')
    if not 1024<=port<=65535:raise ValueError('本地端口应在 1024～65535 之间。')
    settings=settings.model_copy(update={'mobile_access_profile':'tailscale'})
    with access_lock(settings):
        try:data=read_access(settings)
        except FileNotFoundError:data={'secret':secrets.token_urlsafe(48),'pairing_hash':'','pairing_expires':0}
        if data.get('hosts') and data['hosts']!=[host]:
            data.update(secret=secrets.token_urlsafe(48),pairing_hash='',pairing_expires=0)
        data.update(hosts=[host],origins=[f'https://{host}'],port=port,address=f'https://{host}')
        write_access(settings,data)
    return {'address':data['address'],'port':port}

def prepare_server(settings,host):
    ip=ipaddress.ip_address(host)
    if ip.version!=4 or not ip.is_global:raise ValueError('需要公网 IPv4 地址。')
    host=str(ip);settings=settings.model_copy(update={'mobile_access_profile':'server'})
    with access_lock(settings):
        try:data=read_access(settings)
        except FileNotFoundError:data={'secret':secrets.token_urlsafe(48),'pairing_hash':'','pairing_expires':0}
        if data.get('hosts') and data['hosts']!=[host]:data.update(secret=secrets.token_urlsafe(48),pairing_hash='',pairing_expires=0)
        data.update(hosts=[host],origins=[f'https://{host}'],address=f'https://{host}')
        write_access(settings,data)
    return {'address':data['address']}

def main():
    parser=argparse.ArgumentParser();parser.add_argument('command',choices=['prepare','pair','revoke','worker-status'])
    parser.add_argument('--host');parser.add_argument('--port',type=int,default=8443);parser.add_argument('--json',action='store_true');parser.add_argument('--tailscale',action='store_true');parser.add_argument('--server',action='store_true')
    args=parser.parse_args();s=get_settings()
    if args.tailscale:s=s.model_copy(update={'mobile_access_profile':'tailscale'})
    if args.server:s=s.model_copy(update={'mobile_access_profile':'server'})
    try:
        if args.command=='prepare':
            result=prepare_server(s,args.host or '') if args.server else prepare_tailscale(s,args.host or '',args.port) if args.tailscale else prepare(s,args.host or lan_address(),args.port)
            if args.json:print(json.dumps(result))
            elif args.server:print(f"个人服务器地址：{result['address']}")
            elif args.tailscale:print(f"手机地址：{result['address']}\n由 Tailscale Serve 提供 HTTPS，无需安装个人根证书。")
            else:print(f"手机地址：{result['address']}\n证书描述文件：{result['profile']}\n根证书 SHA-256：{result['ca_sha256']}\n尚未修改电脑或手机的证书信任设置。")
        elif args.command=='pair':
            code=issue_pairing(s)
            print(f'一次性配对码：{code[:4]} {code[4:]}\n10 分钟内有效，仅能使用一次。请勿分享给其他人。')
        elif args.command=='revoke':
            with access_lock(s):
                data=read_access(s);data.update(secret=secrets.token_urlsafe(48),pairing_hash='',pairing_expires=0);write_access(s,data)
            print('已撤销所有手机会话，请重新生成配对码。')
        else:
            from ownwords.worker import worker_alive
            raise SystemExit(0 if worker_alive(s) else 3)
    except (ValueError,OSError,subprocess.CalledProcessError):
        print('手机入口操作失败：请先运行对应的 mobile 或 remote 启动命令，并检查地址、端口及本地访问配置；不会自动修改系统信任。',file=sys.stderr)
        raise SystemExit(1)
if __name__=='__main__':main()
