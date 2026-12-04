import subprocess
from pathlib import Path

from kb.ingest import youtube
from kb.ingest.youtube import FetchReport, fetch_youtube, vtt_to_md

FIX = Path(__file__).parent / "fixtures"


def test_vtt_dedup_and_marks():
    md = vtt_to_md((FIX / "sample.vtt").read_text(encoding="utf-8"), "abc123", "Тест")
    assert md.count("всем привет сегодня поговорим") == 1
    assert md.count("про первых клиентов") == 1
    assert md.count("А сколько их нужно?") == 1
    assert "&gt;" not in md and "&amp;" not in md
    assert "— А сколько" in md and "<c>" not in md
    assert "[0:00](https://youtu.be/abc123?t=0)" in md
    assert "?t=34)" in md  # первая реплика после 30 с
    assert "?t=65)" in md
    assert "и & стало" in md


def _cp(args, rc=0, out="", err=""):
    return subprocess.CompletedProcess(args, rc, out, err)


def test_fetch_youtube_reports_failures(tmp_path, monkeypatch):
    vtt = (FIX / "sample.vtt").read_text(encoding="utf-8")

    def fake(name, args, **kw):
        assert name == "yt-dlp"
        if "--flat-playlist" in args:
            return _cp(args, out="vid_ok\nvid_age\n")
        vid = args[-1].rsplit("=", 1)[-1]
        if vid == "vid_age":
            return _cp(args, 1, err="ERROR: [youtube] vid_age: Sign in to confirm your age")
        out_tpl = args[args.index("-o") + 1]
        Path(out_tpl.replace("%(id)s", vid) + ".ru-orig.vtt").write_text(vtt, encoding="utf-8")
        return _cp(args, out=f"{vid}\tЗаголовок\t20260102\tМой Канал\n")

    monkeypatch.setattr(youtube, "run_tool", fake)
    rep = fetch_youtube("https://youtube.com/@x", tmp_path)
    assert isinstance(rep, FetchReport)
    assert rep.failed == [("vid_age", "возрастное ограничение → нужны cookies браузера")]
    assert rep.ok == ["vid_ok"]
    files = list(tmp_path.rglob("*.md"))
    assert [f.name for f in files] == ["20260102_vid_ok.md"]
    assert "youtu.be/vid_ok?t=0" in files[0].read_text(encoding="utf-8")


def test_fetch_youtube_429_and_no_subs(tmp_path, monkeypatch):
    def fake(name, args, **kw):
        if "--flat-playlist" in args:
            return _cp(args, out="a\nb\n")
        if args[-1].endswith("=a"):
            return _cp(args, 1, err="HTTP Error 429: Too Many Requests")
        return _cp(args, out="b\tT\t20260102\tK\n")  # субтитров нет

    monkeypatch.setattr(youtube, "run_tool", fake)
    rep = fetch_youtube("u", tmp_path)
    assert rep.failed == [
        ("a", "429 → повторить позже"),
        ("b", "нет субтитров → нужна расшифровка mlx-whisper"),
    ]
