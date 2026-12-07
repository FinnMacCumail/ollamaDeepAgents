"""Run netbox-benchmark-v6 (the imported instance) across the model matrix.

Same machinery as run_matrix_v5 with three differences:

  - Dataset: loaded from the generated JSON OUTSIDE the repository
    (dataset_v6.dataset_path()) and SYNCED to LangSmith by ensure_dataset_v6().
  - Target check: the bundle records the NetBox URL and version it was built
    against; the runner refuses to score it against a different instance
    unless EVAL_V6_IGNORE_PROVENANCE=1 (a wrong instance makes every answer
    wrong for the wrong reason).
  - EVAL_SUBSET=n runs the first n examples of each tier (a smoke run) under
    the experiment variant "<variant>-subset<n>" so it never masquerades as a
    full run in the skip-completed logic.

Usage:
    EVAL_MODELS=llamacpp:qwen3.8-flash-next-UD-Q4_K_XL EVAL_VARIANT=baseline \
        EVAL_MAX_CONCURRENCY=1 ./venv/bin/python -m tests.eval.run_matrix_v6
    EVAL_SUBSET=3 ... ./venv/bin/python -m tests.eval.run_matrix_v6   # 9-question smoke
"""

from __future__ import annotations

import asyncio
import os
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

import httpx
from langsmith import Client, aevaluate

from src.utils.langsmith_runs import query_runs

from src.agents.netbox_agent import create_netbox_agent
from tests.eval import dataset_v6
from tests.eval.dataset_v6 import (
    DATASET_NAME_V6,
    DIFFICULTIES,
    TOOL_CALL_BUDGET,
    check_provenance,
    ensure_dataset_v6,
    load_bundle,
    load_examples,
)
from tests.eval.evaluators import ALL_EVALUATORS
from tests.eval.run_matrix import (
    _build_target,
    _experiment_prefix,
    _experiment_was_quota_throttled,
    _find_completed_experiment,
    _parse_models_env,
)
from tests.eval.run_matrix_v3 import _fetch_feedback

_DEFAULT_V6_MODELS: list[tuple[str, str]] = [("llamacpp", os.getenv("LLAMACPP_MODEL", "qwen3.8-flash-next-UD-Q4_K_XL"))]
_TRACES_DIR = Path(__file__).resolve().parents[2] / "docs" / "traces"
_SCORE_KEYS = ("entity_coverage", "completeness", "tool_calls", "correctness")


def _variant() -> str:
    v = os.getenv("EVAL_VARIANT", "baseline").strip() or "baseline"
    n = os.getenv("EVAL_SUBSET", "").strip()
    return f"{v}-subset{n}" if n else v


def _subset_questions(examples) -> set[str] | None:
    n = os.getenv("EVAL_SUBSET", "").strip()
    if not n:
        return None
    k = int(n)
    out: set[str] = set()
    for tier in DIFFICULTIES:
        # spread the k items over answer types (count, list, value, ...) so a
        # smoke run does not test one archetype k times
        tier_ex = [e for e in examples if e.difficulty == tier]
        by_type: dict[str, list] = defaultdict(list)
        for e in tier_ex:
            by_type[e.answer_type].append(e)
        picked: list = []
        while len(picked) < min(k, len(tier_ex)):
            for t in ("count", "list", "value", "boolean", "explanation", "absence"):
                if by_type[t] and len(picked) < k:
                    picked.append(by_type[t].pop(0))
        out.update(e.question for e in picked)
    return out


def _live_netbox() -> tuple[str | None, str | None]:
    url = os.getenv("NETBOX_URL")
    token = os.getenv("NETBOX_TOKEN", "")
    if not url:
        return None, None
    try:
        r = httpx.get(f"{url.rstrip('/')}/api/status/", headers={"Authorization": f"Token {token}"}, timeout=10)
        return url, r.json().get("netbox-version") if r.status_code == 200 else None
    except httpx.HTTPError:
        return url, None


