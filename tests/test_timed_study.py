from scripts.timed_study import _page, pick


def items():
    return [{"case_id": i, "stratum": "tp:CYCLE" if i % 2 else "fp:decile01"}
            for i in range(1, 41)]


def test_pick_is_balanced_disjoint_and_ignores_row_order():
    sets = pick(items())
    for chosen in sets.values():
        assert sorted(c["stratum"][:2] for c in chosen) == ["fp", "fp", "tp", "tp", "tp"]
    ids = [c["case_id"] for chosen in sets.values() for c in chosen]
    assert len(set(ids)) == 10
    assert pick(items()[::-1]) == sets


def test_page_never_shows_the_label():
    case = {**items()[0], "account": "a", "transaction_id": "t", "ts": "x", "as_of": "y",
            "score": 0.5, "rules": []}
    assert "tp:" not in _page(case, {}, 1, 1) and "CYCLE" not in _page(case, {}, 1, 1)
