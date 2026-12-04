"""Расшифровка аудио (mlx-whisper) → md с отметками 30 с."""
from __future__ import annotations

import json
import re
import tempfile
from pathlib import Path

from kb.ingest.tools import run_tool
from kb.ingest.youtube import render_marked

MODEL = "mlx-community/whisper-large-v3-turbo"


def run_whisper(audio: Path) -> list[dict]:
    with tempfile.TemporaryDirectory() as td:
        r = run_tool("mlx_whisper", [str(audio), "--model", MODEL, "--output-format", "json",
                                     "--output-dir", td])
        if r.returncode != 0:
            raise RuntimeError(f"mlx_whisper не справился: {r.stderr.strip()[-200:]}")
        data = json.loads((Path(td) / f"{audio.stem}.json").read_text(encoding="utf-8"))
    return data["segments"]


def _download(video_id: str, td: Path) -> tuple[Path, str, str, str]:
    r = run_tool("yt-dlp", ["-x", "--audio-format", "mp3", "--no-simulate",
                            "--print", "%(title)s\t%(upload_date)s\t%(channel)s",
                            "-o", str(td / "%(id)s.%(ext)s"),
                            f"https://www.youtube.com/watch?v={video_id}"])
    if r.returncode != 0:
        raise RuntimeError(f"yt-dlp не скачал аудио: {r.stderr.strip()[-200:]}")
    f = (r.stdout.strip().splitlines()[-1].split("\t") + ["", "", ""])[:3]
    return td / f"{video_id}.mp3", f[0] or video_id, f[1] or "00000000", f[2] or "unknown"


def transcribe(target: str, raw_dir: Path) -> Path:
    """target — путь к аудио/видео-файлу или id видео YouTube."""
    p = Path(target)
    with tempfile.TemporaryDirectory() as td:
        if p.exists():
            vid, title, audio = None, p.stem, p
            dest = raw_dir / "notes" / f"{p.stem}.md"
        else:
            vid = target
            audio, title, date, channel = _download(vid, Path(td))
            ch = re.sub(r"[^\w-]+", "_", channel, flags=re.UNICODE).strip("_") or "unknown"
            dest = raw_dir / "youtube" / ch / f"{date}_{vid}.md"
        segs = run_whisper(audio)
    items = [(int(s["start"]), s["text"].strip()) for s in segs if s["text"].strip()]
    md = render_marked(items, vid, title, 30, " (расшифровка mlx-whisper)" if vid else "")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(md, encoding="utf-8")
    return dest
