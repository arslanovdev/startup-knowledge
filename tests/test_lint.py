from pathlib import Path

import pytest

from kb.cli import main
from kb.lint import BANNED, publish_problems, structure_problems, style_problems
from kb.model import Claim, claim_hash, write_claim

WORD = "слово "


def article(*paras: str, h1="# Заголовок", words=900, front="---\nquestion: q1\nupdated: 2026-12-04\nclaims: []\n---\n\n") -> str:
    """Статья с первым абзацем-ответом, нужным объёмом и абзацами paras."""
    answer = "Прямой ответ на вопрос читателя."
    # объём набирается короткими абзацами со сноской
    chunks = [" ".join([WORD.strip()] * 40) + ". [^c1]" for _ in range(max(words // 40, 1))]
    return front + "\n\n".join([h1, answer, *paras, *chunks]) + "\n"


def msgs(md: str) -> str:
    return "\n".join(style_problems(md))


def test_clean_article_passes():
    assert style_problems(article()) == []


@pytest.mark.parametrize("phrase", ["Таким образом, выбор ясен", "Это является ошибкой", "Нужен комплексный подход",
                                    "Это не просто канал", "Данный метод работает", "Это позволяет расти"])
def test_banned_words(phrase):
    assert "стоп-слово" in msgs(article(f"{phrase}. [^c1]"))


def test_banned_no_false_positive_on_substrings():
    md = article("Заданный срок и данные клиентов — факт. [^c1]")
    assert "стоп-слово" not in msgs(md)


def test_banned_is_constant_list():
    assert isinstance(BANNED, list) and len(BANNED) > 30


def test_banned_ignored_in_code():
    assert style_problems(article("```\nтаким образом\n```")) == []


def test_too_many_dashes():
    assert "тире" in msgs(article("Один — два — три — четыре. [^c1]"))


def test_two_dashes_ok_and_table_dashes_ignored():
    md = article("Один — два — три. [^c1]", "| а | б |\n|---|---|\n| x — y — z — w | q |")
    assert "тире" not in msgs(md)


def test_bold_label_list():
    lst = "- **Раз:** а\n- **Два:** б\n- **Три:** в"
    assert "Подпись" in msgs(article(lst))
    assert "Подпись" not in msgs(article("- **Раз:** а\n- **Два:** б"))


def test_long_paragraph():
    p = " ".join(f"Предложение номер {i}." for i in range(7)) + " [^c1]"
    assert "7 предложений" in msgs(article(p))


def test_abbreviations_do_not_split():
    # сокращение перед строчной буквой или цифрой не граница предложения
    p = "Один, т. е. два, т. д. и т. п. Три. Четыре, гл. 5, стр. 6, 3 млн людей, 5 тыс. руб. в год. Пять. Шесть. [^c1]"
    assert "предложений" not in msgs(article(p))
    assert "предложений" in msgs(article(p + " Семь. Восемь."))


def test_abbreviation_before_capital_is_boundary():
    from kb.lint import _sentences
    p = "5 млн. Потом рост. Цена 100 руб. Далее вывод. Ещё т. д. Конец."
    assert len(_sentences(p)) == 6


def test_banned_dannyi_only_adjective():
    for ok in ("По данным опроса", "Согласно данным отчёта", "Заданный срок"):
        assert "стоп-слово" not in msgs(article(f"{ok} всё ясно. [^c1]"))
    for bad in ("Данный подход", "В данном случае"):
        assert "стоп-слово" in msgs(article(f"{bad} всё ясно. [^c1]"))


def test_banned_klyuchevoy_only_evaluative():
    assert "стоп-слово" not in msgs(article("Ключевые слова и ключевой клиент. [^c1]"))
    assert "стоп-слово" in msgs(article("Ключевой фактор успеха. [^c1]"))


def test_too_many_footnotes():
    assert "3 сносок" in msgs(article("Факт. [^a] Ещё факт. [^b] И ещё. [^c]"))


def test_prose_without_footnote():
    assert "без сноски" in msgs(article("Голое утверждение без источника."))


def test_first_answer_and_exempt_sections_need_no_footnote():
    md = article("## Мой опыт\n\nЯ делал так.", "## Источники\n\nТекст без сносок.")
    # секции стоят до чанков со сносками, поэтому чанки тоже попадают в «Источники»
    assert "без сноски" not in msgs(md)


def test_length_bounds():
    assert "слов, нужно 800–1500" in msgs(article(words=100))
    assert "слов, нужно 800–1500" in msgs(article(words=1700))
    assert "слов, нужно" not in msgs(article(words=1000))


def test_frontmatter_and_urls_not_counted_or_checked():
    front = "---\nquestion: q1\nupdated: 2026-12-04\nclaims: []\nnote: таким образом данный\n---\n\n"
    md = article("Смотри [тут](https://example.com/очень/длинный/путь). [^c1]", front=front)
    assert style_problems(md) == []


# ---------- structure ----------

def setup_kb(tmp_path: Path) -> Path:
    (tmp_path / "wiki" / "authors").mkdir(parents=True)
    (tmp_path / "wiki" / "articles").mkdir()
    (tmp_path / "claims").mkdir()
    (tmp_path / "sources.yml").write_text("s1: {type: web, url: 'http://x', title: T, date: 2026-01-01, raw_path: raw/web/s1.md}\n", encoding="utf-8")
    (tmp_path / "wiki" / "authors" / "ivan.md").write_text("---\nname: Иван\ngroup: ivan\n---\n\nо нём\n", encoding="utf-8")
    (tmp_path / "wiki" / "index.md").write_text("# Индекс\n\n[Статья](articles/a.md)\n", encoding="utf-8")
    (tmp_path / "wiki" / "articles" / "a.md").write_text("---\nquestion: q1\n---\n\n# А\n\n[Иван](../authors/ivan.md)\n", encoding="utf-8")
    (tmp_path / "questions.md").write_text("# Вопросы\n\n- **q1** Первый\n", encoding="utf-8")
    return tmp_path


def mk(**kw) -> Claim:
    base = dict(id="c1", source="s1", speaker="ivan", ref="1", quote="цитата", type="правило",
                questions=["q1"], group="g1", statement="Утверждение.")
    base.update(kw)
    return Claim(**base)


def with_group(root: Path, ids=("c1",)):
    (root / "claims" / "groups.yml").write_text("g1: {claims: [%s]}\n" % ", ".join(ids), encoding="utf-8")


def test_structure_clean(tmp_path):
    root = setup_kb(tmp_path)
    write_claim(mk(), root)
    with_group(root)
    assert structure_problems(root) == []


def test_unknown_source_and_speaker(tmp_path):
    root = setup_kb(tmp_path)
    write_claim(mk(id="c1", source="nope"), root)
    write_claim(mk(id="c2", speaker="ghost"), root)
    write_claim(mk(id="c3", speaker="гость:Пётр"), root)
    write_claim(mk(id="c4", speaker="owner"), root)
    with_group(root, ("c1", "c2", "c3", "c4"))
    out = "\n".join(structure_problems(root))
    assert "c1: неизвестный источник" in out
    assert "c2: неизвестный говорящий" in out
    assert "c3" not in out and "c4" not in out


def test_group_references_missing_claim(tmp_path):
    root = setup_kb(tmp_path)
    write_claim(mk(), root)
    with_group(root, ("c1", "zzz"))
    out = structure_problems(root)
    assert any(p.startswith("ошибка: ") and "zzz" in p for p in out)


def test_broken_link(tmp_path):
    root = setup_kb(tmp_path)
    (root / "wiki" / "articles" / "a.md").write_text("# А\n\n[x](missing.md) [y](https://e.com) [z](../authors/ivan.md#top)\n", encoding="utf-8")
    out = "\n".join(structure_problems(root))
    assert "битая ссылка «missing.md»" in out
    assert "e.com" not in out and "ivan.md#top" not in out


def test_orphan_page_is_warning_index_exempt(tmp_path):
    root = setup_kb(tmp_path)
    (root / "wiki" / "lonely.md").write_text("# Одна\n", encoding="utf-8")
    out = structure_problems(root)
    assert any(p.startswith("предупреждение: ") and "lonely.md" in p for p in out)
    assert not any("index.md" in p for p in out)


def test_question_without_article_is_info(tmp_path):
    root = setup_kb(tmp_path)
    (root / "questions.md").write_text("- **q1** Первый\n- **q2** Второй\n", encoding="utf-8")
    out = structure_problems(root)
    assert [p for p in out if "q2" in p][0].startswith("к сведению: ")
    assert not any("q1" in p for p in out)


def test_claim_without_group_is_info(tmp_path):
    root = setup_kb(tmp_path)
    write_claim(mk(group=None), root)
    out = structure_problems(root)
    assert any(p.startswith("к сведению: ") and "без группы" in p for p in out)


# ---------- publish ----------

def put_article(root: Path, refs: str):
    (root / "wiki" / "articles" / "a.md").write_text(f"---\nquestion: q1\n---\n\n# А\n\nФакт. {refs}\n", encoding="utf-8")


def test_publish_blocks_unverified(tmp_path):
    root = setup_kb(tmp_path)
    write_claim(mk(), root)
    put_article(root, "[^c1]")
    out = publish_problems(root)
    assert len(out) == 1 and "c1" in out[0] and "не проверено" in out[0]


def test_publish_blocks_unknown_claim(tmp_path):
    root = setup_kb(tmp_path)
    put_article(root, "[^nope]")
    assert "[^nope]" in "\n".join(publish_problems(root))


def test_publish_passes_verified_and_blocks_edited_after_verify(tmp_path):
    root = setup_kb(tmp_path)
    c = mk()
    c.verified, c.verified_hash = "2026-12-04", claim_hash(c)
    write_claim(c, root)
    put_article(root, "[^c1]")
    assert publish_problems(root) == []
    c.statement = "Изменённое утверждение."
    write_claim(c, root)
    out = publish_problems(root)
    assert len(out) == 1 and "изменено после проверки" in out[0]


# ---------- CLI ----------

def test_cli_lint_exit_codes(tmp_path, capsys):
    root = setup_kb(tmp_path)
    write_claim(mk(), root)
    with_group(root)
    put_article(root, "[^c1]")
    rc = main(["--root", str(root), "lint"])
    out = capsys.readouterr().out
    assert rc == 1 and "Ошибки" in out  # статья короткая и т. п.
    assert main(["--root", str(root), "lint", "--publish", str(root / "wiki/articles/a.md")]) == 1
    assert "не проверено" in capsys.readouterr().out


def test_group_field_disagrees_with_groups_yml(tmp_path):
    root = setup_kb(tmp_path)
    write_claim(mk(id="c1", group="g2"), root)  # в groups.yml состоит в g1
    with_group(root, ("c1",))
    out = structure_problems(root)
    assert any(p.startswith("ошибка: ") and "c1" in p and "g1" in p and "g2" in p for p in out)


def test_group_field_set_but_not_listed(tmp_path):
    root = setup_kb(tmp_path)
    write_claim(mk(id="c1", group="g1"), root)
    (root / "claims" / "groups.yml").write_text("{}\n", encoding="utf-8")
    out = structure_problems(root)
    assert any(p.startswith("ошибка: ") and "c1" in p and "не перечислено" in p for p in out)


def test_claim_listed_in_group_but_field_empty(tmp_path):
    root = setup_kb(tmp_path)
    write_claim(mk(id="c1", group=None), root)
    with_group(root, ("c1",))
    out = structure_problems(root)
    assert any(p.startswith("ошибка: ") and "c1" in p and "g1" in p for p in out)


def test_claim_listed_in_two_groups(tmp_path):
    root = setup_kb(tmp_path)
    write_claim(mk(id="c1", group="g1"), root)
    (root / "claims" / "groups.yml").write_text("g1: {claims: [c1]}\ng2: {claims: [c1]}\n", encoding="utf-8")
    out = structure_problems(root)
    assert any(p.startswith("ошибка: ") and "c1" in p and "нескольких группах" in p for p in out)


def _put_article(root, claims_line, body):
    (root / "wiki" / "articles" / "a.md").write_text(
        f"---\nquestion: q1\n{claims_line}\n---\n\n# А\n\n{body}\n\n[Иван](../authors/ivan.md)\n", encoding="utf-8")


def test_article_claims_match_footnotes(tmp_path):
    root = setup_kb(tmp_path)
    _put_article(root, "claims: [c1, c2]", "Факт. [^c1] Ещё. [^c2]")
    assert not any("claims" in p for p in structure_problems(root))


def test_article_footnote_missing_in_frontmatter(tmp_path):
    root = setup_kb(tmp_path)
    _put_article(root, "claims: [c1]", "Факт. [^c1] Ещё. [^c2]")
    out = structure_problems(root)
    assert any(p.startswith("ошибка: ") and "нет в frontmatter" in p and "c2" in p for p in out)


def test_article_frontmatter_id_without_footnote(tmp_path):
    root = setup_kb(tmp_path)
    _put_article(root, "claims: [c1, c3]", "Факт. [^c1]")
    out = structure_problems(root)
    assert any(p.startswith("ошибка: ") and "без сноски" in p and "c3" in p for p in out)


def test_style_flags_person_intros_outside_sources():
    from kb.lint import style_problems
    md = ("# Т\n\nОтвет.\n\nРоб Уоллинг, основатель конференции MicroConf, пишет так.[^a-1]\n\n"
          "## Источники\n\n- Роб Уоллинг, автор книги «The SaaS Playbook».\n")
    probs = [p for p in style_problems(md) if "представлен" in p]
    assert len(probs) == 1 and "основатель конференции" in probs[0]
