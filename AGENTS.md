# AGENTS.md — Engineering Conventions & Gotchas

Companion to [CLAUDE.md](CLAUDE.md). CLAUDE.md is the high-level project context; this file is
the engineering reference an agent (human or AI) needs before touching the code. When in doubt,
**verify against the code** — docs drift; the source is ground truth.

---

## 1. Repository map (what actually lives where)

| Path | Responsibility |
|---|---|
| `src/main.py` | CLI entry point. `python -m src.main` (interactive), `--batch`, `--model`, `--no-metrics`, `--skills-path`. |
| `src/agents/netbox_agent.py` | `NetBoxDeepAgent` factory, `NETBOX_SYSTEM_PROMPT`, the Workaround-B `HarnessProfile`, middleware assembly, skill loading. |
| `src/agents/ollama_config.py` | `create_ollama_model()` — `ChatOllama`, detects `:cloud` suffix (skips warm-up probe, disables local fallback). |
| `src/agents/llamacpp_config.py` | `create_llamacpp_model()` — OpenAI-compatible client for the llama.cpp backend. |
| `src/middleware/filter_recovery.py` | `FilterErrorRecoveryMiddleware`, `MetricsMiddleware`. |
| `src/middleware/metrics.py` | `QueryMetricsMiddleware`. |
| `src/tools/netbox_tools.py` | MCP client (`create_netbox_mcp_client`), `NetBoxToolWrapper`, `FilterValidator`, `VALID_SUFFIXES`. |
| `src/utils/config.py` | `OllamaConfig`, `NetBoxConfig`, `QueryMetrics`, `load_config()`, `load_netbox_config()`. |
| `src/skills/netbox-mcp-filters/` | `SKILL.md` (runtime, progressive disclosure) + `examples.md`. |
| `tests/eval/` | Model-matrix evaluation harness (dataset, evaluators, runner). |
| `tests/spike/` | QuickJS PTC verification spikes (reproducible). |
| `docs/development/` | Dated decision history + running index README. |

