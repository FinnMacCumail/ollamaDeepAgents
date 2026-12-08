# NetBox DeepAgents Query System

Ask plain-English questions about a [NetBox](https://netbox.dev/) inventory and get an answer
from an AI agent that reads NetBox for you. Built on LangChain's **DeepAgents 0.7.5**, it runs
on a model served on your own machine or on a hosted one, from a terminal or a browser chat.

The agent is read-only. It cannot change NetBox.

```
You:    How many firewalls are there, and how many per site?
Agent:  looks up the Firewall role, lists the devices with that role, groups them by site,
        and answers with the total and a per-site table
```

## What it does

- **Answers from live NetBox data** through the NetBox MCP server's four read tools, plus two
  read-only GraphQL tools for nested, cross-model questions.
- **Catches bad queries before they reach NetBox.** NetBox ignores a filter it does not
  recognise and returns the whole table with HTTP 200. Filter names and values are checked
  against NetBox's own OpenAPI schema first, and a rejected call comes back with the working
  form in the message so the model can correct itself.
- **Labels every list result** with how many items matched, how many were returned and whether
  the list is complete, and warns when a filter was silently dropped.
- **Loads NetBox know-how on demand** through DeepAgents skills, keeping the prompt small.
- **Runs on two interchangeable model backends**, switched with one line in `.env`.
- **Browser chat** with streaming answers, visible tool activity, cancel, conversations that
  survive a restart, and live token and context figures.
- **Measured, not estimated**: a 90-question benchmark scored through LangSmith gates changes.

## Model backends

| `LLM_BACKEND` | What it talks to | Notes |
|---|---|---|
| `llamacpp` | Any server with the OpenAI chat API: Strata, `llama-server`, other llama.cpp-derived servers | In day-to-day use: Qwen3.8-Flash-Next (176B) on a local Strata server. [Setup](docs/setup/llamacpp.md) |
| `ollama` | Ollama, local models or Ollama Cloud (`:cloud`) | Configured cloud model: `deepseek-v4-pro:cloud`. [Setup](docs/setup/ollama-cloud.md) |

**Privacy.** With the local backend, inference stays on the machine. With Ollama Cloud, queries
and tool results are sent to `ollama.com`. LangSmith tracing is separate from both: while it is
on, questions and the NetBox data the agent reads are sent to LangSmith on either backend.
See [LangSmith setup](docs/setup/langsmith.md).

## Quick start

Requirements: Python 3.11+, a NetBox instance with an API token (read-only is enough and is
recommended), the [NetBox MCP server](https://github.com/netboxlabs/netbox-mcp-server), and one
model backend.

```bash
git clone https://github.com/FinnMacCumail/ollamaDeepAgents.git
cd ollamaDeepAgents
python -m venv venv
./venv/bin/pip install -e .          # add ".[web]" for the browser chat
cp .env.example .env                 # then edit: NetBox URL and token, backend, model
./venv/bin/python -m src.main
```

## Configuration

`.env.example` lists every variable with comments. The essentials:

```env
# NetBox
NETBOX_URL=http://localhost:8000
NETBOX_TOKEN=your-netbox-api-token
MCP_SERVER_PATH=/path/to/netbox-mcp-server

# Backend
LLM_BACKEND=llamacpp                     # llamacpp | ollama

# Local server (LLM_BACKEND=llamacpp)
LLAMACPP_BASE_URL=http://127.0.0.1:8080/v1
LLAMACPP_MODEL=qwen3.8-flash-next-unsloth-ud-q4_k_xl   # the name your server reports
LLAMACPP_API_KEY=not-needed                             # or your server's key

# Ollama (LLM_BACKEND=ollama)
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=deepseek-v4-pro:cloud

# LangSmith tracing (optional; never commit a real key)
LANGCHAIN_API_KEY=lsv2_pt_xxxxxxxx
LANGCHAIN_PROJECT=netbox-deepagents-llamacpp
LANGCHAIN_TRACING_V2=true
```

## Usage

### Terminal

```bash
./venv/bin/python -m src.main                                  # interactive
./venv/bin/python -m src.main --batch "How many sites are there?" "List racks at site X"
./venv/bin/python -m src.main --model <name>                   # try a model without editing .env
```

### Browser chat

```bash
./venv/bin/pip install -e ".[web]"
./venv/bin/python -m src.web                # backend on http://127.0.0.1:8010
cd frontend && npm install && npm run dev   # UI on http://localhost:3010
```

Run book, ports and troubleshooting: [docs/setup/web-chat.md](docs/setup/web-chat.md).

### Python

```python
import asyncio
from src.agents.netbox_agent import create_netbox_agent

async def main():
    agent = await create_netbox_agent()          # backend and model from .env
    print(await agent.query_sync("Show all sites"))
    async for chunk in agent.query("List devices in rack R01"):
        print(chunk, end="")
    await agent.cleanup()

asyncio.run(main())
```

## How it works

### The problem

The NetBox MCP server accepts a narrow set of filters, and NetBox itself fails quietly:

- **Multi-hop filters are rejected**: `device__site_id`, `termination_a__device_id`.
- **Relationships need an ID or slug**, never a display name.
- **Unknown or unsupported filters are ignored, not refused.** `site_id__in`, a relation with
  `__empty`, `within` on IP addresses: each returns every row with HTTP 200. An agent that
  trusts the result then counts the wrong thing.

### What the agent does about it

1. **Validates each call** against an allow-list of lookup suffixes and a vendored index of
   NetBox's OpenAPI schema (filter names and enum values). GraphQL queries are validated
   against the introspected schema.
2. **Returns a structured error** naming the working alternative, which the model reads and
   retries. For example, `device_role_id` is rejected with the suggestion `role_id`.
3. **Resolves names in two steps**: find the object, then filter by its ID.
4. **Heads each list result** with matched and returned counts, and probes any filter that
   came back with the whole table to name the one NetBox dropped.

```python
# Rejected before it reaches NetBox: multi-hop filter
netbox_get_objects("dcim.cable", {"termination_a__device_id": 19})

# What the agent does instead
device = netbox_get_objects("dcim.device", {"name": "router01"})     # step 1: name -> ID
cables = netbox_get_objects("dcim.cable", {"device_id": device_id})  # step 2: filter by ID
```

Full rules: [docs/reference/mcp-constraints.md](docs/reference/mcp-constraints.md) and
[AGENTS.md](AGENTS.md).

## Measured results

Quality is scored on fixed question sets through LangSmith, with a judge model checking each
answer against a reference.

| Benchmark | Data | Latest full run (local model on Strata) |
|---|---|---|
| `netbox-benchmark-v5`, 90 questions in three difficulty tiers | NetBox demo data plus a seeded tenant | 2026-11-10: correctness **0.961**, completeness 0.972, 8,060 s agent time, 384 model calls |
| `netbox-benchmark-v6`, 90 generated questions | A real-world import in a second NetBox instance | 2026-12-07: correctness **1.0**, completeness 0.983, 2,832 s agent time |

v6 is passed on every question, so it works as a regression floor and does not yet separate
good changes from neutral ones. Score tables are in [docs/traces/](docs/traces/); the reasoning
behind each change is in [docs/development/](docs/development/).

## Project layout

```
├── src/
│   ├── main.py              # CLI
│   ├── agents/              # agent factory, Ollama and llama.cpp model setup
│   ├── tools/               # MCP client + filter validator, GraphQL tools, OpenAPI filter index
│   ├── middleware/          # filter-error recovery, metrics
│   ├── skills/              # netbox-mcp-filters, netbox-graphql (loaded on demand)
│   ├── web/                 # FastAPI + WebSocket backend for the browser chat
│   └── utils/               # config, logging, LangSmith run reads
├── frontend/                # Nuxt 3 chat UI
├── scripts/                 # benchmark seeding and generation, CSV importer, filter-index builder
├── tests/                   # unit tests; eval/ holds the benchmark runners
└── docs/                    # setup/, development/, reference/, guides/, traces/
```

## Testing

```bash
./venv/bin/python -m pytest tests/test_filters.py -v      # filter validator
./venv/bin/python -m pytest tests/ -q                     # everything
```

A known handful of tests need a live NetBox or a running Ollama and fail without them.

The benchmark runners in `tests/eval/` are the quality gate after any change to the framework,
middleware, skills or prompt. They take no arguments: **any invocation starts a real run**.
The command and its preconditions are in [CLAUDE.md](CLAUDE.md), under *Development Workflow*.

## Models

- **Local:** Qwen3.8-Flash-Next (176B mixture-of-experts, `UD-Q4_K_XL`) is the first local
  model to pass the benchmark's simple tier; smaller local models tried before it did not.
- **Ollama Cloud, answering as of 2026-12-08:** `deepseek-v4-pro`, `kimi-k2.6`, `minimax-m3`,
  `nemotron-3-ultra`, `nemotron-3-super`, `gpt-oss:120b` (all `:cloud`).
- **Retired by Ollama Cloud (HTTP 410):** `deepseek-v4-flash` and `qwen3.5:397b` (2026-09-25),
  `glm-5` and `gemini-3-flash-preview` (2026-07-15). `ollama list` still shows retired
  entries; test a cloud model with one request before relying on it.

`OLLAMA_MODEL` is checked against a list of allowed prefixes in `src/utils/config.py`. Add a
prefix there, or set `DEBUG=true`, to try another model.

## Troubleshooting

| Symptom | Check |
|---|---|
| `model_not_found` from the local server | `LLAMACPP_MODEL` must match the name the server reports. See [llama.cpp setup](docs/setup/llamacpp.md). |
| HTTP 410 from Ollama | The cloud model has been retired. Pick one from the list above. |
| NetBox authentication errors | `NETBOX_URL` and `NETBOX_TOKEN` in `.env`; the token needs read permission. |
| An answer counts far too many items | A filter may have been ignored. Look for a `WARNING` line at the top of the tool result in the trace. |
| Web chat will not connect | Backend on :8010 and frontend on :3010 must both be running. See [web chat setup](docs/setup/web-chat.md). |

## Documentation

- [Documentation index](docs/README.md)
- Setup: [local model server](docs/setup/llamacpp.md), [Ollama Cloud](docs/setup/ollama-cloud.md),
  [LangSmith](docs/setup/langsmith.md), [web chat](docs/setup/web-chat.md)
- [Development notes](docs/development/): dated decisions with their evidence
- [Architecture](docs/reference/architecture.md) and
  [MCP constraints](docs/reference/mcp-constraints.md)
- [CLAUDE.md](CLAUDE.md) and [AGENTS.md](AGENTS.md): project context and engineering conventions
- [Skills guide](src/skills/README.md)
- Research write-up: <https://finnmaccumail.github.io/rtf-research/>

## Roadmap

- Composite read tools: one call that runs a short lookup sequence and returns a summary
  ([plan](docs/development/2026-11-23_netbox-platform-mcp-plan.md))
- Bring the local NetBox MCP server copy in line with the current upstream release
- A harder tier for the v6 benchmark
- Re-run the cloud model comparison on the current code

## License

MIT. See [LICENSE](LICENSE).

## Acknowledgments

- [DeepAgents](https://docs.langchain.com/oss/python/deepagents/overview), LangChain and
  LangGraph
- [NetBox](https://netbox.dev/) and the NetBox MCP server from NetBox Labs
- Ollama and llama.cpp for model serving
- The Model Context Protocol
