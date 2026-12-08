# CLAUDE.md — NetBox DeepAgents Query System

> **IMPORTANT:** Review [AGENTS.md](AGENTS.md) before beginning any work — it carries the
> deeper technical conventions, gotchas, and the current middleware/HarnessProfile state.
> This file is the high-level project context; AGENTS.md is the engineering companion.

## Project Purpose

An intelligent NetBox infrastructure query system built on the **DeepAgents** framework. It
answers natural-language questions against NetBox data while working around the NetBox MCP
server's strict filter constraints that cause failures in naive implementations.

Inference runs through one of two interchangeable backends (one-line `.env` switch):
- **llama.cpp** (`LLM_BACKEND=llamacpp`) — any OpenAI-compatible local server. This is the
  backend in day-to-day use since 2026-11-08: the Strata server on `127.0.0.1:8080` serving
  Qwen3.8-Flash-Next (`docs/development/2026-11-08_strata-inference-server.md`).
- **Ollama** (`LLM_BACKEND=ollama`) — local models *and* Ollama Cloud frontier models (`:cloud`
  suffix). Its configured model is `deepseek-v4-pro:cloud`
  (`deepseek-v4-flash:cloud`, the previous default, was retired by Ollama Cloud on 2026-09-25).

Privacy note: the Ollama Cloud path sends queries and tool results to `ollama.com`. The
llama.cpp backend (see `docs/setup/llamacpp.md`) keeps inference on the box. LangSmith tracing
is a separate hosted service: while it is on, queries and tool results are sent there on
either backend.

## Before Starting Any Task

1. **Read the docs:** this file, [AGENTS.md](AGENTS.md), `README.md`, and the relevant
   `docs/` subtree (`docs/development/` has the most current decision history).
2. **Understand the problem domain (the core constraint):**
   - The NetBox MCP server rejects multi-hop filters like `device__site_id`.
   - It rejects unsupported Django lookup suffixes. The validator's allow-list of suffixes is:
     `n, ic, nic, isw, nisw, iew, niew, ie, nie, empty, lt, lte, gt, gte` (no `regex` on 4.3.3),
     and filter NAMES + enum values are checked against the vendored OpenAPI index
     (`src/tools/netbox_filter_index.json.gz`, rebuilt by `scripts/build_netbox_filter_index.py`).
     `__in` is rejected on purpose: NetBox silently ignores it. Multi-value = bare key + list.
   - "No `<relation>` assigned" = `{"<relation>_id": None}` only; `__empty`/`__isnull` on a
     relation are silently ignored and `__n: None` inverts. `ipam.ipaddress` uses `parent`,
     never `within`; `vrf_id`, never `vrf`. GraphQL: `filters:`, ONE bare id per ID key,
     `pagination: {limit, offset}`, max 10 aliases (see AGENTS.md).
   - Relationship filters take a **numeric ID or lowercase slug**, never a display name.
   - GenericForeignKey fields (`assigned_object_id`, `scope_id`, `object_id`) are scalar-only.
3. **Check status:** `TODO.md`, recent `git log`, and `docs/development/README.md` (the
   running changelog of architectural decisions).

## Architecture Overview

```
ollamaDeepAgents/
├── src/
│   ├── main.py                       # CLI entry point (python -m src.main)
│   ├── web/                          # Web chat backend (python -m src.web): FastAPI + WebSocket
│   │   ├── api.py                    # routes: /health /status /models /conversations/* /ws/chat
│   │   ├── session.py                # TurnRunner: one turn at a time, queue, cancel, usage ledger
│   │   ├── events.py                 # LangGraph stream -> wire chunks (text, tool_*, usage, done)
│   │   ├── models.py                 # StreamChunk / ClientMessage / CallUsage / TurnUsage
│   │   ├── config.py                 # WebConfig (ports, CORS); load_dotenv() first
│   │   ├── llama_status.py           # llama-server /health + /slots probe
│   │   ├── checkpoints.py            # SQLite checkpointer for conversation memory
│   │   └── tracing.py                # LangSmith trace links for turns
│   ├── agents/
│   │   ├── netbox_agent.py           # Core agent factory + HarnessProfile (Workaround B)
│   │   ├── ollama_config.py          # ChatOllama setup (local + :cloud)
│   │   └── llamacpp_config.py        # llama.cpp OpenAI-compatible backend
│   ├── middleware/
│   │   ├── filter_recovery.py        # FilterErrorRecoveryMiddleware + MetricsMiddleware
│   │   └── metrics.py                # QueryMetricsMiddleware
│   ├── tools/
│   │   ├── netbox_tools.py           # MCP client + NetBoxToolWrapper + FilterValidator
│   │   ├── netbox_graphql.py         # Read-only GraphQL tools (netbox_graphql, netbox_graphql_schema)
│   │   └── netbox_filter_index.json.gz  # Vendored OpenAPI filter index (NetBox 4.3.3)
│   ├── skills/
│   │   ├── netbox-mcp-filters/       # Runtime skill (progressive disclosure): SKILL.md, examples.md
│   │   └── netbox-graphql/           # When and how to use the GraphQL tools
│   └── utils/
│       ├── config.py                 # OllamaConfig/NetBoxConfig, load_config, load_netbox_config
│       ├── langsmith_runs.py         # Shim over the LangSmith v2 runs API
│       └── logging.py
├── tests/
│   ├── test_filters.py               # Validator tests
│   ├── test_netbox_integration.py    # Agent init + query tests
│   ├── test_ollama_models.py
│   ├── eval/                         # Model-matrix evaluation harness (LangSmith)
│   │   ├── dataset.py                # netbox-benchmark-v2 dataset (v3-v6 in dataset_v*.py)
│   │   ├── evaluators.py             # entity_coverage, completeness_judge, tool_call_efficiency
│   │   ├── run_matrix.py             # per-model runner (EVAL_MODELS, EVAL_FORCE_RERUN)
│   │   ├── run_matrix_v5.py          # 90-question v5 run on the demo instance (current benchmark)
│   │   ├── run_matrix_v6.py          # 90-question v6 run on the imported instance (:8001)
│   │   └── run_session.py            # multi-turn session ladder
│   ├── spike/                        # QuickJS PTC verification spikes (1, 2, 3)
│   ├── manual/                       # Manual test scripts
│   └── data/
├── scripts/                         # seed_benchmark_v5/, benchmark_v6/, import_ex_netbox/,
│                                    # build_netbox_filter_index.py, ws_smoke.py (see scripts/README.md)
├── docs/                            # development/, setup/, guides/, reference/, traces/, posts/
├── frontend/                        # Nuxt 3 chat UI (npm run dev -> :3010); talks to src/web on :8010
└── examples/                        # basic_usage.py, failed_query_recovery.py
```

