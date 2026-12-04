"""Сборка сайта: копия wiki/ в site/docs/ со сносками, затем `zensical build`."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

from kb.footnotes import render_footnotes
from kb.ingest.tools import ToolMissing, find_tool
from kb.model import load_authors, load_claims, load_sources, split_frontmatter


def _junk(path: Path) -> bool:
    n = path.name
    return n.startswith(".") or n.endswith(("~", ".swp", ".swo", ".tmp", ".bak"))


def _title(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    meta, body = split_frontmatter(text)
    m = re.search(r"^#\s+(.+?)\s*$", body, re.M)
    return m[1] if m else str(meta.get("name") or path.stem)


def nav_toml(root: Path) -> str:
    """Навигация: О базе, Статьи (по заголовку), Глоссарий, Авторы (если есть)."""
    wiki = root / "wiki"

    def section(name: str, folder: str) -> str | None:
        pages = sorted((p for p in (wiki / folder).glob("*.md") if not _junk(p)),
                       key=lambda p: _title(p).casefold())
        if not pages:
            return None
        items = ", ".join(f"{{ {json.dumps(_title(p), ensure_ascii=False)} = {json.dumps(f'{folder}/{p.name}')} }}"
                          for p in pages)
        return f"{{ {json.dumps(name, ensure_ascii=False)} = [{items}] }}"

    entries = []
    if (wiki / "index.md").exists():
        entries.append('{ "О базе" = "index.md" }')
    entries += [e for e in (section("Статьи", "articles"),) if e]
    if (wiki / "glossary.md").exists():
        entries.append('{ "Глоссарий" = "glossary.md" }')
    entries += [e for e in (section("Авторы", "authors"),) if e]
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
    """
    wiki = root / "wiki"
    out = out if out is not None else root / "site" / "docs"
    claims = load_claims(root)
    sources = load_sources(root / "sources.yml")
    authors = load_authors(wiki / "authors")
    files: list[tuple[Path, str | bytes]] = []
    for src in sorted(wiki.rglob("*")):
        if not src.is_file() or _junk(src):
            continue
        rel = src.relative_to(wiki)
        if src.suffix == ".md":
            text = src.read_text(encoding="utf-8")
            files.append((rel, render_footnotes(text, rel.as_posix(), claims, sources, authors)))
        else:
            files.append((rel, src.read_bytes()))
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
