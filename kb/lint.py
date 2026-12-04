"""Проверка базы и стиля статей. Строки проблем начинаются с «ошибка: », «предупреждение: » или «к сведению: »."""
from __future__ import annotations

import re
from pathlib import Path

from kb.footnotes import REF_RE, UnknownClaim, mask_code
from kb.independence import GUEST_PREFIX, OWNER, is_verified
from kb.model import load_authors, load_claims, load_groups, load_sources, split_frontmatter

ERR, WARN, INFO = "ошибка: ", "предупреждение: ", "к сведению: "

# Источник правды для стоп-слов; STYLE.md ссылается на этот список. Сопоставление без учёта регистра.
BANNED = [
    r"\bв современном мире\b", r"\bв эпоху\b", r"\bна сегодняшний день\b", r"\bв наше время\b",
    r"\bиграет (ключев|важн|решающ)\w* роль\b", r"\bимеет большое значение\b",
    r"\bстоит отметить\b", r"\bважно (отметить|понимать|помнить)\b", r"\bнеобходимо подчеркнуть\b",
    r"\bследует учитывать\b", r"\bнельзя не отметить\b", r"\bявля(ется|ются|лся|лась|лось|лись)\b",
    r"\bпредставля(ет|ют|л|ла|ли) собой\b", r"\bвыступа(ет|ют) в роли\b", r"\bне просто\b",
    r"\bне только\b", r"\bэто не [^.!?\n]*— это\b", r"\bуникальн\w*", r"\bкомплексн\w*",
    r"\bширокий спектр\b", r"\bцелый ряд\b", r"\bнеотъемлем\w*", r"\bключев(ой|ая|ое|ые|ую|ым|ых) (фактор|роль|момент|элемент|значение|аспект|задач|преимуществ|особенност)\w*", r"\bкраеугольн\w*",
    r"\bновые горизонты\b", r"\bпогрузимся\b", r"\bдавайте разбер\w*", r"\bтаким образом\b",
    r"\bв заключение\b", r"\bподводя итог\b", r"\bв целом можно сказать\b",
    r"\bэксперты считают\b", r"\bисследования показывают\b", r"\bкак известно\b",
    r"\bосуществл\w*", r"\bв рамках\b", r"\bв целях\b", r"\bна основе\b",
    # «данные» как существительное допустимо, поэтому только прилагательное
    r"\bданн(ый|ая|ое|ого|ому|ом|ой|ую)\b",
    r"\bсекрет успеха\b", r"\bлайфхак\w*", r"\bgame-changer\b", r"\bпозволя(ет|ют)\b",
]
_BANNED_RE = [re.compile(p, re.I) for p in BANNED]