### Technology Stack
- **Framework:** DeepAgents 0.7.5 (LangChain 1.3.x + LangGraph 1.2.x, LangSmith 0.10.x)
- **Inference:** llama.cpp-compatible server (Strata) or Ollama (local + Cloud), selected via
  `LLM_BACKEND`
- **Models:** Qwen3.8-Flash-Next on the llama.cpp backend; `deepseek-v4-pro:cloud` on Ollama
  (code fallback `gpt-oss:20b` when `OLLAMA_MODEL` is unset)
- **Tools:** NetBox MCP server (stdio transport, 4 tools) plus two read-only GraphQL tools
- **Observability:** LangSmith tracing + the `tests/eval/` harness (v5 and v6 benchmarks)
- **Python:** 3.11+

## The MCP Filter Constraint (the central design problem)

This is the knowledge the `netbox-mcp-filters` skill exists to inject. It remains the most
important domain fact for any work on this agent.

**NEVER:**
- Multi-hop / relationship-traversal filters: `device__site_id`, `termination_a__device_id`
- Display names where an ID/slug is required: `{"site": "DM-Akron"}` (use `site_id` or slug)
- Invented IDs — only use IDs returned by a prior tool call in the same conversation.

**ALWAYS:**
- Direct ID filters: `{"device_id": 123}`, `{"site_id": 5}`
- Two-step queries for relationships — resolve the name to an ID first, then filter by ID.
- `netbox_search_objects(query="pattern")` for partial / fuzzy matching.

The `FilterValidator` in `src/tools/netbox_tools.py` enforces this with an **allow-list** that
mirrors the MCP server's accepted suffixes exactly, and converts violations into structured
`TOOL_VALIDATION_ERROR` messages the model can recover from (rather than opaque 400s).

## Current Framework State (DeepAgents 0.7.5)

Two project-specific framework adaptations live in `src/agents/netbox_agent.py`:

