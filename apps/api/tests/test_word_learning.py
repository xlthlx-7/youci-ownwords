from datetime import UTC, datetime, timedelta
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from ownwords.models import AudioAsset, Expression, Job, PracticeRecord, TrainingAttempt, TrainingUnit, Word
from test_foundation import payload
from test_ios_accounts import ios_client
from test_accounts import PASSWORD, client, register


EXPRESSIONS = '/api/v1/expressions'
LEARNING = '/api/v1/wordbanks/builtin-work/learning'
PERSONAL = '/api/v1/wordbanks/unassigned/learning'


def save(web, **updates):
    response = web.post(EXPRESSIONS, json={**payload(), **updates})
    assert response.status_code == 201, response.text
    return response.json()


def detail(web, word='take ownership', path=LEARNING):
    response = web.get(path + '/detail', params={'word': word})
    assert response.status_code == 200, response.text
    return response.json()


def seed_records(app, expression, position, stages_and_days):
    with app.state.session_factory.begin() as db:
        unit = db.scalar(select(TrainingUnit).where(TrainingUnit.expression_id == expression['id'],
            TrainingUnit.kind == 'sentence', TrainingUnit.position == position))
        for stage, day in stages_and_days:
            completed = datetime(2026, 1, 1, 9, tzinfo=UTC) + timedelta(days=day)
            attempt = TrainingAttempt(owner_id=unit.owner_id, client_request_id=str(uuid4()), unit_id=unit.id,
                                       focus='scene', stage=stage, status='succeeded', completed_at=completed)
            db.add(attempt)
            db.flush()
            db.add(PracticeRecord(attempt_id=attempt.id, expression_id=expression['id'], unit_id=unit.id,
                                  stage=stage, eligible=True, completed_at=completed))


def test_learning_lists_all_modes_with_search_filter_sort_and_matched_question_answer(app):
    with TestClient(app) as web:
        assert detail(web)['status'] == 'unlearned'
        from_word = save(web, source='word', word_bank_id='builtin-work', bank_word='take ownership')
        from_scene = save(web, source='scene', scenes=['工作 / 项目'], sentences=[
            {'en': 'We should take ownership of the incident.', 'zh': '我们应当承担事故处理。'},
            {'en': 'The report is ready.', 'zh': '报告已完成。'},
        ])
        from_custom = save(web, source='custom', scenes=[], words=['take ownership', 'an uncatalogued phrase'])
        with app.state.session_factory.begin() as db:
            unit = db.scalar(select(TrainingUnit).where(TrainingUnit.expression_id == from_scene['id'],
                TrainingUnit.kind == 'sentence', TrainingUnit.position == 0))
            unit.cues = {**unit.cues, 'question_en': 'What should your team do?'}
        word = detail(web, 'TAKE OWNERSHIP')
        assert word['status'] == 'learning' and word['saved_count'] == 3
        linked = {item['source']: item for item in word['expressions']}
        assert linked['word']['id'] == from_word['id'] and linked['custom']['id'] == from_custom['id']
        assert linked['scene']['matched_sentence_ids'] == [from_scene['sentences'][0]['id']]
        assert linked['scene']['sentences'][0]['question_en'] == 'What should your team do?'
        assert linked['scene']['scenes'][0]['name'] == '工作 / 项目'
        assert detail(web, 'an uncatalogued phrase', PERSONAL)['saved_count'] == 1
        assert web.get(PERSONAL).json()['word_count'] == 1

        row = web.get(LEARNING, params={'status': 'learning', 'q': word['meaning']}).json()
        assert row['total'] == 1 and row['items'][0]['text'] == 'take ownership'
        first = web.get(LEARNING, params={'status': 'unlearned', 'sort': 'az', 'limit': 1}).json()
        second = web.get(LEARNING, params={'status': 'unlearned', 'sort': 'az', 'limit': 1, 'offset': 1}).json()
        assert first['total'] == second['total'] and first['items'][0]['text'] < second['items'][0]['text']


