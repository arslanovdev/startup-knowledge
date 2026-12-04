"""Сборка сайта: копия wiki/ в site/docs/ со сносками, затем `zensical build`."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from kb.footnotes import render_footnotes
from kb.ingest.tools import ToolMissing, find_tool
from kb.model import load_authors, load_claims, load_sources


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
        if not src.is_file() or src.name == ".DS_Store":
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
    config = root / "site" / "zensical.toml"
    if not config.exists():
        raise RuntimeError(f"нет конфига сайта: {config}")
    exe = find_tool("zensical")
    if exe is None:
        raise ToolMissing("Программа «zensical» не установлена. Установите: uv sync (она в dev-зависимостях)")
    return subprocess.run([exe, command, "-f", str(config)], cwd=root).returncode
