# 2026-12-06: netbox-benchmark-v6 — the stratified set over the imported instance

**A 90-question benchmark in the v5 shape, generated against the real-world import on port
8001, with every answer computed live by the read-only token and the question set kept out of
this public repository.** v5's questions are written against the demo instance and the seeded
Halvorsen tenant (port 8000); none of them has ground truth on the imported data, and a third
of v5's domains (prefixes, VLANs, VMs, circuits, power feeds) do not exist in the export. v6
replaces the questions and keeps everything else: the four evaluators, the sync loader, the
per-tier budgets, the record format and the authoring rules.

Code: `tests/eval/dataset_v6.py` (schema, validator, loader, LangSmith sync),
`scripts/benchmark_v6/` (`client.py` read-only ground-truth client, `archetypes.py` the 30
archetypes, `build.py` the command), `tests/eval/run_matrix_v6.py` (runner),
`tests/test_benchmark_v6.py` (20 unit tests on synthetic rows). Related:
`2026-11-29_ex-netbox-import.md`, `docs/setup/netbox-ex-instance.md`,
`2026-09-16_v5-question-authoring-plan.md`, research ADR-0037.

## What is different about the data, and what it forced

| | v5 (demo + seeded tenant, :8000) | v6 (imported export, :8001) |
|---|---|---|
| objects | 141 devices, 52 racks, 30 sites, 12 tenants; prefixes, VLANs, VMs, circuits, feeds | 1,450 devices, 160 racks, 22 sites, 94 tenants, 5,111 cables, 472 addresses; no IPAM beyond addresses, no VMs, no circuits, no feeds |
| names | synthetic | real customers, sites, hostnames |
| islands (shortcut axis) | seeded tenant vs demo data | by tenant named: `operator` (the network operator, 961 devices), `major` (the one large customer, 219), `tail` (55 smaller tenants, 247), `unscoped` (site- or instance-scoped) |
| sites | carry tenants | carry none; every site-scoped question is `unscoped` |
| change log | seeded history with deletions | one user, one day, create + update only; only object-scoped history is askable |
| serials / asset tags / primary IPs | seeded on the enriched tenant | operator devices only (896 / 563 / 468); the major customer's devices carry none, which gives the absence twin for the serial lookup |
| sensitive fields | none | a rack lock-combination custom field on 150 racks; free-text comments |
| where the questions live | `tests/eval/dataset_v5.py`, committed | a JSON file beside the data, outside the repo |

**Privacy rule.** The repository is public. No question, reference answer or entity may be
committed, and no record written under `docs/` may contain one. The builder writes to
`~/dev/netboxdev/ex-netbox-data/benchmark-v6/netbox-benchmark-v6.json` (override with
`BENCHMARK_V6_PATH`), strips the lock-combination field and comment text from every record it
reads, and the validator rejects any question or reference containing "combination", "lock
code", "key code", "password" or "passcode". The runner's per-question table lists categories,
not questions; the questions themselves are in LangSmith (`netbox-benchmark-v6`), where the
import note already accepted that traces carry the data.

## How a question is made

An archetype is a function over the loaded tables: it builds a candidate pool, picks targets
deterministically (seeded, spread across the islands it is asked for, preferring objects no
earlier archetype anchored on), computes the answer with live REST calls through the read-only
token, and renders the question, the three-block reference (`ANSWER / ACCEPTABLE VARIANTS /
CONTRADICTIONS`, at most 50 words) and the entities from a template. The exact filter string
of every call is the item's `source_query`, so the answer is recomputable after a re-import.

Three guards are mechanical rather than editorial:

- **Every scoped call must narrow the table.** The client refuses a filter that returns the
  endpoint's unfiltered total (ADR-0041/0045/0047: NetBox answers an unknown key or an
  unhonoured value with 200 and everything). A ground-truth answer cannot be an ignored filter.
- **No bare superlative.** "Most devices", "most cables", "top three roles" are only asked
  where the maximum is verified unique (and the third is above the fourth).
- **Entities are identifiers.** Device, rack, site, tenant and role names, serials, addresses;
  never counts, never digit-only strings (rack names like `07.07.36`, numeric serials and
  asset tags are excluded), never anything that appears in the question. Lists are bounded at
  two to five named objects.

v5's rules carried over unchanged: tier is retrieval mechanism, every island in every tier,
absence items carry no entities and have a twin with identical phrasing over a non-empty
target, scope ambiguities become contrast pairs, no relative-time phrasing, every entity a
substring of its own answer block.

## The 30 archetypes

