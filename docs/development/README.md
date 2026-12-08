# Development Notes

Development decisions, session summaries, and implementation notes.

## Purpose

This directory contains:
- Development session summaries
- Implementation decisions and rationale
- Bug fixes and their analysis
- Planning documents
- Chronological development history

## Available Documents

### [2026-12-07: LangSmith SmithDB migration — two deprecated read calls replaced](2026-12-07_langsmith-smithdb-migration.md)
**LangSmith retires the v1 run-read endpoints behind `Client.list_runs` / `read_run` (410s ramp from 2026-12-08, gone 2027-01-31); the four callers here now go through `src/utils/langsmith_runs.py`, a shim over the v2 `client.runs.query` that resolves project ids, pages, selects fields and keeps the async resource inside one loop.** Nothing else about the project's LangSmith use changes: tracing, datasets, `aevaluate`, feedback and `read_project` are not deprecated and SmithDB is the hosted backend already in use, not something to adopt.
**Key points:**
- Callers: web trace-link backfill, the base runner's quota and reuse checks, the v5 and v6 leaderboards. v3/v4 runners and legacy trace tools left on the old calls deliberately.
- Verified live against the 90-run v6 baseline (90 roots, 386 tool runs, same as the old API) and with the v6 smoke subset on the migrated runner; 6 unit tests on a fake client.

### [2026-12-06: netbox-benchmark-v6 — the stratified set over the imported instance](2026-12-06_benchmark-v6-imported-instance.md)
**A 90-question benchmark in the v5 shape, generated against the real-world import on port 8001 with every answer computed live by the read-only token, and the question set kept out of this public repository.** 30 archetypes, islands by tenant (operator / major / tail / unscoped), v5's exact answer-type mix per tier, absence twins, contrast pairs, no bare superlatives.
**Key points:**
- `scripts/benchmark_v6/build.py` selects targets, refuses any filter that fails to narrow the table, writes `~/dev/netboxdev/ex-netbox-data/benchmark-v6/netbox-benchmark-v6.json` with provenance (NetBox version, snapshot sha256, seed); `tests/eval/run_matrix_v6.py` syncs it to LangSmith and refuses a mismatched instance.
- 47 of 90 answers cross-checked against an independent table dump, 0 mismatches; 20 unit tests on synthetic rows.
- Privacy: lock combinations and comments stripped, sensitive words rejected, records list categories not questions.
- Full run 2026-12-07 (Strata, baseline): correctness 1.0 on all 90, completeness 0.983 (both dissents judge error), 84/90 within tool budget, 2,832 s agent time, 395 model calls, 4.12 M prompt tokens, 0 WARNING/NOTE firings; the 46-call operator-top-role trace is the composite-read case. The set is a regression floor, not a discriminator, until the advanced tier is widened.

### [2026-11-29: Importing three NetBox CSV exports into a second instance](2026-11-29_ex-netbox-import.md)
**160 racks, 1,450 devices and 5,111 of 5,570 cables from production table-view exports loaded into a second NetBox on port 8001, leaving the demo instance and the eval baseline untouched.** The exports carry no port lists, so ports are inferred from the cable rows (`scripts/import_ex_netbox/`).
**Key points:**
- A patch panel prints front and rear ports with the same names; identifying a port by (device, kind, name) recovered 908 cables that a per-name rule lost.
- Device types are all 1U, only cabled ports exist, primary addresses sit on a placeholder interface: port counts and elevations in that instance are not real.
- Importer is idempotent, refuses port 8000, and writes a row-by-row report of what it skipped. Data and tokens stay outside the repository.

### [2026-11-23: Web chat UI refresh](2026-11-23_web-chat-ui.md)
**Frontend-only rework of the Nuxt chat UI after a browser review found the phone drawer unusable and the sidebar unreachable at 768 px.** One-row header, centred reading column, collapsible sidebar / modal drawer with search, recency groups, pinning and undo-delete, one `Disclosure` component for every accordion, tool calls folded into a line above each answer, live progress line, sticky-bottom scrolling, theme toggle.
**Key points:**
- Root causes of the two broken states: a `position: fixed` overlay inside a transformed `<aside>`, and a raw `max-width: 768px` query overlapping Tailwind's `md:`. Now one breakpoint (`lg`) through Tailwind variants only.
- Non-layout fixes: sanitizer stripped `hr`/`del`, opening an old conversation bumped it to "Just now", cancel text ignored a failed rollback, pending tool calls stayed "running" after a cancel.
- Phone transcript share 0.65 -> 0.80 of the viewport; widest line at 1920 px 1,528 -> 768 px.
- Verified with Playwright at four widths plus two live turns; not verified on real phones, with touch styles, or with a screen reader. A dev server started before the change must be restarted.

### [2026-11-23: NetBox Platform MCP — the plan, what is built, and where to pick up](2026-11-23_netbox-platform-mcp-plan.md)
**Parking note for the 27 October Platform MCP review's three levers while work moves to the web UI.** Lever 1 (result envelope) shipped and measured; lever 2 (three composite reads) designed down to where they live (the wrapper) and how generic (a resolve-list-aggregate engine with three presets); lever 3 (upstream 1.2.2 reconciliation, four local patches, three unfiled issues) unbuilt.
**Key points:**
- What the review verified about Platform MCP, Code Mode, `netboxlabs/skills` and `netbox-branching`, and what it rejected on evidence.
- Code Mode and sandboxing: the June 2026 QuickJS spikes (mechanism works, model never used it, +13.7 % slower), the §15 re-trigger conditions, and the rule that any re-test must baseline against the composites, not the raw tools.
- Pick-up order: coverage count → power-estate preset → ladder → inventory, change-log stats → full v5 → lever 3 → Code Mode only if a trigger holds.

### [2026-11-09: Result envelope with a silently-unfiltered detector](2026-11-09_result-envelope.md)
**Every `netbox_get_objects` / `netbox_get_changelogs` result now starts with a header (`NETBOX_RESULT scope=... matched_count=N returned_count=M complete=...`), an `INCOMPLETE:` line with the next offset, and a `WARNING:` when a filtered call returned exactly the endpoint's unfiltered total** — the valid-key, dropped-value case the schema layer cannot see (the JSON-null bug that hid for two runs). First of the three levers from the 27 October Platform MCP review.
**Key points:**
- One `?limit=1` GET per endpoint, cached 10 min (`UnfilteredTotals`); fail-open everywhere; non-list tools and error paths untouched.
- On a hit, each scoped key is re-sent alone with an impossible value: ignored keys are named in the WARNING, honoured ones get a NOTE (the coincidences: `user_id=9` on change-logs, `device_type_id=8` on outlet templates). Replay: 25 of 533 scoped calls on 2026-10-18/19 hit the count rule, all ignored keys or dropped nulls, 0 honoured filters.
- Ladder 1 (count-only rule) went 7/10 on a tenant-scope detour that began before the warnings; the probe was added in response. Ladder 2 (probe): 837 s / 24 calls / 10 of 10, against 840 / 17 / 10 of 10 on 2026-10-20.
- Skill and system prompt tell the model to read the header first; session ladder gate recorded in `docs/traces/2026-11-09_netbox-session_result-envelope.*`.
- Full v5 on the merged code (2026-11-10, `...-v5-envelope-full-ced8482f`): 90/90, correctness 0.939 -> 0.961, agent time 8,603 -> 8,060 s, 412 -> 384 model calls, 400 -> 387 tool calls vs the 2026-11-08 Strata run. 304 headers, 42 INCOMPLETE, 2 NOTE (the predicted coincidences), 0 WARNING: the model sent no ignored key this run, so the warning path is still proven by replay and live checks only.