async def _evaluate_one(backend, model_name, variant, max_concurrency, client, dataset_id, examples, subset):
    print(f"\n=== {backend}:{model_name} [{variant}] ===", flush=True)
    prefix = f"{_experiment_prefix(backend, model_name)}-v6-{variant}"
    n = len(subset) if subset else len(examples)

    if os.getenv("EVAL_FORCE_RERUN", "").strip() not in ("", "0", "false", "False"):
        existing = None
    else:
        existing = _find_completed_experiment(client, dataset_id, prefix, expected_examples=n)
    if existing:
        print(f"  SKIP — already completed: {existing}", flush=True)
        return {"skipped": True, "quota_exhausted": False, "experiment": existing}

    data = DATASET_NAME_V6
    if subset:
        data = [ex for ex in client.list_examples(dataset_name=DATASET_NAME_V6)
                if (ex.inputs or {}).get("question") in subset]

    agent = await create_netbox_agent(backend=backend, model_name=model_name)
    try:
        results = await aevaluate(
            _build_target(agent), data=data, evaluators=ALL_EVALUATORS,
            experiment_prefix=prefix, max_concurrency=max_concurrency,
            metadata={"backend": backend, "model": model_name, "dataset": DATASET_NAME_V6, "variant": variant},
        )
        print(f"  experiment: {results.experiment_name}", flush=True)
        quota_dead = _experiment_was_quota_throttled(client, results.experiment_name, n)
        if quota_dead:
            print("  QUOTA EXHAUSTED — most runs 429'd. Aborting.", flush=True)
        return {"skipped": False, "quota_exhausted": quota_dead, "experiment": results.experiment_name}
    finally:
        await agent.cleanup()


def _mean(xs):
    return round(sum(xs) / len(xs), 3) if xs else None


def _leaderboard(client: Client, experiment_names: list[str], tier_of: dict[str, str]) -> list[dict]:
    rows = []
    for name in experiment_names:
        runs = query_runs(client, project_name=name, is_root=True)
        agg = {k: [] for k in _SCORE_KEYS}
        by_tier: dict[str, dict[str, list]] = defaultdict(lambda: {k: [] for k in _SCORE_KEYS})
        per_q = []
        for r in runs:
            fb = _fetch_feedback(client, r)
            q = (r.inputs or {}).get("question", "")
            tier = tier_of.get(q, "unknown")
            for k in _SCORE_KEYS:
                if fb.get(k) is not None:
                    agg[k].append(fb[k])
                    by_tier[tier][k].append(fb[k])
            per_q.append({
                # the question names a real organisation: the record keeps only
                # its category and tier, the question itself stays in LangSmith
                "category": (r.outputs or {}).get("category") or tier_of.get(q + "#cat", ""),
                "tier": tier,
                **{k: fb.get(k) for k in _SCORE_KEYS},
                "over_budget": fb.get("tool_calls") is not None and fb["tool_calls"] > TOOL_CALL_BUDGET.get(tier, 1e9),
                "error": bool(getattr(r, "error", None)),
            })
        rows.append({
            "experiment": name, "n_runs": len(runs),
            "n_errors": sum(1 for r in runs if getattr(r, "error", None)),
            **{f"{k}_mean": _mean(agg[k]) for k in _SCORE_KEYS},
            "tiers": {t: {f"{k}_mean": _mean(by_tier[t][k]) for k in _SCORE_KEYS}
                         | {"n": len(by_tier[t]["correctness"]) or len(by_tier[t]["entity_coverage"])}
                      for t in DIFFICULTIES if t in by_tier},
            "per_question": per_q,
        })
    rows.sort(key=lambda r: (-(r["correctness_mean"] or 0), -(r["completeness_mean"] or 0), (r["tool_calls_mean"] or 1e9)))
    return rows


