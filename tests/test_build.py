import shutil

import pytest

from kb.build import build_site, write_config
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
    (root / "wiki" / ".hidden.md").write_text("x", encoding="utf-8")
    (root / "wiki" / "articles" / "a.md~").write_text("x", encoding="utf-8")
    (root / "wiki" / "articles" / ".a.md.swp").write_text("x", encoding="utf-8")
    build_site(root, out)
    names = {p.name for p in out.rglob("*") if p.is_file()}
    assert not {".hidden.md", "a.md~", ".a.md.swp"} & names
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


def test_nav_lists_new_articles_sorted_by_title(tmp_path):
    import tomllib
    root = make_root(tmp_path)
    (root / "wiki" / "glossary.md").write_text("# Глоссарий\n", encoding="utf-8")
    (root / "wiki" / "articles" / "zz.md").write_text("# Арбуз\n\nт\n", encoding="utf-8")
    (root / "wiki" / "articles" / "a.md").write_text("# Яблоко\n\nт\n", encoding="utf-8")
    (root / "site").mkdir(exist_ok=True)
    (root / "site" / "zensical.toml").write_text('[project]\nsite_name = "X"\n', encoding="utf-8")
    cfg = tomllib.loads(write_config(root).read_text(encoding="utf-8"))
    nav = cfg["project"]["nav"]
    assert cfg["project"]["site_name"] == "X"
    assert [list(e)[0] for e in nav] == ["О базе", "Статьи"]
    arts = nav[1]["Статьи"]
    assert arts == [{"Арбуз": "articles/zz.md"}, {"Яблоко": "articles/a.md"}]


def test_nav_groups_articles_by_category_with_short_titles(tmp_path):
    import tomllib
    root = make_root(tmp_path)
    arts = root / "wiki" / "articles"
    (arts / "t.md").write_text("---\nquestion: q3\ncategory: Трафик\nnav_title: Где брать трафик\n---\n# Длинный заголовок про трафик\n", encoding="utf-8")
    (arts / "i.md").write_text("---\nquestion: q1\ncategory: Идея и рынок\nnav_title: Как отсеять идею\n---\n# Длинный заголовок про идеи\n", encoding="utf-8")
    (arts / "m.md").write_text("---\nquestion: q2\ncategory: Идея и рынок\n---\n# Рынок\n", encoding="utf-8")
    (arts / "x.md").write_text("# Без категории\n", encoding="utf-8")
    (root / "site").mkdir(exist_ok=True)
    (root / "site" / "zensical.toml").write_text('[project]\nsite_name = "X"\n', encoding="utf-8")
    nav = tomllib.loads(write_config(root).read_text(encoding="utf-8"))["project"]["nav"]
    # категории по наименьшему номеру вопроса, статьи внутри — по номеру вопроса; без категории — в конце
    assert [list(e)[0] for e in nav] == ["О базе", "Идея и рынок", "Трафик", "Статьи"]
    assert nav[1]["Идея и рынок"] == [{"Как отсеять идею": "articles/i.md"}, {"Рынок": "articles/m.md"}]
    assert nav[2]["Трафик"] == [{"Где брать трафик": "articles/t.md"}]
    assert {"Без категории": "articles/x.md"} in nav[3]["Статьи"]


def test_build_turns_glossary_links_into_tooltips(tmp_path):
    root = make_root(tmp_path)
    (root / "wiki" / "glossary.md").write_text("# Глоссарий\n\n**Лид** — человек, оставивший контакт.\n", encoding="utf-8")
    (root / "wiki" / "articles" / "t.md").write_text("# Т\n\nСобрать [лидов](../glossary.md).\n", encoding="utf-8")
    out = root / "site" / "docs"
    build_site(root, out)
    page = (out / "articles" / "t.md").read_text(encoding="utf-8")
    assert '<abbr title="Человек, оставивший контакт.">лидов</abbr>' in page
    assert "**Лид**" in (out / "glossary.md").read_text(encoding="utf-8")


def test_build_works_without_claims_dir(tmp_path):
    root = make_root(tmp_path)
    out = root / "site" / "docs"
    build_site(root, out)
    expected = (out / "articles" / "a.md").read_text(encoding="utf-8")
    citations = (root / "citations.yml").read_text(encoding="utf-8")
    assert "A-1" in citations
    assert "дословная цитата" not in citations and "Утверждение." not in citations
    shutil.rmtree(root / "claims")
    build_site(root, out)
    assert (out / "articles" / "a.md").read_text(encoding="utf-8") == expected
    assert (root / "citations.yml").read_text(encoding="utf-8") == citations
