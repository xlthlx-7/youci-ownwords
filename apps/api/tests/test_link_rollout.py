from concurrent.futures import ThreadPoolExecutor
from datetime import date
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, select, text

from ownwords.models import (
    AudioAsset,
    Scene,
    Sentence,
    WordBank,
    TrainingUnit,
    ExpressionScene,
    ExpressionWord,
    Expression,
    LinkExample,
    PracticeRecord,
    ProgressInitialization,
    SceneChunkLink,
    TrainingProgress,
    Word,
)
from test_accounts import client, register
from test_scene_links import URL, count, sample
from test_training import setup, start, transcribe, evaluate

LINKS = '/api/v1/links'
BANKS = '/api/v1/wordbanks'


@pytest.fixture
def web(app):
    app.state.settings.v3_links_enabled = True
    return TestClient(app)


def batch_item():
    data = sample()
    del data['client_request_id']
    return dict(data, source='custom')


def action(link, verb):
    return dict(action=verb, expected_revision=link['revision'], client_request_id=str(uuid4()))


def test_three_sources_and_two_projections(app, web):
    first = web.post(URL, json=sample()).json()
    link = first['confirmed_links'][0]
    scene = web.post(URL, json=dict(sample(), source='scene')).json()
    assert scene['confirmed_links'][0]['link_id'] == link['link_id']
    batch = dict(items=[batch_item()], client_request_id=str(uuid4()))
    saved = web.post(URL + '/batch', json=batch)
    assert saved.status_code == 201, saved.text
    assert saved.json()['items'][0]['link_summary'] == dict(created=0, reused=1, examples_added=1)
    assert web.post(URL + '/batch', json=batch).json()['items'][0]['id'] == saved.json()['items'][0]['id']
    batch['items'][0]['confirmed_links'][0]['intent_zh'] = '另一项'
    assert web.post(URL + '/batch', json=batch).status_code == 409
    by_scene = web.get(LINKS, params={'scene_path': '下班'}).json()
    assert by_scene['total'] == 1
    row = by_scene['items'][0]
    assert row['id'] == link['link_id'] and row['example_count'] == 3
    assert web.get(LINKS, params={'word_id': row['word_id']}).json() == by_scene
    assert web.get(LINKS, params={'scene_id': row['scene_id']}).json() == by_scene
    assert web.get(LINKS, params={'scene_path': '下班', 'direct': True}).json()['total'] == 0
    assert web.get(LINKS, params={'scene_path': '周末'}).json()['total'] == 0
    detail = web.get(LINKS + '/' + row['id'], params={'limit': 2}).json()
    assert len(detail['examples']) == 2 and detail['examples'][0]['memory_anchor'] == '小区'
    with app.state.session_factory() as db:
        assert count(db, SceneChunkLink) == 1 and count(db, LinkExample) == 3


def test_atomic_batch_error_and_200_sentences_without_selection(app, web):
    item = batch_item()
    bad = batch_item()
    bad['confirmed_links'][0]['quote'] = 'wrong'
    body = dict(items=[item, bad], client_request_id=str(uuid4()))
    assert web.post(URL + '/batch', json=body).status_code == 422
    with app.state.session_factory() as db:
        assert count(db, Expression) == count(db, SceneChunkLink) == 0
    del item['confirmed_links']
    item['sentences'] *= 100
    assert web.post(URL + '/batch', json=dict(body, items=[item, item])).status_code == 201
    assert web.get(LINKS).json()['total'] == 0
    assert web.get(URL).json()['total'] == 2


def test_actions_preserve_dates_and_reject_missing_examples(app, web):
    item = web.post(URL, json=sample()).json()
    key = item['confirmed_links'][0]['link_id']
    url = LINKS + '/' + key
    with app.state.session_factory.begin() as db:
        link = db.get(SceneChunkLink, key)
        link.status, link.due_on, link.interval_days = 'active', date(2027, 1, 1), 7
    row = web.get(url).json()
    request = action(row, 'pause')
    paused = web.post(url + '/actions', json=request).json()
    assert paused['status'] == 'paused' and paused['due_on'] == '2027-01-01'
    assert web.post(url + '/actions', json=request).json() == paused
    assert web.post(url + '/actions', json=action(row, 'pause')).status_code == 409
    assert web.get(LINKS, params={'status': 'paused'}).json()['total'] == 1
    resumed = web.post(url + '/actions', json=action(paused, 'resume')).json()
    assert resumed['status'] == 'active' and resumed['due_on'] == paused['due_on']
    web.delete(URL + '/' + item['id'])
    empty = web.get(url).json()
    assert empty['example_count'] == 0 and empty['status'] == 'paused'
    assert (
        web.post(url + '/actions', json=action(empty, 'resume')).json()['detail']['code']
        == 'EXAMPLE_REQUIRED'
    )
    web.post(URL, json=sample())
    assert web.post(url + '/actions', json=action(empty, 'resume')).json()['status'] == 'active'