Files that do **not** exist (mentioned in old docs — don't reference them): `src/utils/metrics.py`,
`src/middleware/token_optimizer.py`, `src/skills/.../constraints.md`, `tests/results/`,
`verify_langsmith.py`, `test_connection.py`, `test_tool_direct.py`.

---

## 2. The NetBox MCP filter constraint (the load-bearing domain fact)

The NetBox MCP server accepts a **narrow** filter grammar. The `FilterValidator` in
`src/tools/netbox_tools.py` enforces it locally so the model gets a structured, recoverable
error instead of an opaque HTTP 400.

`VALID_SUFFIXES` (the MCP server's whitelist minus `in`, `regex`, `iregex`):
```
n, ic, nic, isw, nisw, iew, niew, ie, nie, empty, lt, lte, gt, gte
```
`regex`/`iregex` were dropped on 2026-10-20: NetBox 4.3.3 silently ignores them (the lookup
arrives in 4.3.5).

**Schema layers (2026-10-20).** After the hand rules, `validate_filter` checks every key
against the per-endpoint parameter list of NetBox's OpenAPI document, vendored as
`src/tools/netbox_filter_index.json.gz` by `scripts/build_netbox_filter_index.py` (re-run
after a NetBox upgrade; the agent warns at start when `/api/status/` reports a different
version), and enum values against the schema's enum tables. Unknown keys are rejected with
the real filter named (`device_role_id` -> `role_id`); `fields`, `brief`, `q`, `limit`,
`offset`, `ordering`, `export`, `format` and `cf_*` are exempt; no index or unknown object
type -> fail-open to the hand rules. Replay gate: `scripts/replay_filter_validator.py`
(needs the research data under `tmp/research/`). The tool wrapper also normalises `None`
-> `"null"` and booleans -> `"true"/"false"` (HTTP clients drop JSON null). GraphQL documents
are validated with `graphql.validate` against the introspected schema plus
`NoNullIdFilterRule`; the hand-written grammar rules are only the fallback.
The wrapper rebuilds MCP tools with `response_format="content_and_artifact"` and returns
`(content, artifact)` on every path; without it the whole pair was stringified into the
ToolMessage and the model read every result twice (fixed 2026-10-20; 63,717 -> 27,076
chars on a 68-device query).

**Result envelope (2026-11-09).** `netbox_get_objects` / `netbox_get_changelogs` results get
a header block in front of the rows: `NETBOX_RESULT scope={...} matched_count=N
returned_count=M complete=true|false`, an `INCOMPLETE:` line naming the next offset when
`next` is set, and, when a scoped call's `count` equals the endpoint's unfiltered total
(`UnfilteredTotals`: one `?limit=1` GET per endpoint, cached 10 min), a probe of each scoped
key alone with an impossible value: ignored keys (unchanged total) get `WARNING: filter(s) X
had NO EFFECT`, honoured keys (400 or fewer) get `NOTE: ... honoured and happen to match
every ...`. That is the silently-unfiltered case the schema layer cannot see (valid key,
dropped value such as `has_primary_ip=no`; custom fields; a stale index). Replayed over the
recorded runs: 25 of 533 scoped calls on 2026-10-18/19 hit the count rule, all ignored keys
or dropped nulls, 0 honoured filters; coincidences (`user_id=9` on change-logs, `object_id=10`
on contact-assignments, `device_type_id=8` on outlet templates) are resolved by the probe.
Never warn on equal counts alone: the first ladder showed coincidences are common on small
endpoints. Fail-open: no paginated payload, unknown endpoint or failed total -> header
without a verdict, or no header at all. The skill and system prompt tell the model to read
the header first. See `docs/development/2026-11-09_result-envelope.md`.
`in` is deliberately excluded: the MCP server lists it, but NetBox 4.3 silently ignores
`<field>__in` and returns the unfiltered set (verified live 2026-10-06, see
`docs/development/2026-10-06_in-lookup-silently-ignored.md`). Multi-value is the bare key
with a list value: `{"device_id": [149, 150]}`.

Three more rules of the same kind (verified live 2026-10-18, see
`docs/development/2026-10-18_filter-naming-after-in.md`):
- **"No `<relation>` assigned" is `{"<relation>_id": None}` only.** `<relation>__empty` and
  `__isnull` are silently ignored (unfiltered set); `<relation>__n: None` returns the
  complement. The validator rejects both with the `_id: null` form in the message
  (`RELATION_FIELDS` lists the relation names it recognises; any `*_id` key also counts).
- **On `ipam.ipaddress`, `within`/`within_include`/`without`/`contains` are rejected** (the
  first is silently ignored by NetBox, the rest 400); addresses inside a prefix use `parent`.
  `vrf` on ipam types is rejected (it wants the route distinguisher); use `vrf_id`.
- **GraphQL** (`src/tools/netbox_graphql.py`, `_validate_filter_grammar`): the argument is
  `filters:`; ID keys take ONE bare id (a list or lookup object is a NetBox error);
  `<x>_id: null` is silently ignored; `limit:`/`offset:` are `pagination: {...}`; at most 10
  aliases. All rejected before the HTTP request. The ID rule applies at any nesting depth
  (`tenant: {id: 14}` is right; `tenant: {id: {exact: 14}}` is rejected).
- **Change-log `action` is `create` / `update` / `delete`** (bare verbs). The upstream MCP
  server description says `created/updated/deleted`; those are 400s on NetBox 4.3.3. The
  validator rejects them (also as a direct `action` argument) and names the verb.

Rules:
- **Relationship filters take a numeric ID or lowercase slug, never a display name.**
  `{"site_id": 5}` ✓ · `{"site": "dm-akron"}` ✓ (slug) · `{"site": "DM-Akron"}` ✗ (400).
- **No multi-hop traversal:** `device__site_id` ✗. Resolve in two steps instead.
- **No invented IDs:** only use IDs returned by a prior tool call in the same conversation.
- **GenericForeignKey fields are scalar-only:** `assigned_object_id`, `scope_id`, `object_id`
  cannot take Django-style relational suffixes.

The canonical recovery pattern (taught by the skill):
```python
# Step 1 — resolve name → id
site = netbox_get_objects("dcim.site", filters={"name": "DM-Akron"}, fields=["id", "slug"])
# Step 2 — filter by id
racks = netbox_get_objects("dcim.rack", filters={"site_id": site_id_from_step_1})
```

---

## 3. Error-recovery architecture

`NetBoxToolWrapper.validated_func` (`netbox_tools.py`) wraps every MCP tool's async call and
converts two failure classes into structured tool messages the model can act on:

| Source | Becomes | Meaning |
|---|---|---|
| `ValueError` from `FilterValidator` | `TOOL_VALIDATION_ERROR: ...` | The filter was malformed before hitting NetBox. |
| `ToolException` (NetBox 4xx/5xx) | `TOOL_API_ERROR: ...` | NetBox rejected the otherwise-valid call. |

Both strings carry a suggestion + a pointer to the `netbox-mcp-filters` skill, and the agent
loop continues rather than crashing.

**Important (verified by the QuickJS spikes):** because the recovery wraps the tool's `_arun()`,
it is **transparent to PTC** — tool calls made from inside a QuickJS `eval` block also surface
these structured errors. See `docs/development/2026-06-03_quickjs-code-interpreter-research.md` §14.

**Read-only GraphQL tools (`netbox_graphql.py`, 2026-07-20):** `netbox_graphql` +
`netbox_graphql_schema` are appended to the tool list **standalone** — they are NOT wrapped by
`NetBoxToolWrapper`, so they bypass `FilterValidator` by design (GraphQL has its own grammar).
They reuse the same `TOOL_VALIDATION_ERROR:` / `TOOL_API_ERROR:` structured-error convention.
Read-only is enforced by `graphql-core` AST inspection (mutations rejected before any HTTP);
query-cost limits (depth/size/timeout, env-overridable) are the primary safety surface. See
`docs/development/2026-07-20_netbox-graphql-read-tool.md`.

**Routing (PRP 2, `src/skills/netbox-graphql/`, 2026-07-21; tightened 2026-08-25):** the
`netbox-graphql` skill + a `NETBOX_SYSTEM_PROMPT` section + the tool description teach routing via
the **anchor-object rule**: *count the anchor objects, not the models the answer touches.* A query
about ONE named object — even if the answer spans its site + IPs + tenant — is a single-object
lookup and stays on the MCP tools (resolve, then read related IDs); `netbox_graphql` is only for
reads anchored on a SET of objects filtered/joined across models, or 3+ ID-joins. This
anchor-object framing (leading, not trailing, in all four routing sites) replaced the earlier
"nested/related data → GraphQL" wording that mis-routed single-object lookups. Generalization to
*any* NetBox type comes from teaching the universal Strawberry grammar (root = snake_case model +
`_list`, IDs bare, strings `{exact:}`/`{in_list:}`, nested filters) + **runtime introspection** via
`netbox_graphql_schema(<Type>)` — NOT a fixed schema. GraphQL is a complementary path, never the default.

**Measured A/B verdict (netbox-benchmark-v4, re-run under deepagents 0.7.5, 2026-08-22, one
run/arm — supersedes the 0.6.10 A/B):** GraphQL routing is a correctness win on cross-domain /
aggregation queries, and **under 0.7.5 it is no longer a tool-call cost trade** (this run it was
cheaper). The `site-comparison` IP-allocation trap — which hallucinated a different fabricated
utilization % on every MCP-only run (7.7 / 17.6 / 100 / 23.2%) — scored **0.0 → 1.0 correctness
(flash)** with GraphQL; multi-site-VLAN went 0.0 → 1.0 (pro) and 0.5 → 1.0 (flash). Combined
correctness 0.667 → 0.75; combined tool calls **15.1 → 12.2** (flash 18.5 → 12.8 — the ~2× cost
seen on 0.6.10 did NOT recur; leaner 0.7 prompts). The one regression — over-routing the simple
`device-detail` lookup to GraphQL (flash 0.5 → 0.0; pro 1.0 → 0.5) — was **fixed by the
2026-08-25 anchor-object routing tightening:** device-detail recovered to **1.0 on both models**
and is now MCP-routed (pro `netbox_get_objects`-only, zero GraphQL — trajectory-verified), with
the cross-domain queries *still* routing to GraphQL (no over-correction). **Confirmed across 3×
replication (2026-08-25):** device-detail holds (flash 3/3 runs = 1.0, pro 2/3 = 1.0 and
MCP-routed; the one pro run that slipped to GraphQL scored 0.5 — proving MCP→right,
GraphQL→wrong on single objects), cross-domain queries route to GraphQL every run, and the
stabilized combined correctness is **≈0.82** (MCP-only 0.667 → GraphQL 0.75 → GraphQL+tightened
≈0.82 — the best configuration measured). Two replication findings (NOT routing bugs): pro
device-detail is 2/3 deterministic (escalate to `LLMToolSelectorMiddleware` only if airtight
routing is ever required — not needed at 2/3), and `tenant-site-summary` is a persistent
model-accuracy weak spot (pro ~0.47) unrelated to GraphQL. Full write-ups:
`docs/traces/2026-08-25_netbox-benchmark-v4_tightened-replication-3x.md` (3× summary),
`..._d075-graphql-tightened.md` + `..._d075-tightened-r2/r3.md` (the three runs),
`2026-08-22_netbox-benchmark-v4_d075-graphql.md` (pre-tightening), and
`2026-07-21_netbox-benchmark-v4_graphql.md` (original 0.6.10 A/B).

---

## 4. DeepAgents 0.7.5 framework state

- **Workaround A:** REMOVED on the 0.6 upgrade. The `read_file(path=)` bug is fixed upstream.
- **Workaround B:** RECONCILED on the 0.7.5 upgrade (2026-08-11) — now largely *inherent* to
  0.7's leaner defaults. In `netbox_agent.py`, a `HarnessProfile` is registered for the `ollama`
  and `openai` providers:
  ```python
  HarnessProfile(
      base_system_prompt="",   # belt-and-suspenders: 0.7 base prompt is empty by default anyway
  )
  ```
  The old `excluded_middleware={"TodoListMiddleware"}` was **removed**: 0.7.0 made planning
  opt-in, so `TodoListMiddleware`/`write_todos` is no longer bundled, and 0.7.x strictly raises
  `ValueError` when an exclusion matches no assembled middleware. The negative-finding regression
  Workaround B originally fixed no longer applies (the middleware isn't present, and the base
  prompt is empty). Full diagnostics: `docs/development/2026-06-14_deepagents-0.6-upgrade.md`
  (original) and `2026-08-11_deepagents-0.7.5-upgrade.md` (reconciliation + eval gate).

- **Custom middleware order:** `FilterErrorRecoveryMiddleware` → `MetricsMiddleware` →
  `QueryMetricsMiddleware`, plus the built-in `SummarizationMiddleware`.
- **Skill loading:** `SkillsMiddleware` reads `src/skills/` via a `FilesystemBackend`
  (`root_dir=PROJECT_ROOT, virtual_mode=True`). Skill frontmatter requires `name:` (not `title:`).
- **Residual known issue:** the VLAN-100-class negative-finding query is still slower than its
  0.5.6 baseline. The QuickJS spikes proved PTC is *not* the fix; the open lever is suppressing
  `SubAgentMiddleware`'s `TASK_SYSTEM_PROMPT`. See the QuickJS doc §16.

---

## 5. Config loading — two entry points

`src/utils/config.py`:
- `load_config()` → `(OllamaConfig, NetBoxConfig)`. `OllamaConfig` validates `OLLAMA_MODEL`
  against `allowed_prefixes`. Used by `src/main.py`.
- `load_netbox_config()` → `NetBoxConfig` only. **Bypasses the model-prefix validator** so the
  eval harness can test arbitrary models. Used by `tests/eval/` and `tests/spike/`.

`NetBoxDeepAgent.__init__` treats `backend` and `model_name` as **authoritative** when passed —
it only falls back to env when they're absent. This is what lets the matrix harness vary
`(backend, model_name)` in one process. Don't reintroduce an unconditional `load_config()` in
the constructor; it would clobber explicit params.

To run a model whose prefix isn't allow-listed: add the prefix to `allowed_prefixes` in
`config.py`, or set `DEBUG=true` to bypass validation.

**NetBox API token — read-only by credential (since 2026-09-16).** `NETBOX_TOKEN` in `.env` is the
`llm-agent` token: a **non-superuser** user, an ObjectPermission granting **`view` on all 156 object
types**, and **`write_enabled=false`**. NetBox itself rejects unsafe methods on this token
(`POST /api/dcim/sites/` → **403**), so read-only is now enforced at the **credential** as well as at the
tool layer (MCP read-only tools + the `graphql-core` AST check in `netbox_graphql.py`). Verified end to
end: REST reads, both GraphQL tools, and all 4 MCP tools return data; writes are refused.

- **Do not swap this back to a superuser token.** The two pre-existing superuser tokens (users `admin`,
  `ola`) are untouched, remain available for admin/seeding work, and are the rollback path.
- **Gotcha:** NetBox 4.3 never returns a token's `key` through the API — the field is absent from the
  serializer, *including in the creation response*. A token's value therefore **cannot be read back**. When
  you need to know it, POST the token with an **explicit `key`** (40 hex chars) instead of letting NetBox
  generate one.
- Reloading the demo SQL dump wipes all users and tokens, so token creation must be part of any re-seed.

---

## 6. Evaluation harness (`tests/eval/`)

The primary quality gate. Replaces the old "fetch trace, eyeball JSON, write a markdown report"
loop.

- `dataset.py` — `netbox-benchmark-v2`, 4 benchmark queries with `expected_entities` ground
  truth pulled from real traces. `ensure_dataset()` is idempotent.
- `evaluators.py` — three evaluators: `entity_coverage` (code-based substring match),
  `completeness_judge` (LLM-as-judge, default judge `gpt-oss:20b`, override `EVAL_JUDGE_MODEL`),
  `tool_call_efficiency` (trajectory count).
- `run_matrix.py` — one `aevaluate()` per model. Env knobs:
  - `EVAL_MODELS="ollama:model-a,ollama:model-b"` — override the default model list.
  - `EVAL_FORCE_RERUN=1` — bypass skip-completed (for regression tests against a baseline).
  - `EVAL_MAX_CONCURRENCY=1` — per-example concurrency (keep at 1; NetBox MCP is stdio).
  - Built-in skip-completed + fail-fast-on-429 (Ollama Cloud quota) logic.

**Convention:** after any change that could affect agent behaviour (framework, middleware,
skill, prompt, validator), re-run `netbox-benchmark-v5` on the local model
(`EVAL_MODELS="llamacpp:<LLAMACPP_MODEL>" EVAL_VARIANT=<name> EVAL_FORCE_RERUN=1
./venv/bin/python -m tests.eval.run_matrix_v5`, with `NETBOX_URL` on the demo instance) and
confirm correctness and agent time hold vs the most recent full v5 run in `docs/traces/` before
merging. `EVAL_MODELS` is required to select the local model: the runner's default is the
Ollama Cloud model `deepseek-v4-pro:cloud`. Full wording in CLAUDE.md, "Development Workflow".

Cost note: a full 10-model cloud sweep can exhaust the Ollama Cloud Pro **session** window
(429s). The runner fails fast on quota; re-run later and skip-completed picks up the remainder.

---

## 7. Conventions

- **Python env:** use `./venv/bin/python` (the repo venv). Avoid `source venv/bin/activate` in
  docs/commands — the explicit interpreter path is more reliable.
- **Imports:** relative within `src/` (`from ..tools.netbox_tools import ...`).
- **Secrets:** never commit real NetBox tokens or LangSmith keys. `.env` is the only home for
  them; docs use `xxxx` placeholders.
- **Git:** branch off `master` for non-trivial work; feature branch → `--no-ff` merge → delete.
  Don't commit/push unless asked.
- **Decision records:** non-obvious architectural choices get a dated `docs/development/` note +
  a one-line entry in `docs/development/README.md`.
- **Skill edits:** the runtime skill is `src/skills/netbox-mcp-filters/SKILL.md`. Frontmatter
  needs `name:`. Keep `VALID_SUFFIXES` in `netbox_tools.py`, the skill's suffix guidance, and
  the suffix lists in this file and `CLAUDE.md` in sync.

---

## 8. Testing

```bash
./venv/bin/python -m pytest tests/test_netbox_integration.py   # agent init + query
./venv/bin/python -m pytest tests/test_filters.py              # validator
./venv/bin/python -m tests.eval.run_matrix                     # model-matrix eval (LangSmith)
./venv/bin/python -m tests.spike.spike1_mcp_ptc_bridge         # PTC bridge (needs MCP up)
```

Fixtures live in `tests/conftest.py` (`mock_netbox_config`, `mock_ollama_config`,
`mock_netbox_response`, `failed_queries`, `invalid_filters`, …). The eval and spike suites need
the real NetBox MCP server reachable at `localhost:8000` and the relevant env set.

---

## 9. Pointers

- Current decision history & roadmap: `docs/development/README.md`
- Why the middleware looks the way it does: `docs/development/2026-06-14_deepagents-0.6-upgrade.md`
- Why PTC isn't adopted (yet) + re-trigger conditions: `docs/development/2026-06-03_quickjs-code-interpreter-research.md`
- Model-matrix plan & tiered roadmap: `docs/development/2026-06-03_langsmith-evaluation-research.md`
