"""Сборка сайта: копия wiki/ в site/docs/ со сносками, затем `zensical build`."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

from kb.footnotes import REF_RE, mask_code, render_footnotes
from kb.glossary import load_terms, render_terms
from kb.ingest.tools import ToolMissing, find_tool
from kb.model import (load_authors, load_citations, load_claims, load_sources, split_frontmatter,
                      write_citations)


def _junk(path: Path) -> bool:
    n = path.name
    return n.startswith(".") or n.endswith(("~", ".swp", ".swo", ".tmp", ".bak"))


def _title(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    meta, body = split_frontmatter(text)
    m = re.search(r"^#\s+(.+?)\s*$", body, re.M)
    return m[1] if m else str(meta.get("name") or path.stem)


def _qnum(meta: dict) -> int:
    m = re.fullmatch(r"q(\d+)", str(meta.get("question") or ""))
    return int(m[1]) if m else 10**6


def nav_toml(root: Path) -> str:
    """Навигация: «О базе», затем статьи по категориям (frontmatter `category`).

    Категории идут по наименьшему номеру вопроса их статей, статьи внутри — по номеру
    вопроса, затем по заголовку. В меню — `nav_title`, если он есть, иначе H1. Статьи
    без категории — в разделе «Статьи» в конце. Глоссарий и авторы в меню не выводятся,
    но страницы собираются: на них ведут ссылки из статей и сносок."""
    wiki = root / "wiki"
    groups: dict[str, list[tuple[int, str, str, str]]] = {}
    for p in (wiki / "articles").glob("*.md"):
        if _junk(p):
            continue
        meta, _ = split_frontmatter(p.read_text(encoding="utf-8"))
        title = _title(p)
        label = str(meta.get("nav_title") or title)
        cat = str(meta.get("category") or "").strip()
        groups.setdefault(cat, []).append((_qnum(meta), title.casefold(), label, f"articles/{p.name}"))

    def entry(name: str, pages: list) -> str:
        items = ", ".join(f"{{ {json.dumps(label, ensure_ascii=False)} = {json.dumps(path)} }}"
                          for _, _, label, path in sorted(pages))
        return f"{{ {json.dumps(name, ensure_ascii=False)} = [{items}] }}"

    entries = []
    if (wiki / "index.md").exists():
        entries.append('{ "О базе" = "index.md" }')
    named = sorted((c for c in groups if c), key=lambda c: (min(q for q, *_ in groups[c]), c.casefold()))
    entries += [entry(c, groups[c]) for c in named]
    if "" in groups:
        entries.append(entry("Статьи", groups[""]))
    return "nav = [\n  " + ",\n  ".join(entries) + ",\n]\n"


def write_config(root: Path) -> Path:
    """site/zensical.build.toml = site/zensical.toml + сгенерированная навигация."""
    base = root / "site" / "zensical.toml"
    if not base.exists():
        raise RuntimeError(f"нет конфига сайта: {base}")
    text = base.read_text(encoding="utf-8")
    head, sep, rest = text.partition("[project]\n")
    if not sep:
        raise RuntimeError(f"в {base} нет секции [project]")
    dest = root / "site" / "zensical.build.toml"
    dest.write_text(head + sep + nav_toml(root) + rest, encoding="utf-8")
    return dest


def build_site(root: Path, out: Path | None = None) -> list[Path]:
    """Пересобирает `out` (по умолчанию site/docs) из wiki/; возвращает записанные файлы.

    Публикуется только wiki/. Сначала рендерятся все страницы: ошибка сноски
    прерывает сборку, не трогая прежний `out`.

    `claims/` не публикуется, поэтому данные сносок сохраняются в citations.yml:
    по нему сайт собирается и там, где папки claims/ нет.
    """
    wiki = root / "wiki"
    out = out if out is not None else root / "site" / "docs"
    own_claims = load_claims(root)
    claims = {**load_citations(root / "citations.yml"), **own_claims}
    cited: set[str] = set()
    sources = load_sources(root / "sources.yml")
    authors = load_authors(wiki / "authors")
    gfile = wiki / "glossary.md"
    terms = load_terms(gfile.read_text(encoding="utf-8")) if gfile.exists() else {}
    files: list[tuple[Path, str | bytes]] = []
    for src in sorted(wiki.rglob("*")):
        if not src.is_file() or _junk(src):
            continue
        rel = src.relative_to(wiki)
        if src.suffix == ".md":
            text = src.read_text(encoding="utf-8")
            cited |= {m[1] for m in REF_RE.finditer(mask_code(text))}
            text = render_footnotes(text, rel.as_posix(), claims, sources, authors)
            if src != gfile:
                text = render_terms(text, terms)
            files.append((rel, text))
        else:
            files.append((rel, src.read_bytes()))
    if own_claims:
        write_citations([claims[cid] for cid in cited], root / "citations.yml")
    if out.exists():
        shutil.rmtree(out)
    written: list[Path] = []
    for rel, content in files:
        dest = out / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, str):
            dest.write_text(content, encoding="utf-8")
        else:
            dest.write_bytes(content)
        written.append(dest)
    css = root / "site" / "overrides" / "extra.css"
    if css.exists():
        dest = out / "stylesheets" / "extra.css"
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(css, dest)
        written.append(dest)
    return written


def run_zensical(root: Path, command: str) -> int:
    """`zensical build|serve` с конфигом site/zensical.toml; вывод идёт в терминал."""
    config = write_config(root)
    exe = find_tool("zensical")
    if exe is None:
        raise ToolMissing("Программа «zensical» не установлена. Установите: uv sync (она в dev-зависимостях)")
    return subprocess.run([exe, command, "-f", str(config)], cwd=root).returncode
