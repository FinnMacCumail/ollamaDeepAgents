# 2026-11-23: NetBox Platform MCP — the plan, what is built, and where to pick up

**Status: parked 2026-11-23** while work moves to the web UI. This note gathers everything the
27 October review of NetBox Labs' Platform MCP server produced, so the thread can be resumed
without the conversation that held it. Lever 1 is shipped and measured; levers 2 and 3 are
designed and unbuilt; Code Mode and sandboxing are deferred with explicit re-trigger conditions.

Related: `2026-11-09_result-envelope.md` (lever 1), `2026-06-03_quickjs-code-interpreter-research.md`
(Code Mode spikes), `2026-08-10_langchain-ecosystem-vs-netbox-cloud-platform.md` (ecosystem
survey), `2026-10-20_upstream-issues-draft.md` (lever 3's three issues), research repo ADR-0045,
ADR-0046, ADR-0047.

## 1. What the 27 October review established

The review fact-checked a ChatGPT answer about Platform MCP against the repo's own measurements.

**Landscape, verified at the time:**

- Platform MCP went GA on the NetBox Cloud SaaS edition on 13 October 2026; Agents in public
  preview; self-managed "future". Code Mode is three tools, Professional plan or above; the
  vendor's "85 % less context, 2-3× faster" was measured on Opus/Sonnet-class models, not a
  14 tok/s local model.
- `netboxlabs/skills`: 22 skills, Apache 2.0, including a Platform MCP skill. They target NetBox
  4.7 and contradict our 4.3.3 facts on `regex` lookups, `__in` and the change-log verbs.
- `netbox-branching` is under a limited-use licence; 0.6.2 is the last release for 4.3.x.
- Upstream `netbox-mcp-server`: fixed `__in` its own way in 1.2.0, added plugin-type discovery,
  has FastMCP 4 migration PRs open, still ships the eight-type search default and the wrong
  `action` docstring. Our copy (`/home/ola/dev/rnd/mcp/testmcp/netbox-mcp-server`) is 1.0.0 plus
  **four** local commits: `__in` removal, change-log verbs, search defaults, version-stamped
  docstring fixes.

**Verdict on the ChatGPT answer:** right diagnosis, a week behind the unpushed 20 October work.
Its "schema-aware capability registry" was already built (vendored OpenAPI index + GraphQL
introspection, ADR-0045). Rejected on evidence: a `describe_object_type` tool (traces show the
model does not ask before using a wrong filter; rejection with the right name in the message is
what works), vendoring upstream skills unmeasured (a more usable GraphQL skill doubled GraphQL use
on 18 October and ate the saving), Code Mode / sandboxing (see §5), writes and workflows (the
app is read-only; the 4.3.x branching plugin is non-permissive).

**The plan it set**, in this order, then one full v5 to measure everything together:

| lever | what | status |
|---|---|---|
| 1. Result envelope + silently-unfiltered detector | header on every list result; probe names dropped filters | **shipped 2026-11-09, measured 2026-11-10** |
| 2. Three composite read operations | one call runs a request sequence in code, returns a few hundred chars | designed (§3), unbuilt |
| 3. Reconcile local MCP server with upstream 1.2.2 | patch-by-patch review, rebase, file the drafted issues | unbuilt |

## 2. Lever 1 — done, and what it proved

Decision note `2026-11-09_result-envelope.md`; app commits `a966bd5` / merge `b33a8ce` /
record `8d69ea1`; research ADR-0047.

- Every `netbox_get_objects` / `netbox_get_changelogs` result opens with
  `NETBOX_RESULT scope=... matched_count=N returned_count=M complete=true|false`, an
  `INCOMPLETE:` line with the next offset, and on a whole-table hit a per-key impossible-value
  probe: `WARNING` names the keys NetBox ignored, `NOTE` says the filters are honoured and really
  match everything. Fail-open everywhere.
- Replay of the October runs: 25 of 533 scoped calls were the unfiltered table, all ignored keys
  or dropped nulls, 0 honoured filters flagged. Count-only rule rejected after a 7/10 ladder
  (two coincidences on an already-wrong scope); probe rule 837 s / 24 calls / 10 of 10.
- Full v5 vs the 8 November Strata run, envelope the only change: correctness 0.939 → **0.961**,
  agent time 8,603 → **8,060 s**, model calls 412 → **384**, tool calls 400 → 387, prompt tokens
  5.62M → **5.10M**. 304 headers, 42 INCOMPLETE, 2 NOTE (the predicted coincidences), 0 WARNING.
- **Token question answered**: the headers cost ~8k tokens over the run and saved ~520k, because
  the model stopped re-querying for counts it could read. A skill cannot supply the endpoint's
  total; the model fetched the skill on 8 of 90 questions, the header was on all 304 results.
- **Still unproven**: the WARNING path in a benchmark setting (the model sent no ignored key on
  10 November). A small adversarial set inviting `has_primary_ip=no` or a null relation would
  prove it. Probe blind spot: a key whose honoured-ness depends on the value form is probed with
  a string; no recorded call has that shape.

## 3. Lever 2 — composite reads, designed

**The cost it attacks.** Not the server or the filters: the plan. Each NetBox request is
< 100 ms; each tool call is a model turn that re-reads the whole context. Ladder evidence
(`docs/traces/2026-11-09_netbox-session_result-envelope-probe.*`): the PDU outlet question is
114 s / 3 calls (377 s / 9 calls in October); the Halvorsen-vs-NC-State feed comparison is
210 s / 10 calls. The 27 October review's numbers: 36 % of model time followed oversized
results before the tool-result fix; the model fetched all 68 tenant devices on 3 of 4 attempts
at the PDU question despite guidance; change-log dumps were 11 of the 14 largest results on
20 October; each run still has ~58 results over 20k characters.

**The three, chosen from benchmark evidence, build in this order:**

| composite | arguments | runs | returns | evidence |
|---|---|---|---|---|
| tenant power estate | tenant name, optional site | resolve tenant → PDUs with outlet counts and in-use counts → feeds with status and rack → upstream connection check | ~300 chars: PDU count, per-PDU outlets/in-use, totals, feed states | 7 of 11 ladder questions |
| tenant inventory by role and site | tenant name, optional role/site | resolve tenant → device counts grouped by role × site with status breakdown | a small table | medium-tier inventory questions where the model fetches the full list and counts rows |
| change-log statistics | window, optional object type / user | counts by action and object type, latest change per type | a small table | change-log questions paging 3,543 rows 100 at a time |

**Decision 1 — where they live: the agent's tool wrapper, not the MCP server.** Synthetic tools
over the existing four keep the server at upstream parity (lever 3), and every sub-call passes
the validator, null normalisation and the envelope, so the probe still catches a dropped filter
inside a composite. The server route's only advantage, reuse by other clients, has no taker.

**Decision 2 — how generic: a generic engine inside, specific presets outside.** Three levels
were weighed:

1. One fixed sequence per question shape (generic by argument: any tenant, any site; specific
   by shape). Reliable triggering, narrow schema, needs one tool per shape.
2. One engine with a fixed pattern — *resolve a parent by name → list children of a type with
   filters → aggregate (count / sum field / group by)*. All three composites are instances of
   it, and so are "circuits per provider" or "VMs per cluster". Cost: the planning moves into
   the arguments (child type, count field, grouping), the skill guidance gets vaguer.
3. The model writes the sequence (a sandbox). Maximally flexible; re-introduces the planning
   cost lever 2 removes. See §5.

**Recommendation: build level 2 once in the wrapper, expose the three level-1 presets as thin
wrappers over it** with narrow schemas and precise skill text. A fourth preset is then an hour.
Whether to also expose the raw engine as a generic tool is decided after the ladder shows how
the model handles the presets.

**Design rules learned from the ladders:** scope by tenant *id*, never by name match or device
type (the count-only ladder's detour began with `model__ic=PDU`); return a small ledger of the
filters each sub-call sent and what it matched (the envelope fields give the shape) so a wrong
composite answer is traceable; the outlet-count and outlets-in-use questions need different
fields, so the preset must carry both.

**Gate:** unit tests on the sequence logic with recorded responses; live check of all three;
session ladder against 837 s / 24 / 10 of 10; full v5 against `...-v5-envelope-full-ced8482f`
(0.961, 8,060 s, 384 model calls). Watch tool calls and agent time per tier with correctness
held. Before building, count from the LangSmith traces how many of the 90 v5 questions the three
shapes cover (rough reading: about a third).

## 4. Lever 3 — upstream reconciliation, unbuilt

- For each of the four local commits decide: superseded by upstream, still applies, or file
  upstream. Rebase survivors onto 1.2.2; run the server's tests and the agent's.
- File the three issues drafted in `2026-10-20_upstream-issues-draft.md` (`None` dropped on the
  wire, `action` docstring verbs, search defaults). Not recorded as filed.
- **Risk flagged in the review:** the FastMCP 4 migration may change the tool result shape that
  the `response_format="content_and_artifact"` fix and the envelope's `list_payload` depend on.
  Both need a test against the upgraded server, not only against a fake tool.
- Re-run the filter replay and one ladder on the new server; re-check the filter index (a 4.3.3
  artefact) if NetBox itself is upgraded.

## 5. Code Mode and sandboxing — deferred, with re-trigger conditions

The user may return to this (2026-11-23). Prior work: `2026-06-03_quickjs-code-interpreter-research.md`
(spikes 2026-06-15, decision 2026-06-22, scripts `tests/spike/`), DeepAgents 0.6
`CodeInterpreterMiddleware` on `langchain-quickjs`.

- **Spike 1:** MCP tools auto-bridge into the JS `tools.*` namespace as one outer call. ✅
- **Spike 2:** `FilterErrorRecoveryMiddleware` still sees errors from sandbox-invoked tools. ✅
- **Spike 3:** on the VLAN-100 multi-call query the model never called `eval` (0 eval, 21 direct
  calls) and the variant with the sandbox available was **+13.7 % slower** from prompt bloat. ❌
- **Decision:** defer. Re-confirmed by the August survey and the 27 October review: Code Mode's
  saving comes from keeping intermediate results out of the model, which composite tools give
  without a sandbox; the vendor's numbers are for frontier models.

**Re-trigger conditions (June note §15), any one of which justifies a ~½-day Spike-3-equivalent:**
tool count crosses ~10; ≥ 2 independent data sources queryable in parallel (most likely
trigger); cross-source joins composed in code; large result sets needing pre-filtering. The
last is arguably already met (~58 results over 20k chars per run) and is the honest argument for
revisiting.

**What a return must include:** steering (a `netbox-mcp-ptc` skill or prompt section — both the
system prompt and the filters skill teach direct calls, which is why Spike 3 saw zero `eval`);
the `{field: undefined}` avoidance pattern (issue #3926); a per-model matrix, since small local
models may regress where frontier models gain; and **a baseline of the composites, not the raw
tools** — if lever 2 is built first, a sandbox re-test must beat the presets or it is claiming a
saving the composites already took. Clean comparison: probe-rule ladder and the 10 November v5
as baseline → composites → composites + sandbox.

## 6. Smaller items carried from the ADRs

- Cloud-matrix re-run owed since the `__in` change (ADR-0041), so the cloud models are measured
  on the same filter rules as the local one.
- Positive benchmark test of the envelope's WARNING path (§2).
- Any judge model runs on CPU while Strata holds both GPUs; quote agent time, not wall
  (ADR-0046).

## 7. Where to pick up

1. Count composite coverage over the 90 v5 questions from LangSmith (half a day).
2. Build the resolve-list-aggregate engine in `src/tools/` with the power-estate preset; unit
   tests on recorded responses; live check; ladder. Then inventory, then change-log statistics.
3. Full v5 against `...-v5-envelope-full-ced8482f`.
4. Lever 3, then the one full run with everything on.
5. Only then, if a §5 trigger holds, the Code Mode re-test against the composites.
