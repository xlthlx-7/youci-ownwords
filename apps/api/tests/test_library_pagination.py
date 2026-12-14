"""Exercise real API pagination against a temporary migrated SQLite database."""
from datetime import UTC, datetime
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import event, update
from test_library import material
from test_word_learning import seed_records

from ownwords.models import Expression


def test_expression_pages_break_time_ties_and_bound_queries(app):
    with TestClient(app) as client:
        ids = []
        for i in range(21):
            payload = dict(material(scenes=['工作 / 项目']), title=f'Item {i}')
            payload['sentences'] *= 3
            response = client.post('/api/v1/expressions', json=payload)
            assert response.status_code == 201
            ids.append(response.json()['id'])
        with app.state.session_factory.begin() as db:
            db.execute(update(Expression).values(updated_at=datetime(2026, 1, 1, tzinfo=UTC)))

        statements = []
        def capture(conn, cursor, sql, *args):
            if sql.lstrip().upper().startswith('SELECT'):
                statements.append(sql)

        def page(limit, offset, preview):
            statements.clear()
            result = client.get('/api/v1/expressions', params={
                'scene_path': '工作', 'limit': limit, 'offset': offset, 'preview': preview
            }).json()
            assert result['total'] == 21
            assert [row['id'] for row in result['items']] == sorted(ids, reverse=True)[offset:offset + limit]
            return result['items']

        event.listen(app.state.engine, 'before_cursor_execute', capture)
        try:
            first = page(1, 0, False)
            full_count = len(statements)
            assert page(20, 0, False)[0] == first[0]
            assert len(statements) == full_count <= 10
            previews = page(20, 0, True)
            assert len(statements) <= 5
            assert not any('practice_records' in sql or 'training_units' in sql for sql in statements)
            assert set(previews[0]) == {'id', 'title', 'revision', 'scenes', 'sentences'}
            assert previews[0]['revision'] == first[0]['revision']
            assert len(previews[0]['sentences']) == 3
            assert len(page(20, 20, True)) == 1
            assert not page(20, 40, True)
        finally:
            event.remove(app.state.engine, 'before_cursor_execute', capture)


def test_status_filters_before_paging_including_unrecorded_achievements(app):
    with TestClient(app) as client:
        entries = [{'text': w, 'meaning': '词义_%'} for w in ['zeta', 'alpha', 'Straße', 'delta']]
        bank = client.post('/api/v1/wordbanks', json={
            'name': 'Status', 'words': entries, 'client_request_id': str(uuid4())
        }).json()
        path = '/api/v1/wordbanks/' + bank['id'] + '/learning'
        for word in ['zeta', 'alpha', 'Straße']:
            saved = client.post('/api/v1/expressions', json=material(words=[word])).json()
            if word != 'alpha':
                seed_records(app, saved, 0, [(1, 0), (4, 0), (4, 1)])
        for offset, expected in enumerate(['Straße', 'zeta']):
            data = client.get(path, params={'status':'learned', 'sort':'az', 'offset':offset, 'limit':1}).json()
            assert data['total'] == 2 and data['items'][0]['text'] == expected
            assert data['items'][0]['saved_count'] == 1
        assert client.get(path, params={'status':'learning'}).json()['items'][0]['text'] == 'alpha'
        assert client.get(path, params={'status':'unlearned'}).json()['items'][0]['text'] == 'delta'
        assert client.get(path, params={'q':'STRASSE 词义_%'}).json()['total'] == 1
        assert client.get(path, params={'sort':'newest'}).json()['items'][-1]['text'] == 'delta'
        assert client.get(path, params={'sort':'oldest'}).json()['items'][0]['text'] == 'delta'
        assert client.get(path, params={'sort':'bank'}).json()['items'][0]['text'] == 'zeta'
        assert client.put(path + '/mastery', json={'word':'delta', 'mastered':True}).status_code == 200
        assert client.get(path, params={'status':'mastered'}).json()['total'] == 1
        assert client.get(path, params={'status':'unlearned'}).json()['total'] == 0


def test_collected_search_uses_displayed_meaning_and_personal_counts(app):
    with TestClient(app) as client:
        for name, meaning in [('A','其他释义'), ('B','正确_100%')]:
            bank = client.post('/api/v1/wordbanks', json={
                'name':name, 'words':[{'text':'Straße', 'meaning':meaning}], 'client_request_id':str(uuid4())
            }).json()
        client.post('/api/v1/expressions', json={
            **material(words=['Straße']), 'source':'word', 'bank_word':'Straße', 'word_bank_id':bank['id']
        }).raise_for_status()
        client.post('/api/v1/expressions', json=material(words=['apple extra', 'zebra extra'])).raise_for_status()
        def words(q):
            return client.get('/api/v1/words', params={'q':q, 'limit':1}).json()
        assert words('其他释义')['total'] == 0
        assert words('STRASSE 正确_100%')['total'] == 1
        assert words('%')['total'] == 1
        item = words('_')['items'][0]
        assert item['meaning'] == '正确_100%'
        assert client.get('/api/v1/words/' + item['id']).json()['learning_bank_id'] == bank['id']
        personal = client.get('/api/v1/wordbanks/unassigned/learning', params={'q':'zebra'}).json()
        assert personal['word_count'] == 2 and personal['total'] == 1
        assert personal['items'][0]['text'] == 'zebra extra'


def test_detail_pages_keep_full_status_when_earned_on_another_page(app):
    with TestClient(app) as client:
        old, recent = [client.post('/api/v1/expressions', json=material(words=['take ownership'])).json()
                       for _ in range(2)]
        seed_records(app, old, 0, [(1, 0), (4, 0), (4, 1)])
        path = '/api/v1/wordbanks/builtin-work/learning/detail'
        for offset, ids in enumerate([[recent['id']], [old['id']], []]):
            result = client.get(path, params={'word': 'take ownership', 'offset': offset, 'limit': 1}).json()
            assert result['saved_count'] == 2 and result['status'] == 'learned'
            assert [item['id'] for item in result['expressions']] == ids
