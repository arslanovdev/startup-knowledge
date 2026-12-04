import pytest

from kb.build import build_site
from kb.footnotes import UnknownClaim

CLAIM = """---
id: A-1
source: s1
speaker: ivan
ref: t=750
quote: дословная цитата
type: fact
---

Утверждение.
"""


def make_root(tmp_path, article="Текст со сноской.[^A-1]\n"):
    (tmp_path / "wiki" / "articles").mkdir(parents=True)
    (tmp_path / "wiki" / "authors").mkdir()
    (tmp_path / "wiki" / "index.md").write_text("# База\n", encoding="utf-8")
    (tmp_path / "wiki" / "authors" / "ivan.md").write_text("---\nname: Иван Петров\n---\n\nо нём\n", encoding="utf-8")
    (tmp_path / "wiki" / "articles" / "a.md").write_text(article, encoding="utf-8")
    (tmp_path / "claims" / "s1").mkdir(parents=True)
    (tmp_path / "claims" / "s1" / "A-1.md").write_text(CLAIM, encoding="utf-8")
    (tmp_path / "claims" / "groups.yml").write_text("{}\n", encoding="utf-8")
    (tmp_path / "raw").mkdir()
    (tmp_path / "raw" / "secret.md").write_text("секрет\n", encoding="utf-8")
    (tmp_path / "sources.yml").write_text(
        "s1:\n  type: youtube\n  url: https://youtu.be/abc\n  title: Как запускать\n"
        "  date: 2024-03-05\n  raw_path: raw/secret.md\n", encoding="utf-8")
    return tmp_path


def test_build_renders_footnotes(tmp_path):
    root = make_root(tmp_path)
    out = root / "site" / "docs"
    paths = build_site(root, out)
    text = (out / "articles" / "a.md").read_text(encoding="utf-8")
    assert "[^A-1]: Иван Петров, Как запускать, 05.03.2024, 12:30" in text
    assert (out / "articles" / "a.md") in paths
    assert (out / "index.md").exists() and (out / "authors" / "ivan.md").exists()
    assert "дословная цитата" not in text


def test_build_fails_on_unknown_claim(tmp_path):
    root = make_root(tmp_path, "Текст.[^NOPE-1]\n")
    with pytest.raises(UnknownClaim, match="NOPE-1"):
        build_site(root, root / "site" / "docs")


def test_build_excludes_raw_and_claims(tmp_path):
    root = make_root(tmp_path)
    out = root / "site" / "docs"
    build_site(root, out)
    names = {p.name for p in out.rglob("*") if p.is_file()}
    assert "secret.md" not in names and "A-1.md" not in names and "groups.yml" not in names
    assert not (out / "raw").exists() and not (out / "claims").exists()


def test_build_clears_stale_pages(tmp_path):
    root = make_root(tmp_path)
    out = root / "site" / "docs"
    out.mkdir(parents=True)
    (out / "stale.md").write_text("старое", encoding="utf-8")
    build_site(root, out)
    assert not (out / "stale.md").exists()


def test_build_copies_non_md_assets(tmp_path):
    root = make_root(tmp_path)
    (root / "wiki" / "pic.png").write_bytes(b"\x89PNG")
    out = root / "site" / "docs"
    build_site(root, out)
    assert (out / "pic.png").read_bytes() == b"\x89PNG"


def test_build_copies_extra_css(tmp_path):
    root = make_root(tmp_path)
    (root / "site" / "overrides").mkdir(parents=True)
    (root / "site" / "overrides" / "extra.css").write_text("a{}", encoding="utf-8")
    out = root / "site" / "docs"
    build_site(root, out)
    assert (out / "stylesheets" / "extra.css").read_text() == "a{}"
