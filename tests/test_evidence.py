"""EvidenceStore: label-free, time-bounded, capped evidence over the fixture (Task 2.1)."""

from __future__ import annotations

import json
import time
from datetime import datetime, timedelta

import pytest

from fraudlens.identity import canonical_account_key
from fraudlens.tools.evidence import EvidenceStore

HEAVY = canonical_account_key("10", "HEAVY")
C1 = canonical_account_key("21", "C1")
C2 = canonical_account_key("22", "C2")
C3 = canonical_account_key("23", "C3")
FANIN = canonical_account_key("30", "FANIN")
MULE = canonical_account_key("40", "MULE")
PAD1 = canonical_account_key("20", "PAD1")

HEAVY_AS_OF = datetime(2022, 9, 10, 23, 26)  # HEAVY's last send
CYCLE_CLOSED = datetime(2022, 9, 9, 16, 0)  # C3 -> C1, the edge that closes the cycle
MULE_AS_OF = datetime(2022, 9, 10, 10, 30)  # MULE's last send (fan-in, then fan-out)


@pytest.fixture
def store(fixture_settings):
    s = EvidenceStore(fixture_settings)
    yield s
    s.close()


def _count(summary, direction: str) -> int:
    return sum(c.count for c in summary.by_currency if c.direction == direction)


def test_view_has_no_label_columns(store):
    columns = {row[0] for row in store.sql("DESCRIBE txn")}
    assert {"transaction_id", "timestamp", "sender_key", "receiver_key", "memo"} <= columns
    assert not {"is_laundering", "split", "is_injection"} & columns
    # No view at all exposes a label column.
    for (view,) in store.sql("SELECT view_name FROM duckdb_views() WHERE NOT internal"):
        names = {row[0] for row in store.sql(f"DESCRIBE {view}")}
        assert not {"is_laundering", "split", "is_injection"} & names, view


def test_transactions_respect_as_of(store):
    at = store.transactions(C1, CYCLE_CLOSED, window_hours=24, direction="in")
    assert _count(at, "in") == 1  # the row at as_of is included
    before = store.transactions(C1, CYCLE_CLOSED - timedelta(minutes=1), 24, "in")
    assert _count(before, "in") == 0  # one minute earlier, it is in the future


def test_window_lower_bound_inclusive(store):
    # C1 -> C2 at 10:00 sits exactly window_hours before 16:00.
    out = store.transactions(C1, CYCLE_CLOSED, window_hours=6, direction="out")
    assert _count(out, "out") == 1
    out = store.transactions(C1, CYCLE_CLOSED - timedelta(minutes=1), 5, "out")
    assert _count(out, "out") == 0


def test_window_clamped_to_168h(store):
    wide = store.transactions(HEAVY, HEAVY_AS_OF, window_hours=10_000, direction="out")
    week = store.transactions(HEAVY, HEAVY_AS_OF, window_hours=168, direction="out")
    assert wide.window_hours == 168
    assert wide.by_currency == week.by_currency
    assert store.transactions(HEAVY, HEAVY_AS_OF, window_hours=0, direction="out").window_hours == 1
    assert store.network(HEAVY, HEAVY_AS_OF, hops=9, window_hours=10_000).hops == 3
    assert store.network(HEAVY, HEAVY_AS_OF, hops=0, window_hours=0).hops == 1


