# 2026-12-07: LangSmith SmithDB migration — two deprecated read calls replaced

**LangSmith is retiring the v1 run-read endpoints behind `Client.list_runs` and
`Client.read_run`; from 2026-12-08 a rising share of calls to them return 410 and on
2027-01-31 they stop. This repo used them in four places. A small shim over the v2 runs API
replaces all four; nothing else about how the project uses LangSmith changes.**

Code: `src/utils/langsmith_runs.py` (the shim), `src/web/tracing.py`, `tests/eval/run_matrix.py`,
`tests/eval/run_matrix_v5.py`, `tests/eval/run_matrix_v6.py` (the callers),
`tests/test_langsmith_runs.py` (6 unit tests on a fake client). Source: LangSmith's two
notification emails (25 Nov, 2 Dec 2026) and the SmithDB SDK migration guide.

## What SmithDB is, and why it is not a decision

SmithDB is the storage engine LangChain now runs under the hosted LangSmith service, replacing
ClickHouse (cloud roll-out May 2026). Traces sent today already land in it. The migration a
cloud user sees is only that the endpoints which *read runs back* changed shape: the new ones
want a project id on every query rather than a name, page by cursor, return only the fields
asked for, and in `langsmith` 0.10.x are exposed through an async-only resource. Nothing
moves, no key rotates, and trace ingestion, datasets, `aevaluate`, feedback and
`read_project` are not deprecated. The only place SmithDB is a real choice is self-hosting,
which this project does not do.

## What was affected here

| site | what it does | fix |
|---|---|---|
| `src/web/tracing.py` `list_thread_runs` | backfills trace links for web turns that ran before the web layer minted run ids (filter on `thread_id` metadata) | `query_runs(Client(), project_id=linker.project_id, filter=…, limit=…)`; the linker already held the project id |
| `tests/eval/run_matrix.py` `_experiment_was_quota_throttled`, `_find_complete_experiment` | post-run scan of root runs for 429 signatures; reuse check | `query_runs(client, project_name=…)` / `project_id=str(proj.id)` |
| `tests/eval/run_matrix_v5.py` `_leaderboard` | root runs of each experiment for the per-tier record | `query_runs(client, project_name=name)` |
| `tests/eval/run_matrix_v6.py` `_leaderboard` | same, categories instead of questions | same |

Not touched: `tests/eval/run_matrix_v3.py`, `run_matrix_v4.py`, `rescore_v4.py`,
`scripts/fetch_run_details.py` and `tests/manual/legacy-trace-tools/*` still call the old
methods. They are superseded runners and one-off analysis tools; they will start failing
intermittently from 8 December and fully on 31 January, and are left as-is deliberately.

## The shim

`query_runs(client, *, project_name | project_id, is_root=True, filter=None, run_type=None,
trace_id=None, limit=None, selects=DEFAULT_SELECTS)` resolves a name with `read_project` on
the caller's client, then runs `client.runs.query` on a **fresh** `Client` inside one
short-lived event loop (in a helper thread if the caller is already inside a loop) and closes
that client's pool before the loop ends. The fresh client matters: the v2 resource's httpx
pool belongs to the loop that first used it, and closing it after that loop is gone produces
`RuntimeError: Event loop is closed` on garbage collection, which the first draft did.
`aquery_runs` is the same for async callers; `aretrieve_run` wraps `runs.retrieve`, which
needs the project id too.

`DEFAULT_SELECTS` names everything the runners read (`ID, NAME, RUN_TYPE, STATUS, START_TIME,
END_TIME, ERROR, INPUTS, OUTPUTS, TRACE_ID, EXTRA` and the three token counts). A bare v2
query returns only `id`; the leaderboard's `r.inputs["question"]` and `r.error` depend on
asking.

## Verification

- Live, against the 90-run v6 baseline experiment: `query_runs` returns 90 roots from outside
  a loop, 90 from inside one, and `aquery_runs(run_type="tool")` returns 386 tool runs, the
  same counts the old `list_runs` gave on 2026-12-07 02:18 UTC. A thread-id-filtered query on
  the web project returns the same 9 turns the backfill needs.
- Unit: 6 new tests on a fake client (parameter translation, limit and page size, name
  resolution on the caller, fresh client and pool close, in-loop helper thread, retrieve);
  web tracing and web API tests unchanged and passing.
- End to end, the v6 smoke subset on the migrated runner (2026-12-07 18:03–18:10 UTC,
  `EVAL_SUBSET=2 EVAL_VARIANT=smithdb`, Strata, LangSmith
  `llamacpp-qwen3.8-flash-next-unsloth-ud-q4_k_xl-v6-smithdb-subset2-dd44ff70`): 6 of 6
  correct, completeness 1.0, 2.5 tool calls mean, 7 min 06 s; the leaderboard and the record
  `docs/traces/2026-12-07_netbox-benchmark-v6_smithdb-subset2.md` (six category rows, all
  scores present) were built entirely through `query_runs`. Run with
  `-W default::DeprecationWarning`: zero `list_runs`/`read_run` deprecation warnings; the only
  ones left are the SDK's own `ast.Str` notices.
- Full unit suite: 221 passed, 14 failed, the 14 being the known pre-existing Ollama,
  integration and recovery-count failures; none touch LangSmith.

## What to do before 31 January 2027

Nothing further for the live paths. If any of the superseded runners or legacy trace tools is
needed again, port its `list_runs`/`read_run` call to `query_runs`/`aretrieve_run` first. The
LangSmith page Settings → Deprecated API Usage shows whether the organisation's key still
hits a v1 endpoint; after this change the only remaining sources would be those tools.
