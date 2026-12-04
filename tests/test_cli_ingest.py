from pathlib import Path

from kb import cli
from kb.ingest import tools

FIX = Path(__file__).parent / "fixtures"


def test_split_book_txt(tmp_path, capsys):
    hf = tmp_path / "h.txt"
    hf.write_text("Введение\nГлава 1. Рынок\nГлава 2. Продукт\n", encoding="utf-8")
    book = tmp_path / "book.txt"
    book.write_text((FIX / "book.txt").read_text(encoding="utf-8") * 1, encoding="utf-8")
    rc = cli.main(["--root", str(tmp_path), "split-book", str(book), "--headings-file", str(hf)])
    assert rc == 0
    files = sorted(p.name for p in (tmp_path / "raw/books/book").glob("*.md"))
    assert len(files) == 3 and files[0].startswith("01_")
    assert "3" in capsys.readouterr().out


def test_missing_tool_is_reported_in_russian(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(tools.shutil, "which", lambda n: None)
    monkeypatch.setattr(tools, "_LOCAL_BIN", tmp_path / "nope")
    rc = cli.main(["--root", str(tmp_path), "fetch-web", "https://example.com"])
    assert rc != 0
    assert "npm i -g defuddle" in capsys.readouterr().err


def test_fetch_telegram_cli(tmp_path, monkeypatch, capsys):
    from kb.ingest import telegram_public as tp
    html = (FIX / "tg_page.html").read_text(encoding="utf-8")
    monkeypatch.setattr(tp, "_get", lambda url: html)
    monkeypatch.setattr(tp.time, "sleep", lambda s: None)
    assert cli.main(["--root", str(tmp_path), "fetch-telegram", "chan", "--limit", "5"]) == 0
    assert (tmp_path / "raw/telegram/chan/2026-11.md").exists()
    assert "3" in capsys.readouterr().out


def test_unknown_command_prints_help(capsys):
    assert cli.main([]) == 0