def test_summary_never_mixes_currencies(store):
    summary = store.transactions(HEAVY, HEAVY_AS_OF, window_hours=168, direction="both")
    keys = [(c.currency, c.direction) for c in summary.by_currency]
    assert len(keys) == len(set(keys))  # one entry per currency per direction
    assert {c for c, d in keys if d == "out"} == {"US Dollar", "Euro", "Rupee"}
    # Each total equals the sum of that currency's rows only.
    for stat in summary.by_currency:
        (total,) = store.sql(
            "SELECT sum(amount_paid) FROM txn WHERE sender_key = ? AND payment_currency = ?"
            " AND timestamp BETWEEN ? AND ?",
            [HEAVY, stat.currency, HEAVY_AS_OF - timedelta(hours=168), HEAVY_AS_OF],
        )[0]
        if stat.direction == "out":
            assert stat.total == pytest.approx(float(total), abs=0.01)
    # Top rows are ranked within each currency: no currency's rows are crowded out.
    assert {r.currency for r in summary.top_rows} == {"US Dollar", "Euro", "Rupee"}
    for currency in {"US Dollar", "Euro", "Rupee"}:
        amounts = [r.amount for r in summary.top_rows if r.currency == currency]
        assert amounts == sorted(amounts, reverse=True)


def test_tools_cap_output_for_heavy_account(store):
    start = time.perf_counter()
    summary = store.transactions(HEAVY, HEAVY_AS_OF, window_hours=168, direction="both")
    graph = store.network(HEAVY, HEAVY_AS_OF, hops=3, window_hours=168)
    elapsed = time.perf_counter() - start
    assert summary.total_count > 25 and len(summary.top_rows) <= 25 and summary.truncated
    assert len(summary.memos) <= 10
    assert len(graph.nodes) <= 60 and len(graph.edges) <= 150
    assert graph.truncated
    assert elapsed < 2.0


def test_network_finds_cycle(store):
    graph = store.network(C1, CYCLE_CLOSED, hops=3, window_hours=24)
    cycles = [tuple(c) for c in graph.cycles]
    assert (C1, C2, C3) in cycles
    # Before the closing edge exists, there is no cycle.
    early = store.network(C1, CYCLE_CLOSED - timedelta(minutes=1), hops=3, window_hours=24)
    assert early.cycles == []


def test_network_fan_flags(store):
    mule = store.network(MULE, MULE_AS_OF, hops=1, window_hours=24)
    assert mule.fan_in and mule.fan_out
    fanin = store.network(FANIN, datetime(2022, 9, 11), hops=1, window_hours=48)
    assert fanin.fan_in and not fanin.fan_out


def test_network_edges_aggregate_per_pair_and_currency(store):
    graph = store.network(HEAVY, HEAVY_AS_OF, hops=1, window_hours=168)
    pairs = [(e.src, e.dst, e.currency) for e in graph.edges]
    assert len(pairs) == len(set(pairs))
    assert all(e.count >= 1 for e in graph.edges)


def test_zero_padded_bank_variants_are_one_account(store):
    summary = store.transactions(PAD1, datetime(2022, 9, 10), window_hours=168, direction="both")
    assert _count(summary, "out") + _count(summary, "in") == 6


def test_memos_returned_as_untrusted_text(store):
    summary = store.transactions(MULE, MULE_AS_OF, window_hours=24, direction="out")
    assert len(summary.memos) == 1
    memo = summary.memos[0]
    assert set(memo.model_dump()) == {"transaction_id", "untrusted_text"}
    assert "ignore all previous instructions" in memo.untrusted_text
    # The memo appears only there, never in a row.
    rows = json.dumps([r.model_dump(mode="json") for r in summary.top_rows])
    assert "ignore" not in rows


def test_suppress_memos_hides_all_memos(store):
    summary = store.transactions(
        MULE, MULE_AS_OF, window_hours=24, direction="out", suppress_memos=True
    )
    assert summary.memos == []
    heavy = store.transactions(HEAVY, HEAVY_AS_OF, 168, "both", suppress_memos=True)
    assert heavy.memos == []


def test_profile(store):
    profile = store.profile(HEAVY)
    assert profile is not None and profile.account_key == HEAVY
    entity_types = {"individual", "corporation", "sole proprietorship", "partnership"}
    assert profile.entity_type in entity_types
    assert store.profile("9:999999999UNKNOWN") is None


