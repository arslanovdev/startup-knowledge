from dataclasses import replace
from pathlib import Path

from kb.model import (
    Claim, claim_hash, load_authors, load_claim, load_claims, load_disputes,
    load_groups, load_sources, write_claim,
)


def make_claim(**kw) -> Claim:
    base = dict(
        id="yt-abc-001", source="yt-abc", speaker="tabunov", ref="12:30",
        quote="пример дословной цитаты", type="правило", questions=["q1"],
        conditions="только B2B", example="кейс: «Ромашка»", group=None,
        statement="Первым делом проверяй спрос.", verified=None, verified_hash=None,
    )
    base.update(kw)
    return Claim(**base)


def test_claim_roundtrip(tmp_path: Path):
    c = make_claim()
    p = write_claim(c, tmp_path)
    assert p == tmp_path / "claims" / "yt-abc" / "yt-abc-001.md"
    assert p.exists()
    assert "пример дословной" in p.read_text(encoding="utf-8")
    assert load_claim(p) == c
    assert load_claims(tmp_path) == {c.id: c}


def test_claim_roundtrip_with_group_and_verified(tmp_path: Path):
    c = make_claim(group="g1", verified="2026-12-04", verified_hash="abc123")
    assert load_claim(write_claim(c, tmp_path)) == c


def test_claim_hash_changes_on_statement_edit():
    c = make_claim()
    assert claim_hash(replace(c, statement="Другое.")) != claim_hash(c)
    assert claim_hash(replace(c, verified="2026-12-04")) == claim_hash(c)
    assert len(claim_hash(c)) == 12


def test_load_groups_empty_file(tmp_path: Path):
    p = tmp_path / "groups.yml"
    p.write_text("", encoding="utf-8")
    assert load_groups(p) == {}
    assert load_disputes(p) == {}


def test_load_groups_dict_and_list_forms(tmp_path: Path):
    p = tmp_path / "groups.yml"
    p.write_text(
        "g1:\n  claims: [a, b]\n  disputes: [g2]\ng2: [c]\n", encoding="utf-8"
    )
    assert load_groups(p) == {"g1": ["a", "b"], "g2": ["c"]}
    assert load_disputes(p) == {"g1": ["g2"], "g2": []}


def test_load_sources(tmp_path: Path):
    p = tmp_path / "sources.yml"
    p.write_text(
        "yt-abc:\n  type: youtube\n  url: https://y.t/abc\n  title: Лекция\n"
        "  date: '2026-01-02'\n  raw_path: raw/youtube/yt-abc.md\n"
        "book-1:\n  type: book\n  title: Книга\n  raw_path: raw/books/book-1\n",
        encoding="utf-8",
    )
    s = load_sources(p)
    assert s["yt-abc"].title == "Лекция" and s["yt-abc"].date == "2026-01-02"
    assert s["book-1"].url is None and s["book-1"].date is None
    assert s["book-1"].raw_path == "raw/books/book-1"
    p.write_text("", encoding="utf-8")
    assert load_sources(p) == {}


def test_load_authors_reads_frontmatter(tmp_path: Path):
    (tmp_path / "tabunov.md").write_text(
        "---\nname: Табунов\ngroup: tabunov-team\n---\n\nО нём.\n", encoding="utf-8"
    )
    a = load_authors(tmp_path)["tabunov"]
    assert a.group == "tabunov-team"
    assert a.name == "Табунов"
    assert a.about == "О нём."