### [2026-11-08: Strata as the inference server — same weights, 1.67× the agent speed](2026-11-08_strata-inference-server.md)
**Switched the llamacpp backend to James's Strata 0.2.10 (closed ggml/llama.cpp-derived server, `:8080`, API key, one slot) serving the same UD-Q4_K_XL files;** three additions in `llamacpp_config.py` / `llama_status.py` (Bearer header on the `/models` and `/slots` probes, `timings.cache_n` fallback for the cached column, `timings` kept on non-streaming calls so every LangSmith model call carries server-side compute time).
**Key points:**
- Full v5 (`...-v5-strata-full-00b39a92`, trace `docs/traces/2026-11-08_netbox-benchmark-v5_strata-full.md`): 90/90, agent time 14,396 → 8,603 s (1.67×), 33.9 → 19.2 s per model call, correctness 0.922 → 0.939, identical model-call count (412 vs 411); per-call timings show 21 s total queue wait, so no interference from the shared slot.
- Wall was slower (5.3 → 5.9 h) only because the `gpt-oss:20b` judge ran on CPU — Strata leaves < 1 GB per GPU.
- 8-question subset first (1.73×, 8/8); idle-box probes: prefill 937 vs 219–315 tok/s, decode equal on agent output; James's 33.6 tok/s was short prose.
- llama-server cannot run beside Strata; `.env` switch documented, cloud-matrix re-run still owed.

### [2026-10-20: Schema-driven filter validation, implemented](2026-10-20_schema-validation-implemented.md)
**Implementation of the research plan (steps 0–5, 7):** filter names and enum values are now checked against a vendored index of NetBox's OpenAPI schema (`scripts/build_netbox_filter_index.py` → `src/tools/netbox_filter_index.json.gz`); GraphQL documents are validated with `graphql.validate` against the introspected schema; JSON null is normalised to `"null"` on the wire (it was being dropped); `regex`/`iregex` and GraphQL `ordering` un-whitelisted.
**Key points:**
- Replay gate over 1,237 recorded calls: 52/52 unknown-key calls rejected, 0 false positives, hand rules intact.
- Index: 145 endpoints, 11,520 params, 919 enums, 126/126 object types, 27.6 KB, 1 ms load; version warning at agent start.
- Same afternoon: the wrapper rebuilt MCP tools without `response_format="content_and_artifact"`, so every tool result reached the model twice (escaped text + structured copy, 2.4x across a run); fixed, 63,717 → 27,076 chars on the 68-device query.
- Session ladder after the tuple fix: **839 s / 17 calls / 10 of 10**, context at end 40,911 vs 70,321 tokens.
- Session ladder (before the tuple fix): **971 s / 15 calls / 10 of 10**, against 1,248 / 16 / 9.5 the day before; 0 validator rejections (no false positives). Full v5 run (step 6) held back on purpose.

### [2026-10-20: OpenAPI schema driven filter validation (research)](2026-10-20_openapi-schema-driven-filter-validation.md)
**Research report (four notes + prototype replay in `2026-10-20_openapi-validation-notes/`):** should the validator check filter keys against NetBox's OpenAPI schema? Yes, as layers in front of the hand rules: 54 true catches, 0 false positives on 1,237 recorded calls; graphql-core `validate` reproduces NetBox's messages; found that JSON null never reached NetBox and that `__regex` is silently ignored on 4.3.3.

### [2026-10-20: Draft upstream reports for the NetBox MCP server (not filed)](2026-10-20_upstream-issues-draft.md)
**Three defects found here, each verified live on NetBox 4.3.3 and carried as a local patch, written up as issue reports for `netboxlabs/netbox-mcp-server`:** `null` filter values dropped on the wire, the change-log `action` docstring verbs, and the search tool's default object types. Not yet filed; check the upstream tracker again first.

### [2026-10-19: The search tool could not see tenants, and a count question fetched the children](2026-10-19_search-cannot-see-tenants.md)
**Correction (MCP server search defaults + skill + prompt):** a 377 s / 9-call web-chat turn traced to `netbox_search_objects` returning eight empty lists for a tenant name (tenants were not in its default types), then two 73 KB / 46 KB child fetches where one role-filtered device query with `power_outlet_count` (2.7 KB) answers the question.
**Key points:**
- 26 of 35 (17 Oct) and 18 of 24 (18 Oct) benchmark searches returned nothing — nearly all tenant-name lookups — the largest remaining wasted-call category.
- Local MCP server now searches `tenancy.tenant`, `circuits.provider`, `dcim.manufacturer` by default (`d7809d9`, patch saved); skill sections on name resolution and per-parent counts; prompt lines.
- Full v5 run (`...-v5-search-types-full-ba60270e`, trace `docs/traces/2026-10-20_netbox-benchmark-v5_search-types-full.md`): fastest of the four runs — wall 5.26 → 5.14 h, median 113 → 97 s, tool calls 4.99 → 4.49; empty default-type searches 12 → 0; GraphQL usage fell back (53 → 17 queries); correctness 0.917 / completeness 0.972, inside judge spread. Tool-result size unchanged (next lever).
- Gate: session harness (`docs/traces/2026-10-19_netbox-session_search-types.*`): 1,248 s / 16 calls / 9.5 of 10, against 1,444 / 36 / 9.5 yesterday and 1,312 / 20 / 7.0 on 6 Oct; the tenant resolved in one search on turn 4.