MIN_WORDS, MAX_WORDS = 800, 1500
EXEMPT_H2 = ("мой опыт", "источники", "см. также")
_ABBR = re.compile(r"\b(?:т\. ?[едп]\.|гл\.|стр\.|тыс\.|руб\.|млн\.)(?-i:(?=\s*[a-zа-яё0-9]))", re.I)
_SENT_SPLIT = re.compile(r"(?<=[.!?…])\s+(?=[А-ЯЁA-Z«\"0-9])")
_LINK = re.compile(r"(?<!!)\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
_BOLD_LABEL = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+\*\*[^*\n]+:\*\*", re.M)


def _blocks(masked: str) -> list[str]:
    return [b.strip("\n") for b in re.split(r"\n\s*\n", masked) if b.strip()]


def _kind(block: str) -> str:
    s = block.lstrip()
    if s.startswith("#"):
        return "heading"
    if s.startswith("|"):
        return "table"
    if re.match(r"([-*+]|\d+[.)])\s", s):
        return "list"
    if s.startswith(">"):
        return "quote"
    if s.startswith("<"):
        return "html"
    if s.startswith("[^"):
        return "footnote"
    return "prose"


def _sentences(par: str) -> list[str]:
    t = REF_RE.sub("", par)
    t = _ABBR.sub(lambda m: m.group(0).replace(".", "\x00"), t)
    t = " ".join(t.split())
    return [s for s in _SENT_SPLIT.split(t) if s.strip()]


def _word_count(masked: str) -> int:
    t = re.sub(r"\]\([^)]*\)", "]", masked)
    t = re.sub(r"https?://\S+", " ", t)
    t = REF_RE.sub(" ", t)
    return len(re.findall(r"\w+(?:-\w+)*", t))


# Представления людей в тексте статьи («Роб Уоллинг, основатель конференции…»): кто есть кто — в «Источниках».
_INTRO_RE = re.compile(r"(основател[а-яё]*\s+(конференции|компании|сервиса|фонда)|автор[а-яё]*\s+(книги|канала)|ведущ[а-яё]*\s+(канала|стрима)|соведущ[а-яё]*)", re.I)


def style_problems(article_md: str) -> list[str]:
    _, body = split_frontmatter(article_md)
    masked = mask_code(body)
    out: list[str] = []
    for rx in _BANNED_RE:
        for m in rx.finditer(masked):
            line = masked.count("\n", 0, m.start()) + 1
            out.append(f"{ERR}стоп-слово «{m.group(0).lower()}» (строка {line} тела)")

    section = ""
    seen_h1 = False
    first_answer_done = False
    for b in _blocks(masked):
        kind = _kind(b)
        head = b.lstrip()
        if kind == "heading":
            if re.match(r"#\s", head):
                seen_h1 = True
            elif re.match(r"##\s", head):
                section = head[2:].strip().lower()
            continue
        short = " ".join(b.split())[:60]
        if kind == "list":
            n = len(_BOLD_LABEL.findall(b))
            if n >= 3:
                out.append(f"{ERR}{n} пунктов списка с «**Подпись:**»: «{short}…»")
            continue
        if kind in ("prose", "list", "table") and not section.startswith("источник"):
            for m in _INTRO_RE.finditer(b):
                out.append(f"{ERR}представление человека в тексте «{m.group(0)}»: кто есть кто — в «Источниках»: «{short}…»")
        if kind != "prose":
            continue
        is_answer = seen_h1 and not first_answer_done
        if seen_h1:
            first_answer_done = True
        dashes = b.count(" — ")
        if dashes > 2:
            out.append(f"{ERR}{dashes} тире в абзаце: «{short}…»")
        n_sent = len(_sentences(b))
        if n_sent > 6:
            out.append(f"{ERR}в абзаце {n_sent} предложений (не больше 6): «{short}…»")
        n_refs = len(REF_RE.findall(b))
        if n_refs > 2:
            out.append(f"{ERR}{n_refs} сносок в абзаце (не больше 2): «{short}…»")
        if n_refs == 0 and not is_answer and not section.startswith(EXEMPT_H2):
            out.append(f"{ERR}абзац прозы без сноски: «{short}…»")

    words = _word_count(masked)
    if not MIN_WORDS <= words <= MAX_WORDS:
        out.append(f"{ERR}{words} слов, нужно {MIN_WORDS}–{MAX_WORDS}")
    return out


def _articles(root: Path) -> list[Path]:
    return sorted((root / "wiki" / "articles").glob("*.md"))


def _valid_speaker(speaker: str, authors: dict) -> bool:
    if speaker in authors or speaker in (OWNER, "зритель", "неизвестно"):
        return True
    return speaker.startswith(GUEST_PREFIX) and bool(speaker[len(GUEST_PREFIX):].strip())


def _wiki_links(path: Path) -> list[tuple[str, Path | None]]:
    """(исходная ссылка, разрешённый путь) для относительных ссылок страницы."""
    text = mask_code(split_frontmatter(path.read_text(encoding="utf-8"))[1])
    res = []
    for m in _LINK.finditer(text):
        href = m.group(1)
        if re.match(r"([a-z][a-z0-9+.-]*:|#|//)", href, re.I):
            continue
        target = href.split("#", 1)[0].split("?", 1)[0]
        if not target:
            continue
        res.append((href, (path.parent / target).resolve()))
    return res


def structure_problems(root: Path) -> list[str]:
    out: list[str] = []
    claims = load_claims(root)
    sources = load_sources(root / "sources.yml")
    authors = load_authors(root / "wiki" / "authors")
    groups = load_groups(root / "claims" / "groups.yml")

    for c in claims.values():
        if c.source not in sources:
            out.append(f"{ERR}утверждение {c.id}: неизвестный источник «{c.source}»")
        if not _valid_speaker(c.speaker, authors):
            out.append(f"{ERR}утверждение {c.id}: неизвестный говорящий «{c.speaker}»")
    for gid, ids in groups.items():
        for cid in ids:
            if cid not in claims:
                out.append(f"{ERR}группа {gid} ссылается на несуществующее утверждение {cid}")

    wiki = root / "wiki"
    pages = sorted(wiki.rglob("*.md")) if wiki.exists() else []
    incoming: set[Path] = set()
    for page in pages:
        for href, target in _wiki_links(page):
            if not target.exists():
                out.append(f"{ERR}{page.relative_to(root)}: битая ссылка «{href}»")
            elif target != page.resolve():
                incoming.add(target)
    for page in pages:
        if page.resolve() != (wiki / "index.md").resolve() and page.resolve() not in incoming:
            out.append(f"{WARN}{page.relative_to(root)}: на страницу никто не ссылается")

    for art in _articles(root):
        meta, body = split_frontmatter(art.read_text(encoding="utf-8"))
        in_text = {m[1] for m in REF_RE.finditer(mask_code(body))}
        declared = {str(x) for x in (meta.get("claims") or [])}
        rel = art.relative_to(root)
        if in_text - declared:
            out.append(f"{ERR}{rel}: сноски есть в тексте, но нет в frontmatter claims: {', '.join(sorted(in_text - declared))}")
        if declared - in_text:
            out.append(f"{ERR}{rel}: в frontmatter claims есть id без сноски в тексте: {', '.join(sorted(declared - in_text))}")

    qfile = root / "questions.md"
    if qfile.exists():
        covered = {split_frontmatter(p.read_text(encoding="utf-8"))[0].get("question") for p in _articles(root)}
        for m in re.finditer(r"^- \*\*(q\d+)\*\*\s*(.*)$", qfile.read_text(encoding="utf-8"), re.M):
            if m[1] not in covered:
                out.append(f"{INFO}вопрос {m[1]} без статьи: {m[2].strip()}")

    member_of: dict[str, list[str]] = {}
    for gid, ids in groups.items():
        for cid in ids:
            member_of.setdefault(cid, []).append(gid)
    for c in claims.values():
        listed = member_of.get(c.id, [])
        if c.group and c.group not in listed:
            if listed:
                out.append(f"{ERR}утверждение {c.id}: поле group «{c.group}», а в groups.yml оно в «{', '.join(listed)}»")
            else:
                out.append(f"{ERR}утверждение {c.id}: поле group «{c.group}», но в groups.yml оно не перечислено")
        elif not c.group and listed:
            out.append(f"{ERR}утверждение {c.id}: в groups.yml оно в «{', '.join(listed)}», а поле group пусто")
        elif len(listed) > 1:
            out.append(f"{ERR}утверждение {c.id}: в groups.yml сразу в нескольких группах: {', '.join(listed)}")

    grouped = set(member_of)
    for c in claims.values():
        if not c.group and c.id not in grouped:
            out.append(f"{INFO}утверждение {c.id} без группы")
    return out


def publish_problems(root: Path) -> list[str]:
    out: list[str] = []
    claims = load_claims(root)
    for art in _articles(root):
        rel = str(art.relative_to(root))
        body = mask_code(split_frontmatter(art.read_text(encoding="utf-8"))[1])
        ids: list[str] = []
        for m in REF_RE.finditer(body):
            if m[1] not in ids:
                ids.append(m[1])
        for cid in ids:
            claim = claims.get(cid)
            if claim is None:
                out.append(f"{ERR}{UnknownClaim(rel, cid)}")
            elif not is_verified(claim):
                why = "не проверено" if claim.verified is None else "изменено после проверки"
                out.append(f"{ERR}{rel}: утверждение {cid} {why}")
    return out
