"""Explicit opt-in live text verification, using only synthetic facts and an isolated DB."""
import json
import tempfile
import time
from pathlib import Path
from uuid import uuid4
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from ownwords.config import get_settings, ROOT
from ownwords.main import create_app


def main():
    settings=get_settings()
    if not settings.text_configured:
        print(json.dumps({'configured':False,'passed':False}));return
    with tempfile.TemporaryDirectory(prefix='ownwords-anchor-live-') as directory:
        isolated=settings.model_copy(update={'storage_root':Path(directory),'database_url':''})
        config=Config(str(ROOT/'apps/api/alembic.ini'));config.attributes['settings']=isolated
        command.upgrade(config,'head')
        app=create_app(isolated)
        with TestClient(app) as c:
            start=time.monotonic()
            response=c.post('/api/v1/ai/anchor',json={'client_request_id':str(uuid4()),'source':'word','target':'take ownership','scene':'','task':'','length':'sentence','original_text':'','messages':[
                {'role':'assistant','content':'有没有一件事，原本没人负责，后来你主动接了下来？'},
                {'role':'user','content':'这是联调使用的设想：一次项目交接没人负责，我会主动整理问题清单并请团队确认负责人。'}]})
            result=response.json()
            report={'synthetic_facts_only':True,'isolated_database':True,'status':response.status_code,'seconds':round(time.monotonic()-start,2),'passed':response.status_code==200 and result.get('status')=='ready'}
            if report['passed']:
                m=result['material'];report.update(sentence_count=len(m['sentences']),memory_anchor=m['memory_anchor'],scenes=m['scenes'])
                saved=c.post('/api/v1/expressions',json={**m,'source':'word','word_bank_id':'builtin-work','bank_word':'take ownership','client_request_id':str(uuid4())})
                report['saved']=saved.status_code==201
                report['passed']=report['passed'] and report['saved']
            else: report['error_code']=result.get('detail',{}).get('code','not_ready')
            (ROOT/'docs/validation/live-anchor.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
            print(json.dumps(report,ensure_ascii=False))

if __name__=='__main__': main()