| tier | count (7) | list (7) | value (6) | boolean (4) | explanation (3) | absence (3) |
|---|---|---|---|---|---|---|
| simple | site device count ×2, tenant device count ×3 (one per island), device change-log count, cluster member count | site rack list ×3, tenant device list ×3, rack device list | serial ×2, asset tag, rack + position ×2, address → device | rack occupancy ×4 (two empty, two held) | device status and its meaning ×3 (one per island, three different statuses) | tenant with racks but no devices ×2 (twin: tenant device list), device without serial (twin: serial lookup) |
| medium | site × role ×2, site cable status, tenant × role, site × manufacturer, device update records, tenant × site with primary IP | site × status device list ×2, tenant's sites ×2, "what is X cabled to" across all port kinds ×2, tenant's racks | rack with most devices at site ×3, tenant's busiest site ×2, operator's commonest role | tenant at site yes/no, device cabled yes/no | device placement (site, rack, U, tenant) ×3 | status absent at site ×2 (twin: site × status list), tenant with devices but no racks (twin: tenant racks) |
| advanced | site × role not active ×2, two-site status comparison, decommissioning devices with a connected cable, asset tag without serial, manufacturer's site spread, tenant × site × status | empty racks at site ×2, tenant's non-active devices ×2, top-three roles at site ×2, unracked devices at site | cable far end ×2, primary address → rack, rack's change-log or cable leader, PDU with most power cables, biggest customer at site after the operator | role has a primary IP yes/no, rack all active yes/no | cable into a patch panel (front or rear port), tenant footprint ×2 | no unracked devices (twin: unracked list), tenant all active (twin: non-active list), false-premise site (twin: empty racks) |

The "cabled to" archetype is the failure the 29 November web-chat trace recorded (8 of 9
cables, the console port never queried), now a scored medium item on two islands. The
patch-panel and far-end items exercise the port kinds the importer inferred; NetBox accepted
every planned cable, so the pairs are consistent even where a kind is a guess.

## Build result (seed 6, 2026-12-06 23:47 UTC)

```
examples: 90
  difficulty  : advanced 30, medium 30, simple 30
  answer_type : absence 9, boolean 12, count 21, explanation 9, list 21, value 18   (v5's exact mix)
  domain      : dcim 49, tenancy 17, cabling 9, assets 5, ipam 5, changelog 3, power 1, virt 1
  island      : unscoped 39, tail 22, operator 18, major 11; every island in every tier
  ground-truth calls recorded: 465; validation errors: 0; warnings: 2 four-character rack entities
```

Provenance in the file: NetBox 4.3.3 at `http://localhost:8001`, snapshot
`10-ex-networks-import-20261129.dump` (sha256 `be2b0cc7…68af`), seed, object counts, call count.
The runner refuses to score the set against a different URL or NetBox version unless
`EVAL_V6_IGNORE_PROVENANCE=1`.

**Independent cross-check.** 47 of the 90 answers (every device count, device and rack list,
serial, rack-maximum and cable-count item) were recomputed from a full table dump taken before
the builder existed: 0 mismatches. The remaining 43 are the join and trace items whose
`source_query` is the only practical recomputation path.

**What is weaker than v5 and stated up front.** 39 items carry no entity (every count, absence
and most boolean items), so `entity_coverage` is defined on 51 items and `correctness` is the
primary metric throughout, as it already was. Twelve warnings name item pairs whose entities
coincide (the same status label on two items; a tenant's sites named by both its site-list and
footprint items); `correctness_judge` tells those apart, `entity_coverage` does not. The
change-log domain is thin (3 items) because the import's history has one actor on one day.
Rack elevations are all 1U and only cabled ports exist, so nothing asks about free units or
port utilisation. The per-site composition is uneven by construction (one site holds 329
devices); the builder prefers unused anchors but the major tenant is one object and recurs.

## Running it

```bash
# build (or rebuild after a re-import); refuses port 8000; writes outside the repo
./venv/bin/python -m scripts.benchmark_v6.build            # --dry-run, --seed N, --show-questions
# smoke: first two items of each tier
EVAL_SUBSET=2 EVAL_MAX_CONCURRENCY=1 ./venv/bin/python -m tests.eval.run_matrix_v6
# full 90
EVAL_VARIANT=baseline EVAL_MAX_CONCURRENCY=1 ./venv/bin/python -m tests.eval.run_matrix_v6
```

The runner defaults to `llamacpp:$LLAMACPP_MODEL`. Strata now rejects a model name other than
the one it serves (`model_not_found`), so `EVAL_MODELS` must use the reported name
(`qwen3.8-flash-next-unsloth-ud-q4_k_xl`), which `.env` carries; the first smoke attempt used
the old alias and every call 404ed. Records go to `docs/traces/<date>_netbox-benchmark-v6_<variant>.md`
with categories in place of questions.

## Smoke run (2026-12-06 23:50–23:58 UTC)

`EVAL_SUBSET=2`, Strata, `qwen3.8-flash-next-unsloth-ud-q4_k_xl`, judge `gpt-oss:20b`; LangSmith
`llamacpp-qwen3.8-flash-next-unsloth-ud-q4_k_xl-v6-baseline-subset2-639ca849`; record
`docs/traces/2026-12-06_netbox-benchmark-v6_baseline-subset2.md`.