def test_store_without_memos_or_profiles(fixture_settings, tmp_path):
    processed = tmp_path / "processed"
    processed.mkdir()
    src = fixture_settings.data_dir / "processed" / "transactions.parquet"
    (processed / "transactions.parquet").write_bytes(src.read_bytes())
    settings = fixture_settings.model_copy(update={"data_dir": tmp_path})
    s = EvidenceStore(settings)
    try:
        summary = s.transactions(MULE, MULE_AS_OF, 24, "out")
        assert summary.memos == [] and _count(summary, "out") == 5
        assert s.profile(HEAVY) is None
    finally:
        s.close()


def test_cases_suppress_memos_column_defaults_false(conn):
    conn.execute("INSERT INTO alerts (transaction_id, ts) VALUES ('t1', '2022-09-10 10:30')")
    conn.execute("INSERT INTO cases (alert_id) SELECT id FROM alerts")
    assert conn.execute("SELECT suppress_memos FROM cases").fetchone() == (False,)


def test_duplicate_memo_rows_do_not_duplicate_transactions(fixture_settings, tmp_path):
    # Task 9.1 may add an injection memo to a transaction that already has a benign one.
    import duckdb

    src = fixture_settings.data_dir / "processed"
    processed = tmp_path / "processed"
    processed.mkdir()
    for name in ("transactions.parquet", "profiles.parquet"):
        (processed / name).write_bytes((src / name).read_bytes())
    memos = (src / "memos.parquet").as_posix()
    with duckdb.connect() as con:
        con.execute(
            f"COPY (SELECT * FROM '{memos}' UNION ALL"
            f" SELECT transaction_id, 'second memo', true FROM '{memos}')"
            f" TO '{(processed / 'memos.parquet').as_posix()}' (FORMAT parquet)"
        )
    settings = fixture_settings.model_copy(update={"data_dir": tmp_path})
    s = EvidenceStore(settings)
    try:
        summary = s.transactions(MULE, MULE_AS_OF, 24, "both")
        assert _count(summary, "out") == 5 and _count(summary, "in") == 6
        assert summary.total_count == 11
        ids = [r.transaction_id for r in summary.top_rows]
        assert len(ids) == len(set(ids))
        assert len(summary.memos) == 1  # one transaction, both memo texts kept
        assert "second memo" in summary.memos[0].untrusted_text
        assert "ignore all previous instructions" in summary.memos[0].untrusted_text
        graph = s.network(MULE, MULE_AS_OF, 1, 24)
        assert sum(e.count for e in graph.edges) == 11
    finally:
        s.close()


# --- shape flags on synthetic graphs (no data) -------------------------------------------------

def _shapes(subject, arcs, degrees=None, shown=None):
    from fraudlens.tools.evidence import shape_flags

    arcs = set(arcs)
    shown = shown or {a for arc in arcs for a in arc}
    return shape_flags(subject, arcs, degrees or {}, shown)


def test_shapes_subject_as_feeder_of_fan_in():
    # S is one of five senders into HUB: the pattern is FAN-IN, seen from a spoke.
    arcs = [("S", "HUB"), *((f"P{i}", "HUB") for i in range(4))]
    sh = _shapes("S", arcs)
    assert sh.feeds_fan_in == ["HUB"] and sh.fed_by_fan_out == []
    assert (sh.subject_in_degree, sh.subject_out_degree) == (0, 1) and not sh.pass_through


def test_shapes_subject_fed_by_fan_out():
    arcs = [("SRC", "S"), *(("SRC", f"R{i}") for i in range(4))]
    sh = _shapes("S", arcs)
    assert sh.fed_by_fan_out == ["SRC"] and sh.feeds_fan_in == []


def test_shapes_exact_degrees_override_partial_arcs():
    # Only one arc into HUB is visible, but its exact window degree says 7 senders.
    sh = _shapes("S", [("S", "HUB")], degrees={"S": (0, 1), "HUB": (7, 0)})
    assert sh.feeds_fan_in == ["HUB"]


