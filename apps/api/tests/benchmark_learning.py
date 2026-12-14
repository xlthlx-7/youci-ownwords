"""Local v3.1 benchmark. Run from apps/api with PYTHONPATH=. .venv/bin/python tests/benchmark_learning.py."""

from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from uuid import uuid4

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import event

from benchmark_v3_library import seed
from ownwords.config import ROOT, Settings
from ownwords.main import create_app


def benchmark(root):
    config = Config(str(ROOT / "apps/api/alembic.ini"))
    settings = Settings(
        _env_file=None, storage_root=root, database_url="", auth_enabled=False,
        v3_links_enabled=True, v3_review_enabled=True, v3_groups_enabled=True, v3_link_owners="",
        v31_learning_enabled=True,
    )
    config.attributes["settings"] = settings
    command.upgrade(config, "head")
    app = create_app(settings)
    with TestClient(app) as web:
        def create(path, **payload):
            return web.post("/api/v1/" + path, json=dict(client_request_id=str(uuid4()), **payload)).raise_for_status().json()

        rows = [dict(text=f"word{i}", meaning="词义") for i in range(10000)]
        bid = create("wordbanks", words=rows, name="万词")["id"]
        statements = []
        event.listen(app.state.engine, "before_cursor_execute", lambda *args: statements.append(args[2]))
        for n in [0, 2000]:
            if n:
                with app.state.session_factory.begin() as db:
                    seed(db)
            for path in [f"wordbanks/{bid}/entries?limit=20", f"wordbanks/{bid}/entries?status=pending", "review/home"]:
                times = []
                for i in range(31):
                    statements.clear()
                    start = perf_counter()
                    response = web.get("/api/v1/" + path).raise_for_status()
                    times.append((perf_counter()-start)*1000)
                if path == "review/home":
                    bank = next(b for b in response.json()["banks"] if b["id"] == bid)
                    assert bank["covered"] == n and bank["pending"] == n*2
                    assert len(response.content)<51200
                print(n, path, len(statements), "SQL", len(response.content), "bytes", "P95", round(sorted(times[1:])[28], 2), "ms", flush=True)
            if web.get("/api/v1/system").json()["capabilities"].get("learning_groups"):
                for order in ("ordered", "random"):
                    times = []
                    for i in range(31):
                        start = perf_counter()
                        group = create("learning/groups", bank_id=bid, order=order)["group"]
                        times.append((perf_counter()-start)*1000)
                        assert group["total"] == 5
                        create("learning/groups/"+group["id"]+"/end", revision=group["revision"])
                    print(n, order, "P95", round(sorted(times[1:])[28], 2), "ms", flush=True)


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        benchmark(Path(folder))
