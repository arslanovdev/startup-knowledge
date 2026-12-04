"""YouTube: автосубтитры (.vtt) → md с отметками времени."""
from __future__ import annotations

import html
import re
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

from kb.ingest.tools import run_tool

_TS = re.compile(r"^(?:(\d+):)?(\d\d):(\d\d)\.\d+\s+-->")
_TAG = re.compile(r"<[^>]+>")
_LANGS = ["ru-orig", "en-orig", "ru", "en"]


@dataclass
class FetchReport:
    ok: list[str] = field(default_factory=list)
    failed: list[tuple[str, str]] = field(default_factory=list)


def fmt_mark(sec: int, video_id: str | None = None) -> str:
    label = f"{sec // 60}:{sec % 60:02d}"
    if video_id:
        return f"[{label}](https://youtu.be/{video_id}?t={sec})"
    return f"[{label}]"


def render_marked(items: list[tuple[int, str]], video_id: str | None, title: str,
                  interval_s: int = 30, source_note: str = "") -> str:
    """items: (секунда, текст). Отметка ставится не реже interval_s."""
    parts: list[str] = []
    last_mark = None
    for sec, text in items:
        if last_mark is None or sec - last_mark >= interval_s:
            parts.append(f"\n{fmt_mark(sec, video_id)} ")
            last_mark = sec
        parts.append(text + " ")
    head = f"# {title}\n\n"
    if video_id:
        head += f"Источник: https://youtu.be/{video_id}{source_note}\n"
    elif source_note:
        head += f"Источник:{source_note}\n"
    return head + "".join(parts).rstrip() + "\n"


def vtt_to_md(vtt: str, video_id: str, title: str, interval_s: int = 30) -> str:
    items: list[tuple[int, str]] = []
    recent: list[str] = []
    cur = 0
    for raw in vtt.splitlines():
        raw = raw.strip()
        m = _TS.match(raw)
        if m:
            h, mi, s = m.groups()
            cur = int(h or 0) * 3600 + int(mi) * 60 + int(s)
            continue
        if not raw or raw.startswith(("WEBVTT", "Kind:", "Language:", "NOTE")) or "-->" in raw:
            continue
        text = html.unescape(_TAG.sub("", raw)).strip()
        text = re.sub(r"^(>>\s*)+", "— ", text)
        if not text or text in recent:
            continue
        recent = (recent + [text])[-6:]
        items.append((cur, text))
    return render_marked(items, video_id, title, interval_s, " (автосубтитры)")


def _known_reason(stderr: str) -> str | None:
    s = stderr.lower()
    if "429" in s or "too many requests" in s:
        return "429 → повторить позже"
    if "confirm your age" in s or "age-restricted" in s or "age restricted" in s:
        return "возрастное ограничение → нужны cookies браузера"
    if "sign in to confirm" in s:
        return "требуется вход → нужны cookies браузера"
    return None


def _classify(stderr: str) -> str:
    known = _known_reason(stderr)
    if known:
        return known
    first = stderr.strip().splitlines()[-1] if stderr.strip() else "неизвестная ошибка"
    return f"ошибка yt-dlp: {first[:200]}"


def _slug(s: str) -> str:
    s = re.sub(r"[^\w-]+", "_", s.strip(), flags=re.UNICODE).strip("_")
    return s or "channel"


def _pick_vtt(tmp: Path, vid: str) -> Path | None:
    files = {p.name[len(vid) + 1:-4]: p for p in tmp.glob(f"{vid}.*.vtt")}
    for lang in _LANGS:
        if lang in files:
            return files[lang]
    return None


def fetch_youtube(url: str, out_dir: Path, cookies_from_browser: str | None = None,
                  sleep_between: float = 20.0) -> FetchReport:
    """Скачивает автосубтитры по видео в отдельности → out_dir/<канал>/<YYYYMMDD>_<id>.md.

    Между видео ждём sleep_between секунд (только если видео несколько), чтобы не получить 429.
    Успех определяется наличием .vtt-файла, а не кодом возврата yt-dlp: при запросе нескольких
    языков yt-dlp может выйти с ошибкой из-за второго языка, когда основной уже скачан.
    """
    rep = FetchReport()
    base = ["--cookies-from-browser", cookies_from_browser] if cookies_from_browser else []
    lst = run_tool("yt-dlp", [*base, "--ignore-no-formats-error", "--flat-playlist", "--print", "%(id)s", url])
    ids = [x.strip() for x in lst.stdout.splitlines() if x.strip()]
    if lst.returncode != 0 and not ids:
        rep.failed.append((url, _classify(lst.stderr)))
        return rep
    for i, vid in enumerate(ids):
        if i > 0 and len(ids) > 1 and sleep_between > 0:
            time.sleep(sleep_between)
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            args = [*base, "--skip-download", "--write-auto-subs", "--sub-langs", ",".join(_LANGS),
                    "--sub-format", "vtt", "--no-simulate", "--ignore-no-formats-error",
                    "--print", "%(id)s\t%(title)s\t%(upload_date)s\t%(channel)s",
                    "-o", str(tmp / "%(id)s"), f"https://www.youtube.com/watch?v={vid}"]
            r = run_tool("yt-dlp", args)
            vtt = _pick_vtt(tmp, vid)
            if vtt is None:
                if _known_reason(r.stderr):
                    rep.failed.append((vid, _known_reason(r.stderr)))
                elif r.returncode != 0:
                    rep.failed.append((vid, _classify(r.stderr)))
                else:
                    rep.failed.append((vid, "нет субтитров → нужна расшифровка mlx-whisper"))
                continue
            line = next((l for l in r.stdout.splitlines() if l.split("\t", 1)[0] == vid), vid)
            f = (line.split("\t") + ["", "", "", ""])[:4]
            title, date, channel = f[1] or vid, f[2] or "00000000", f[3] or "unknown"
            md = vtt_to_md(vtt.read_text(encoding="utf-8"), vid, title)
            dest = out_dir / _slug(channel) / f"{date}_{vid}.md"
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(md, encoding="utf-8")
            rep.ok.append(vid)
    return rep
