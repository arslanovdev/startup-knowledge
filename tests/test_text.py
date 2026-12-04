from kb import cli
from kb.model import Claim, Source, write_claim
from kb.text import _normalize_map, context_around, find_quote, normalize, quote_problems

import yaml


def test_find_quote_typography():
    raw = "«Посевы — это дёшево»,  сказал он"
    assert find_quote(raw, '"посевы - это дешево"') is not None


def test_find_quote_across_line_break():
    assert find_quote("посевы это\nдёшево и быстро", "посевы это дешево") is not None


def test_find_quote_paraphrase_fails():
    assert find_quote("посевы очень дешёвый канал", "посевы дешёвый канал трафика") is None


def test_find_quote_needs_word_boundaries():
    assert find_quote("посевы дешевые", "посевы дешев") is None


def test_find_quote_ignores_youtube_time_links():
    raw = "мы запускали посевы и [12:30](https://youtu.be/ABC?t=750) они сработали хорошо"
    assert find_quote(raw, "запускали посевы и они сработали") is not None
    assert "youtu" not in normalize(raw)


def test_normalize_map_is_cached():
    _normalize_map.cache_clear()
    raw = "посевы это дешево и быстро, а ещё много других слов для проверки кэша"
    assert find_quote(raw, "посевы это дешево") is not None
    assert find_quote(raw, "быстро а ещё") is not None
    assert _normalize_map.cache_info().hits >= 1


def test_context_around_returns_original_text():
    raw = "начало. «Посевы — это дёшево», сказал он. конец"
    ctx = context_around(raw, "посевы это дешево", chars=5)
    assert "«Посевы — это дёшево»" in ctx
    assert context_around(raw, "нет такого") is None


def test_context_default_is_2000():
    raw = "а " * 3000 + "ключевая фраза здесь" + " б" * 3000
    ctx = context_around(raw, "ключевая фраза здесь")
    assert 4000 < len(ctx) < 4100


def _setup(tmp_path, raw_text, quote, as_dir=False):
    raw = tmp_path / "raw" / "s1"
    if as_dir:
        raw.mkdir(parents=True, exist_ok=True)
        (raw / "a.md").write_text(raw_text[0], encoding="utf-8")
        (raw / "b.md").write_text(raw_text[1], encoding="utf-8")
    else:
        raw = raw.with_suffix(".md")
        raw.parent.mkdir(parents=True, exist_ok=True)
        raw.write_text(raw_text, encoding="utf-8")
    (tmp_path / "sources.yml").write_text(yaml.safe_dump(
        {"s1": {"type": "web", "title": "t", "raw_path": str(raw.relative_to(tmp_path))}}), encoding="utf-8")
    write_claim(Claim(id="c1", source="s1", speaker="owner", ref="", quote=quote, type="факт",
                      statement="Посевы дешёвые"), tmp_path)


def test_quote_problems_lists_missing(tmp_path):
    _setup(tmp_path, "посевы дорогие", "посевы дешевые")
    probs = quote_problems(tmp_path)
    assert probs == ["c1: цитата не найдена в raw/s1.md"]


def test_quote_problems_ok_and_directory(tmp_path):
    _setup(tmp_path, ("посевы это", "дешево"), "посевы это дешево", as_dir=True)
    assert len(quote_problems(tmp_path)) == 1  # не матчится через границу файлов
    _setup(tmp_path, ("посевы это дешево", "x"), "посевы это дешево", as_dir=True)
    assert quote_problems(tmp_path) == []


def test_cli_verify_quotes_and_context(tmp_path, capsys):
    _setup(tmp_path, "Он сказал: «посевы — это дёшево».", "посевы это дешево")
    assert cli.main(["--root", str(tmp_path), "verify-quotes"]) == 0
    assert cli.main(["--root", str(tmp_path), "context", "c1"]) == 0
    out = capsys.readouterr().out
    assert "Посевы дешёвые" in out and "«посевы — это дёшево»" in out
    _setup(tmp_path, "другое", "посевы это дешево")
    assert cli.main(["--root", str(tmp_path), "verify-quotes"]) == 1
    assert cli.main(["--root", str(tmp_path), "context", "c1"]) == 1
    assert "не найдена" in capsys.readouterr().out


def test_numbers_keep_meaning():
    assert find_quote("цена 1,5 млн", "цена 15 млн") is None
    assert find_quote("цена 1,5 млн", "цена 1.5 млн") is not None
    assert find_quote("рост 10% в год", "рост 10 в год") is None
    assert find_quote("рост 10% в год", "рост 10") is None
    assert find_quote("цена $500", "цена 500") is None
    assert find_quote("цена $500", "цена $500") is not None
    assert find_quote("рост 10 % в год", "рост 10% в год") is not None


def test_number_groups_and_separators():
    assert find_quote("это 1 000 клиентов", "это 1000 клиентов") is None
    assert find_quote("от 100 200 человек", "100200 человек") is None
    assert find_quote("это 1\u00a0000 клиентов", "это 1 000 клиентов") is not None
    assert find_quote("он сказал нет.Да", "сказал нет да") is not None
    assert find_quote("а/б тест", "а б тест") is not None


def test_context_keeps_original_number_formatting():
    raw = "до. выручка 1 500,5 ₽ в месяц, сказал. после"
    ctx = context_around(raw, "выручка 1 500.5 ₽ в месяц", chars=3)
    assert "выручка 1 500,5 ₽ в месяц" in ctx


def test_word_quote_after_percent_is_found():
    raw = "вайбкодится на 80%\nГлавный минус: это долго"
    assert find_quote(raw, "Главный минус: это долго") is not None


def test_word_quote_before_dollar_is_found():
    raw = "платят за это $500 в месяц"
    assert find_quote(raw, "платят за это") is not None


def test_number_quote_not_matched_next_to_modifier():
    assert find_quote("было 45+ человек", "45 человек") is None
    assert find_quote("было ~45 человек", "45 человек") is None
    assert find_quote("было <45 человек", "45 человек") is None
    assert find_quote("было 45‰ человек", "45 человек") is None
    assert find_quote("в месяц 500₴ в месяц", "500 в месяц") is None


def test_number_quote_before_punctuation_is_found():
    assert find_quote("было 45. Дальше", "было 45") is not None


def test_number_quote_modifier_exemption_is_edge_only():
    assert find_quote("45+ человек + 2", "45 человек + 2") is None
    assert find_quote("цена $500", "цена $500") is not None
    assert find_quote("рост 10%", "рост 10%") is not None
    assert find_quote("45 человек + 2", "45 человек + 2") is not None


def test_dash_attached_to_number_is_modifier():
    assert find_quote("минус −45 градусов", "45 градусов") is None
    assert find_quote("диапазон 45–50 человек", "45") is None
    assert find_quote("минус −45 градусов", "45 градусов") is None
    assert find_quote("Табунов — 45 человек", "45 человек") is not None
    assert find_quote("в месяца 3-4 раза", "месяца 3-4") is not None


def test_number_quote_modifier_missing_in_raw_is_rejected():
    assert find_quote("45 человек", "+45 человек") is None
    assert find_quote("45 градусов", "−45 градусов") is None
    assert find_quote("45 градусов", "-45 градусов") is None
    assert find_quote("45 человек", "~45 человек") is None
