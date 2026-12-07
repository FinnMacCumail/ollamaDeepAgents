# netbox-benchmark-v6 [smithdb-subset2] — 2026-12-07 18:10 UTC

- Dataset: **netbox-benchmark-v6** (6 examples; generated set, not in the repository)
- Instance: NetBox 4.3.3 at `http://localhost:8001`; snapshot `10-ex-networks-import-20261129.dump`; built 2026-12-06T23:47:19+00:00 seed 6
- Evaluators: entity_coverage · completeness · tool_calls · **correctness**
- Tool-call budgets: simple≤3, medium≤7, advanced≤12

## Leaderboard (ranked by correctness ↓)

| # | Model (experiment) | correctness | completeness | entity_cov | tool_calls | errors |
|---|---|---|---|---|---|---|
| 1 | `llamacpp-qwen3.8-flash-next-unsloth-ud-q4_k_xl-v6-smithdb-subset2-dd44ff70` | 1.0 | 1.0 | 1.0 | 2.5 | 0 |

## Per-tier breakdown

### `llamacpp-qwen3.8-flash-next-unsloth-ud-q4_k_xl-v6-smithdb-subset2-dd44ff70`

| tier | n | correctness | completeness | entity_cov | tool_calls | budget |
|---|---|---|---|---|---|---|
| simple | 2 | 1.0 | 1.0 | 1.0 | 2.0 | ≤3 |
| medium | 2 | 1.0 | 1.0 | 1.0 | 2.5 | ≤7 |
| advanced | 2 | 1.0 | 1.0 | 1.0 | 3.0 | ≤12 |

## Per-question detail (by category; the questions name real organisations and stay in LangSmith)

### `llamacpp-qwen3.8-flash-next-unsloth-ud-q4_k_xl-v6-smithdb-subset2-dd44ff70`

| category | tier | correctness | completeness | entity_cov | tool_calls | over | err |
|---|---|---|---|---|---|---|---|
| site-device-count | simple | 1.0 | 1.0 | None | 2.0 |  |  |
| site-rack-list | simple | 1.0 | 1.0 | 1.0 | 2.0 |  |  |
| site-role-count | medium | 1.0 | 1.0 | None | 3.0 |  |  |
| site-status-list | medium | 1.0 | 1.0 | 1.0 | 2.0 |  |  |
| empty-rack-list | advanced | 1.0 | 1.0 | 1.0 | 3.0 |  |  |
| site-role-not-active-count | advanced | 1.0 | 1.0 | None | 3.0 |  |  |
