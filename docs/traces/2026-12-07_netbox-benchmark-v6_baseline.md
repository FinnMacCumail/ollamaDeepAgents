# netbox-benchmark-v6 [baseline] — 2026-12-07 02:15 UTC

- Dataset: **netbox-benchmark-v6** (90 examples; generated set, not in the repository)
- Instance: NetBox 4.3.3 at `http://localhost:8001`; snapshot `10-ex-networks-import-20261129.dump`; built 2026-12-06T23:47:19+00:00 seed 6
- Evaluators: entity_coverage · completeness · tool_calls · **correctness**
- Tool-call budgets: simple≤3, medium≤7, advanced≤12

## Leaderboard (ranked by correctness ↓)

| # | Model (experiment) | correctness | completeness | entity_cov | tool_calls | errors |
|---|---|---|---|---|---|---|
| 1 | `llamacpp-qwen3.8-flash-next-unsloth-ud-q4_k_xl-v6-baseline-fee731d0` | 1.0 | 0.983 | 1.0 | 4.289 | 0 |

## Per-tier breakdown

### `llamacpp-qwen3.8-flash-next-unsloth-ud-q4_k_xl-v6-baseline-fee731d0`

| tier | n | correctness | completeness | entity_cov | tool_calls | budget |
|---|---|---|---|---|---|---|
| simple | 30 | 1.0 | 1.0 | 1.0 | 2.0 | ≤3 |
| medium | 30 | 1.0 | 0.983 | 1.0 | 5.533 | ≤7 |
| advanced | 30 | 1.0 | 0.967 | 1.0 | 5.333 | ≤12 |

## Per-question detail (by category; the questions name real organisations and stay in LangSmith)

### `llamacpp-qwen3.8-flash-next-unsloth-ud-q4_k_xl-v6-baseline-fee731d0`

