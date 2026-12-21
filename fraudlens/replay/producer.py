"""Time-ordered replay of the held-out scores through Celery (Task 6.1).

    python -m fraudlens.replay --from 2022-09-09T00:00 --to 2022-09-09T06:00 --speedup 360

Each minute of ``scores_primary_test.parquet`` in [--from, --to) is sent, in time order, to the
Celery task ``score_batch``, which writes that minute's alerts (see fraudlens.replay.scoring) and
enqueues their investigations. ``--speedup 360`` plays a simulated hour in 10 real seconds;
0 sends every minute at once. The budget default, 400 alerts a day, is the K that Task 1.5 chose on
validation (docs/decisions/decisions.md).
"""

from __future__ import annotations

import argparse
import json
import logging
import time
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

from celery.result import EagerResult

from fraudlens.config import Settings, get_settings
from fraudlens.detection.duck import sql_path
from fraudlens.replay.scoring import duckdb_rows, scores_path

log = logging.getLogger(__name__)

DEFAULT_BUDGET_PER_DAY = 400


@dataclass
class ReplayStats:
    minutes: int
    transactions: int
    alerts: int | None  # alerts created; None when the tasks run on a worker (not known here)


def minute_groups(path: Path, start: datetime, end: datetime) -> list[tuple[datetime, int]]:
    """(minute, transactions) for every minute in [start, end) that has transactions."""
    return duckdb_rows(
        f"SELECT date_trunc('minute', ts) AS m, count(*)"
        f" FROM read_parquet({sql_path(path)})"
        " WHERE ts >= $start AND ts < $end GROUP BY m ORDER BY m",
        {"start": start, "end": end},
    )


def enqueue(minute_iso: str, budget_per_day: int, investigate: bool, dataset: str = "ibm"):
    """Send one minute to the worker (a seam the tests replace)."""
    from fraudlens.worker.tasks import score_batch

    if dataset == "ibm":  # same task arguments as before P13
        return score_batch.delay(minute_iso, budget_per_day, investigate)
    return score_batch.delay(minute_iso, budget_per_day, investigate, dataset)


def replay(start: datetime, end: datetime, speedup: float, budget_per_day: int, *,
           investigate: bool = True, settings: Settings | None = None,
           sleep=time.sleep, monotonic=time.monotonic, dataset: str = "ibm") -> ReplayStats:
    """Send each minute in [start, end) to score_batch, paced so that a simulated second lasts
    1/speedup real seconds (counted from ``start``); speedup <= 0 sends without waiting."""
    if end <= start:
        raise ValueError("--to must be after --from")
    if budget_per_day < 1:
        raise ValueError("the daily budget must be at least 1")
    settings = settings or get_settings()
    groups = minute_groups(scores_path(settings, dataset), start, end)
    began = monotonic()
    alerts: int | None = 0
    for minute, _ in groups:
        if speedup > 0:
            wait = (minute - start).total_seconds() / speedup - (monotonic() - began)
            if wait > 0:
                sleep(wait)
        result = (enqueue(minute.isoformat(), budget_per_day, investigate) if dataset == "ibm"
                  else enqueue(minute.isoformat(), budget_per_day, investigate, dataset))
        # Eager Celery (tests, inline runs) returns the result; a real worker does not.
        if alerts is not None and isinstance(result, EagerResult):
            alerts += int(result.get())
        else:
            alerts = None
    return ReplayStats(minutes=len(groups), transactions=sum(n for _, n in groups),
                       alerts=alerts if groups else 0)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m fraudlens.replay")
    parser.add_argument("--from", dest="start", type=datetime.fromisoformat, required=True)
    parser.add_argument("--to", dest="end", type=datetime.fromisoformat, required=True)
    parser.add_argument("--speedup", type=float, default=60.0,
                        help="simulated seconds per real second (0: no pacing)")
    parser.add_argument("--budget", type=int, default=DEFAULT_BUDGET_PER_DAY,
                        help="score alerts per simulated day (rule hits are extra)")
    parser.add_argument("--no-investigate", dest="investigate", action="store_false",
                        help="write alerts without enqueueing investigations")
    parser.add_argument("--dataset", choices=["ibm", "india"], default="ibm",
                        help="india: the synthetic Indian data (rules only; needs"
                             " FRAUDLENS_INDIA_DATA_DIR); its window is 2026-11-17 to 2026-12-01")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO)
    stats = replay(args.start, args.end, args.speedup, args.budget,
                   investigate=args.investigate, dataset=args.dataset)
    print(json.dumps(asdict(stats)))


if __name__ == "__main__":
    main()
