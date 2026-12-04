import pytest

from kb.footnotes import UnknownClaim, footnote_text, render_footnotes
from kb.model import Author, Claim, Source


def claim(id="A-1", source="s1", speaker="ivan", ref="t=750", **kw):
    return Claim(id=id, source=source, speaker=speaker, ref=ref, quote="дословная цитата", type="fact", **kw)


YT = Source("s1", "youtube", "https://youtu.be/abc", "Как запускать", "2024-03-05", "raw/s1.md")
AUTHORS = {"ivan": Author("ivan", "Иван Петров", "ivan", "")}


def test_youtube_footnote_has_time_link():
    t = footnote_text(claim(), YT, AUTHORS["ivan"])
    assert t == "Иван Петров, Как запускать, 05.03.2024, 12:30 — [смотреть](https://youtu.be/abc?t=750)"
    assert "дословная" not in t


def test_youtube_ref_formats_and_existing_query():
    yt = Source("s1", "youtube", "https://www.youtube.com/watch?v=abc", "T", None, "r")
    assert footnote_text(claim(ref="1:02:03"), yt, None).endswith("1:02:03 — [смотреть](https://www.youtube.com/watch?v=abc&t=3723)")
    assert "12:30 — [смотреть](https://www.youtube.com/watch?v=abc&t=750)" in footnote_text(claim(ref="750"), yt, None)
    assert footnote_text(claim(ref="12:30"), yt, None).startswith("T, 12:30")


def test_telegram_footnote():
    tg = Source("s2", "telegram", "https://t.me/your_pet_project", "Мой канал", "2024-01-02", "r")
    t = footnote_text(claim(ref="812"), tg, AUTHORS["ivan"])
    assert t == "Иван Петров, Telegram Мой канал, 02.01.2024 — [пост](https://t.me/your_pet_project/812)"


def test_book_footnote_has_no_link():
    b = Source("b", "book", None, "Бизнес с нуля", "2012-01-01", "r")
    t = footnote_text(claim(ref="глава 3"), b, AUTHORS["ivan"])
    assert t == "Иван Петров, *Бизнес с нуля*, глава 3"
    assert "http" not in t and "](" not in t


def test_web_footnote():
    w = Source("w", "web", "https://example.com/a", "Статья", None, "r")
    assert footnote_text(claim(ref=""), w, AUTHORS["ivan"]) == "Иван Петров, [Статья](https://example.com/a)"


def test_notes_footnote_is_my_experience():
    n = Source("n", "notes", None, "Заметки", "2024-01-01", "r")
    assert footnote_text(claim(speaker="owner"), n, None) == "Мой опыт"
    assert footnote_text(claim(speaker="owner"), YT, None) == "Мой опыт"


def test_speaker_names():
    assert footnote_text(claim(speaker="гость:Анна"), YT, None).startswith("Анна, Как запускать")
    assert footnote_text(claim(speaker="зритель"), YT, None).startswith("зритель, Как запускать")
    assert footnote_text(claim(speaker="неизвестно"), YT, None).startswith("Как запускать")
    assert footnote_text(claim(speaker="nobody"), YT, None).startswith("Как запускать")


def render(md, claims=None):
    claims = claims or {"A-1": claim("A-1"), "B_2": claim("B_2", ref="60")}
    return render_footnotes(md, "wiki/x.md", claims, {"s1": YT}, AUTHORS)


def test_unknown_claim_raises():
    with pytest.raises(UnknownClaim) as e:
        render("Текст [^NOPE-1].")
    assert "NOPE-1" in str(e.value) and "wiki/x.md" in str(e.value)


def test_order_of_first_use():
    out = render("Раз [^B_2]. Два [^A-1].")
    assert out.index("[^B_2]:") < out.index("[^A-1]:")
    assert out.startswith("Раз [^B_2]. Два [^A-1].")


def test_repeated_ref_defined_once():
    out = render("Раз [^A-1]. Опять [^A-1].")
    assert out.count("[^A-1]:") == 1


def test_code_is_ignored():
    md = "Текст [^A-1] и `[^NOPE]`.\n\n```\n[^NOPE2]\n[^X]: def\n```\n"
    out = render(md)
    assert out.count("[^A-1]:") == 1 and "NOPE" in out


def test_existing_definition_raises():
    with pytest.raises(ValueError) as e:
        render("Текст [^A-1].\n\n[^A-1]: уже есть")
    assert "wiki/x.md" in str(e.value)


def test_no_refs_unchanged():
    assert render("Просто текст.\n") == "Просто текст.\n"