### [2026-10-18: After `__in` — four more filters NetBox ignores, inverts or rejects](2026-10-18_filter-naming-after-in.md)
**Correction (validator + GraphQL pre-check + skills + prompt):** mined both 90-question v5 runs for wasted tool calls and verified each suspect filter live. "No X assigned" is `{"<x>_id": None}` only (`__empty`/`__isnull` silently ignored, `__n: null` inverted); `within` on ip-addresses silently ignored (`parent` is the filter); `vrf` wants an RD; the GraphQL skill was teaching an ID-list form NetBox 4.3.3 rejects.
**Key points:**
- 41 of 439 October tool calls (9%, ~23 min) were spent on these; GraphQL grammar errors were half of them.
- Validator now rejects `<relation>__empty`, `<relation>__n: null`, ip-address containment keys and `vrf`, each with the working form in the message; recovery middleware gained matching strategies.
- `netbox_graphql` rejects `filter:`, `limit:`, list/lookup/null on ID keys and >10 aliases before the HTTP round trip.
- Skills: ID-list claim reversed, new *UNASSIGNED RELATIONS* and *TENANTS OWN CIRCUITS* sections.
- Full v5 run (`...-v5-filter-naming-full-8b847369`, trace `docs/traces/2026-10-19_netbox-benchmark-v5_filter-naming-full.md`): wall 5.30 → 5.26 h, correctness 0.922 → 0.928, completeness 0.944 → 0.978; REST null/containment/400 fumbles 8 → 0, GraphQL grammar rejections 8 → 0, but GraphQL usage doubled (31 → 53 queries) so GraphQL rejections stayed at 16 (now field-name errors). Two follow-ups found: changelog `action` values are `create/update/delete` (server docstring says `created/...`), and nested `id: {exact: ...}` lookups escape the pre-check.
- Follow-ups (2026-10-19): change-log `action` must be `create`/`update`/`delete` (validator rule, server docstring patch `2026-10-19_netbox-mcp-server-changelog-action.patch`, skill line); GraphQL ID rule now applies at any nesting depth (`tenant: {id: {exact: 14}}` rejected before HTTP). Unit-tested, not re-gated.
- Gate: session harness, same ladder as 2026-10-06 (`docs/traces/2026-10-18_netbox-session_filter-naming.*`): 0 validation errors, 9.5/10 vs 7.0/10 correct, 1,444 s vs 1,312 s on 36 vs 20 calls (planning variance, turn 6).

### [2026-10-17: MoE expert cache A/B, server switch to b11713 + `--load-mode none`, v5 subset rerun](2026-10-17_moe-cache-ab-and-server-switch.md)
**Measurement (llama-bench + production server + agent rerun):** llama.cpp's new `--moe-cache-mib` GPU expert cache is slower than no cache at every VRAM-feasible size on this host; the wins were a newer build, pinned-RAM weight loading and starting on NUMA node 1.
**Key points:**
- Cache: 15.9 tok/s without, 4.7 / 7.9 / 10.2 at 2 / 4 / 6 GiB; socket locality worth 1%, the miss path is the cost. Recorded as a dead end in `scripts/serve_qwen4exp.sh`.
- `--load-mode none`: prefill 189 → 390 tok/s in llama-bench, 97 → 219 tok/s aggregate on real agent traffic (server `print_timing` lines, 24-day legacy log vs new). Decode 13.6 → 14.6.
- `--numa isolate` pins to whichever node the process starts on; node 1 decoded 15.7 vs 11.7 on node 0, so the script now starts under `taskset -c 10-19,30-39`.
- Eight v5 questions rerun (`...-v5-newbuild-subset-a155acd7`): 8/8 correct, 35.7 → 28.5 s per LLM call; summed wall only 1.09× because the model planned more tool calls.
- Raw llama-bench tables in `docs/traces/2026-10-17_llama-bench_moe-cache-ab.md`; legacy per-question latencies in `docs/traces/2026-10-17_v5-legacy-root-run-latencies.tsv`.
- Full 90-question v5 rerun (`...-v5-newbuild-full-2865e34b`, trace `docs/traces/2026-10-17_netbox-benchmark-v5_newbuild-full.md`): wall 6.78 → 5.30 h, agent time 1.34× (advanced tier 1.53×), correctness 0.906 → 0.922, tool calls 5.52 → 4.88, 40.8 → 33.9 s per model call. Attributed to the server change, not ADR-0041's `__in` fix (8 uses in 5 questions in September; October read more tool text and was still faster).

### [2026-10-17: MoE offloading research — colibri, comparable tools, and ~55 papers against this agent's latency profile](2026-10-17_moe-offloading-research.md)
**Research report (sourced):** whether expert-offloading tooling could cut the agent's latency. Verdict: skip colibri (NVMe streaming for models that exceed RAM; this one is RAM-resident), every offloading technique acts on decode while the worst turns are prefill, and the levers with measured payoff are fewer round trips, smaller tool results, GPU/NUMA affinity and slot save/restore.
**Key points:**
- Turn anatomy from the project's own traces: ~5.6 sequential LLM calls, 97.9% of wall inside the model, ~85% of prompt tokens cache-served; a 1.5× decode gain is worth ~18 s of a 167 s turn.
- Tool landscape: KTransformers needs AMX (absent on Cascade Lake); ik_llama.cpp, MoE-Infinity, PowerInfer, Fiddler cannot run `qwen4exp` or Turing; vLLM/Ollama have no merged offload.
- Literature: learned prefetchers gain ~1.09× over plain LRU inside llama.cpp (ProMoE); oracle beats LRU by 13 points of hit rate at 13% residency; prefill is untouched by every cache.
- Led directly to the A/B above.

