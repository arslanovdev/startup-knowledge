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
    rep = fetch_youtube("https://youtube.com/@x", tmp_path, sleep_between=0)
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
    rep = fetch_youtube("u", tmp_path, sleep_between=0)
    assert rep.failed == [
        ("a", "429 → повторить позже"),
        ("b", "нет субтитров → нужна расшифровка mlx-whisper"),
    ]


def _write_vtt(args, vid, lang="ru-orig"):
    out_tpl = args[args.index("-o") + 1]
    vtt = (FIX / "sample.vtt").read_text(encoding="utf-8")
    Path(out_tpl.replace("%(id)s", vid) + f".{lang}.vtt").write_text(vtt, encoding="utf-8")


def test_nonzero_exit_with_written_vtt_is_success(tmp_path, monkeypatch):
    def fake(name, args, **kw):
        if "--flat-playlist" in args:
            return _cp(args, out="v1\n")
        vid = args[-1].rsplit("=", 1)[-1]
        _write_vtt(args, vid, "ru-orig")
        return _cp(args, 1, out=f"{vid}\tT\t20260102\tK\n",
                   err="ERROR: Unable to download video subtitles for 'ru': HTTP Error 429")

    monkeypatch.setattr(youtube, "run_tool", fake)
    rep = fetch_youtube("u", tmp_path, sleep_between=0)
    assert rep.failed == []
    assert rep.ok == ["v1"]
    assert [f.name for f in tmp_path.rglob("*.md")] == ["20260102_v1.md"]


def test_ignore_no_formats_error_always_passed(tmp_path, monkeypatch):
    seen = []

    def fake(name, args, **kw):
        seen.append(args)
        if "--flat-playlist" in args:
            return _cp(args, out="v1\n")
        _write_vtt(args, args[-1].rsplit("=", 1)[-1])
        return _cp(args, out="v1\tT\t20260102\tK\n")

    monkeypatch.setattr(youtube, "run_tool", fake)
    fetch_youtube("u", tmp_path, cookies_from_browser="chrome", sleep_between=0)
    assert len(seen) == 2  # листинг и одно видео
    assert all("--ignore-no-formats-error" in a for a in seen)
    assert all("chrome" in a for a in seen)


def test_no_vtt_with_429_is_failure(tmp_path, monkeypatch):
    def fake(name, args, **kw):
        if "--flat-playlist" in args:
            return _cp(args, out="v1\n")
        return _cp(args, 1, err="ERROR: Unable to download video subtitles for 'ru': HTTP Error 429")

    monkeypatch.setattr(youtube, "run_tool", fake)
    rep = fetch_youtube("u", tmp_path, sleep_between=0)
    assert rep.ok == []
    assert rep.failed == [("v1", "429 → повторить позже")]


def test_pause_between_videos_only_when_several(tmp_path, monkeypatch):
    sleeps = []
    monkeypatch.setattr(youtube.time, "sleep", lambda s: sleeps.append(s))

    def fake_for(ids):
        def fake(name, args, **kw):
            if "--flat-playlist" in args:
                return _cp(args, out="".join(f"{i}\n" for i in ids))
            _write_vtt(args, args[-1].rsplit("=", 1)[-1])
            return _cp(args, out="x\tT\t20260102\tK\n")
        return fake

    monkeypatch.setattr(youtube, "run_tool", fake_for(["a", "b", "c"]))
    fetch_youtube("u", tmp_path / "many", sleep_between=5)
    assert sleeps == [5, 5]

    sleeps.clear()
    monkeypatch.setattr(youtube, "run_tool", fake_for(["solo"]))
    fetch_youtube("u", tmp_path / "one", sleep_between=5)
    assert sleeps == []


def test_exit_zero_429_on_stderr_without_vtt_is_429(tmp_path, monkeypatch):
    def fake(name, args, **kw):
        if "--flat-playlist" in args:
            return _cp(args, out="v1\n")
        return _cp(args, 0, out="v1\tT\t20260102\tK\n",
                   err="WARNING: Unable to download video subtitles for 'ru': HTTP Error 429")

    monkeypatch.setattr(youtube, "run_tool", fake)
    rep = fetch_youtube("u", tmp_path, sleep_between=0)
    assert rep.ok == []
    assert rep.failed == [("v1", "429 → повторить позже")]


def test_unknown_language_vtt_is_not_picked(tmp_path, monkeypatch):
    def fake(name, args, **kw):
        if "--flat-playlist" in args:
            return _cp(args, out="v1\n")
        _write_vtt(args, args[-1].rsplit("=", 1)[-1], "fr")
        return _cp(args, out="v1\tT\t20260102\tK\n")

    monkeypatch.setattr(youtube, "run_tool", fake)
    rep = fetch_youtube("u", tmp_path, sleep_between=0)
    assert rep.ok == []
    assert rep.failed == [("v1", "нет субтитров → нужна расшифровка mlx-whisper")]


def test_metadata_line_matched_by_exact_id(tmp_path, monkeypatch):
    def fake(name, args, **kw):
        if "--flat-playlist" in args:
            return _cp(args, out="ab\n")
        _write_vtt(args, "ab")
        return _cp(args, out="abc\tWRONG\t20250101\tX\nab\tRight\t20260102\tK\n")

    monkeypatch.setattr(youtube, "run_tool", fake)
    rep = fetch_youtube("u", tmp_path, sleep_between=0)
    assert rep.ok == ["ab"]
    files = list(tmp_path.rglob("*.md"))
    assert [f.name for f in files] == ["20260102_ab.md"]
    assert "# Right" in files[0].read_text(encoding="utf-8")
