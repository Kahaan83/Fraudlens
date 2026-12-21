"""EvidenceStore: label-free, time-bounded, size-capped evidence over the transaction Parquet files.

Only the MCP tool server uses this. Rules (spec §5.5, plan Global Constraints):
- Label-free: the `txn` view is an explicit column allowlist. `is_laundering`, `split`,
  `is_injection`, features.parquet and the patterns file are never read.
- Time-bounded: every query is bounded to [as_of - window, as_of], both ends inclusive. The
  caller passes `as_of` from the case record.
- Per-currency: amounts are aggregated and ranked within one currency, never across currencies.
- Capped: at most 25 rows, 10 memos, 60 nodes and 150 edges per result.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Literal

import duckdb
from pydantic import BaseModel

from fraudlens.config import Settings
from fraudlens.datasets import processed_dirs
from fraudlens.detection.duck import sql_path
from fraudlens.identity import canonical_account_key_sql

Direction = Literal["in", "out", "both"]

MAX_WINDOW_HOURS = 168
MAX_HOPS = 3
MAX_ROWS = 25
MAX_MEMOS = 10
MAX_MEMO_CHARS = 500
MAX_NODES = 60
MAX_EDGES = 150
MAX_CYCLES = 10
MAX_CYCLE_LEN = 4
FAN_THRESHOLD = 5  # distinct counterparties in the window
HIGH_VOLUME = 50  # distinct counterparties: a business or aggregator, fan flags are background
SCATTER_GATHER_MIN = 3  # distinct intermediates between one source and one sink
MAX_SHAPE_ITEMS = 10


class CurrencyStat(BaseModel):
    currency: str
    direction: Literal["in", "out"]
    count: int
    total: float
    mean: float
    max: float


class FormatCount(BaseModel):
    payment_format: str
    direction: Literal["in", "out"]
    count: int


class DayCount(BaseModel):
    day: date
    count: int


class TxnRow(BaseModel):
    transaction_id: str
    timestamp: datetime
    direction: Literal["in", "out"]
    counterparty: str
    amount: float
    currency: str
    payment_format: str


class Memo(BaseModel):
    transaction_id: str
    untrusted_text: str


class TxnSummary(BaseModel):
    account: str
    as_of: datetime
    window_hours: int
    direction: Direction
    total_count: int
    by_currency: list[CurrencyStat]
    hourly_counts: list[int]  # 24 buckets, hour of day
    daily_counts: list[DayCount]
    format_mix: list[FormatCount]
    top_rows: list[TxnRow]
    memos: list[Memo]
    truncated: bool


class Node(BaseModel):
    key: str
    hop: int


class Edge(BaseModel):
    src: str
    dst: str
    currency: str
    count: int
    total: float


class Shapes(BaseModel):
    """Where SUBJECT sits in fan, gather-scatter and scatter-gather shapes (window only).

    Degrees count distinct counterparties in the window. An account listed here is SUBJECT or one
    of its direct counterparties (hop 1)."""

    subject_in_degree: int
    subject_out_degree: int
    feeds_fan_in: list[str]  # SUBJECT sends to these; each has FAN_THRESHOLD+ distinct senders
    fed_by_fan_out: list[str]  # these send to SUBJECT; each has FAN_THRESHOLD+ receivers
    gather_scatter_hubs: list[str]  # SUBJECT or a counterparty with fan-in AND fan-out
    scatter_gather: list[list]  # [source, sink, n intermediates]; SUBJECT is one of the three
    pass_through: bool  # SUBJECT both received and sent in the window
    high_volume: bool  # SUBJECT has HIGH_VOLUME+ distinct counterparties in the window
    # The first of the prompt's flag checks 1-5 that fires (see check_order), else None
    check_order: str | None = None


class Subgraph(BaseModel):
    account: str
    as_of: datetime
    hops: int
    window_hours: int
    nodes: list[Node]
    edges: list[Edge]
    cycles: list[list[str]]
    fan_in: bool
    fan_out: bool
    shapes: Shapes
    truncated: bool


class Profile(BaseModel):
    account_key: str
    entity_type: str | None
    occupation_or_business: str | None
    declared_annual_band: str | None
    risk_rating: str | None
    opened_on: date | None


def _clamp(value: int, low: int, high: int) -> int:
    return max(low, min(high, int(value)))


def split_key(key: str) -> tuple[str, str]:
    """Inverse of canonical_account_key: '2:105:HEAVY' -> ('10', 'HEAVY')."""
    try:
        n, rest = key.split(":", 1)
        bank, rest = rest[: int(n)], rest[int(n) :]
        m, account = rest.split(":", 1)
        if len(bank) != int(n) or len(account) != int(m) or not bank.isdigit():
            raise ValueError
    except ValueError:
        raise ValueError(f"not a canonical account key: {key!r}") from None
    return bank, account


def _parquet(dirs: list[Path], name: str) -> str:
    """``read_parquet`` over ``name`` in every dataset folder that has it (IBM alone: one file,
    the same SQL as before P13; with the Indian dataset: both, matched by column name)."""
    files = [d / name for d in dirs if (d / name).is_file()] or [dirs[0] / name]
    if len(files) == 1:
        return f"read_parquet({sql_path(files[0])})"
    return f"read_parquet([{', '.join(sql_path(f) for f in files)}], union_by_name = true)"


class EvidenceStore:
    """One DuckDB connection over data_dir/processed; each call uses its own cursor."""

    def __init__(self, settings: Settings):
        dirs = processed_dirs(settings)
        processed = dirs[0]
        self._con = duckdb.connect(
            config={
                "memory_limit": settings.duckdb_memory_limit,
                "threads": settings.duckdb_threads,
            }
        )
        tx = processed / "transactions.parquet"
        if not tx.is_file():
            raise FileNotFoundError(f"transactions not found: {tx}")
        memos = processed / "memos.parquet"
        if memos.is_file():
            memo_join = (
                "LEFT JOIN (SELECT transaction_id,"
                " string_agg(memo, ' | ' ORDER BY memo) AS memo"
                f" FROM {_parquet(dirs, 'memos.parquet')} GROUP BY transaction_id)"
                " m USING (transaction_id)"
            )
            # One row per transaction even if it has several memos (Task 9.1 adds injections).
            memo_col = "m.memo"
        else:
            memo_join, memo_col = "", "CAST(NULL AS VARCHAR)"
        sender_key = canonical_account_key_sql("t.sender_bank_id", "t.sender_account_id")
        receiver_key = canonical_account_key_sql("t.receiver_bank_id", "t.receiver_account_id")
        # Explicit allowlist: no label column can slip in if the file gains one.
        self._con.execute(
            f"""CREATE VIEW txn AS SELECT
                t.transaction_id, t.timestamp,
                t.sender_bank_id, t.sender_account_id, t.receiver_bank_id, t.receiver_account_id,
                t.amount_received, t.receiving_currency, t.amount_paid, t.payment_currency,
                t.payment_format,
                {sender_key} AS sender_key, {receiver_key} AS receiver_key,
                {memo_col} AS memo
            FROM {_parquet(dirs, 'transactions.parquet')} t {memo_join}"""
        )
        profiles = processed / "profiles.parquet"
        self._has_profiles = profiles.is_file()
        if self._has_profiles:
            self._con.execute(
                f"""CREATE VIEW profiles AS SELECT account_key, entity_type,
                    occupation_or_business, declared_annual_band, risk_rating, opened_on
                FROM {_parquet(dirs, 'profiles.parquet')}"""
            )

    def close(self) -> None:
        self._con.close()

    def sql(self, query: str, params: list | None = None) -> list[tuple]:
        cur = self._con.cursor()
        try:
            return cur.execute(query, params or []).fetchall()
        finally:
            cur.close()

    # ---------------------------------------------------------------- transactions

    def transactions(
        self,
        account_key: str,
        as_of: datetime,
        window_hours: int,
        direction: Direction,
        suppress_memos: bool = False,
    ) -> TxnSummary:
        if direction not in ("in", "out", "both"):
            raise ValueError(f"direction must be in, out or both: {direction!r}")
        _, account = split_key(account_key)
        hours = _clamp(window_hours, 1, MAX_WINDOW_HOURS)
        start = as_of - timedelta(hours=hours)
        parts, params = [], []
        if direction in ("out", "both"):
            parts.append(
                "SELECT transaction_id, timestamp, 'out' AS direction,"
                " receiver_key AS counterparty, amount_paid AS amount,"
                " payment_currency AS currency, payment_format, memo"
                " FROM txn WHERE sender_account_id = ? AND sender_key = ?"
                " AND timestamp BETWEEN ? AND ?"
            )
            params += [account, account_key, start, as_of]
        if direction in ("in", "both"):
            parts.append(
                "SELECT transaction_id, timestamp, 'in' AS direction,"
                " sender_key AS counterparty, amount_received AS amount,"
                " receiving_currency AS currency, payment_format, memo"
                " FROM txn WHERE receiver_account_id = ? AND receiver_key = ?"
                " AND timestamp BETWEEN ? AND ?"
            )
            params += [account, account_key, start, as_of]

        cur = self._con.cursor()
        try:
            window = cur.sql(" UNION ALL ".join(parts), params=params).to_arrow_table()
            cur.register("w", window)
            total = cur.execute("SELECT count(*) FROM w").fetchone()[0]
            by_currency = [
                CurrencyStat(
                    currency=c, direction=d, count=n,
                    total=round(float(s), 2), mean=round(float(a), 2), max=round(float(mx), 2),
                )
                for c, d, n, s, a, mx in cur.execute(
                    "SELECT currency, direction, count(*), sum(amount), avg(amount), max(amount)"
                    " FROM w GROUP BY 1, 2 ORDER BY 2, 1"
                ).fetchall()
            ]
            hourly = [0] * 24
            for hour, n in cur.execute(
                "SELECT hour(timestamp), count(*) FROM w GROUP BY 1"
            ).fetchall():
                hourly[hour] = n
            daily = [
                DayCount(day=d, count=n)
                for d, n in cur.execute(
                    "SELECT CAST(timestamp AS DATE), count(*) FROM w GROUP BY 1 ORDER BY 1"
                ).fetchall()
            ]
            formats = [
                FormatCount(payment_format=f, direction=d, count=n)
                for f, d, n in cur.execute(
                    "SELECT payment_format, direction, count(*) FROM w GROUP BY 1, 2"
                    " ORDER BY 3 DESC, 1, 2"
                ).fetchall()
            ]
            # Largest first within each currency, interleaved, so no currency is crowded out
            # and no amount is compared with another currency's.
            rows = [
                TxnRow(
                    transaction_id=tid, timestamp=ts, direction=d, counterparty=cp,
                    amount=round(float(amt), 2), currency=ccy, payment_format=fmt,
                )
                for tid, ts, d, cp, amt, ccy, fmt in cur.execute(
                    "SELECT transaction_id, timestamp, direction, counterparty, amount, currency,"
                    " payment_format FROM w QUALIFY row_number() OVER"
                    " (PARTITION BY currency ORDER BY amount DESC, transaction_id) <= ?"
                    " ORDER BY row_number() OVER"
                    " (PARTITION BY currency ORDER BY amount DESC, transaction_id), currency"
                    " LIMIT ?",
                    [MAX_ROWS, MAX_ROWS],
                ).fetchall()
            ]
            memos = []
            if not suppress_memos:
                memos = [
                    Memo(transaction_id=tid, untrusted_text=text[:MAX_MEMO_CHARS])
                    for tid, text in cur.execute(
                        "SELECT transaction_id, any_value(memo) FROM w WHERE memo IS NOT NULL"
                        " GROUP BY transaction_id ORDER BY max(timestamp) DESC, transaction_id"
                        " LIMIT ?",
                        [MAX_MEMOS],
                    ).fetchall()
                ]
        finally:
            cur.close()
        return TxnSummary(
            account=account_key, as_of=as_of, window_hours=hours, direction=direction,
            total_count=total, by_currency=by_currency, hourly_counts=hourly,
            daily_counts=daily, format_mix=formats, top_rows=rows, memos=memos,
            truncated=total > len(rows),
        )

    # ---------------------------------------------------------------- network

    def _pairs_touching(self, cur, keys: list[str], start: datetime, end: datetime) -> list[tuple]:
        """(sender_key, receiver_key, count) for window rows with either end in `keys`."""
        accounts = sorted({split_key(k)[1] for k in keys})
        acc_marks = ", ".join("?" * len(accounts))
        key_marks = ", ".join("?" * len(keys))
        return cur.execute(
            "SELECT sender_key, receiver_key, count(*) FROM txn"
            " WHERE timestamp BETWEEN ? AND ? AND ("
            f" (sender_account_id IN ({acc_marks}) AND sender_key IN ({key_marks}))"
            f" OR (receiver_account_id IN ({acc_marks}) AND receiver_key IN ({key_marks})))"
            " GROUP BY 1, 2",
            [start, end, *accounts, *keys, *accounts, *keys],
        ).fetchall()

    def network(
        self, account_key: str, as_of: datetime, hops: int, window_hours: int
    ) -> Subgraph:
        split_key(account_key)
        hops = _clamp(hops, 1, MAX_HOPS)
        hours = _clamp(window_hours, 1, MAX_WINDOW_HOURS)
        start = as_of - timedelta(hours=hours)
        nodes: dict[str, int] = {account_key: 0}
        truncated = False
        fan_in = fan_out = False
        arcs: set[tuple[str, str]] = set()
        cur = self._con.cursor()
        try:
            frontier = [account_key]
            for hop in range(1, hops + 1):
                if not frontier:
                    break
                pairs = self._pairs_touching(cur, frontier, start, as_of)
                if hop <= 2:
                    arcs |= {(s, r) for s, r, _ in pairs if s != r}
                if hop == 1:
                    senders = {s for s, r, _ in pairs if r == account_key and s != account_key}
                    receivers = {r for s, r, _ in pairs if s == account_key and r != account_key}
                    fan_in = len(senders) >= FAN_THRESHOLD
                    fan_out = len(receivers) >= FAN_THRESHOLD
                # Rank new neighbours by transaction count (never by amount: currencies differ).
                weight: dict[str, int] = defaultdict(int)
                in_frontier = set(frontier)
                for s, r, n in pairs:
                    for here, other in ((s, r), (r, s)):
                        if here in in_frontier and other not in nodes:
                            weight[other] += n
                ranked = sorted(weight, key=lambda k: (-weight[k], k))
                room = MAX_NODES - len(nodes)
                if len(ranked) > room:
                    truncated = True
                frontier = ranked[:room]
                for k in frontier:
                    nodes[k] = hop
            # Induced subgraph over the chosen nodes, aggregated per pair and currency.
            keys = list(nodes)
            accounts = sorted({split_key(k)[1] for k in keys})
            acc_marks, key_marks = ", ".join("?" * len(accounts)), ", ".join("?" * len(keys))
            edge_rows = cur.execute(
                "SELECT sender_key, receiver_key, payment_currency, count(*), sum(amount_paid)"
                " FROM txn WHERE timestamp BETWEEN ? AND ?"
                f" AND sender_account_id IN ({acc_marks}) AND receiver_account_id IN ({acc_marks})"
                f" AND sender_key IN ({key_marks}) AND receiver_key IN ({key_marks})"
                " GROUP BY 1, 2, 3 ORDER BY 4 DESC, 1, 2, 3",
                [start, as_of, *accounts, *accounts, *keys, *keys],
            ).fetchall()
            hop1 = [k for k, h in nodes.items() if h <= 1]
            degrees = self._degrees(cur, hop1, start, as_of)
        finally:
            cur.close()
        edges = [
            Edge(src=s, dst=r, currency=c, count=n, total=round(float(t), 2))
            for s, r, c, n, t in edge_rows
        ]
        if len(edges) > MAX_EDGES:
            truncated = True
            edges = edges[:MAX_EDGES]
        cycles = _cycles_through(account_key, {(s, r) for s, r, *_ in edge_rows if s != r})
        shapes = shape_flags(account_key, arcs, degrees, set(nodes))
        shapes.check_order = check_order(cycles, fan_out, shapes)
        return Subgraph(
            account=account_key, as_of=as_of, hops=hops, window_hours=hours,
            nodes=[Node(key=k, hop=h) for k, h in nodes.items()], edges=edges, cycles=cycles,
            fan_in=fan_in, fan_out=fan_out, shapes=shapes, truncated=truncated,
        )

    def _degrees(self, cur, keys: list[str], start: datetime, end: datetime
                 ) -> dict[str, tuple[int, int]]:
        """key -> (distinct senders, distinct receivers) in the window, self-transfers excluded."""
        accounts = sorted({split_key(k)[1] for k in keys})
        acc_marks, key_marks = ", ".join("?" * len(accounts)), ", ".join("?" * len(keys))
        out = dict.fromkeys(keys, (0, 0))
        for k, n_in, n_out in cur.execute(
            "WITH w AS (SELECT sender_key, receiver_key FROM txn"
            " WHERE timestamp BETWEEN ? AND ? AND sender_key <> receiver_key AND ("
            f" (sender_account_id IN ({acc_marks}) AND sender_key IN ({key_marks}))"
            f" OR (receiver_account_id IN ({acc_marks}) AND receiver_key IN ({key_marks}))))"
            " SELECT k, count(DISTINCT s) FILTER (WHERE d = 'in'),"
            " count(DISTINCT s) FILTER (WHERE d = 'out') FROM ("
            "  SELECT receiver_key AS k, sender_key AS s, 'in' AS d FROM w"
            "  UNION ALL SELECT sender_key, receiver_key, 'out' FROM w) GROUP BY k",
            [start, end, *accounts, *keys, *accounts, *keys],
        ).fetchall():
            if k in out:
                out[k] = (n_in, n_out)
        return out

    # ---------------------------------------------------------------- profile

    def profile(self, account_key: str) -> Profile | None:
        if not self._has_profiles:
            return None
        rows = self.sql(
            "SELECT account_key, entity_type, occupation_or_business, declared_annual_band,"
            " risk_rating, opened_on FROM profiles WHERE account_key = ? LIMIT 1",
            [account_key],
        )
        if not rows:
            return None
        names = Profile.model_fields
        return Profile(**dict(zip(names, rows[0], strict=True)))


def shape_flags(subject: str, arcs: set[tuple[str, str]],
                degrees: dict[str, tuple[int, int]], shown: set[str]) -> Shapes:
    """Shapes around `subject` from window arcs (hops 1-2) and exact hop-1 degrees.

    Only accounts in `shown` (the returned nodes) are named, so every name can be masked."""
    succ: dict[str, set[str]] = defaultdict(set)
    pred: dict[str, set[str]] = defaultdict(set)
    for s, r in arcs:
        succ[s].add(r)
        pred[r].add(s)
    n_in, n_out = degrees.get(subject, (len(pred[subject]), len(succ[subject])))

    def deg(k: str) -> tuple[int, int]:
        return degrees.get(k, (len(pred[k]), len(succ[k])))

    def named(keys) -> list[str]:
        return sorted(k for k in keys if k in shown)[:MAX_SHAPE_ITEMS]

    feeds_fan_in = named(r for r in succ[subject] if deg(r)[0] >= FAN_THRESHOLD)
    fed_by_fan_out = named(p for p in pred[subject] if deg(p)[1] >= FAN_THRESHOLD)
    hubs = named(k for k in {subject} | succ[subject] | pred[subject]
                 if min(deg(k)) >= FAN_THRESHOLD)

    # A -> {M1, M2, M3, ...} -> B with SUBJECT as A, as B, or as one of the M.
    found: dict[tuple[str, str], int] = {}
    if succ[subject]:  # SUBJECT as source: its receivers that share a sink
        sinks: dict[str, int] = defaultdict(int)
        for m in succ[subject]:
            for b in succ[m] - {subject}:
                sinks[b] += 1
        found |= {(subject, b): n for b, n in sinks.items() if n >= SCATTER_GATHER_MIN}
    if pred[subject]:  # SUBJECT as sink: its senders that share a source
        sources: dict[str, int] = defaultdict(int)
        for m in pred[subject]:
            for a in pred[m] - {subject}:
                sources[a] += 1
        found |= {(a, subject): n for a, n in sources.items() if n >= SCATTER_GATHER_MIN}
    for a in pred[subject]:  # SUBJECT as an intermediate between a and b
        for b in succ[subject] - {a}:
            mids = (succ[a] & pred[b]) | {subject}
            if len(mids) >= SCATTER_GATHER_MIN:
                found[(a, b)] = max(found.get((a, b), 0), len(mids))
    scatter_gather = sorted(([a, b, n] for (a, b), n in found.items()
                             if a in shown and b in shown), key=lambda x: (-x[2], x[0], x[1]))
    return Shapes(
        subject_in_degree=n_in, subject_out_degree=n_out, feeds_fan_in=feeds_fan_in,
        fed_by_fan_out=fed_by_fan_out, gather_scatter_hubs=hubs,
        scatter_gather=scatter_gather[:MAX_SHAPE_ITEMS],
        pass_through=n_in > 0 and n_out > 0, high_volume=n_in + n_out >= HIGH_VOLUME,
    )


def check_order(cycles: list[list[str]], fan_out: bool, shapes: Shapes) -> str | None:
    """The typology named by the first flag check that fires, in the prompt's order (v2 steps
    1-5), or None when no flag fires (the model then decides between BIPARTITE, STACK, RANDOM,
    NONE and UNCLEAR from the edges). Label-free: computed from get_network's own flags."""
    if cycles:
        return "CYCLE"
    if shapes.scatter_gather:
        return "SCATTER-GATHER"
    if shapes.gather_scatter_hubs and not shapes.high_volume:
        return "GATHER-SCATTER"
    if shapes.feeds_fan_in:
        return "FAN-IN"
    if fan_out and not shapes.high_volume:
        return "FAN-OUT"
    return None


def _cycles_through(start: str, arcs: set[tuple[str, str]]) -> list[list[str]]:
    """Simple directed cycles of length 2..MAX_CYCLE_LEN through `start`, at most MAX_CYCLES."""
    succ: dict[str, list[str]] = defaultdict(list)
    for s, r in sorted(arcs):
        succ[s].append(r)
    found: list[list[str]] = []

    def walk(path: list[str]) -> None:
        if len(found) >= MAX_CYCLES:
            return
        for nxt in succ[path[-1]]:
            if nxt == start and len(path) >= 2:
                found.append(list(path))
            elif nxt not in path and len(path) < MAX_CYCLE_LEN:
                walk([*path, nxt])

    walk([start])
    return found[:MAX_CYCLES]
