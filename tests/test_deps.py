"""The API pool checks only connections that sat idle: a check is a round trip to the database."""

from __future__ import annotations

from fraudlens.api import deps


class FakeConn:
    pass


def test_recently_used_connection_is_not_checked(monkeypatch):
    checked = []
    monkeypatch.setattr(deps.ConnectionPool, "check_connection", staticmethod(checked.append))
    conn = FakeConn()
    monkeypatch.setattr(deps.time, "monotonic", lambda: 1000.0)
    deps._mark_used(conn)
    monkeypatch.setattr(deps.time, "monotonic", lambda: 1000.0 + deps.CHECK_AFTER_IDLE_S - 1)
    deps._check_if_idle(conn)
    assert checked == []


def test_idle_or_never_used_connection_is_checked(monkeypatch):
    checked = []
    monkeypatch.setattr(deps.ConnectionPool, "check_connection", staticmethod(checked.append))
    fresh, idle = FakeConn(), FakeConn()
    monkeypatch.setattr(deps.time, "monotonic", lambda: 1000.0)
    deps._mark_used(idle)
    monkeypatch.setattr(deps.time, "monotonic", lambda: 1000.0 + deps.CHECK_AFTER_IDLE_S + 1)
    deps._check_if_idle(fresh)
    deps._check_if_idle(idle)
    assert checked == [fresh, idle]
