"""Explicit opt-in paid API validation using only synthetic facts and a temporary database.
Run from repo root with: uv run --project apps/api --locked python apps/api/tests/live_smoke.py
Never collected by pytest and never imported by the running app.
"""
from pathlib import Path
import json
import tempfile
import sys
from ownwords.providers.text import CloudTextProvider
from ownwords.ai import checked_result
from ownwords.ai_schemas import AiInput
from pydantic import ValidationError
import time
from uuid import uuid4
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from ownwords.config import Settings, ROOT
from ownwords.main import create_app


def main():
    configured = Settings()
    if not configured.text_configured:
        raise SystemExit('TEXT_NOT_CONFIGURED')
    report = {'model': configured.text_model, 'synthetic_input_only': True, 'checks': []}
    output = ROOT / 'docs/validation/m2-live-results.json'
    cached = {}
    if '--resume' in sys.argv and output.exists():
        old = json.loads(output.read_text())
        if old.get('model') == configured.text_model:
            cached = {x['check']:x for x in old['checks'] if (x['check'] in ('tasks','words','chat','chat_followup') or ('--scene-only' in sys.argv and x['check'] != 'scene_generation')) and x['http_status']==200}
    with tempfile.TemporaryDirectory(prefix='ownwords-live-') as location:
        settings = configured.model_copy(update={'storage_root': Path(location), 'database_url': ''})
        migration = Config(str(ROOT / 'apps/api/alembic.ini'))
        migration.attributes['settings'] = settings
        command.upgrade(migration, 'head')
        app = create_app(settings)
        class RecordingProvider(CloudTextProvider):
            last = None
            def complete(self, *args):
                self.last = super().complete(*args)
                return self.last
        provider = RecordingProvider(settings)
        app.state.text_provider = provider
        with TestClient(app) as client:
            def run(operation, payload, label=None):
                name = label or operation
                if name in cached:
                    report['checks'].append(cached[name])
                    print('Reused earlier validation: ' + name, flush=True)
                    return cached[name]['result']
                started = time.monotonic()
                response = client.post('/api/v1/ai/' + operation, json={'client_request_id': str(uuid4()), **payload})
                item = {'check': label or operation, 'http_status': response.status_code, 'seconds': round(time.monotonic()-started, 2)}
                if not response.is_success:
                    item['error'] = response.json().get('detail', {})
                    if provider.last is not None and item['error'].get('code') == 'TEXT_INVALID_RESULT':
                        try:
                            checked_result(operation, AiInput(client_request_id='diagnostic-request', **payload), provider.last)
                        except ValidationError as exc:
                            item['validation_errors'] = [{'loc':e['loc'],'msg':e['msg']} for e in exc.errors()]
                        except ValueError as exc:
                            item['validation_errors'] = [str(exc)]
                        item['invalid_result'] = provider.last
                    report['checks'].append(item)
                    output.write_text(json.dumps(report, ensure_ascii=False, indent=2))
                    print(json.dumps(item, ensure_ascii=False), flush=True)
                    raise SystemExit(1)
                result = response.json()
                item['result'] = result
                report['checks'].append(item)
                output.write_text(json.dumps(report, ensure_ascii=False, indent=2))
                print(json.dumps({k:v for k,v in item.items() if k!='result'}, ensure_ascii=False), flush=True)
                return result
            base = {'source':'word','scene':'求职面试','task':'介绍一次主动承担交接工作的经历','target':'take ownership','length':'paragraph','messages':[]}
            tasks = run('tasks', base)
            assert len(tasks['tasks']) == 3
            words = run('words', base)
            assert len(words['words']) == 3
            first = run('chat', base)
            messages = [{'role':'assistant','content':first['reply']},{'role':'user','content':'项目交接时，任务负责人不清楚。我主动整理待解决的问题，并和同事确认各自的分工。没有量化结果，不要添加数字或成功成果。'}]
            reply = run('chat', {**base,'messages':messages}, 'chat_followup')
            messages.append({'role':'assistant','content':reply['reply']})
            for source in ['word','scene']:
                data = run('generate', {**base,'source':source,'target':'take ownership' if source=='word' else '', 'messages':messages}, source+'_generation')
                assert data['status']=='ready', 'Concrete synthetic facts should allow generation'
                material = data['material']
                saved = client.post('/api/v1/expressions', json={**material,'source':source,'original_text':'Agent: '+first['reply']+'\nUser: '+messages[1]['content'],'client_request_id':str(uuid4())})
                assert saved.status_code == 201, 'Generated material failed save contract'
                assert saved.json()['learning_support']
            custom={'source':'custom','original_text':'我负责项目交接，整理了待解决问题，并与同事确认了分工。没有量化结果。','messages':[]}
            result=run('complete',custom,'custom_completion')
            assert result['status']=='ready', 'Concrete import should allow completion'
            saved=client.post('/api/v1/expressions',json={**result['material'],'source':'custom','original_text':custom['original_text'],'client_request_id':str(uuid4())})
            assert saved.status_code==201
            short=run('complete',{'source':'custom','original_text':'项目','messages':[]},'custom_clarification')
            assert short['status']=='needs_input', 'Ambiguous input must request clarification'
            conflict=run('complete',{'source':'custom','original_text':'I led a team of three people.\n我带领了一个十人团队。','messages':[]},'bilingual_conflict')
            assert conflict['status']=='needs_input', 'Conflicting facts must request clarification'
            report['saved_materials'] = client.get('/api/v1/library/stats').json()['expressions']
            report['passed'] = True
            output.write_text(json.dumps(report,ensure_ascii=False,indent=2))
            print('Live validation passed; temporary data only.',flush=True)

if __name__=='__main__':
    main()
