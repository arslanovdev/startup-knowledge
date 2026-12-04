"""Веб-страницы → md."""
from __future__ import annotations

import re
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

from kb.ingest.tools import run_tool


def _slug(url: str) -> str:
    u = urlparse(url)
    s = re.sub(r"[^a-zA-Z0-9]+", "-", f"{u.netloc}{u.path}").strip("-").lower()
    return s[:80] or "page"


def fetch_web(url: str, out_dir: Path, today: str | None = None) -> Path:
    r = run_tool("defuddle", ["parse", url, "--md"])
    if r.returncode != 0 or not r.stdout.strip():
        r = run_tool("trafilatura", ["-u", url, "--output-format", "markdown"])
    if r.returncode != 0 or not r.stdout.strip():
        raise RuntimeError(f"Не удалось получить текст страницы: {r.stderr.strip()[:200]}")
    body = r.stdout.strip()
    m = re.match(r"#\s+(.+)", body)
    if m:
        title = m.group(1).strip()
        body = body[m.end():].strip()
    else:
        title = url
    stamp = today or date.today().strftime("%Y%m%d")
    path = out_dir / f"{stamp}_{_slug(url)}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"# {title}\n\nИсточник: {url}\n\n{body}\n", encoding="utf-8")
    return path
