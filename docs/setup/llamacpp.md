# Local model server setup (llama.cpp backend)

How to run the agent against a model served on this machine. Set `LLM_BACKEND=llamacpp` and the
agent talks to any server that speaks the OpenAI chat API: Strata, upstream `llama-server`, or
another llama.cpp-derived server. This is the backend in day-to-day use.

*Last reviewed 2026-12-08 against `src/agents/llamacpp_config.py`, `.env.example` and
`scripts/serve_qwen4exp.sh`.*

## What runs today

| | |
|---|---|
| Model | Qwen3.8-Flash-Next, a 176B mixture-of-experts model, `UD-Q4_K_XL` GGUF quantisation |
| Server | Strata 0.2.x on `127.0.0.1:8080`, API key required, one slot |
| Hardware | Dual-socket workstation, 2× RTX 2080 Ti; most of the model is resident in RAM |
| Context window | 131,072 tokens |

Why a local server: queries and tool results stay on the box for inference. LangSmith tracing is
a separate hosted service and is not covered by that statement; see [langsmith.md](langsmith.md).

## Configuration

All of it is in `.env` (template: `.env.example`).

```bash
LLM_BACKEND=llamacpp

LLAMACPP_BASE_URL=http://127.0.0.1:8080/v1
LLAMACPP_MODEL=qwen3.8-flash-next-unsloth-ud-q4_k_xl   # the name the server reports
LLAMACPP_API_KEY=<server key>                           # or not-needed

LLAMACPP_N_CTX=131072            # context declared to LangChain; keep in step with the server
LLAMACPP_MAX_TOKENS=8192         # output ceiling per model call; reasoning counts against it
LLAMACPP_REASONING_EFFORT=low    # low | medium | high | "" (send nothing)
LLAMACPP_VALIDATE_ON_INIT=true   # one blocking test call at startup; the web server turns it off
LLAMACPP_STREAM_CHUNK_TIMEOUT_S=0   # streaming silence watchdog in seconds, 0 = off
```

Notes on the ones that have caused trouble:

- **`LLAMACPP_MODEL` must match the name the server reports.** Strata rejects a mismatched name
  with `model_not_found`. Check with the `curl` under *Verify* below.
- **`LLAMACPP_API_KEY`**: `not-needed` sends no `Authorization` header. Any other value is sent as
  a Bearer token on every request, including the `/v1/models`, `/health` and `/slots` probes.
- **`LLAMACPP_REASONING_EFFORT=low`** prevents blank answers: with a higher setting the model can
  spend the whole output budget on reasoning and return nothing (`finish_reason=length`).
- **`LLAMACPP_STREAM_CHUNK_TIMEOUT_S=0`**: `langchain-openai`'s default of 120 s ends a turn
  whenever a large tool result makes the next prefill take longer than that in silence.

The code's fallbacks when a variable is unset (`http://localhost:58123/v1`,
`Qwen_Qwen3-14B-Q5_K_M.gguf`) date from the first llama.cpp setup. Set the variables explicitly.

## Option A: Strata (current)

Strata is a closed, precompiled llama.cpp-derived server with an expert cache, KV streaming and
speculative decoding, installed on this machine by a collaborator. It serves the same
`UD-Q4_K_XL` files on port 8080 behind an API key, with one slot, and holds both GPUs, so
`llama-server` cannot run at the same time.

```bash
LLAMACPP_BASE_URL=http://127.0.0.1:8080/v1
LLAMACPP_MODEL=qwen3.8-flash-next-unsloth-ud-q4_k_xl
LLAMACPP_API_KEY=$(cat ~/.strata-api-key.plenum)
```

- The key is required on every request, even from localhost.
- Strata reports `cached_tokens: 0` in `usage`; the app reads the real prefix-reuse count from
  `timings.cache_n`.
- The web chat's status panel shows the server as "Strata" because the server names itself in
  its `/health` response.
- Measured on the full 90-question v5 benchmark against `llama-server` on the same weights:
  agent time 14,396 → 8,603 s (1.67× faster), 33.9 → 19.2 s per model call, correctness
  0.922 → 0.939. Details: `docs/development/2026-11-08_strata-inference-server.md`.

## Option B: upstream llama-server

`scripts/serve_qwen4exp.sh` starts `llama-server` on port 58123 with the settings that were
measured to matter on this hardware:

```bash
./scripts/serve_qwen4exp.sh          # optional argument: port (default 58123)
```

```bash
LLAMACPP_BASE_URL=http://localhost:58123/v1
LLAMACPP_MODEL=qwen3.8-flash-next-UD-Q4_K_XL   # the script's --alias
LLAMACPP_API_KEY=not-needed
```

What the script sets, and why:

| Flag | Reason |
|---|---|
| `taskset -c 10-19,30-39` and `--numa isolate -t 10` | Pin to NUMA node 1. Without isolation the server loses about a third of its decode speed on this dual-socket box; node 1 decoded 15.7 tok/s against 11.7 on node 0. |
| `-c 131072` | Context window. A smaller one cost correctness (8/12 → 11/12 on a stratified sample). |
| `-b 2048 -ub 2048` | Batch size: 3.8× faster prefill. |
| `--load-mode none` | Weights loaded into pinned RAM: prefill 97 → 219 tok/s on real agent traffic. |
| `-ngl 999 -ncmoe 48`, `-ot 'per_layer_token_embd=CPU'` | GPU/CPU split for the MoE layers. |
| `--jinja`, `-fa auto` | Chat template with tool calling; flash attention. |

The first start pages about 105 GiB from disk; later starts are warm. The server has one slot, so
the web chat runs one turn at a time and queues the rest.

Measured dead ends, so nobody repeats them: llama.cpp's GPU expert cache (`--moe-cache-mib`) was
slower than no cache at every size that fits
(`docs/development/2026-10-17_moe-cache-ab-and-server-switch.md`); n-gram speculation had 0 of 163
drafts accepted and draft-model speculation was not possible
(`docs/development/2026-09-21_week-in-review-v5-benchmark-and-local-inference.md`).

## Verify

```bash
# Which model name does the server report? (drop the header if no key is needed)
curl -s -H "Authorization: Bearer $LLAMACPP_API_KEY" http://127.0.0.1:8080/v1/models \
  | python3 -m json.tool

# One question through the agent
./venv/bin/python -m src.main --batch "How many sites are there?"

# Through the web backend, without a browser
./venv/bin/python scripts/ws_smoke.py "What sites do I have?" --usage
```

The web chat's status panel (`docs/setup/web-chat.md`) shows the server name, the model, whether
the slot is busy and how full the context is.

## Switching backends

```bash
LLM_BACKEND=llamacpp     # local server, settings above
LLM_BACKEND=ollama       # Ollama, local or cloud; see ollama-cloud.md
```

Restart the CLI or `python -m src.web` after changing `.env`. To test a model without editing
`.env`: `./venv/bin/python -m src.main --model <name>`.

In code:

```python
from src.agents.netbox_agent import create_netbox_agent

agent = await create_netbox_agent(backend="llamacpp")   # model and URL from .env
```

`src/agents/llamacpp_config.py` also exposes `get_llamacpp_models()` and `get_model_info()` for
listing what the server offers.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `model_not_found` | `LLAMACPP_MODEL` does not match the server's reported name. Run the `curl` above and copy the `id`. |
| 401 on any request | The server wants a key. Set `LLAMACPP_API_KEY`; Strata requires it even locally. |
| Connection refused | Nothing is listening on the port in `LLAMACPP_BASE_URL`. Strata is on 8080, the serve script on 58123. |
| Blank answer, `finish_reason=length` | Reasoning used the output budget. Keep `LLAMACPP_REASONING_EFFORT=low`, or raise `LLAMACPP_MAX_TOKENS`. |
| Turn dies after a long silence | A large tool result made prefill exceed the stream watchdog. Keep `LLAMACPP_STREAM_CHUNK_TIMEOUT_S=0`. |
| Second question waits | Expected: the server has one slot. The web chat shows the queue position. |
| `llama-server` will not start | Strata is running and holds both GPUs. Stop one before starting the other. |

## Choosing a model

There is no fixed recommendation table; the evidence is the benchmark.

- Every local model tried before Qwen3.8-Flash-Next failed the *simple* tier of the v5 benchmark.
  It was the first to pass (11/12 on a stratified sample, then 0.906 on the full 90 questions),
  so on this project small local models are not sufficient.
- Cost is time, not capability: a full 90-question run takes 2.2 to 2.4 hours of agent time on
  Strata (8,060 and 8,603 s on the two recorded runs).
- To evaluate another model, run `netbox-benchmark-v5` on it (command in `CLAUDE.md`,
  *Development Workflow*) and compare with the latest full run in `docs/traces/`.

## Related

- `docs/development/2026-11-08_strata-inference-server.md`: the server switch and its measurement
- `docs/development/2026-10-17_moe-cache-ab-and-server-switch.md`: llama-server flags, measured
- `docs/development/2026-09-21_week-in-review-v5-benchmark-and-local-inference.md`: first local
  frontier run, wins and dead ends
- [LangChain OpenAI chat integration](https://docs.langchain.com/oss/python/integrations/chat/openai)
  (the connector used, pointed at the local server)
- [DeepAgents overview](https://docs.langchain.com/oss/python/deepagents/overview)