- **Workaround A — REMOVED.** The old `read_file(path=)` vs `file_path` tool-description
  override (issues #3185/#3188) is gone; the upstream bug was fixed in 0.6.
- **Workaround B — RECONCILED on the 0.7.5 upgrade (2026-08-11).** A `HarnessProfile` is
  registered for the `ollama` and `openai` providers with `base_system_prompt=""` only. The
  old `excluded_middleware={"TodoListMiddleware"}` is gone: 0.7 makes planning opt-in, and
  0.7.x raises if an excluded middleware matches nothing. The empty base prompt is kept as a
  safeguard (0.6 appended ~9.6K chars of default prompt content that regressed negative-finding
  queries). Rationale: `docs/development/2026-06-14_deepagents-0.6-upgrade.md` and
  `2026-08-11_deepagents-0.7.5-upgrade.md`.

**Middleware stack** (custom, in order): `FilterErrorRecoveryMiddleware`, `MetricsMiddleware`,
`QueryMetricsMiddleware`, plus DeepAgents' built-in `SummarizationMiddleware`.
`TokenOptimizationMiddleware` was **removed** (commit `01df4e9`) — it head-truncated tool
results and skill bodies.

## Configuration (`.env`)

```bash
# Backend selection
LLM_BACKEND=ollama                       # ollama | llamacpp

# NetBox
NETBOX_URL=http://localhost:8000
NETBOX_TOKEN=your-netbox-api-token
MCP_SERVER_PATH=/path/to/netbox-mcp-server

# Ollama (local + cloud)
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=deepseek-v4-pro:cloud       # default; gpt-oss:20b if unset
OLLAMA_TEMPERATURE=0.0

# llama.cpp backend (when LLM_BACKEND=llamacpp)
LLAMACPP_BASE_URL=http://127.0.0.1:8080/v1
LLAMACPP_MODEL=qwen3.8-flash-next-unsloth-ud-q4_k_xl   # must match the name the server reports
LLAMACPP_API_KEY=your-server-key                        # Strata requires one, even locally

# LangSmith tracing (never commit a real key)
LANGCHAIN_API_KEY=lsv2_pt_xxxxxxxx
LANGCHAIN_PROJECT=netbox-deepagents-ollama
LANGCHAIN_TRACING_V2=true

# Dev
DEBUG=false                              # DEBUG=true bypasses the model-prefix validator
```

`config.py` exposes two loaders: `load_config()` (validates `OLLAMA_MODEL` against an
allow-list of prefixes) and `load_netbox_config()` (NetBox creds only — used by the eval
harness so it can test arbitrary models without tripping the validator).

## Running the System

```bash
# Interactive agent
./venv/bin/python -m src.main

# Batch mode
./venv/bin/python -m src.main --batch "query 1" "query 2"

# Override model without editing .env
./venv/bin/python -m src.main --model deepseek-v4-pro:cloud

# Web chat (backend :8010, then frontend :3010) — see docs/setup/web-chat.md
./venv/bin/python -m src.web
cd frontend && npm run dev
./venv/bin/python scripts/ws_smoke.py "What sites do I have?" --usage   # protocol check, no browser

# Model-matrix evaluation (LangSmith)
./venv/bin/python -m tests.eval.run_matrix
EVAL_MODELS="ollama:glm-5:cloud,ollama:kimi-k2.6:cloud" ./venv/bin/python -m tests.eval.run_matrix
./venv/bin/python -m tests.eval.run_matrix_v5    # 90-question benchmark, demo instance
./venv/bin/python -m tests.eval.run_matrix_v6    # 90-question benchmark, imported instance (:8001)

# Tests
./venv/bin/python -m pytest tests/test_netbox_integration.py
```

## Development Workflow

- Branch off `master` for non-trivial work; the recent pattern is feature branch → `--no-ff`
  merge → delete branch (see `git log`).
- After any framework, middleware, skill, or prompt change, re-run `netbox-benchmark-v5` on
  the local model before merging, and compare against the most recent full v5 run recorded in
  `docs/traces/` (2026-11-10 envelope run at the time of writing: correctness 0.961, agent time
  8,060 s):
  ```bash
  EVAL_MODELS="llamacpp:<LLAMACPP_MODEL from .env>" EVAL_VARIANT=<short-name> EVAL_FORCE_RERUN=1 \
    ./venv/bin/python -m tests.eval.run_matrix_v5
  ```
  - `EVAL_MODELS` is required to select the local model: the runner's built-in default is the
    Ollama Cloud model `deepseek-v4-pro:cloud`.
  - v5 is scored against the demo instance, so `NETBOX_URL` must point at `:8000`, not the
    imported instance on `:8001` (that one has its own set, `run_matrix_v6`).
  - The runner takes no arguments: any invocation, including `--help`, starts a real run.
  - Quote agent time, not wall time (the judge model runs on CPU).
- Record non-obvious architectural decisions in a dated `docs/development/` note and add a line
  to `docs/development/README.md`.

## AI Assistant Behavior Rules

**DO:**
- Verify file paths and current code state before acting — this doc and the audits can drift.
- Prefer two-step (resolve-name-to-ID) queries for any relationship traversal.
- Use the skills system for NetBox domain knowledge rather than inlining it.
- Validate filter patterns against the allow-list before assuming they work.
- Surface real errors (auth, quota, 400s) rather than masking them.

**DON'T:**
- Assume multi-hop filters or display-name filters will work — they won't.
- Invent NetBox IDs; only use IDs returned by prior tool calls.
- Hardcode model names in code (model identity flows through config/params).
- Commit real credentials (NetBox tokens, LangSmith keys).

## Resources

### Internal
- [AGENTS.md](AGENTS.md) — engineering conventions and gotchas
- `docs/development/` — dated decision history + the running index README
- `docs/reference/architecture.md`, `docs/reference/mcp-constraints.md`,
  `docs/reference/model-compatibility.md`
- `docs/setup/` — ollama-cloud.md, llamacpp.md, langsmith.md, web-chat.md, netbox-ex-instance.md
- `src/skills/README.md` — skills development guide

### External
- [DeepAgents Documentation](https://docs.langchain.com/oss/python/deepagents)
- [Ollama Cloud](https://ollama.com/cloud) · [Model Library](https://ollama.com/library)
- [NetBox API](https://docs.netbox.dev/en/stable/rest-api/) · [MCP](https://modelcontextprotocol.io/)

---

*Update this file as the project evolves. When framework/middleware/model defaults change,
update both this file and AGENTS.md, and add a dated note under `docs/development/`.*
