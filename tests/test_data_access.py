from agent_server import data_access


def test_name_tokens_split_and_lowercase():
    assert data_access.name_tokens("Burlington Textiles, Corp.") == ["burlington", "textiles", "corp"]


def test_name_tokens_ignore_filler_words():
    assert data_access.name_tokens("United Oil and Gas Corp") == data_access.name_tokens(
        "United Oil & Gas Corp."
    )


def test_name_tokens_empty_and_punctuation_only():
    assert data_access.name_tokens("") == []
    assert data_access.name_tokens("%_;--") == []


def test_name_tokens_capped():
    assert len(data_access.name_tokens("a b c d e f g h")) == 6


def test_search_binds_tokens_as_parameters(monkeypatch):
    captured = {}

    def fake_run_query(sql, params=None):
        captured["sql"], captured["params"] = sql, params
        return []

    monkeypatch.setattr(data_access, "run_query", fake_run_query)
    data_access.search_accounts("Edge'; DROP TABLE x; --")
    assert "DROP" not in captured["sql"]
    assert captured["params"]["t0"] == "%edge%"


def test_search_with_no_tokens_skips_query(monkeypatch):
    monkeypatch.setattr(data_access, "run_query", lambda *a, **k: (_ for _ in ()).throw(AssertionError))
    assert data_access.search_accounts("???") == []


def test_guide_sections_sorted_numerically(monkeypatch):
    rows = [
        {"id": f"g-{i}", "title": "Guide", "section": f"s{i}", "version": "v", "status": "approved",
         "updated_at": "2026-07-06T00:00:00.000Z", "content": "t"}
        for i in (10, 2, 1)
    ]
    monkeypatch.setattr(data_access, "run_query", lambda *a, **k: rows)
    monkeypatch.setattr(data_access, "_guide_cache", None)
    monkeypatch.setattr(data_access, "GUIDE_SOURCE", "table")
    guide = data_access.get_training_guide()
    assert [s["section"] for s in guide["sections"]] == ["s1", "s2", "s10"]
    assert guide["updated"] == "2026-07-06"


def test_guide_loads_from_file(monkeypatch):
    monkeypatch.setattr(data_access, "_guide_cache", None)
    monkeypatch.setattr(data_access, "GUIDE_SOURCE", "file")
    guide = data_access.get_training_guide()
    assert guide["updated"] == "2026-07-06"
    assert "Nuclear PPA" in guide["document"]
    assert len(guide["sections"]) > 10
