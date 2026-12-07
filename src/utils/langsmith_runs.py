"""Read runs back from LangSmith through the SmithDB (v2) runs API.

LangSmith deprecated ``Client.list_runs`` and ``Client.read_run`` with its SmithDB
migration: from 2026-12-08 a rising share of calls to the old endpoints return 410, and on
2027-01-31 they stop. The replacements, ``client.runs.query`` and ``client.runs.retrieve``,
differ in four ways that every caller in this repo would otherwise have to repeat:

- they take a project **id**, not a project name (``read_project`` still resolves names);
- they page with ``page_size`` and a cursor, not ``limit``;
- they return only the fields named in ``selects`` (a bare query returns just ``id``);
- in langsmith 0.10.x the ``runs`` resource is async-only (an ``AsyncPaginator``).

This module hides all four. ``aquery_runs`` is the async form for callers already inside an
event loop (the eval runners); ``query_runs`` is the sync form (the web backfill's worker
thread, the runners' sync leaderboard helpers): it runs the query on a fresh client inside
one short-lived loop, in a helper thread if the caller is already inside a loop, so an httpx
pool is never shared across loops or left to close after its loop has gone.

Trace ingestion, datasets, ``aevaluate`` and feedback are not part of the deprecation and
keep using the ``Client`` methods they always did.
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import inspect
from typing import Any, Sequence

# Everything the runners and the web layer read off a root run. Tokens are included so a
# post-run analysis can sum them without a second call.
DEFAULT_SELECTS: tuple[str, ...] = (
    "ID", "NAME", "RUN_TYPE", "STATUS", "START_TIME", "END_TIME", "ERROR",
    "INPUTS", "OUTPUTS", "TRACE_ID", "EXTRA",
    "PROMPT_TOKENS", "COMPLETION_TOKENS", "TOTAL_TOKENS",
)
_PAGE_SIZE = 100


def project_id_for(client: Any, project_name: str) -> str:
    """Resolve a project (experiment) name to the id the v2 endpoints require."""
    return str(client.read_project(project_name=project_name).id)


async def aquery_runs(
    client: Any,
    *,
    project_id: str,
    is_root: bool | None = True,
    filter: str | None = None,  # noqa: A002 - mirrors the LangSmith parameter name
    run_type: str | None = None,
    trace_id: str | None = None,
    limit: int | None = None,
    selects: Sequence[str] = DEFAULT_SELECTS,
) -> list[Any]:
    """Runs of one project via ``client.runs.query``, auto-paginated, capped at ``limit``."""
    kw: dict[str, Any] = {
        "project_ids": [str(project_id)],
        "selects": list(selects),
        "page_size": min(limit, _PAGE_SIZE) if limit else _PAGE_SIZE,
    }
    if is_root is not None:
        kw["is_root"] = is_root
    if filter:
        kw["filter"] = filter
    if run_type:
        kw["run_type"] = run_type
    if trace_id:
        kw["trace_id"] = str(trace_id)
    out: list[Any] = []
    async for run in client.runs.query(**kw):
        out.append(run)
        if limit and len(out) >= limit:
            break
    return out


async def _aclose_v2(client: Any) -> None:
    """Shut the v2 resource's httpx pool while its loop is still open (quietly if absent)."""
    api = getattr(client, "_langsmith_api", None)
    close = getattr(api, "close", None)
    if close is None:
        return
    try:
        result = close()
        if inspect.isawaitable(result):
            await result
    except Exception:  # noqa: BLE001 - closing is best effort
        pass


def query_runs(
    client: Any,
    *,
    project_name: str | None = None,
    project_id: str | None = None,
    **kw: Any,
) -> list[Any]:
    """Sync form of :func:`aquery_runs`; accepts a project name or id.

    The name is resolved on the caller's client (a plain sync call). The query itself runs
    on a fresh ``Client`` that lives and dies inside one event loop, so the caller's client
    is never bound to a loop it did not create and no pool outlives its loop. Outside an
    event loop that loop is run here; inside one it runs in a helper thread.
    """
    if project_id is None:
        if not project_name:
            raise ValueError("query_runs needs project_name or project_id")
        project_id = project_id_for(client, project_name)

    cfg = {"api_key": getattr(client, "api_key", None), "api_url": getattr(client, "api_url", None)}

    async def _on_fresh_client() -> list[Any]:
        from langsmith import Client

        fresh = Client(**cfg)
        try:
            return await aquery_runs(fresh, project_id=project_id, **kw)
        finally:
            await _aclose_v2(fresh)
            close = getattr(fresh, "close", None)
            if close is not None:
                try:
                    close()
                except Exception:  # noqa: BLE001
                    pass

    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(_on_fresh_client())
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, _on_fresh_client()).result()


async def aretrieve_run(client: Any, run_id: str, *, project_id: str, selects: Sequence[str] = DEFAULT_SELECTS) -> Any:
    """One run via ``client.runs.retrieve`` (needs the project id; returns only ``selects``)."""
    return await client.runs.retrieve(str(run_id), project_id=str(project_id), selects=list(selects))