| tier | n | correctness | completeness | tool calls (budget) |
|---|---|---|---|---|
| simple | 2 | 1.0 | 1.0 | 2.0 (≤3) |
| medium | 2 | 1.0 | 1.0 | 3.5 (≤7) |
| advanced | 2 | 1.0 | 1.0 | 5.0 (≤12) |

Six of six, 8 min 7 s, no tool errors, no validator rejections, no envelope warnings. The
end-to-end path is proven: generated set → LangSmith sync → agent on the imported instance →
four evaluators → record. What it does not prove: the first run's subset took the first two
items of each tier, which were the same count archetype twice; the picker now spreads a
subset over answer types, so the next smoke exercises lists, lookups, booleans and absences.
The full 90 ran next (below).

## Full run (2026-12-07 00:04–02:15 UTC)

`EVAL_VARIANT=baseline EVAL_MAX_CONCURRENCY=1`, Strata, `qwen3.8-flash-next-unsloth-ud-q4_k_xl`,
judge `gpt-oss:20b` on CPU; LangSmith `llamacpp-qwen3.8-flash-next-unsloth-ud-q4_k_xl-v6-baseline-fee731d0`;
record `docs/traces/2026-12-07_netbox-benchmark-v6_baseline.md`.

| tier | n | correctness | completeness | entity_cov (defined) | tool calls mean | over budget |
|---|---|---|---|---|---|---|
| simple | 30 | 1.0 | 1.0 | 1.0 (21) | 2.0 (≤3) | 0 |
| medium | 30 | 1.0 | 0.983 | 1.0 (16) | 5.5 (≤7) | 5 |
| advanced | 30 | 1.0 | 0.967 | 1.0 (14) | 5.3 (≤12) | 1 |
| **all** | 90 | **1.0** | 0.983 | 1.0 (51) | 4.3 | 6 |

| | v5 envelope run (2026-11-09, demo :8000) | v6 baseline (imported :8001) |
|---|---|---|
| correctness | 0.961 | 1.0 |
| agent time (sum of root-run latency) | 8,060 s | 2,832 s (median 21 s, p90 63 s, max 220 s per question) |
| wall clock | 5 h 20 m | 2 h 11 m |
| model calls | 384 | 395 |
| tool calls | — | 386 (276 `get_objects`, 46 `graphql`, 23 `get_object_by_id`, 21 `graphql_schema`, 9 changelog, 8 search, 3 skill reads) |
| prompt / completion tokens | 5.10 M / — | 4.12 M / 82 k |
| run errors | 0 | 0 |

**The judge was checked, not trusted.** All 90 `correctness` comments cite the specific figure or
names that matched the reference. The two `completeness` dissents were read against the trace and
are both judge error: on the false-premise site item the judge wanted racks listed for a site that
does not exist (correctness 1.0, the agent said so); on the tenant-rack-list item the agent named
the tenant's five racks exactly as the reference does, and the judge mistook the three-name entity
list (two rack names are too short to be entities) for the full set.

**Detector activity.** 46 `INCOMPLETE` pagination lines, 0 `WARNING`, 0 `NOTE` in tool output (the
one of each that a text search finds is the skill file the agent read three times). The schema
filter validator (ADR-0041) rejected 27 REST calls: `device_role_id` 23 times, `cable_id` 2,
`device_id` 2. Three `ToolException`s were converted to structured errors and recovered
(`object_type` omitted on a paginated follow-up ×2; `fields` passed to the change-log tool ×1).

**Where the cost went.** Six items exceeded budget: the two "cabled to" items (14 and 11 calls,
one per port kind, answers correct), the cabled-yes boolean (12), site × manufacturer (11), the
PDU-with-most-power-cables value (29) and the operator's commonest role (46). The 46-call trace is
the composite-read case in miniature: the agent enumerated 21 roles with `device_role_id` in one
parallel batch, received 21 identical validator rejections, then re-enumerated all 21 with
`role_id` and `limit=1` to read `matched_count`, and answered correctly. Two things are visible
there: the resolve → enumerate → aggregate pattern that lever 2 of the platform plan proposes to
do in Python, and that a parallel tool batch repeats one wrong key N times before the model reads
the first rejection. Peak single-question context was 404 k prompt tokens.

**What the ceiling means.** v6 as built does not discriminate at the top: the agent is at 1.0 on the
first run, so the benchmark's signal on this model is cost (tool calls, overruns, tokens, agent
time), not correctness. It is a sound regression floor for the imported instance and a gate for
levers 2 and 3 on efficiency. To regain headroom on correctness the advanced tier needs archetypes
that the current data can support but the current set does not ask: multi-hop cable traces through
patch panels to the far-end device's tenant, cross-site tenant aggregates with a tie to break,
change-log joins (which device at site X was updated most), and absence items whose twin sits in
another island. That is a seed-7 build with a widened `PLAN`, not a redesign.