| category | tier | correctness | completeness | entity_cov | tool_calls | over | err |
|---|---|---|---|---|---|---|---|
| absence-device-serial | simple | 1.0 | 1.0 | None | 1.0 |  |  |
| absence-tenant-devices | simple | 1.0 | 1.0 | None | 3.0 |  |  |
| absence-tenant-devices | simple | 1.0 | 1.0 | None | 3.0 |  |  |
| cluster-device-count | simple | 1.0 | 1.0 | None | 2.0 |  |  |
| device-asset-tag-lookup | simple | 1.0 | 1.0 | 1.0 | 1.0 |  |  |
| device-changelog-count | simple | 1.0 | 1.0 | None | 3.0 |  |  |
| device-rack-position | simple | 1.0 | 1.0 | 1.0 | 1.0 |  |  |
| device-rack-position | simple | 1.0 | 1.0 | 1.0 | 2.0 |  |  |
| device-serial-lookup | simple | 1.0 | 1.0 | 1.0 | 1.0 |  |  |
| device-serial-lookup | simple | 1.0 | 1.0 | 1.0 | 1.0 |  |  |
| device-status-meaning | simple | 1.0 | 1.0 | 1.0 | 1.0 |  |  |
| device-status-meaning | simple | 1.0 | 1.0 | 1.0 | 1.0 |  |  |
| device-status-meaning | simple | 1.0 | 1.0 | 1.0 | 1.0 |  |  |
| ip-to-device | simple | 1.0 | 1.0 | 1.0 | 2.0 |  |  |
| rack-device-list | simple | 1.0 | 1.0 | 1.0 | 3.0 |  |  |
| rack-occupancy-empty | simple | 1.0 | 1.0 | None | 3.0 |  |  |
| rack-occupancy-empty | simple | 1.0 | 1.0 | None | 3.0 |  |  |
| rack-occupancy-held | simple | 1.0 | 1.0 | 1.0 | 3.0 |  |  |
| rack-occupancy-held | simple | 1.0 | 1.0 | 1.0 | 3.0 |  |  |
| site-device-count | simple | 1.0 | 1.0 | None | 2.0 |  |  |
| site-device-count | simple | 1.0 | 1.0 | None | 2.0 |  |  |
| site-rack-list | simple | 1.0 | 1.0 | 1.0 | 2.0 |  |  |
| site-rack-list | simple | 1.0 | 1.0 | 1.0 | 2.0 |  |  |
| site-rack-list | simple | 1.0 | 1.0 | 1.0 | 2.0 |  |  |
| tenant-device-count | simple | 1.0 | 1.0 | None | 2.0 |  |  |
| tenant-device-count | simple | 1.0 | 1.0 | None | 2.0 |  |  |
| tenant-device-count | simple | 1.0 | 1.0 | None | 2.0 |  |  |
| tenant-device-list | simple | 1.0 | 1.0 | 1.0 | 2.0 |  |  |
| tenant-device-list | simple | 1.0 | 1.0 | 1.0 | 2.0 |  |  |
| tenant-device-list | simple | 1.0 | 1.0 | 1.0 | 2.0 |  |  |
| absence-site-status | medium | 1.0 | 1.0 | None | 5.0 |  |  |
| absence-site-status | medium | 1.0 | 1.0 | None | 3.0 |  |  |
| absence-tenant-racks | medium | 1.0 | 1.0 | None | 3.0 |  |  |
| device-cabled-no | medium | 1.0 | 1.0 | None | 5.0 |  |  |
| device-cabled-to | medium | 1.0 | 1.0 | 1.0 | 14.0 | ⚠ |  |
| device-cabled-to | medium | 1.0 | 1.0 | 1.0 | 11.0 | ⚠ |  |
| device-cabled-yes | medium | 1.0 | 1.0 | None | 12.0 | ⚠ |  |
| device-changelog-updates | medium | 1.0 | 1.0 | None | 7.0 |  |  |
| device-placement | medium | 1.0 | 1.0 | 1.0 | 2.0 |  |  |
| device-placement | medium | 1.0 | 1.0 | 1.0 | 1.0 |  |  |
| device-placement | medium | 1.0 | 1.0 | 1.0 | 1.0 |  |  |
| rack-max-occupancy | medium | 1.0 | 1.0 | 1.0 | 2.0 |  |  |
| rack-max-occupancy | medium | 1.0 | 1.0 | 1.0 | 2.0 |  |  |
| rack-max-occupancy | medium | 1.0 | 1.0 | 1.0 | 2.0 |  |  |
| site-cable-status-count | medium | 1.0 | 1.0 | None | 2.0 |  |  |
| site-manufacturer-count | medium | 1.0 | 1.0 | None | 11.0 | ⚠ |  |
| site-role-count | medium | 1.0 | 1.0 | None | 4.0 |  |  |
| site-role-count | medium | 1.0 | 1.0 | None | 3.0 |  |  |
| site-status-list | medium | 1.0 | 1.0 | 1.0 | 2.0 |  |  |
| site-status-list | medium | 1.0 | 1.0 | 1.0 | 2.0 |  |  |
| tenant-at-site-no | medium | 1.0 | 1.0 | None | 3.0 |  |  |
| tenant-at-site-yes | medium | 1.0 | 1.0 | None | 3.0 |  |  |
| tenant-rack-list | medium | 1.0 | 0.5 | 1.0 | 2.0 |  |  |
| tenant-role-count | medium | 1.0 | 1.0 | None | 4.0 |  |  |
| tenant-site-list | medium | 1.0 | 1.0 | 1.0 | 2.0 |  |  |
| tenant-site-list | medium | 1.0 | 1.0 | 1.0 | 2.0 |  |  |
| tenant-site-primary-ip-count | medium | 1.0 | 1.0 | None | 3.0 |  |  |
| tenant-top-role | medium | 1.0 | 1.0 | 1.0 | 46.0 | ⚠ |  |
| tenant-top-site | medium | 1.0 | 1.0 | 1.0 | 5.0 |  |  |
| tenant-top-site | medium | 1.0 | 1.0 | 1.0 | 2.0 |  |  |
| absence-false-premise-site | advanced | 1.0 | 0 | None | 5.0 |  |  |
| absence-tenant-non-active | advanced | 1.0 | 1.0 | None | 2.0 |  |  |
| absence-unracked | advanced | 1.0 | 1.0 | None | 6.0 |  |  |
| asset-tag-without-serial | advanced | 1.0 | 1.0 | None | 7.0 |  |  |
| cable-far-end | advanced | 1.0 | 1.0 | 1.0 | 4.0 |  |  |
| cable-far-end | advanced | 1.0 | 1.0 | 1.0 | 8.0 |  |  |
| decommissioning-still-cabled | advanced | 1.0 | 1.0 | None | 9.0 |  |  |
| empty-rack-list | advanced | 1.0 | 1.0 | 1.0 | 3.0 |  |  |
| empty-rack-list | advanced | 1.0 | 1.0 | 1.0 | 3.0 |  |  |
| manufacturer-site-spread | advanced | 1.0 | 1.0 | None | 5.0 |  |  |
| patch-panel-landing | advanced | 1.0 | 1.0 | 1.0 | 10.0 |  |  |
| pdu-most-power-cables | advanced | 1.0 | 1.0 | 1.0 | 29.0 | ⚠ |  |
| primary-ip-to-rack | advanced | 1.0 | 1.0 | 1.0 | 4.0 |  |  |
| rack-all-active-no | advanced | 1.0 | 1.0 | 1.0 | 3.0 |  |  |
| rack-all-active-yes | advanced | 1.0 | 1.0 | None | 4.0 |  |  |
| rack-changelog-leader | advanced | 1.0 | 1.0 | 1.0 | 8.0 |  |  |
| site-role-has-ip-no | advanced | 1.0 | 1.0 | None | 3.0 |  |  |
| site-role-has-ip-yes | advanced | 1.0 | 1.0 | None | 3.0 |  |  |
| site-role-not-active-count | advanced | 1.0 | 1.0 | None | 3.0 |  |  |
| site-role-not-active-count | advanced | 1.0 | 1.0 | None | 3.0 |  |  |
| site-role-top3 | advanced | 1.0 | 1.0 | 1.0 | 7.0 |  |  |
| site-role-top3 | advanced | 1.0 | 1.0 | 1.0 | 5.0 |  |  |
| site-status-comparison | advanced | 1.0 | 1.0 | None | 4.0 |  |  |
| site-top-customer | advanced | 1.0 | 1.0 | 1.0 | 2.0 |  |  |
| tenant-footprint | advanced | 1.0 | 1.0 | 1.0 | 5.0 |  |  |
| tenant-footprint | advanced | 1.0 | 1.0 | 1.0 | 3.0 |  |  |
| tenant-non-active-list | advanced | 1.0 | 1.0 | 1.0 | 2.0 |  |  |
| tenant-non-active-list | advanced | 1.0 | 1.0 | 1.0 | 2.0 |  |  |
| tenant-site-status-count | advanced | 1.0 | 1.0 | None | 3.0 |  |  |
| unracked-device-list | advanced | 1.0 | 1.0 | 1.0 | 5.0 |  |  |
