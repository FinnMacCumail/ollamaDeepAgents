# LangSmith setup

LangSmith is LangChain's hosted service for recording and scoring agent runs. This project uses
it for three things:

1. **Tracing**: every question becomes a trace showing each model call and tool call, with
   inputs, outputs, timings and token counts.
2. **Evaluation**: the benchmark runners in `tests/eval/` store their datasets, experiments and
   scores there.
3. **Trace links in the web chat**: each answer carries a link to its own trace.

Tracing is optional. The agent runs the same with it off.

*Last reviewed 2026-12-08 against `src/web/tracing.py`, `src/utils/langsmith_runs.py`,
`tests/eval/` and `.env.example`.*

## Before you turn it on: what leaves the machine

LangSmith is a cloud service. While tracing is on it receives:

- every question asked
- every tool call and its full result, meaning the NetBox data the agent read
- every prompt and completion

This applies on both backends. Running the model locally keeps *inference* on the box; it does
not keep traces there. If the NetBox instance holds data that must not leave the machine, turn
tracing off for that work (`LANGCHAIN_TRACING_V2=false`, then restart the CLI or web backend).

The NetBox API token is not part of what is traced: it reaches the tools through the
environment, not through tool arguments.

## Setup

### 1. Get an API key

Sign in at <https://smith.langchain.com/>, open **Settings → API Keys**, and create a key
(it starts with `lsv2_`).

### 2. Set three variables in `.env`

```bash
LANGCHAIN_API_KEY=lsv2_pt_your_key_here
LANGCHAIN_PROJECT=netbox-deepagents-llamacpp
LANGCHAIN_TRACING_V2=true
```

- `LANGCHAIN_PROJECT` is the name traces are filed under. This project uses
  `netbox-deepagents-llamacpp` for the local backend and `netbox-deepagents-ollama` for Ollama,
  so the two do not mix.
- The newer names `LANGSMITH_API_KEY`, `LANGSMITH_PROJECT` and `LANGSMITH_TRACING` are also
  recognised.
- `.env` is gitignored. Never commit a real key.

### 3. Verify

```bash
./venv/bin/python -c "
from dotenv import load_dotenv; load_dotenv()
import os
from langsmith import Client
assert os.getenv('LANGCHAIN_API_KEY'), 'LANGCHAIN_API_KEY not set'
list(Client().list_datasets(limit=1))
print('LangSmith client authenticated OK')
"
```

A `401 Unauthorized` means the key is missing, expired or revoked. A clean exit means the key
works.

### 4. Produce a trace

```bash
./venv/bin/python -m src.main --batch "How many sites are there?"
```

Open <https://smith.langchain.com/>, choose the project named in `LANGCHAIN_PROJECT`, and the
run is at the top of the list.

## What a trace shows

One trace per question. Inside it, in order:

```
Question: "How many firewalls are there, and how many per site?"
├─ model call      decides which tool to use
├─ tool call       netbox_get_objects  (arguments, result, duration)
├─ model call      reads the result, decides the next step
├─ tool call       ...
└─ model call      writes the answer
```

For each model call: prompt and completion, input and output tokens, how many prompt tokens were
served from cache, and the server's own compute time. For each tool call: the arguments sent,
the result returned, and any validation error the agent recovered from. A typical question on
this project is four to six model calls.

## Where LangSmith shows up in this project

### Web chat

With tracing on, each answer in the web chat has a link that opens that turn's trace. The
backend assigns the run id before the turn starts, so the link works while the answer is still
streaming. With tracing off the link is absent. See [web-chat.md](web-chat.md).

### Benchmarks

The runners in `tests/eval/` sync a dataset to LangSmith, run the agent over it, and record
scores (correctness, completeness, entity coverage, tool calls) as an experiment:

```bash
# 90 questions on the demo NetBox, local model
EVAL_MODELS="llamacpp:<LLAMACPP_MODEL from .env>" EVAL_VARIANT=<short-name> EVAL_FORCE_RERUN=1 \
  ./venv/bin/python -m tests.eval.run_matrix_v5
```

The runners take no arguments: any invocation, including `--help`, starts a real run and
creates an experiment. Each run also writes a score table to `docs/traces/`.

### Trace reports

Written analyses of individual traces live in `docs/traces/`, indexed in
`docs/traces/README.md`.

### Reading runs back in code

LangSmith is retiring the v1 run-read endpoints behind `Client.list_runs` and
`Client.read_run`: errors ramp up from 2026-12-08 and the endpoints are gone on 2027-01-31.
Code that reads runs here goes through `src/utils/langsmith_runs.py`, a small wrapper over the
v2 runs API (`query_runs`, `aquery_runs`, `aretrieve_run`). Use it for anything new.

Not migrated, on purpose: the v3/v4 benchmark runners and the older helper script
`scripts/fetch_run_details.py`. They will stop working when the old endpoints are removed.
Details: `docs/development/2026-12-07_langsmith-smithdb-migration.md`.

Tracing, datasets, experiments and feedback are unaffected by that retirement.

## Troubleshooting

| Symptom | Check |
|---|---|
| No traces appear | `LANGCHAIN_TRACING_V2` must be `true` and the process restarted after editing `.env`. Confirm with `./venv/bin/python -c "from dotenv import load_dotenv; load_dotenv(); import os; print(os.getenv('LANGCHAIN_TRACING_V2'))"`. |
| Traces appear under the wrong project | `LANGCHAIN_PROJECT` is read at startup. Check its value, restart. |
| `401 Unauthorized` | Key copied incompletely, has trailing spaces, or was revoked. Create a new one. |
| No trace link in the web chat | Tracing is off, or the key is not set, in the web backend's environment. |
| `410 Gone` when reading runs | Code is calling the retired v1 read endpoints. Use `src/utils/langsmith_runs.py`. |

## Related

- `docs/guides/langsmith-tracing.md`: longer walkthrough of reading traces (written May 2026;
  its setup steps are superseded by this page)
- `docs/development/2026-06-03_langsmith-evaluation-research.md`: why the evaluation harness is
  built the way it is
- `docs/development/2026-12-07_langsmith-smithdb-migration.md`: the runs-API change
- [LangSmith observability docs](https://docs.langchain.com/langsmith/observability)
- [LangSmith evaluation concepts](https://docs.langchain.com/langsmith/evaluation-concepts)