### [2026-10-06: `__in` is silently ignored by NetBox — removed from the validator and the skill](2026-10-06_in-lookup-silently-ignored.md)
**Correction (validator + skill + docs + local MCP server copy):** `<field>__in` is not an error on NetBox 4.3, it is a no-op that returns the unfiltered set; the only multi-value syntax is a list on the bare key.
**Key points:**
- Found via the web chat: `device_id__in` on 12 PDUs returned 200 outlets of every tenant (52,721 chars), a 283 s model call and a wrong sum. Verified live on pk, relational-id, string and integer fields: none honour `__in`.
- `in` dropped from `VALID_SUFFIXES` (now diverges from the MCP server's list on purpose); `suggest_alternative` points at `{"device_id": [149, 150]}`; skill's "BATCHING MULTIPLE IDs" rewritten; `AGENTS.md`/`CLAUDE.md` suffix lists updated.
- The MCP server's own tool description was the source of the bad example; corrected in the local copy, diff saved as `2026-10-06_netbox-mcp-server-in-suffix.patch`.
- Session harness re-run recorded in the note (`docs/traces/2026-10-06_netbox-session_in-lookup-fix.*`).

### [2026-10-05: Web Chat Persistence — SQLite checkpoints and cancel rollback](2026-10-05_web-chat-persistence.md)
**Feature (implemented from `PRPs/netbox-web-chat-persistence.md`):** conversation memory for the web chat survives backend restarts; cancelled turns are rolled back instead of leaving an orphaned question in the thread.
**Key points:**
- `NetBoxDeepAgent(checkpointer=...)` with the `InMemorySaver` default unchanged for CLI/eval; the web lifespan injects `AsyncSqliteSaver` (`langgraph-checkpoint-sqlite==3.1.1`, nothing else upgraded) and fails startup if the DB cannot open.
- Verified restart: thread known after `python -m src.web` restart, follow-up answered from memory with 0 tool calls.
- Cancel left orphaned messages and a pending graph task; `rollback_turn()` removes them via `aupdate_state` + `RemoveMessage`, attributed to the node that routes to END (discovered from the graph; it is `FilterErrorRecoveryMiddleware.after_model`, not `model`).
- `resumed` carries `conversation_id`; `DELETE /conversations/{id}` forgets a thread server-side. No transcript import, no catalogue DB (by design).

### [2026-09-28: Web Chat — FastAPI + Nuxt over the local Qwen3.8-Flash-Next agent](2026-09-28_web-chat.md)
**Feature (implemented from `PRPs/netbox-web-chat.md`):** a browser chat with token-level streaming, tool-activity display, cancel, per-conversation memory and server-reported token/context accounting, without changing the agent.
**Key points:**
- One `NetBoxDeepAgent` per process; the browser conversation id is the LangGraph `thread_id`. `query()` untouched; a new `stream_events()` uses `stream_mode=["messages","updates"]`.
- Turns are serialised with an `asyncio.Lock` instead of `--parallel` (one llama-server slot, stdio MCP); waiting clients get a queue position; cancel frees the slot.
- Token counts are the server's: `stream_usage=True` (off by default for a custom `base_url`) plus a `ChatOpenAI` subclass that keeps llama.cpp `timings`, so the UI shows resident context, cached share and real prefill/decode t/s.
- The pre-existing "silent empty reply" (`finish_reason=length`, reasoning ate the budget) is now a visible error with its usage evidence.

### [2026-09-21: Week in Review — v5 Benchmark and Local Frontier Inference](2026-09-21_week-in-review-v5-benchmark-and-local-inference.md)
**Retrospective (both workstreams delivered):** what the week of 15–21 Sep produced across both repos — and the part not recoverable from any single commit: two published claims that the next run contradicted, and the corrections.
**Key points:**
- **43 commits, ~8,110 lines**, six days. An unusually high share of the `fix` work corrects *prior claims*, not code. llama.cpp carries **zero** commits of ours — rebuilt and consumed as a dependency.
- **The v5 "ceiling" was wrong.** Three closely-matched families inside a 2.7pp band looked saturated (69/90 solved by all three); `qwen3.5:397b` then produced the benchmark's **first significant results** (pro−qwen **+0.117 [+0.038, +0.196]**), moving saturation to 59/90. **Corrected claim:** the set resolves gaps of **~9pp and above**, not the ~3pp between flash/pro/kimi. *Saturation is a property of the models you test, not of the questions.*
- **A 90/90 factual audit found zero errors — and could not catch the three reference-WORDING defects** that were each penalising a *correct* answer. Re-scoring raised flash 0.911 / kimi 0.928 / pro 0.944, **widening** qwen's gap. An ambiguous reference is more dangerous than a wrong one; nothing in the harness flags it.
- **A 176B model runs locally.** Qwen3.8-Flash-Next scored **11/12** on a stratified sample — every prior local candidate had failed the *simple* tier. Local capability is no longer the constraint; **cost is** (~15.8 h per full v5 run).
- **Three measured wins** (`--numa isolate -t 10` +56% decode; `-c 131072 --no-kv-offload` 8/12→11/12 correct; `-b 2048 -ub 2048` 3.8× prefill / 1.23× end-to-end) and **four documented dead ends** (n-gram speculation 0 of 163 drafts accepted; draft-model speculation impossible; prompt caching already ~85% effective; alternative runtimes unusable on this host).
- **Read-only is now enforced at the credential layer**, not just tool design — the agent had been using a write-enabled superuser token. `POST → HTTP 403` verified.
- **Process:** the cheap hypothesis ("is the context window too small?") took 20 seconds and made a two-run, ~3-hour detour unnecessary. **A test written from the same misunderstanding as the code cannot catch that misunderstanding.**
- **Where the narrative lives:** the `docs/traces/` files are pure score tables — every conclusion, timing and the ceiling claim/retraction live in the **commit messages**. `git log` is this project's primary narrative source.

### [2026-09-16: v5 Question Authoring Plan](2026-09-16_v5-question-authoring-plan.md)
**Plan (authoring not started):** how to author the ~90 v5 questions so they score *validly* under the four existing evaluators, and so difficulty measures reasoning rather than topic.
**Key points:**
- **Found a bug in the existing v4 set:** 4 of 6 examples have `expected_entities` their own `reference_answer` cannot match (site-comparison self-scores **0.500**), so a perfect answer cannot score 1.0 and some quoted v4 coverage numbers are depressed by an authoring bug.
- **Verified harness semantics:** `entity_coverage` strips punctuation but keeps spaces (`0%`→`0`, matching any zero; `10.112.129.0/24`→`10112129024`); `correctness_judge` scores **contradiction, not completeness**; `tool_calls` is a raw count.
- **Authoring rules:** pin scope in the question (our live cases differ 3-vs-4 and 68-vs-69 by scope); reference template = ANSWER / ACCEPTABLE VARIANTS / CONTRADICTIONS; entities 1–5, never appearing in the question, no bare integers or percentages; absence items twinned with positives; no relative time phrasing.
- **Composition:** 90 = 30 per tier × (count 7 / list 7 / value 6 / boolean 4 / explanation 3 / absence 3). Difficulty defined by *mechanism* (hops, filters, aggregation), and every tenant/domain must appear in all three tiers or the routing evaluation measures topic.
- **Two mandatory harness fixes first:** `_fetch_feedback` returns at 3 evaluators but there are 4 (can drop `correctness`); `ensure_dataset_*` is create-only so editing examples silently has no effect.
- **Statistics:** 30/tier → ±9pp SE, so only ~15–20pp effects are detectable; use paired analysis for routing comparisons.

### [2026-09-15: NetBox Data Enrichment for v5 — Research](2026-09-15_netbox-v5-data-enrichment-research.md)
**Research (live audit + 2 online threads; no data changed):** what today's NetBox data can support for v5, and what must be enriched, how, and safely.
**Key points:**
- **Unmodified v4.3 demo dump.** Rich inventory, but the relationships advanced queries need are empty: **0/72 devices with a primary IP, 0/180 IPs on interfaces, 62/69 active prefixes empty, 0 VLAN assignments, 0/180 VMs with resources, 0 change-log rows, 100% `active`**.
- **Archetype score:** ADVANCED tier only **3/10 answerable** (5 degenerate, 2 impossible). SIMPLE/MEDIUM are mostly fine.
- **Strategy: additive new tenant** ("Halvorsen Logistics": ~6 sites / ~74 devices / ~200 IPs / ~250 cables / 14 circuits / 30 VMs) in 10.60.0.0/16, with a **17-item planted-defect answer key**. Keeps v4 valid; avoid VID 100 and patch one global "180 IPs" sentence in the v4 reference.
- **Toolchain:** idempotent **pynetbox 7.5.0** REST seed (the only reproducible path that writes the change log); `trace_paths` + `reindex`; pin to a **`pg_dump -Fc` snapshot**; gold answers computed by script with a read-only token.
- **Prerequisites found:** job-queue Valkey AOF corrupt (worker down, `/api/status/` returns 500); `CHANGELOG_RETENTION` unset (90-day pruning); **agent token is a write-enabled superuser** (should be view-only + `write_enabled=false`); a demo reload wipes tokens.
- **4.3 gotchas:** no API backdating; `changelog_message` is 4.4+; containers count only same-VRF children; rack utilization counts reservations.
- **Does the additive tenant satisfy v5? (§5.1)** Yes, conditionally — coverage and volume are met (~45–60 ADVANCED candidates vs a 30–50 target). Binding condition: **tiers must cross both data islands** (some SIMPLE questions on HVL, some MEDIUM/ADVANCED on demo data), or the tenant name becomes a proxy for difficulty and routing can be gamed. Plus: cap near-duplicates, include the P3 domains for full coverage, scope audits to the tenant.

### [2026-09-15: netbox-benchmark-v5 Dataset Expansion Design](2026-09-15_netbox-benchmark-v5-expansion-design.md)
**Design (spec, not yet built):** how far to expand the eval dataset (currently 6 examples) and on what basis — for trustworthy A/B numbers AND to serve the upcoming model-handoff routing (which needs difficulty-graded examples).
**Key points:**
- **6 is too small** on three grounds: statistical (n=6 → 95% CI ±0.32–0.40), coverage (whole NetBox domains untested), stratification (1 example/category = no per-tier routing signal).
- **Target: ~90–150 examples, stratified 30–50 per difficulty tier** (simple/medium/advanced), from a ~22-archetype coverage checklist. Two free power levers: **paired test** (same questions across arms) + **breadth-over-replication** (more questions beats more runs).
- **Difficulty taxonomy = the routing decision**; objective discriminator = NetBox's no-multi-hop-filter rule. Negative-finding + capacity-math queries are where cheap models fail → weight for escalation tests.
- **Data-enrichment prerequisite:** demo data too thin for the advanced tier — expansion + enrichment go together.
- **Measured cost (timing probe):** 6-q pair = 12m44s / ~1.86M tokens; **90-q pair run ≈ 3.2 hrs / ~28M tokens** (≈$0 on flat-rate Pro). Expanding lets replication drop from 3× → 1–2×.

### [2026-08-11: DeepAgents 0.6.10 → 0.7.5 Upgrade](2026-08-11_deepagents-0.7.5-upgrade.md)
**Execution:** Crosses the 0.7.0 major (also bumps langchain 1.3.9→1.3.14, langchain-core 1.4.7→1.5.3, langsmith 0.8.15→0.10.17). Tracks the current subagent + `RubricMiddleware` APIs for the planned model-handoff routing.
**Key points:**
- **One breaking change:** 0.7.0 makes planning opt-in, so `TodoListMiddleware` isn't bundled — and 0.7.x strictly errors when `excluded_middleware` matches nothing. **Workaround B reconciled:** removed the TodoList exclusion (suppression is now inherent), kept `base_system_prompt=""` as belt-and-suspenders.
- Workaround B API (`HarnessProfile`/`register_harness_profile`) survived; agent builds, skills load.
- **Regression-neutral** (12 unit failures all pre-exist on 0.6.10, proven by reinstall-and-compare).
- **Eval gate passed:** no correctness regression vs the 0.6.10 baseline (combined mean 0.70→0.667, flat within variance; flash −0.167, pro +0.10). Negative-finding queries healthy (Jimbob VLAN 100 = 1.0/1.0 both models).
- `langchain-quickjs 0.2.0` now pins `<0.7` — harmless (deferred package, only used by `tests/spike/`).

### [2026-08-10: LangChain Ecosystem vs. the NetBox Cloud Platform MCP](2026-08-10_langchain-ecosystem-vs-netbox-cloud-platform.md)
**Research (5 parallel agents):** maps the current (Aug 2026) LangChain/LangGraph/DeepAgents/LangSmith ecosystem against NetBox Labs' Cloud-only "Platform MCP Server" to decide what's reproducible on this self-hosted, read-only stack.
**Key points:**
- Cloud's edge = tool breadth (~100 tools) + Code Mode, both of which only pay off at that breadth. **Code Mode reconfirmed "skip"** (Anthropic τ²-bench: sequential single-call workloads gain nothing, ~8% more cost) — the **already-shipped GraphQL tool is the right lever** for round-trips.
- Reproducible & self-hostable: **subagents** (scoping + the planned model-handoff routing — the Aug-5 LangChain "SRE agent" blog is the blueprint), **Skills** (already in use), **`RubricMiddleware`** (structured self-correction), server-side tool generation from NetBox OpenAPI/GraphQL (LangChain can't add tools mid-run, #33808).
- **Skip** all hosted products (Managed Deep Agents, LLM Gateway, Context Hub, hosted LangSmith) under the privacy mandate; use `openevals`/`agentevals` (MIT) + OTel for on-prem eval parity.
**Actionable task (§8):** upgrade `deepagents` 0.6.10 → **0.7.5** (crosses the 0.7.0 major: planning opt-in, empty base prompt ~65% token cut, `FilesystemMiddleware` read-only allowlist) — behind the eval gate. ~½–1 day.

### [2026-07-20: NetBox GraphQL Read Tool (PRP 1)](2026-07-20_netbox-graphql-read-tool.md)
**Execution:** First PRP-driven feature since the harvested PRP workflow was added. Adds two standalone **read-only** GraphQL tools (`netbox_graphql`, `netbox_graphql_schema`) so the agent can retrieve nested/cross-model data in one server-side request instead of multi-hop MCP decomposition.
**Key points:**
- Standalone tools appended in `netbox_agent.py` — NOT wrapped by `NetBoxToolWrapper`, so they bypass `FilterValidator` by design (GraphQL has its own grammar).
- Read-only via `graphql-core` AST inspection (mutations/subscriptions/malformed rejected before any HTTP); but the *primary* safety surface is query-cost limits (depth/size/timeout), since the endpoint is read-only server-side anyway.
- Live-verified: introspection enabled; legacy `Authorization: Token` auth; 4.3/4.4 Strawberry filter grammar (bare `id: 6`, string `{exact:}`, `<model>_list` roots).
- 23/23 new unit tests pass; regression-neutral (same 7 pre-existing integration failures with/without the change).
**Not done (PRP 2):** routing skill + GraphQL-vs-MCP A/B on `netbox-benchmark-v3`. No performance claim yet.

### [2026-06-22: Multi-repo update plan — rtf-research × deepagents × ollamaDeepAgents](2026-06-22_multi-repo-update-plan.md)
**Coordination plan for publishing this project's work as the next chapter of the RTF AI research programme across three repositories.** Per-repo execution details live in each repository's own commits.

### [2026-06-14: DeepAgents 0.5.6 → 0.6.10 Upgrade](2026-06-14_deepagents-0.6-upgrade.md)
**Execution:** First Tier 2 item from the LangSmith eval research executed. Upgrades `deepagents` from 0.5.6 → 0.6.10 (also bumps langchain 1.2.17→1.3.9, langgraph 1.1.10→1.2.5, langsmith 0.8.0→0.8.15).
**Key findings:**
- Workaround A (the `read_file(path=…)` framework bug from issues #3185/#3188) removed — upstream fix shipped; ~50 lines deleted from `netbox_agent.py`
- Workaround B added — 0.6 silently appends ~9.6K chars of new system-prompt content (`BASE_AGENT_PROMPT` + `TASK_SYSTEM_PROMPT` + `WRITE_TODOS_SYSTEM_PROMPT`) that actively regress quality on negative-finding queries
- Empirical regression on `netbox-benchmark-v2` VLAN 100 query: entity 1.00→0.40, completeness 1.00→0.00. Root cause traced via sub-run chronology — penultimate LLM call had perfect answer; TodoListMiddleware's "answer-after-last-write_todos" instruction forced an extra finishing turn that produced "All done. Let me know..." overwriting it.
- Fix: `HarnessProfile(base_system_prompt="", excluded_middleware=frozenset({"TodoListMiddleware"}))` registered for ollama and openai providers. Quality restored to 0.5.6 baseline (entity 0.95 / completeness 1.00).
**Trade-offs:** Aggregate latency +22% (34.6s → 42.3s) concentrated on VLAN 100. Likely candidates for the residual hedging: `SubAgentMiddleware`'s prompt addition or `PatchToolCallsMiddleware`. (Update 2026-06-15: QuickJS spikes confirmed PTC is NOT the fix for this — the model won't use `eval` on this workload. See `2026-06-03_quickjs-code-interpreter-research.md` §16 for the actual recommended levers, starting with suppressing `SubAgentMiddleware`'s `TASK_SYSTEM_PROMPT`.)
**Bonus:** `tests/eval/run_matrix.py` gained `EVAL_FORCE_RERUN=1` env override during this work — useful for future regression validation.

### [2026-06-08: Self-Hosting Frontier LLMs — Open Weights & GPU Rental Research](2026-06-08_self-hosting-gpu-rental-research.md)  ·  *Updated 2026-06-30 (strict-privacy addendum)*
**Research:** Open-weights audit and self-host feasibility for the 5 top models from the `netbox-benchmark-v2` 10-model cloud sweep, plus current (June 2026) GPU rental pricing and inference-stack recommendations.
**⚠️ 2026-06-30 addendum (operative):** the project now has a **strict data-privacy mandate**, which *reverses* the original "self-hosting is irrational on cost" conclusion. Key points: rented cloud GPU is still third-party hardware (may fail a strict residency mandate — decision tiers in the addendum); DeepSeek-V4-Flash's 160 GB load tax forces **always-on** for interactive use (~$600/mo budget 5090-offload, ~$1,020/mo RTX Pro 6000 INT4, ~$3,460/mo 2× H200); for true on-prem residency the standout is an **owned Mac Studio M3 Ultra 512GB (~$10–15k, ~20 tok/s, breaks even vs rental in 3–18 months)** or a ~$5–6k RTX 5090 workstation.
**Confidentiality vs residency (§A.5):** "strict" splits into *confidentiality* (no third party may read our data) vs *residency* (bytes physically stay with us) — different correct answers. The deciding factor for hired GPU is **where the GPU is** (that's where the data is processed), not who owns the VM. For confidentiality there's a real rented-GPU answer — **Confidential Computing** (CC-mode GPU + CPU TEE + attestation, host can't read VRAM) — but Hopper CC is **single-GPU only** (no NVLink encryption), so full-precision DeepSeek-V4-Flash can't run confidentially today; feasible config is **INT4 on a single confidential H200** (Phala ~$2,340–3,500/mo). For residency, only owned hardware qualifies. Open item: confirm which privacy tier/flavour applies before purchase.
**Key findings (original, 2026-06-08):**
- 4 of 5 leaderboard winners have open weights (DeepSeek-V4-Flash MIT, DeepSeek-V4-Pro MIT, Nemotron-3-Ultra OpenMDW, GLM-5 MIT); MiniMax-M3 weights expected ~2026-06-11
- Correction: Nemotron-3-Ultra is 550B/55B MoE hybrid Mamba-Transformer, NOT a 340B dense model as earlier speculated
- DeepSeek-V4-Flash is the standout self-host candidate — 158-160 GB FP4+FP8 native, runs on 2× H200 at 266 tok/s, or 1× RTX 5090 + 256GB DDR5 via KTransformers at 20+ tok/s
- Cheapest credible H100 rental: Thunder Compute $1.38/hr; cheapest H200: Hyperbolic $2.15/hr
- VRAM math now anchored to 64K context (peak observed in v2 benchmark = 55,264 tokens on the multi-aspect Dunder Mifflin query); GPU tier recommendations don't shift vs. earlier 32K assumption because DeepSeek/GLM/Nemotron all use compressed attention architectures (CSA+HCA / DSA / hybrid Mamba)
- For single-user NetBox workload (~50-200 queries/mo), self-hosting is financially irrational vs. Ollama Cloud Pro ($30/mo) unless privacy, quota frustration, or specific model curiosity applies
**Recommendations:** "Easiest credible spike" = 1× RTX 5090 + KTransformers (~$10 half-day cost). "Production-grade spike" = 2× H200 SGLang FP4+FP8 (~$20 half-day cost). Don't replace Ollama Cloud daily on cost grounds alone.

### [2026-06-03: QuickJS Code Interpreter Middleware Research + Spikes](2026-06-03_quickjs-code-interpreter-research.md)
**Research + 3 verification spikes (executed 2026-06-15).** Deep-dive on DeepAgents 0.6's `CodeInterpreterMiddleware` (`langchain-quickjs`) PTC, followed by empirical spikes against the real NetBox MCP server on `deepseek-v4-flash:cloud`. Spike scripts in `tests/spike/`.
**DECISION: defer adoption** — mechanism works, but no benefit for the current single-source sequential NetBox workload.
**Spike outcomes:**
- **Spike 1 (MCP→PTC bridge): ✅ works.** MCP tools auto-bridge as `tools.netboxGetObjects(...)` (camelCase), real round-trip, counts as one outer tool call. No adapter needed.
- **Spike 2 (error recovery): ✅ works — prediction was wrong.** `FilterErrorRecoveryMiddleware` DOES see PTC errors (it wraps `_arun()`, which PTC calls). Bad filters surface as recoverable `TOOL_VALIDATION_ERROR` strings. No skill `try/catch` rewrite needed.
- **Spike 3 (wall-time): ❌ no benefit.** The model **never invoked `eval`** on the VLAN 100 query (0 eval, 21 direct calls); the with-PTC variant was **+13.7% slower** purely from prompt-bloat tax. Confirms Anthropic's τ²-bench finding that sequential single-call workflows don't benefit. The original "70s → 20-30s" projection is invalidated.
**Re-trigger conditions (§15):** re-investigate (~½ day, Spikes 1+2 don't need re-running) when the app gains ≥10 tools, ≥2 independent data sources queryable in parallel (most likely for a multi-source app), cross-source joins composed in code, or large result sets needing pre-filtering. Any future adoption must *steer* the model to `eval` via skill/prompt content — it won't use PTC on its own.
**Residual VLAN-100 latency (§16):** PTC is not the fix. Better levers: suppress `SubAgentMiddleware`'s `TASK_SYSTEM_PROMPT` (~½ day), an MCP-server-side composite query, or teaching parallel native tool calls in the skill.
**Notes:** `langchain-quickjs` 0.2.0 (2026-06-12) dropped `skills_backend`, added `subagents: bool = True` default `task` bridge. Open issue #3926 (PTC + `{field: undefined}` Pydantic failure) is a latent MCP risk for future adoption.

### [2026-06-03: LangSmith Evaluation Infrastructure Research](2026-06-03_langsmith-evaluation-research.md)
**Research:** Eight LangChain offerings from Interrupt 2026 (Engine, SmithDB, Sandboxes, ADLC, Deep Agents 0.6, Managed Deep Agents, Context Hub, LangSmith UI evaluation surface) mapped to a concrete model-matrix evaluation plan for this project.
**Key findings:**
- DeepAgents 0.6 fixes the framework bug Workaround A (commit `3b65e0c`) was patching — upgrade lets us delete ~30 lines
- QuickJS code interpreter middleware in 0.6 could materially shrink wall time on multi-call queries (the 70.6s VLAN-class slow case) — drilled into separately in `2026-06-03_quickjs-code-interpreter-research.md`
- `evaluate_comparative` is the official mechanism for the cross-stack/cross-model diff workflow currently done by hand
- Context Hub eliminates skill-content drift across model-matrix runs and across dual stacks
**Use case refined:** primary axis is now "model matrix within DeepAgents" rather than "framework A vs framework B" — Claude SDK becomes an occasional reference baseline
**Recommendations:** Tier 1 (this week): stand up the model-matrix evaluation harness. Tier 2: Deep Agents 0.6 upgrade, Context Hub, Engine. Tier 3: skip Managed Deep Agents and Sandboxes for now.

### [2026-05-05: Claude SDK Comparison](2026-05-05_claude-sdk-comparison.md)
**Analysis:** Comparing Claude SDK implementation with DeepAgents
**Key findings:**
- Claude SDK has more comprehensive system prompt with field optimization
- Better output formatting guidelines (tables, ASCII art)
- Evidence suggests netbox-mcp-filters skill not yet triggered in traces
**Recommendations:** Adopt Claude SDK's system prompt patterns

### [2026-05-04: Streaming Fix](2026-05-04_streaming-fix.md)
**Problem:** Messy output with 7+ chunks for simple queries
**Solution:** Filter streaming to only yield final AI responses
**Impact:** Clean single-chunk output, 11% faster performance

Key insights:
- `stream_mode="values"` yields all message types
- Filter logic: only AI messages with content, no tool_calls
- Full tracing still preserved in LangSmith

### [2026-02-09: Session Summary](2026-02-09_session-summary.md)
**Problem:** Tool wrapper signature errors, model compatibility
**Solutions:**
- Fixed wrapper to accept positional arguments
- Identified model compatibility issues
- Tested multiple Ollama models

Key insights:
- LangChain invokes tools with positional args
- Some models require specific prompting patterns
- Validation middleware catches filter errors early

### [Initial Planning](initial-planning.md)
Original feature specification and architecture planning:
- Requirements and goals
- DeepAgents framework selection
- Skills system design
- MCP integration approach

## Development Timeline

Newest first. Every dated note in this directory has a row.

| Date | Topic | Document |
|------|-------|----------|
| 2026-12-07 | LangSmith SmithDB migration: v2 runs API shim | [2026-12-07_langsmith-smithdb-migration.md](2026-12-07_langsmith-smithdb-migration.md) |
| 2026-12-06 | netbox-benchmark-v6 over the imported instance | [2026-12-06_benchmark-v6-imported-instance.md](2026-12-06_benchmark-v6-imported-instance.md) |
| 2026-11-29 | Importing three NetBox CSV exports into a second instance | [2026-11-29_ex-netbox-import.md](2026-11-29_ex-netbox-import.md) |
| 2026-11-23 | Web chat UI refresh | [2026-11-23_web-chat-ui.md](2026-11-23_web-chat-ui.md) |
| 2026-11-23 | NetBox Platform MCP plan: built, designed, parked | [2026-11-23_netbox-platform-mcp-plan.md](2026-11-23_netbox-platform-mcp-plan.md) |
| 2026-11-09 | Result envelope with a silently-unfiltered detector | [2026-11-09_result-envelope.md](2026-11-09_result-envelope.md) |
| 2026-11-08 | Strata as the inference server | [2026-11-08_strata-inference-server.md](2026-11-08_strata-inference-server.md) |
| 2026-10-20 | Schema-driven filter validation, implemented | [2026-10-20_schema-validation-implemented.md](2026-10-20_schema-validation-implemented.md) |
| 2026-10-20 | OpenAPI schema driven filter validation (research) | [2026-10-20_openapi-schema-driven-filter-validation.md](2026-10-20_openapi-schema-driven-filter-validation.md) |
| 2026-10-20 | Draft upstream reports for the NetBox MCP server (not filed) | [2026-10-20_upstream-issues-draft.md](2026-10-20_upstream-issues-draft.md) |
| 2026-10-19 | Search tool could not see tenants | [2026-10-19_search-cannot-see-tenants.md](2026-10-19_search-cannot-see-tenants.md) |
| 2026-10-18 | After `__in`: four more filters NetBox ignores, inverts or rejects | [2026-10-18_filter-naming-after-in.md](2026-10-18_filter-naming-after-in.md) |
| 2026-10-17 | MoE expert cache A/B and server switch | [2026-10-17_moe-cache-ab-and-server-switch.md](2026-10-17_moe-cache-ab-and-server-switch.md) |
| 2026-10-17 | MoE offloading research | [2026-10-17_moe-offloading-research.md](2026-10-17_moe-offloading-research.md) |
| 2026-10-06 | `__in` is silently ignored by NetBox | [2026-10-06_in-lookup-silently-ignored.md](2026-10-06_in-lookup-silently-ignored.md) |
| 2026-10-05 | Web chat persistence: SQLite checkpoints, cancel rollback | [2026-10-05_web-chat-persistence.md](2026-10-05_web-chat-persistence.md) |
| 2026-09-28 | Web chat: FastAPI + Nuxt over the local agent | [2026-09-28_web-chat.md](2026-09-28_web-chat.md) |
| 2026-09-21 | Week in review: v5 benchmark and local frontier inference | [2026-09-21_week-in-review-v5-benchmark-and-local-inference.md](2026-09-21_week-in-review-v5-benchmark-and-local-inference.md) |
| 2026-09-16 | v5 question authoring plan | [2026-09-16_v5-question-authoring-plan.md](2026-09-16_v5-question-authoring-plan.md) |
| 2026-09-15 | NetBox data enrichment for v5 (research) | [2026-09-15_netbox-v5-data-enrichment-research.md](2026-09-15_netbox-v5-data-enrichment-research.md) |
| 2026-09-15 | netbox-benchmark-v5 dataset expansion design | [2026-09-15_netbox-benchmark-v5-expansion-design.md](2026-09-15_netbox-benchmark-v5-expansion-design.md) |
| 2026-08-11 | DeepAgents 0.6.10 → 0.7.5 upgrade | [2026-08-11_deepagents-0.7.5-upgrade.md](2026-08-11_deepagents-0.7.5-upgrade.md) |
| 2026-08-10 | LangChain ecosystem vs NetBox Cloud Platform MCP | [2026-08-10_langchain-ecosystem-vs-netbox-cloud-platform.md](2026-08-10_langchain-ecosystem-vs-netbox-cloud-platform.md) |
| 2026-07-20 | NetBox GraphQL read tool (PRP 1) | [2026-07-20_netbox-graphql-read-tool.md](2026-07-20_netbox-graphql-read-tool.md) |
| 2026-06-22 | Multi-repo update plan (rtf-research, deepagents, this repo) | [2026-06-22_multi-repo-update-plan.md](2026-06-22_multi-repo-update-plan.md) |
| 2026-06-15 | QuickJS code-interpreter spikes, decision: defer | [2026-06-03_quickjs-code-interpreter-research.md](2026-06-03_quickjs-code-interpreter-research.md) |
| 2026-06-14 | DeepAgents 0.5.6 → 0.6.10 upgrade | [2026-06-14_deepagents-0.6-upgrade.md](2026-06-14_deepagents-0.6-upgrade.md) |
| 2026-06-08 | Self-hosting GPU rental research | [2026-06-08_self-hosting-gpu-rental-research.md](2026-06-08_self-hosting-gpu-rental-research.md) |
| 2026-06-03 | QuickJS code interpreter middleware research | [2026-06-03_quickjs-code-interpreter-research.md](2026-06-03_quickjs-code-interpreter-research.md) |
| 2026-06-03 | LangSmith eval research and model-matrix plan | [2026-06-03_langsmith-evaluation-research.md](2026-06-03_langsmith-evaluation-research.md) |
| 2026-05-05 | Claude SDK comparison | [2026-05-05_claude-sdk-comparison.md](2026-05-05_claude-sdk-comparison.md) |
| 2026-05-04 | Streaming output fix | [2026-05-04_streaming-fix.md](2026-05-04_streaming-fix.md) |
| 2026-02-09 | Tool wrapper and model testing | [2026-02-09_session-summary.md](2026-02-09_session-summary.md) |
| Initial | Project planning | [initial-planning.md](initial-planning.md) |

## Key Learnings

A digest of the notes above as of 2026-12-08. Each point names the note that holds the evidence.

### Framework (DeepAgents, LangChain, LangSmith)

- **The app runs DeepAgents 0.7.5.** Framework defaults are written for large cloud models: on
  0.6 the default system-prompt content regressed negative-finding answers, so the base prompt
  is kept empty through a `HarnessProfile` (2026-06-14, 2026-08-11).
- **Code execution by the model is deferred.** The mechanism works, but the model never used it
  and its presence made the test query 13.7 % slower. Conditions for a re-test are recorded
  (2026-06-03, 2026-11-23 plan).
- **Conversation memory is a LangGraph checkpointer:** in-memory for the CLI and evals, SQLite
  for the web chat so threads survive a restart (2026-10-05).
- **LangSmith is used for tracing and for scoring benchmark runs.** Run reads go through a shim
  over the v2 runs API (2026-12-07).

### Local inference

- **A 176B model answers the benchmark locally.** Capability stopped being the constraint in
  September; time per run is (2026-09-21).
- **The inference server matters as much as the model.** Same weights on Strata: 1.67× faster
  agent time, 33.9 → 19.2 s per model call, correctness unchanged or better (2026-11-08).
- **Prefill dominates, not decode.** About 98 % of a turn's wall time is inside the model and
  about 85 % of prompt tokens are cache-served, so offloading tricks that speed up decode buy
  little. NUMA pinning and pinned-RAM loading paid off; the MoE expert cache did not
  (2026-10-17, both notes).

### Performance patterns

- **Each tool call is a model turn that re-reads the context.** NetBox answers in under 100 ms;
  the cost is the number of round trips and the size of what comes back (2026-11-23 plan).
- **A one-line header on every list result paid for itself many times over:** about 8k tokens
  of headers saved about 520k across a 90-question run, because the model stopped re-querying
  for counts (2026-11-09).
- **Check what the model actually receives.** Tool results were reaching it twice (2.4× across
  a run) until the wrapper was fixed (2026-10-20, implemented).
- **Composite reads are the next lever,** designed and unbuilt: one call that runs a short
  sequence and returns a summary (2026-11-23 plan).

### NetBox filters

- **NetBox ignores what it does not recognise and returns everything.** `__in`,
  `<relation>__empty`, `within` on addresses and `__regex` on 4.3.3 all return the unfiltered
  set with HTTP 200 (2026-10-06, 2026-10-18).
- **Reject before the request, with the working form in the message.** Filter names and enum
  values are checked against a vendored index of NetBox's OpenAPI schema: 52 of 52 unknown-key
  calls caught, 0 false positives, on 1,237 recorded calls (2026-10-20).
- **"No X assigned" is `{"<x>_id": None}` only,** and JSON null was being dropped on the wire
  until it was normalised (2026-10-18, 2026-10-20).
- **The search tool's default object types decide what a name lookup can find.** Tenants were
  not among them (2026-10-19).
- **Read-only is enforced by the token,** not only by tool design (2026-09-21).

### Evaluation

- **Saturation is a property of the models tested, not of the questions.** A set three models
  tie on can still separate a fourth (2026-09-21).
- **An ambiguous reference answer is more dangerous than a wrong one:** a factual audit found
  no errors and still missed three wordings that penalised correct answers (2026-09-21).
- **Quote agent time, not wall time.** The judge model runs on CPU while the local model holds
  the GPUs (2026-11-08).
- **A benchmark every question of which passes is a regression floor, not a discriminator**
  (2026-12-06).
- **Imported data can be internally consistent and still not real.** In the second instance
  port kinds, device heights and address interfaces are inferred (2026-11-29).

## Contributing

When adding development notes:

### File Naming
Use format: `YYYY-MM-DD_<topic>.md`

Examples:
- `2026-05-04_streaming-fix.md`
- `2026-05-10_gpu-optimization.md`
- `2026-06-01_new-middleware.md`

### Document Structure
```markdown
# Title: Brief Description

**Date:** YYYY-MM-DD
**Status:** ✅ Completed / 🚧 In Progress / ❌ Failed

## Problem

[Clear description of the issue]

## Investigation

[What was explored and discovered]

## Solution

[What was implemented]

## Impact

[Results and metrics]

## Lessons Learned

[Key takeaways]
```

### What to Document

**Do document:**
- Non-obvious solutions
- Performance improvements
- Bug fixes with analysis
- Architecture decisions
- Failed approaches (what NOT to do)

**Don't document:**
- Routine updates
- Trivial bug fixes
- Changes already in git commits

## Cross-References

Development notes often reference:
- [Trace Analysis](../traces/) - Performance data
- [Reference](../reference/) - Technical specs
- [Guides](../guides/) - Implementation details
- [Setup](../setup/) - Configuration changes

## Archive Policy

Documents are moved to [Archive](../archive/) when:
- No longer relevant to current implementation
- Superseded by newer approaches
- Historical interest only

Currently active documents stay here for easy reference.

---

**Maintained by:** Development team
**Last Updated:** 2026-12-08
