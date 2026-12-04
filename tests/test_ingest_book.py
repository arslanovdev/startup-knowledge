from pathlib import Path

from kb.ingest.book import split_by_headings

FIX = Path(__file__).parent / "fixtures"


def test_split_by_headings_skips_toc():
    text = (FIX / "book.txt").read_text(encoding="utf-8")
    parts = split_by_headings(text, ["Введение", "Глава 1. Рынок", "Глава 2. Продукт"])
    assert [h for h, _ in parts] == ["Введение", "Глава 1. Рынок", "Глава 2. Продукт"]
    assert parts[0][1].startswith("Это введение")
    assert "Выбирайте большой рынок" in parts[1][1] and "Глава 2" not in parts[1][1]
    assert parts[2][1].startswith("Продукт должен")
