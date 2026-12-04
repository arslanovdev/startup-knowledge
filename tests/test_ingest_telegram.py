from pathlib import Path

from kb.ingest import telegram_public as tp
from kb.ingest.telegram_public import fetch_channel, parse_page, write_posts

FIX = Path(__file__).parent / "fixtures"


def _html(name):
    return (FIX / name).read_text(encoding="utf-8")


def test_parse_page_extracts_posts():
    posts = parse_page(_html("tg_page.html"))
    assert [p.id for p in posts] == [1257, 1265, 1266]
    assert posts[0].date == "2026-11-02"
    assert posts[0].text.startswith("Вайб хакинг")
    assert posts[1].forwarded_from == "Босс своего босса"
    assert posts[2].text == "вот это от души)"
    assert posts[0].forwarded_from == ""


def test_fetch_channel_stops_when_no_new_posts(monkeypatch):
    calls = []
    monkeypatch.setattr(tp, "_get", lambda url: calls.append(url) or _html("tg_page.html"))
    monkeypatch.setattr(tp.time, "sleep", lambda s: None)
    posts = fetch_channel("c", limit=100)
    assert len(calls) <= 3
    assert sorted(p.id for p in posts) == [1257, 1265, 1266]


def test_fetch_channel_since_id_and_limit(monkeypatch):
    monkeypatch.setattr(tp, "_get", lambda url: _html("tg_page.html"))
    monkeypatch.setattr(tp.time, "sleep", lambda s: None)
    assert [p.id for p in fetch_channel("c", since_id=1257)] == [1266, 1265]
    assert [p.id for p in fetch_channel("c", limit=1)] == [1266]


def test_write_posts_by_month_and_idempotent(tmp_path):
    posts = parse_page(_html("tg_page.html"))
    paths = write_posts(posts, "chan", tmp_path)
    assert sorted(p.name for p in paths) == ["2026-11.md"]
    assert paths[0].parent == tmp_path / "chan"
    text = paths[0].read_text(encoding="utf-8")
    assert "## 1257 · 2026-11-02" in text and "## 1266 · 2026-11-18" in text
    write_posts(posts, "chan", tmp_path)
    assert paths[0].read_text(encoding="utf-8") == text


def test_write_posts_skips_media_only(tmp_path):
    posts = parse_page(_html("tg_page_media_only.html"))
    assert posts and posts[0].has_media and not posts[0].text
    assert write_posts(posts, "chan", tmp_path) == []
    assert not list(tmp_path.rglob("*.md"))