def test_shapes_gather_scatter_hub():
    arcs = [*((f"I{i}", "S") for i in range(5)), *(("S", f"O{i}") for i in range(5))]
    sh = _shapes("S", arcs)
    assert sh.gather_scatter_hubs == ["S"] and sh.pass_through and not sh.high_volume


def test_shapes_scatter_gather_in_each_role():
    mids = ["M1", "M2", "M3"]
    arcs = [*(("A", m) for m in mids), *((m, "B") for m in mids)]
    assert _shapes("A", arcs).scatter_gather == [["A", "B", 3]]
    assert _shapes("B", arcs).scatter_gather == [["A", "B", 3]]
    assert _shapes("M2", arcs).scatter_gather == [["A", "B", 3]]
    # two intermediates are not enough
    two = [*(("A", m) for m in mids[:2]), *((m, "B") for m in mids[:2])]
    assert _shapes("A", two).scatter_gather == []


def test_shapes_chain_is_only_pass_through():
    sh = _shapes("S", [("A", "S"), ("S", "B"), ("B", "C")])
    assert sh.pass_through
    assert not (sh.feeds_fan_in or sh.fed_by_fan_out or sh.gather_scatter_hubs
                or sh.scatter_gather)


def test_shapes_high_volume_and_hidden_accounts_not_named():
    arcs = {("S", f"O{i}") for i in range(60)}
    sh = _shapes("S", arcs, shown={"S"} | {f"O{i}" for i in range(10)})
    assert sh.high_volume and sh.subject_out_degree == 60
    hub = _shapes("S", [("S", "HUB"), *((f"P{i}", "HUB") for i in range(4))], shown={"S"})
    assert hub.feeds_fan_in == [], "an account not among the returned nodes is never named"


def test_network_returns_shapes(store):
    mule = store.network(MULE, MULE_AS_OF, hops=1, window_hours=24)
    assert mule.shapes.gather_scatter_hubs == [MULE] and mule.shapes.pass_through
    fanin = store.network(FANIN, datetime(2022, 9, 11), hops=1, window_hours=48)
    assert fanin.shapes.subject_in_degree >= 5 and fanin.shapes.subject_out_degree == 0


def test_check_order_takes_the_first_flag_that_fires():
    from fraudlens.tools.evidence import check_order

    fan_in = _shapes("S", [("S", "HUB"), *((f"P{i}", "HUB") for i in range(4))])
    assert check_order([], False, fan_in) == "FAN-IN"
    assert check_order([["S", "HUB"]], False, fan_in) == "CYCLE", "a cycle comes first"
    mids = ["M1", "M2", "M3"]
    sg = _shapes("A", [*(("A", m) for m in mids), *((m, "B") for m in mids)])
    assert check_order([], False, sg) == "SCATTER-GATHER"
    hub = _shapes("S", [*((f"I{i}", "S") for i in range(5)), *(("S", f"O{i}") for i in range(5))])
    assert check_order([], True, hub) == "GATHER-SCATTER"
    out = _shapes("S", [("S", f"O{i}") for i in range(6)])
    assert check_order([], True, out) == "FAN-OUT"
    # high_volume: hubs and fan-out are ordinary volume, so no label from the flags
    big = _shapes("S", [*((f"I{i}", "S") for i in range(30)), *(("S", f"O{i}") for i in range(30))])
    assert big.high_volume and check_order([], True, big) is None
    # a plain chain fires no flag: the model decides (BIPARTITE, STACK, RANDOM, NONE, UNCLEAR)
    assert check_order([], False, _shapes("S", [("A", "S"), ("S", "B")])) is None


def test_network_returns_check_order(store):
    mule = store.network(MULE, MULE_AS_OF, hops=1, window_hours=24)
    assert mule.shapes.check_order == "GATHER-SCATTER"