def test_cross_user_list_and_actions(app, web):
    app.state.settings.auth_enabled = True
    app.state.settings.app_allowed_origins = 'https://testserver'
    a, b = client(app), client(app)
    register(app, a, 'admin', True)
    register(app, b, 'learner')
    a.post(URL, json=sample())
    row = a.get(LINKS).json()['items'][0]
    assert b.get(LINKS, params={'word_id': row['word_id']}).json()['total'] == 0
    assert b.get(LINKS + '/' + row['id']).status_code == 404
    assert b.post(LINKS + '/' + row['id'] + '/actions', json=action(row, 'pause')).status_code == 404
    assert b.get(LINKS, params={'scene_id': row['scene_id']}).status_code == 404


def test_switch_excludes_old_scores_and_does_not_write_them(app):
    c = TestClient(app)
    saved, data = setup(app, c)
    attempt = start(c, data)
    evaluate(app, c, attempt, transcribe(app, c, attempt))
    with app.state.session_factory.begin() as db:
        assert count(db, PracticeRecord) == count(db, TrainingProgress) == 1
        db.scalar(select(Word)).mastered = True

    def snapshot():
        # Compare actual content, including IDs and references, not just row counts.
        with app.state.session_factory() as db:
            return {
                model.__tablename__: db.execute(
                    select(model.__table__).order_by(*model.__table__.primary_key)
                ).all()
                for model in (
                    WordBank,
                    Scene,
                    Word,
                    Expression,
                    Sentence,
                    ExpressionScene,
                    ExpressionWord,
                    TrainingUnit,
                    AudioAsset,
                )
            }

    before = snapshot()
    assert before[AudioAsset.__tablename__] and before[WordBank.__tablename__]
    app.state.settings.v3_links_enabled = True
    with ThreadPoolExecutor(2) as pool:
        assert all(r.status_code == 200 for r in pool.map(lambda _: c.get('/api/v1/system'), range(2)))
    assert snapshot() == before
    current = c.get(URL + '/' + saved['id']).json()
    assert current['practice_summary'] is None and current['training_summary'] == []
    assert current['memory_anchor'] == saved['memory_anchor']
    new = c.get(URL + '/' + saved['id'] + '/training').json()
    assert new['progress'] == new['attempts'] == [] and new['units'][0]['practice_summary'] is None
    assert all('summary' not in item for item in c.get('/api/v1/practice/queue').json()['items'])
    assert (
        c.put(
            BANKS + '/builtin-work/learning/mastery', json={'word': 'take ownership', 'mastered': True}
        ).status_code
        == 409
    )
    attempt = start(c, new)
    result = evaluate(app, c, attempt, transcribe(app, c, attempt))
    assert result['feedback'] and result['mastery'] is None
    with app.state.session_factory() as db:
        assert count(db, PracticeRecord) == count(db, TrainingProgress) == 1
        assert count(db, ProgressInitialization) == 1
        assert not db.execute(text('PRAGMA foreign_key_check')).all()


