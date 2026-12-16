"""Opt-in local benchmark. Run from apps/api via PYTHONPATH=. .venv/bin/python tests/benchmark_v3_library.py."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from pathlib import Path
import resource
import sys
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import event, insert, text

from ownwords.config import ROOT, Settings
from ownwords.db import OWNER_ID
from ownwords.main import create_app
from ownwords.models import (
    ChunkSense,
    Expression,
    ExpressionScene,
    ExpressionWord,
    LinkExample,
    Scene,
    SceneChunkLink,
    SceneIntent,
    Sentence,
    TrainingUnit,
    Word,
)


def seed(db):
    def add(model, build, n=2000):
        db.execute(insert(model), [build(str(i)) for i in range(n)])

    owner = OWNER_ID
    add(Scene, lambda i: dict(id=i, owner_id=owner, name='场景' + i, normalized_name='场景' + i), 2)
    add(
        SceneIntent,
        lambda i: dict(id=i, owner_id=owner, scene_id=i, label_zh='情景', normalized_label='情景'),
        2,
    )
    add(Word, lambda i: dict(id=i, owner_id=owner, text='word' + i, normalized_text='word' + i))
    add(
        Expression,
        lambda i: dict(
            id=i, owner_id=owner, client_request_id=i, request_hash=i, title='材料' + i, source='custom'
        ),
    )
    add(Sentence, lambda i: dict(id=i, expression_id=i, position=0, en='word' + i, zh='词条'))
    add(
        TrainingUnit,
        lambda i: dict(
            id=i,
            owner_id=owner,
            expression_id=i,
            kind='sentence',
            position=0,
            en='word' + i,
            zh='词条',
            sentence_ids=[i],
            content_hash=i,
            cues={},
        ),
    )
    add(ExpressionWord, lambda i: dict(expression_id=i, word_id=i))
    add(ChunkSense, lambda i: dict(id=i, owner_id=owner, word_id=i, gloss_zh='词义', normalized_gloss='词义'))
    for scene in ('0', '1'):
        add(ExpressionScene, lambda i: dict(expression_id=i, scene_id=scene))
        add(
            SceneChunkLink,
            lambda i: dict(id=scene + '-' + i, owner_id=owner, scene_id=scene, intent_id=scene, sense_id=i),
        )
        add(
            LinkExample,
            lambda i: dict(
                owner_id=owner,
                link_id=scene + '-' + i,
                unit_id=i,
                quote='word' + i,
                start_char=0,
                end_char=len(i) + 4,
                verified_revision=1,
            ),
        )
    assert not db.execute(text('PRAGMA foreign_key_check')).all()


def benchmark(root):
    config = Config(str(ROOT / 'apps/api/alembic.ini'))
    settings = Settings(
        _env_file=None,
        storage_root=root,
        database_url='',
        auth_enabled=False,
        v3_links_enabled=True,
        v3_link_owners='',
    )
    config.attributes['settings'] = settings
    command.upgrade(config, 'head')
    app = create_app(settings)
    with TestClient(app) as c:
        c.get('/api/v1/system').raise_for_status()
        words = [dict(text='word' + str(i), meaning='词义' + str(i)) for i in range(10000)]
        bank = (
            c.post('/api/v1/wordbanks', json=dict(words=words, name='万条库', client_request_id='test-bank'))
            .raise_for_status()
            .json()
        )
        base = '/api/v1/wordbanks/' + bank['id']
        statements = []
        event.listen(
            app.state.engine, 'before_cursor_execute', lambda *args: statements.append((args[2], args[3]))
        )
        for size in (0, 2000):
            if size:
                with app.state.session_factory.begin() as db:
                    seed(db)
            for path in ('/entries?sort=az&limit=20', '/entries?status=pending&limit=20', '?compact=true'):
                c.get(base + path).raise_for_status()
                times = []
                for _ in range(30):
                    statements.clear()
                    start = perf_counter()
                    response = c.get(base + path).raise_for_status()
                    times.append(1000 * (perf_counter() - start))
                rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (
                    1024**2 if sys.platform == 'darwin' else 1024
                )
                print(
                    size,
                    path,
                    len(statements),
                    'SQL',
                    len(response.content),
                    'bytes',
                    f'median {median(times):.1f} ms, P95 {sorted(times)[28]:.1f} ms, process peak RSS {rss:.1f} MiB',
                    flush=True,
                )
                if '/entries' in path and response.json()['items']:
                    statement, params = next(
                        (sql, args) for sql, args in statements if 'json_each' in sql and 'LIMIT' in sql
                    )
                    with app.state.engine.connect() as conn:
                        plan = conn.exec_driver_sql('EXPLAIN QUERY PLAN ' + statement, params)
                        print(' | '.join(row[-1] for row in plan), flush=True)

        check_last_slot(c, app.state.engine, words[:-1])


def check_last_slot(client, engine, words):
    bank = (
        client.post(
            '/api/v1/wordbanks', json=dict(name='并发导入', client_request_id='race-create', words=words)
        )
        .raise_for_status()
        .json()
    )
    barrier = Barrier(2)
    waits = []

    @event.listens_for(engine, 'before_cursor_execute')
    def begin(conn, cursor, statement, params, context, many):
        if statement == 'BEGIN IMMEDIATE':
            context.lock_start = perf_counter()

    @event.listens_for(engine, 'after_cursor_execute')
    def finish(conn, cursor, statement, params, context, many):
        if statement == 'BEGIN IMMEDIATE':
            waits.append((perf_counter() - context.lock_start) * 1000)

    def request(word):
        barrier.wait(timeout=5)
        return client.post(
            '/api/v1/wordbanks/' + bank['id'] + '/import',
            json=dict(
                version=bank['version'],
                client_request_id='last-slot-' + word,
                words=[dict(text=word, meaning='测试')],
            ),
        ).status_code

    with ThreadPoolExecutor(2) as pool:
        statuses = sorted(pool.map(request, ['first', 'second']))
    print('Last slot', statuses, 'BEGIN IMMEDIATE (ms)', [round(value, 2) for value in sorted(waits)])
    assert statuses == [200, 409] and len(waits) == 2


if __name__ == '__main__':
    with TemporaryDirectory() as root:
        benchmark(Path(root))
