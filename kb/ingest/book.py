"""Книги: pdf/txt → главы."""
from __future__ import annotations

from pathlib import Path

from kb.ingest.tools import run_tool


def split_by_headings(text: str, headings: list[str]) -> list[tuple[str, str]]:
    """(заголовок, текст) по второму вхождению каждого заголовка (первое — оглавление).

    Если заголовок встречается один раз, берётся оно. Заголовки идут по порядку в книге.
    """
    lines = text.splitlines()
    starts: list[tuple[str, int]] = []
    pos = 0
    for h in headings:
        hits = [i for i in range(pos, len(lines)) if lines[i].strip().startswith(h)]
        if not hits:
            continue
        i = hits[1] if len(hits) > 1 else hits[0]
        starts.append((h, i))
        pos = i + 1
    out = []
    for n, (h, i) in enumerate(starts):
        end = starts[n + 1][1] if n + 1 < len(starts) else len(lines)
        out.append((h, "\n".join(lines[i + 1:end]).strip()))
    return out


def read_book(path: Path) -> str:
    if path.suffix.lower() == ".pdf":
        r = run_tool("pdftotext", ["-layout", str(path), "-"])
        if r.returncode != 0:
            raise RuntimeError(f"pdftotext не справился: {r.stderr.strip()[:200]}")
        return r.stdout
    return path.read_text(encoding="utf-8")


def looks_scanned(text: str, min_chars: int = 500) -> bool:
    return len(text.strip()) < min_chars