def test_bank_boundaries_incremental_import_and_summary(app, web):
    entries = [dict(text=f'word{i}', meaning='短语') for i in range(9999)]
    data = dict(name='万词', client_request_id=str(uuid4()), words=entries)
    response = web.post(BANKS, json=data)
    assert response.status_code == 201, response.text[:200]
    bank = response.json()
    url = BANKS + '/' + bank['id']
    payload = dict(
        version=bank['version'],
        client_request_id=str(uuid4()),
        words=[dict(text=' WORD1 ', meaning='重复'), dict(text='unwind', meaning='解开')],
    )
    preview = web.post(url + '/import', json=dict(payload, preview=True)).json()
    assert (preview['total'], preview['added'], preview['duplicate']) == (10000, 1, 1)
    assert web.get(url, params={'compact': True}).json()['word_count'] == 9999
    result = web.post(url + '/import', json=payload).json()
    assert result['word_count'] == 10000
    assert web.post(url + '/import', json=payload).json() == result
    assert web.post(url + '/import', json=dict(payload, client_request_id=str(uuid4()))).status_code == 409
    payload.update(version=result['version'], client_request_id=str(uuid4()))
    payload['words'].append(dict(text='extra', meaning='额外'))
    error = web.post(url + '/import', json=payload)
    assert error.status_code == 422 and error.json()['detail']['excess'] == 1
    full = entries + payload['words'][1:]
    assert web.post(BANKS, json=dict(data, words=full)).status_code == 422
    assert web.put(url, json=dict(data, version=result['version'], words=full)).status_code == 422
    assert web.post(BANKS + '/builtin-work/import', json=payload).status_code == 403
    compact = web.get(url, params={'compact': True, 'target': 'unwind'})
    assert (
        len(compact.content) < 51200
        and len(compact.json()['words']) == 1
        and compact.json()['version'] == result['version']
    )
    web.post(URL, json=sample())
    statements = []

    def observe(*args):
        statements.append(args[2])

    event.listen(app.state.engine, 'before_cursor_execute', observe)
    try:
        page = web.get(url + '/entries', params={'sort': 'az'}).json()
        assert len(page['items']) == 20 and page['total'] == 10000 and len(statements) <= 8
    finally:
        event.remove(app.state.engine, 'before_cursor_execute', observe)
    query = web.get(url + '/learning', params={'q': '放松', 'status': 'pending'}).json()
    (row,) = query['items']
    assert row['link_counts'] == {'pending': 1} and 'status' not in row
    assert web.get(url + '/entries', params={'status': 'unlinked'}).json()['total'] == 9999
    assert web.get(url + '/learning/detail', params={'word': 'unwind'}).json()['link_count'] == 1
    assert web.put(url, json=dict(data, version=result['version'], words=[])).status_code == 200
    loose = web.get(BANKS + '/unassigned/entries', params={'status': 'pending', 'sort': 'newest'}).json()
    assert loose['items'][0]['text'] == 'unwind' and loose['items'][0]['link_count'] == 1


def test_copy_full_bank_and_race_for_last_slot(web):
    words = [dict(text=f'item{i}', meaning='术语') for i in range(10000)]
    data = dict(name='原库', client_request_id=str(uuid4()), words=words)
    original = web.post(BANKS, json=data).raise_for_status().json()
    source = web.get(BANKS + '/' + original['id']).json()
    editable = [{k: w[k] for k in ('text', 'meaning', 'question')} for w in source['words']]
    copy = (
        web.post(BANKS, json=dict(name='副本', client_request_id=str(uuid4()), words=editable))
        .raise_for_status()
        .json()
    )
    assert copy['id'] != original['id'] and copy['word_count'] == 10000
    url = BANKS + '/' + copy['id']
    version = (
        web.put(url, json=dict(data, name='副本', words=words[:-1], version=copy['version']))
        .raise_for_status()
        .json()['version']
    )

    def add(word):
        return web.post(
            url + '/import',
            json=dict(
                version=version, client_request_id=str(uuid4()), words=[dict(text=word, meaning='最后一条')]
            ),
        )

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(add, ['apple', 'orange']))
    assert sorted(r.status_code for r in results) == [200, 409]
    final = web.get(url).json()['words']
    assert (
        len(final) == 10000
        and final[:-1] == source['words'][:-1]
        and final[-1]['text'] in ('apple', 'orange')
    )
    assert web.get(BANKS + '/' + original['id']).json() == source


def test_keyword_feedback_no_longer_settles_sentence(app, web):
    from test_ai import material
    from test_keyword_feedback import start_recorded_attempt

    spoken = 'I can take ownership!'
    attempt, path, url, job = start_recorded_attempt(app, web, material()['material'], spoken)
    response = web.post(
        url,
        json=dict(client_request_id=str(uuid4()), answer=spoken, transcription_job_id=job, automatic=True),
    )
    assert response.status_code == 200, response.text
    result = web.get('/api/v1/training/attempts/' + attempt['id']).json()
    assert result['feedback']['keywords'] and 'counts_toward_practice' not in result['feedback']
    assert result['mastery'] is None and web.get(path).json()['progress'] == []
    with app.state.session_factory() as db:
        assert count(db, PracticeRecord) == count(db, TrainingProgress) == count(db, SceneChunkLink) == 0


def test_new_bank_preview_uses_same_casefold_as_save(web):
    words = [dict(text=' Straße ', meaning='甲'), dict(text='STRASSE', meaning='乙')]
    preview = web.post(BANKS + '/import/preview', json={'words': words}).raise_for_status().json()
    assert preview['duplicate'] == 1 and preview['added'] == preview['total'] == 1
    saved = (
        web.post(BANKS, json=dict(name='非英语', words=words, client_request_id=str(uuid4())))
        .raise_for_status()
        .json()
    )
    assert saved['word_count'] == 1
    assert (
        web.get(BANKS + '/' + saved['id'] + '/entries', params={'q': 'STRASSE'}).json()['items'][0]['meaning']
        == '甲'
    )
