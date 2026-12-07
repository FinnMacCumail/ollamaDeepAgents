"""Unit tests for src.utils.langsmith_runs: the shim over LangSmith's v2 runs API.

A fake client stands in for langsmith.Client: `runs.query` returns an async iterator and
records the keyword arguments it was called with, so the tests check the translation
(project id, page_size, selects, limit) without touching the network.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from src.utils import langsmith_runs as L


class _FakeRuns:
    def __init__(self, n: int):
        self.n = n
        self.calls: list[dict] = []

    def query(self, **kw):
        self.calls.append(kw)

        async def gen():
            for i in range(self.n):
                yield SimpleNamespace(id=f"run-{i}", **{k.lower(): None for k in kw["selects"] if k != "ID"})

        return gen()


class _FakeClient:
    api_key = "k"
    api_url = "https://example.invalid"

    def __init__(self, n: int = 3):
        self.runs = _FakeRuns(n)

    def read_project(self, project_name: str):
        return SimpleNamespace(id=f"pid-for-{project_name}", name=project_name)


def test_aquery_translates_name_free_call_to_project_ids_and_selects():
    c = _FakeClient(3)
    runs = asyncio.run(L.aquery_runs(c, project_id="p1", filter='eq(a, "b")', run_type="tool"))
    assert [r.id for r in runs] == ["run-0", "run-1", "run-2"]
    kw = c.runs.calls[0]
    assert kw["project_ids"] == ["p1"]
    assert kw["is_root"] is True
    assert kw["filter"] == 'eq(a, "b")'
    assert kw["run_type"] == "tool"
    assert kw["page_size"] == 100
    assert set(kw["selects"]) == set(L.DEFAULT_SELECTS)
    assert "limit" not in kw and "project_name" not in kw


def test_aquery_limit_caps_results_and_page_size():
    c = _FakeClient(10)
    runs = asyncio.run(L.aquery_runs(c, project_id="p1", limit=4))
    assert len(runs) == 4
    assert c.runs.calls[0]["page_size"] == 4


@pytest.fixture
def fresh_clients(monkeypatch):
    """Capture every Client the sync form constructs for its own loop."""
    made: list[_FakeClient] = []

    class _Fresh(_FakeClient):
        def __init__(self, **cfg):
            super().__init__(5)
            self.cfg = cfg
            self.closed = False
            made.append(self)

        def close(self):
            self.closed = True

    import langsmith

    monkeypatch.setattr(langsmith, "Client", _Fresh)
    return made


def test_query_runs_resolves_the_name_on_the_caller_and_queries_on_a_fresh_client(fresh_clients):
    caller = _FakeClient(0)
    runs = L.query_runs(caller, project_name="exp-1", selects=("ID", "ERROR"))
    assert len(runs) == 5
    assert caller.runs.calls == []                                   # caller never bound to a loop
    fresh = fresh_clients[0]
    assert fresh.cfg == {"api_key": "k", "api_url": "https://example.invalid"}
    assert fresh.runs.calls[0]["project_ids"] == ["pid-for-exp-1"]   # resolved via caller.read_project
    assert fresh.runs.calls[0]["selects"] == ["ID", "ERROR"]
    assert fresh.closed                                              # pool shut inside its loop


def test_query_runs_requires_a_project():
    with pytest.raises(ValueError):
        L.query_runs(_FakeClient())


def test_query_runs_inside_a_running_loop_works_via_a_helper_thread(fresh_clients):
    caller = _FakeClient(0)

    async def inside_loop():
        return L.query_runs(caller, project_id="p9", limit=2)

    runs = asyncio.run(inside_loop())
    assert len(runs) == 2
    assert caller.runs.calls == []
    assert fresh_clients[0].runs.calls[0]["project_ids"] == ["p9"]


def test_aretrieve_passes_project_id_and_selects():
    seen = {}

    class _R:
        async def retrieve(self, run_id, **kw):
            seen.update(run_id=run_id, **kw)
            return SimpleNamespace(id=run_id)

    c = SimpleNamespace(runs=_R())
    r = asyncio.run(L.aretrieve_run(c, "r1", project_id="p1", selects=("ID", "OUTPUTS")))
    assert r.id == "r1"
    assert seen == {"run_id": "r1", "project_id": "p1", "selects": ["ID", "OUTPUTS"]}
