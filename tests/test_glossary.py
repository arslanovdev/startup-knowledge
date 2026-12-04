from kb.glossary import load_terms, match_term, render_terms

GLOSSARY = """# Глоссарий

**ACV** — годовая стоимость контракта. Если 10 000 в месяц, ACV 120 000.

**Лид** — человек, который оставил контакт и ещё **не** купил.

**Бутстрэппинг** — запуск бизнеса на свои деньги.

**B2B SaaS** — подписочный сервис для компаний.

**SaaS** — программа по подписке через интернет.

**Чек** — сумма одного платежа клиента.

**Частотность** — как часто у клиента возникает задача.

**Конверсия** — доля людей, сделавших шаг; "кавычки" & <теги>.
"""


def test_load_terms_strips_markdown():
    t = load_terms(GLOSSARY)
    assert t["Лид"] == "Человек, который оставил контакт и ещё не купил."
    assert list(t)[0] == "ACV"


def test_match_inflected_and_abbreviations():
    t = load_terms(GLOSSARY)
    assert match_term("лидов", t) == "Лид"
    assert match_term("бутстрэпперов", t) == "Бутстрэппинг"
    assert match_term("Бутстрэппнутым", t) == "Бутстрэппинг"
    assert match_term("конверсию", t) == "Конверсия"
    assert match_term("SaaS", t) == "SaaS"
    assert match_term("B2B", t) == "B2B SaaS"
    assert match_term("чек", t) == "Чек"
    assert match_term("частотность", t) == "Частотность"
    assert match_term("отток", t) is None


def test_render_replaces_glossary_links_with_abbr_tooltips():
    t = load_terms(GLOSSARY)
    md = "Считайте [лидов](../glossary.md) и [ACV](glossary.md), а [отток](../glossary.md) — нет. `[чек](../glossary.md)`"
    out = render_terms(md, t)
    assert '<abbr title="Человек, который оставил контакт и ещё не купил.">лидов</abbr>' in out
    assert '<abbr title="Годовая стоимость контракта. Если 10 000 в месяц, ACV 120 000.">ACV</abbr>' in out
    assert "[отток](../glossary.md)" in out  # не нашли — ссылка остаётся
    assert "`[чек](../glossary.md)`" in out  # код не трогаем


def test_render_escapes_title():
    t = load_terms(GLOSSARY)
    out = render_terms("[конверсия](../glossary.md)", t)
    assert 'title="Доля людей, сделавших шаг; &quot;кавычки&quot; &amp; &lt;теги&gt;."' in out
