from uuid import uuid4
from fastapi.testclient import TestClient
from test_ai import ControlledProvider, material as proposal, body
from test_library import material


def test_banks_import_queue_save_and_duplicate_recovery(app):
    with TestClient(app) as c:
        banks=c.get('/api/v1/wordbanks').json()['items']
        assert {'职场常用词组','日常实用表达','四级核心精选','六级进阶精选','雅思话题精选','商务英语精选'}=={b['name'] for b in banks}
        detail=c.get('/api/v1/wordbanks/builtin-work').json()
        assert detail['next_word']['text']=='take ownership'
        assert detail['next_word']['saved_count']==0
        payload={**material(), 'source':'word','words':['take ownership'], 'word_bank_id':'builtin-work','bank_word':'take ownership','memory_anchor':'那次主动整理交接清单。'}
        first=c.post('/api/v1/expressions',json=payload)
        assert first.status_code==201,first.text
        assert c.post('/api/v1/expressions',json=payload).json()['id']==first.json()['id']
        detail=c.get('/api/v1/wordbanks/builtin-work?after=take%20ownership').json()
        assert detail['next_word']['text']=='follow up'
        assert detail['words'][0]['saved_count']==1
        assert c.get('/api/v1/expressions',params={'q':'交接清单'}).json()['total']==1
        custom={'name':'自己的词库','words':[{'text':'resilience','meaning':'韧性'}],'client_request_id':str(uuid4())}
        result=c.post('/api/v1/wordbanks',json=custom)
        assert result.status_code==201
        assert c.post('/api/v1/wordbanks',json=custom).json()==result.json()
        assert c.get('/api/v1/wordbanks/'+result.json()['id']).json()['words'][0]['meaning']=='韧性'
        custom['words'].append({'text':'RESILIENCE','meaning':'韧性'})
        assert c.post('/api/v1/wordbanks',json=custom).status_code==422
        assert c.post('/api/v1/expressions',json={**payload,'client_request_id':str(uuid4()),'bank_word':'missing'}).status_code==422
        assert c.get('/api/v1/wordbanks/missing').status_code==404


def test_short_anchor_without_scene_or_task(app):
    generated=proposal();generated['material']['memory_anchor']='上次交接没人管，我整理清单并明确负责人。'
    provider=ControlledProvider(generated);app.state.text_provider=provider
    with TestClient(app) as c:
        payload=body('word',scene='',task='')
        result=c.post('/api/v1/ai/anchor',json=payload)
        assert result.status_code==200,result.text
        assert result.json()['material']['memory_anchor']
        assert c.post('/api/v1/ai/anchor',json=payload).json()==result.json()
        assert provider.calls==1
        assert c.post('/api/v1/ai/anchor',json=body('word',messages=[])).status_code==422
        bad=proposal();bad['material']['memory_anchor']=''
        app.state.text_provider=ControlledProvider(bad)
        assert c.post('/api/v1/ai/anchor',json=body('word')).status_code==502


def test_flatten_legacy_scenes_keeps_ids_and_materials(tmp_path):
    from alembic import command
    from alembic.config import Config
    from ownwords.config import Settings, ROOT
    from ownwords.db import make_engine
    from ownwords.main import create_app
    from sqlalchemy import text
    settings=Settings(_env_file=None,storage_root=tmp_path,database_url='',text_api_key='',stt_api_key='')
    config=Config(str(ROOT/'apps/api/alembic.ini'));config.attributes['settings']=settings
    command.upgrade(config,'0004_tags')
    engine=make_engine(settings)
    with engine.begin() as db:
        db.execute(text("INSERT INTO scenes (id,owner_id,name,normalized_name) VALUES ('s1','local-owner','工作 / 项目 / 问题','工作 / 项目 / 问题')"))
        db.execute(text("INSERT INTO scenes (id,owner_id,name,normalized_name) VALUES ('s2','local-owner','工作 / 项目 · 问题','工作 / 项目 · 问题')"))
        db.execute(text("INSERT INTO expressions (id,owner_id,client_request_id,request_hash,title,source,task,original_text,revision,created_at,updated_at) VALUES ('legacy','local-owner','legacy-request','hash','旧材料','custom','','',1,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)"))
        db.execute(text("INSERT INTO expression_scenes (expression_id,scene_id) VALUES ('legacy','s1')"))
    engine.dispose();command.upgrade(config,'head')
    application=create_app(settings)
    with TestClient(application) as c:
        item=c.get('/api/v1/expressions/legacy').json()
        assert item['scenes'][0]['id']=='s1'
        assert len(item['scenes'][0]['name'].split(' / '))==2
        assert item['revision']==2 and item['memory_anchor']==''
        assert len({s['name'] for s in c.get('/api/v1/scenes').json()['items']})==2


def test_expanded_banks_have_valid_distinct_words_and_can_be_practiced(app):
    from ownwords.wordbanks import BankWord
    with TestClient(app) as c:
        banks=c.get('/api/v1/wordbanks').json()['items']
        assert sum(b['word_count'] for b in banks)==416
        for key in ['cet4','cet6','ielts','business']:
            detail=c.get('/api/v1/wordbanks/builtin-'+key).json()
            assert detail['word_count']==100 and len(detail['words'])==100
            assert len({w['text'].casefold() for w in detail['words']})==100
            assert detail['description'] and all(w['question'].strip() for w in detail['words'])
            for word in detail['words']:
                BankWord.model_validate({k:v for k,v in word.items() if k!='saved_count'})
            word=detail['next_word']['text']
            saved=c.post('/api/v1/expressions',json={**material(),'source':'word','word_bank_id':detail['id'],'bank_word':word,'words':[word]})
            assert saved.status_code==201,saved.text
            refreshed=c.get('/api/v1/wordbanks/'+detail['id']).json()
            assert refreshed['words'][0]['saved_count']==1
            assert refreshed['next_word']['text']!=word


def test_management_copy_edit_conflict_and_preserve_expressions(app):
    with TestClient(app) as c:
        preset=c.get('/api/v1/wordbanks/builtin-work').json()
        body={'name':'我的副本','words':preset['words'],'client_request_id':str(uuid4())}
        body['words']=[{k:v for k,v in w.items() if k!='saved_count'} for w in body['words']]
        assert c.put('/api/v1/wordbanks/builtin-work',json={**body,'version':preset['version']}).status_code==403
        copied=c.post('/api/v1/wordbanks',json=body);assert copied.status_code==201
        id=copied.json()['id'];path='/api/v1/wordbanks/'+id
        saved=c.post('/api/v1/expressions',json={**material(),'source':'word','words':['take ownership'],'word_bank_id':id,'bank_word':'take ownership'})
        assert saved.status_code==201
        old=c.get(path).json()
        change={**body,'name':'改名词库','words':[{'text':'clarify','meaning':'澄清'}],'version':old['version']}
        updated=c.put(path,json=change);assert updated.status_code==200,updated.text
        assert c.put(path,json=change).status_code==200  # same write retry is safe
        assert c.put(path,json={**change,'name':'过期修改'}).status_code==409
        assert c.get('/api/v1/expressions/'+saved.json()['id']).json()['bank_word']=='take ownership'
        fresh=c.get(path).json()
        assert c.put(path,json={**change,'version':fresh['version'],'words':[]}).status_code==200
        assert c.get(path).json()['next_word'] is None
        assert c.get('/api/v1/wordbanks/builtin-work').json()['words']==preset['words']