def test_only_linked_sentence_level_three_earns_learning_and_delete_snapshots_legacy_progress(app):
    with TestClient(app) as web:
        expression = save(web, source='scene', scenes=[], words=['take ownership', 'an uncatalogued phrase'], sentences=[
            {'en': 'We should take ownership of the incident.', 'zh': '我们应当承担事故处理。'},
            {'en': 'The report contains an uncatalogued phrase.', 'zh': '报告里有个词组。'},
        ])
        seed_records(app, expression, 1, [(1, 0), (4, 0), (4, 1)])
        assert detail(web)['status'] == 'learning'
        assert detail(web, 'an uncatalogued phrase', PERSONAL)['status'] == 'learned'
        seed_records(app, expression, 0, [(1, 0), (4, 0), (4, 0)])
        assert detail(web)['status'] == 'learning'
        seed_records(app, expression, 0, [(4, 1)])
        # Simulate migrated practice records that have reached level 3 without ever saving a word state.
        with app.state.session_factory() as db:
            assert all(word.learned_at is None for word in db.scalars(select(Word)))

        path = EXPRESSIONS + '/' + expression['id']
        assert web.delete(path).status_code == 204
        assert web.delete(path).status_code == 204
        assert web.get(path).status_code == 404
        assert web.get(path + '/practice').status_code == 404
        assert expression['id'] not in [item['expression_id'] for item in web.get('/api/v1/practice/queue').json()['items']]
        row = detail(web)
        assert row['status'] == 'learned' and row['saved_count'] == 0 and row['expressions'] == []
        personal = detail(web, 'an uncatalogued phrase', PERSONAL)
        assert personal['status'] == 'learned' and personal['saved_count'] == 0
        with app.state.session_factory() as db:
            assert db.get(Expression, expression['id']).deleted_at is not None
            assert db.scalar(select(func.count()).select_from(PracticeRecord)) == 7

        master = LEARNING + '/mastery'
        assert web.put(master, json={'word': 'take ownership', 'mastered': True}).json()['status'] == 'mastered'
        assert web.put(master, json={'word': 'take ownership', 'mastered': False}).json()['status'] == 'learned'


def test_ios_deletes_only_owned_unclassified_material_and_keeps_recording(ios_server):
    browser = client(ios_server)
    register(ios_server, browser, 'admin', True)
    other = client(ios_server)
    register(ios_server, other, 'learner')
    phone = ios_client(ios_server)
    login = phone.post('/api/v1/auth/login', json={'username': 'admin', 'password': PASSWORD})
    phone.headers['Authorization'] = 'Bearer ' + login.json()['session_token']

    unclassified = save(browser, scenes=[])
    named = save(browser, scenes=['未归类'])
    foreign = save(other, scenes=[])
    unclassified_rows = phone.get(EXPRESSIONS, params={'unclassified': True}).json()
    assert [item['id'] for item in unclassified_rows['items']] == [unclassified['id']]
    assert phone.get('/api/v1/scenes').json()['unclassified_count'] == 1
    assert phone.delete(EXPRESSIONS + '/' + foreign['id']).status_code == 404

    path = EXPRESSIONS + '/' + unclassified['id']
    practice = phone.get(path + '/practice').json()
    response = phone.post('/api/v1/practice/attempts', json={'unit_id': practice['units'][0]['id'],
        'stage': 1, 'client_request_id': str(uuid4())})
    attempt_id = response.json()['id']
    # A queued Web upload remains protected when the same owner deletes via iOS.
    response = browser.post('/api/v1/transcriptions', data={'attempt_id': attempt_id, 'upload_key': str(uuid4())},
                          files={'audio': ('a.webm', b'\x1aE\xdf\xa3' + b'\0' * 100)})
    assert response.status_code == 202, response.text
    job_id, audio_id = response.json()['job_id'], response.json()['audio_id']

    assert phone.delete(path).status_code == 204
    assert phone.get('/api/v1/training/attempts/' + attempt_id).status_code == 404
    assert phone.get('/api/v1/jobs/' + job_id).status_code == 404
    assert phone.get('/api/v1/audio/' + audio_id).status_code == 404
    assert phone.get(EXPRESSIONS + '/' + named['id']).status_code == 200
    assert phone.get(EXPRESSIONS, params={'unclassified': True}).json()['total'] == 0
    assert phone.get('/api/v1/scenes').json()['unclassified_count'] == 0
    with ios_server.state.session_factory() as db:
        assert db.get(Job, job_id).error_code == 'MATERIAL_DELETED'
        asset = db.get(AudioAsset, audio_id)
        assert ios_server.state.settings.storage_root.joinpath(asset.storage_key).is_file()
        assert db.get(TrainingAttempt, attempt_id)
