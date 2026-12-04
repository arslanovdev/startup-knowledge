import subprocess

import pytest

from kb.ingest import transcribe, web
from kb.ingest.tools import ToolMissing, run_tool


def test_missing_tool_message():
    with pytest.raises(ToolMissing) as e:
        run_tool("definitely-not-installed-xyz", [])
    assert "не установлен" in str(e.value)


def test_missing_known_tool_has_install_command(monkeypatch):
    monkeypatch.setattr("kb.ingest.tools.shutil.which", lambda n: None)
    monkeypatch.setattr("kb.ingest.tools._LOCAL_BIN", __import__("pathlib").Path("/nonexistent"))
    with pytest.raises(ToolMissing) as e:
        run_tool("defuddle", ["parse"])
    assert "npm i -g defuddle" in str(e.value)


def test_fetch_web_writes_md(tmp_path, monkeypatch):
    def fake(name, args, **kw):
        assert name == "defuddle"
        return subprocess.CompletedProcess(args, 0, "# Заголовок статьи\n\nТекст.\n", "")

    monkeypatch.setattr(web, "run_tool", fake)
    p = web.fetch_web("https://example.com/a/b-c?x=1", tmp_path, today="20261204")
    assert p.name == "20261204_example-com-a-b-c.md"
    t = p.read_text(encoding="utf-8")
    assert "Заголовок статьи" in t and "https://example.com/a/b-c?x=1" in t


def test_fetch_web_falls_back_to_trafilatura(tmp_path, monkeypatch):
    seen = []

    def fake(name, args, **kw):
        seen.append(name)
        if name == "defuddle":
            return subprocess.CompletedProcess(args, 1, "", "boom")
        return subprocess.CompletedProcess(args, 0, "Просто текст\n", "")

    monkeypatch.setattr(web, "run_tool", fake)
    p = web.fetch_web("https://example.com/", tmp_path, today="20261204")
    assert seen == ["defuddle", "trafilatura"]
    assert "Просто текст" in p.read_text(encoding="utf-8")


def test_transcribe_audio(tmp_path, monkeypatch):
    audio = tmp_path / "talk.mp3"
    audio.write_bytes(b"x")
    segs = [{"start": 0.0, "text": " Привет"}, {"start": 12.0, "text": " мир"},
            {"start": 41.0, "text": " дальше"}]
    monkeypatch.setattr(transcribe, "run_whisper", lambda p: segs)
    out = transcribe.transcribe(str(audio), tmp_path / "raw")
    t = out.read_text(encoding="utf-8")
    assert out.parent == tmp_path / "raw" / "notes"
    assert "[0:00]" in t and "[0:41]" in t and "[0:12]" not in t
    assert "Привет мир" in t