def _write_records(rows: list[dict], variant: str, stamp: str, n_examples: int, provenance: dict) -> Path:
    _TRACES_DIR.mkdir(parents=True, exist_ok=True)
    path = _TRACES_DIR / f"{stamp[:10]}_netbox-benchmark-v6_{variant}.md"
    lines = [
        f"# netbox-benchmark-v6 [{variant}] — {stamp}",
        "",
        f"- Dataset: **{DATASET_NAME_V6}** ({n_examples} examples; generated set, not in the repository)",
        f"- Instance: NetBox {provenance.get('netbox_version')} at `{provenance.get('netbox_url')}`; "
        f"snapshot `{provenance.get('snapshot', '?')}`; built {provenance.get('built_at')} seed {provenance.get('seed')}",
        "- Evaluators: entity_coverage · completeness · tool_calls · **correctness**",
        f"- Tool-call budgets: {', '.join(f'{t}≤{b}' for t, b in TOOL_CALL_BUDGET.items())}",
        "",
        "## Leaderboard (ranked by correctness ↓)", "",
        "| # | Model (experiment) | correctness | completeness | entity_cov | tool_calls | errors |",
        "|---|---|---|---|---|---|---|",
    ]
    for i, r in enumerate(rows, 1):
        lines.append(f"| {i} | `{r['experiment']}` | {r['correctness_mean']} | {r['completeness_mean']} | "
                     f"{r['entity_coverage_mean']} | {r['tool_calls_mean']} | {r['n_errors']} |")
    lines += ["", "## Per-tier breakdown", ""]
    for r in rows:
        lines += [f"### `{r['experiment']}`", "",
                  "| tier | n | correctness | completeness | entity_cov | tool_calls | budget |",
                  "|---|---|---|---|---|---|---|"]
        for t, s in r["tiers"].items():
            lines.append(f"| {t} | {s['n']} | {s['correctness_mean']} | {s['completeness_mean']} | "
                         f"{s['entity_coverage_mean']} | {s['tool_calls_mean']} | ≤{TOOL_CALL_BUDGET.get(t, '—')} |")
        lines.append("")
    lines += ["## Per-question detail (by category; the questions name real organisations and stay in LangSmith)", ""]
    for r in rows:
        lines += [f"### `{r['experiment']}`", "",
                  "| category | tier | correctness | completeness | entity_cov | tool_calls | over | err |",
                  "|---|---|---|---|---|---|---|---|"]
        for q in sorted(r["per_question"], key=lambda x: (DIFFICULTIES.index(x["tier"]) if x["tier"] in DIFFICULTIES else 9, x["category"])):
            lines.append(f"| {q['category']} | {q['tier']} | {q['correctness']} | {q['completeness']} | "
                         f"{q['entity_coverage']} | {q['tool_calls']} | {'⚠' if q['over_budget'] else ''} | {'✗' if q['error'] else ''} |")
        lines.append("")
    path.write_text("\n".join(lines))
    return path


async def main() -> None:
    variant = _variant()
    bundle = load_bundle()
    examples = load_examples()
    url, version = _live_netbox()
    problems = check_provenance(bundle, url, version)
    if problems and os.getenv("EVAL_V6_IGNORE_PROVENANCE", "") not in ("1", "true"):
        raise SystemExit("v6 provenance mismatch: " + "; ".join(problems) +
                         " (set EVAL_V6_IGNORE_PROVENANCE=1 to override)")
    dataset = ensure_dataset_v6()
    client = Client()
    models = _parse_models_env() or _DEFAULT_V6_MODELS
    max_concurrency = int(os.getenv("EVAL_MAX_CONCURRENCY", "1"))
    subset = _subset_questions(examples)
    tier_of = {ex.question: ex.difficulty for ex in examples}
    tier_of.update({ex.question + "#cat": ex.category for ex in examples})

    print(f"v6 [{variant}]: {len(models)} model(s) × {DATASET_NAME_V6} "
          f"({len(subset) if subset else len(examples)} examples) against NetBox {version} at {url}", flush=True)
    for b, m in models:
        print(f"  - {b}:{m}", flush=True)

    experiment_names, aborted = [], False
    for backend, model in models:
        try:
            res = await _evaluate_one(backend, model, variant, max_concurrency, client, str(dataset.id), examples, subset)
            if res.get("experiment"):
                experiment_names.append(res["experiment"])
            if res.get("quota_exhausted"):
                aborted = True
                break
        except Exception as e:  # noqa: BLE001
            print(f"  FAILED {backend}:{model}: {type(e).__name__}: {e}", flush=True)

    if experiment_names:
        stamp = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
        rows = _leaderboard(client, experiment_names, tier_of)
        path = _write_records(rows, variant, stamp, len(subset) if subset else len(examples), bundle.get("provenance", {}))
        print(f"\nRecorded [{variant}] -> {path}", flush=True)
        for i, r in enumerate(rows, 1):
            print(f"  {i}. {r['experiment']}: corr={r['correctness_mean']} comp={r['completeness_mean']} tools={r['tool_calls_mean']}", flush=True)
            for t, s in r["tiers"].items():
                print(f"       {t:<9} n={s['n']:<3} corr={s['correctness_mean']} tools={s['tool_calls_mean']} (budget ≤{TOOL_CALL_BUDGET.get(t)})", flush=True)
    if aborted:
        print("\nAborted on quota.", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
