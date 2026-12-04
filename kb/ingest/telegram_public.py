"""Публичные Telegram-каналы через t.me/s/<канал>."""
from __future__ import annotations

import re
import time
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from bs4 import BeautifulSoup

_UA = "Mozilla/5.0 (kb knowledge-base fetcher)"


@dataclass
class Post:
    id: int
    date: str
    text: str
    links: list[str] = field(default_factory=list)
    forwarded_from: str = ""
    has_media: bool = False


def _get(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": _UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8")


def parse_page(html: str) -> list[Post]:
    soup = BeautifulSoup(html, "html.parser")
    posts = []
    for msg in soup.select("div.tgme_widget_message[data-post]"):
        pid = int(msg["data-post"].split("/")[1])
        t = msg.select_one(".tgme_widget_message_text")
        when = msg.select_one("time[datetime]")
        fwd = msg.select_one(".tgme_widget_message_forwarded_from_name")
        posts.append(Post(
            id=pid,
            date=when["datetime"][:10] if when else "",
            text=t.get_text("\n", strip=True) if t else "",
            links=[a["href"] for a in t.select("a[href]")] if t else [],
            forwarded_from=fwd.get_text(strip=True) if fwd else "",
            has_media=bool(msg.select_one(
                ".tgme_widget_message_photo_wrap, .tgme_widget_message_video_player, "
                ".tgme_widget_message_document, .tgme_widget_message_roundvideo_player")),
        ))
    return posts


def fetch_channel(channel: str, limit: int | None = None, since_id: int | None = None) -> list[Post]:
    """Новые → старые. Останавливается, когда страница не даёт новых постов."""
    seen: dict[int, Post] = {}
    before: int | None = None
    while limit is None or len(seen) < limit:
        url = f"https://t.me/s/{channel}" + (f"?before={before}" if before else "")
        batch = parse_page(_get(url))
        new = [p for p in batch if p.id not in seen and (since_id is None or p.id > since_id)]
        for p in new:
            seen[p.id] = p
        if not batch or not new:
            break
        lowest = min(p.id for p in batch)
        if before is not None and lowest >= before:
            break
        before = lowest
        if since_id is not None and lowest <= since_id:
            break
        time.sleep(1)
    posts = sorted(seen.values(), key=lambda p: p.id, reverse=True)
    return posts[:limit] if limit else posts


def _render(p: Post) -> str:
    out = [f"## {p.id} · {p.date}", ""]
    if p.forwarded_from:
        out += [f"_Переслано из: {p.forwarded_from}_", ""]
    out += [p.text, ""]
    if p.links:
        out += ["Ссылки: " + " ".join(p.links), ""]
    return "\n".join(out)


def write_posts(posts: list[Post], channel: str, out_dir: Path) -> list[Path]:
    """По файлу на месяц; дописывает к существующему без дублей; посты без текста пропускает."""
    by_month: dict[str, dict[int, str]] = {}
    for p in posts:
        if not p.text.strip():
            continue
        by_month.setdefault(p.date[:7] or "unknown", {})[p.id] = _render(p)
    paths = []
    for month, blocks in sorted(by_month.items()):
        path = out_dir / channel / f"{month}.md"
        if path.exists():
            for chunk in re.split(r"(?m)^(?=## \d+ · )", path.read_text(encoding="utf-8"))[1:]:
                m = re.match(r"## (\d+) · ", chunk)
                blocks.setdefault(int(m.group(1)), chunk.rstrip("\n") + "\n")
        body = "\n".join(blocks[i].rstrip("\n") + "\n" for i in sorted(blocks, reverse=True))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"# t.me/{channel} — {month}\n\n{body}", encoding="utf-8")
        paths.append(path)
    return paths
