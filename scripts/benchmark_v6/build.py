"""Build netbox-benchmark-v6 against the imported instance and write it OUTSIDE the repo.

    ./venv/bin/python -m scripts.benchmark_v6.build [--seed 6] [--out PATH] [--dry-run]
                                                    [--only s_site_rack_list,...]

Reads NETBOX_URL (must not be the :8000 demo instance) and the read-only agent
token (NETBOX_EX_AGENT_TOKEN_FILE, default ~/dev/netboxdev/.netbox-ex-agent-token,
else NETBOX_TOKEN). Writes {"provenance", "composition", "examples"} to --out
(default: dataset_v6.DEFAULT_PATH). Prints the composition report, validator
output and every recorded ground-truth call; never prints a question.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

from dotenv import load_dotenv

from tests.eval import dataset_v6
from tests.eval.dataset_v6 import composition_report, validate_examples

from .archetypes import Ctx, build_all
from .client import ReadOnlyNetBox

SNAPSHOT_DIR = Path(os.path.expanduser("~/dev/netboxdev/netbox-snapshots"))


def _snapshot_provenance() -> dict:
    """Newest *.dump.sha256 in the snapshot dir, if any (the importer's pg_dump)."""
    if not SNAPSHOT_DIR.exists():
        return {}
    files = sorted(SNAPSHOT_DIR.glob("*.dump.sha256"), key=lambda p: p.stat().st_mtime)
    if not files:
        return {}
    line = files[-1].read_text().split()
    return {"snapshot": files[-1].name.replace(".sha256", ""), "snapshot_sha256": line[0] if line else ""}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seed", type=int, default=6)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--dry-run", action="store_true", help="select and compute, write nothing")
    ap.add_argument("--only", default="", help="comma-separated archetype function names")
    ap.add_argument("--show-questions", action="store_true",
                    help="print the generated questions to the terminal (they name real organisations)")
    args = ap.parse_args(argv)

    load_dotenv(Path(__file__).resolve().parents[2] / ".env")
    nb = ReadOnlyNetBox.from_env()
    version = nb.version()
    print(f"target {nb.url} NetBox {version}; seed {args.seed}", flush=True)

    ctx = Ctx.load(nb, args.seed)
    print(f"loaded: {len(ctx.sites)} sites, {len(ctx.racks)} racks, {len(ctx.devices)} devices, "
          f"{len(ctx.tenants)} tenants, {len(ctx.cables)} cables, {len(ctx.ips)} addresses; "
          f"islands: operator={ctx.operator['device_count']} devices, major={ctx.major['device_count']}", flush=True)

    only = {s.strip() for s in args.only.split(",") if s.strip()} or None
    examples, failures = build_all(ctx, only)
    errs, warns = validate_examples(examples)

    print()
    print(composition_report(examples))
    print(f"\nground-truth calls recorded: {len(nb.calls)}")
    if failures:
        print(f"\nARCHETYPE FAILURES ({len(failures)}):")
        for f in failures:
            print(f"  x {f}")
    print(f"\nVALIDATION ERRORS ({len(errs)}):")
    for e in errs:
        print(f"  x {e}")
    print(f"VALIDATION WARNINGS ({len(warns)}):")
    for w in warns:
        print(f"  ! {w}")
    if args.show_questions:
        print()
        for ex in examples:
            print(f"[{ex.difficulty:8}/{ex.answer_type:11}/{ex.island:8}] {ex.question}")

    ok = not failures and not errs and (only is not None or len(examples) == 90)
    if args.dry_run:
        print("\ndry run: nothing written")
        return 0 if ok else 1
    if not ok:
        print("\nrefusing to write an incomplete or invalid set", file=sys.stderr)
        return 1

    out = args.out or dataset_v6.dataset_path()
    out.parent.mkdir(parents=True, exist_ok=True)
    bundle = {
        "dataset": dataset_v6.DATASET_NAME_V6,
        "provenance": {
            "netbox_url": nb.url,
            "netbox_version": version,
            "built_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "seed": args.seed,
            "counts": {"sites": len(ctx.sites), "racks": len(ctx.racks), "devices": len(ctx.devices),
                       "tenants": len(ctx.tenants), "cables": len(ctx.cables), "ip_addresses": len(ctx.ips)},
            "ground_truth_calls": len(nb.calls),
            **_snapshot_provenance(),
        },
        "composition": composition_report(examples),
        "examples": [ex.to_json() for ex in examples],
    }
    text = json.dumps(bundle, indent=1, ensure_ascii=False)
    out.write_text(text)
    digest = hashlib.sha256(text.encode()).hexdigest()
    print(f"\nwrote {len(examples)} examples -> {out} (sha256 {digest[:16]}...)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
