"""Термины глоссария: ссылки `[термин](../glossary.md)` в статьях становятся подсказками.

Сборка заменяет такую ссылку на `<abbr title="определение">термин</abbr>`; тема сайта
(`content.tooltips`) показывает определение во всплывающей подсказке. Термин в тексте
может стоять в другой форме («лидов» → «Лид»), поэтому ищется по общему началу слова.
Если термин не найден, ссылка остаётся как есть.
"""
from __future__ import annotations

import html
import re

from kb.footnotes import mask_code

_ENTRY = re.compile(r"^\*\*(.+?)\*\*\s+[—–-]\s+(.+?)\s*$", re.M)
_LINK = re.compile(r"\[([^\]\n]+)\]\((?:\.\./)?glossary\.md(?:#[^)\s]*)?\)")


def _plain(md: str) -> str:
    md = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", md)
    md = re.sub(r"(\*\*|__|\*|_|`)", "", md)
    return " ".join(md.split())


def load_terms(glossary_md: str) -> dict[str, str]:
    """Термин → определение простым текстом с заглавной буквы, в порядке глоссария."""
    out = {}
    for m in _ENTRY.finditer(glossary_md):
        d = _plain(m[2])
        out[m[1].strip()] = d[:1].upper() + d[1:]
    return out


def _common_prefix(a: str, b: str) -> int:
    n = 0
    for x, y in zip(a, b):
        if x != y:
            break
        n += 1
    return n


def match_term(text: str, terms: dict[str, str]) -> str | None:
    """Термин глоссария для слова из текста статьи или None."""
    t = text.casefold().strip()
    best: tuple[int, int, str] | None = None
    for term in terms:
        k = term.casefold()
        if t == k:
            return term
        n = _common_prefix(t, k)
        # нужное начало: короткий термин или слово целиком, иначе не меньше 4 букв
        need = min(4, len(t), len(k))
        if n < need or n < min(len(t), len(k)) * 0.6:
            continue
        cand = (n, -len(k), term)
        if best is None or cand > best:
            best = cand
    return best[2] if best else None


def render_terms(article_md: str, terms: dict[str, str]) -> str:
    """Ссылки на глоссарий → `<abbr title=…>`; код и ненайденные термины не трогаются."""
    if not terms:
        return article_md
    masked = mask_code(article_md)
    out: list[str] = []
    pos = 0
    for m in _LINK.finditer(masked):
        text = article_md[m.start(1):m.end(1)]
        term = match_term(text, terms)
        if term is None:
            continue
        title = html.escape(terms[term], quote=True)
        out.append(article_md[pos:m.start()])
        out.append(f'<abbr title="{title}">{text}</abbr>')
        pos = m.end()
    out.append(article_md[pos:])
    return "".join(out)
