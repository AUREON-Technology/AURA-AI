#!/usr/bin/env python3
"""Compare memory and knowledge in Postgres with their Qdrant points, and repair the drift (KAN-231).

Postgres is canonical; Qdrant is derived. They are written one after the other with no transaction,
so a failed upsert leaves a row nobody can retrieve, and a failed delete (or a superseded memory,
whose point is left behind on purpose) leaves a point nothing wants. This lists both per store and,
unless ``--measure-only``, re-embeds what is missing and deletes what is not wanted.

**Run it after any Qdrant restore or snapshot recovery**: a snapshot is older than Postgres, and
points written since are exactly the "missing" ones. (Whole-index loss, or an embedder change, is a
rebuild instead: ``scripts/rebuild_index.py --all``.)

    python scripts/reconcile_vectors.py --measure-only     # report; changes nothing
    python scripts/reconcile_vectors.py                    # repair memory and knowledge
    python scripts/reconcile_vectors.py --store memory --orphan-grace 0

Railway: ``railway ssh``, then the same command; or a daily cron service. Exit status 0 when every
store is in step or was repaired, 1 when a store could not be compared or a batch failed to repair,
3 under ``--measure-only`` when drift above ``--fail-above`` (default 0.05) was found.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


async def run(args: argparse.Namespace) -> int:
    from aura_core.config.settings import load_settings
    from aura_core.container import Container

    container = Container(load_settings(refresh=True, validate=False))
    await container.startup()
    try:
        stores = ("memory", "knowledge") if args.store == "all" else (args.store,)
        result = await container.reconcile_vectors(
            repair=not args.measure_only, stores=stores, orphan_grace_s=args.orphan_grace)
    finally:
        await container.shutdown()
    print(json.dumps(result, indent=2, default=str))
    failed = any("error" in r or r.get("failures") for r in result.values())
    skipped = any(r.get("skipped") for r in result.values())
    if failed or (skipped and args.strict):
        return 1
    if args.measure_only and any(r.get("drift_ratio", 0) > args.fail_above for r in result.values()):
        return 3
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--store", choices=("all", "memory", "knowledge"), default="all")
    parser.add_argument("--measure-only", action="store_true", help="report drift, change nothing")
    parser.add_argument("--orphan-grace", type=float, default=120.0,
                        help="seconds to wait before deleting knowledge orphans, so an ingest in flight is not hit")
    parser.add_argument("--fail-above", type=float, default=0.05, help="--measure-only exit 3 above this drift")
    parser.add_argument("--strict", action="store_true", help="treat a skipped store (index not ready) as failure")
    return asyncio.run(run(parser.parse_args(argv)))


if __name__ == "__main__":
    raise SystemExit(main())
