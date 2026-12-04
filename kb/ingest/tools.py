"""Единая точка вызова внешних программ (в тестах подменяется monkeypatch)."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

_LOCAL_BIN = Path.home() / ".local" / "bin"

INSTALL = {
    "yt-dlp": "uv tool install yt-dlp",
    "pdftotext": "brew install poppler",
    "defuddle": "npm i -g defuddle",
    "trafilatura": "uv tool install trafilatura",
    "mlx_whisper": "uv tool install mlx-whisper",
}


class ToolMissing(RuntimeError):
    pass


def find_tool(name: str) -> str | None:
    found = shutil.which(name)
    if found:
        return found
    local = _LOCAL_BIN / name
    return str(local) if local.exists() else None


def run_tool(name: str, args: list[str], **kw) -> subprocess.CompletedProcess:
    exe = find_tool(name)
    if exe is None:
        hint = INSTALL.get(name)
        msg = f"Программа «{name}» не установлена."
        if hint:
            msg += f" Установите: {hint}"
        raise ToolMissing(msg)
    return subprocess.run([exe, *args], capture_output=True, text=True, **kw)
