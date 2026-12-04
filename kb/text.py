"""Проверка цитат: нормализация текста и поиск цитаты в исходнике."""
from __future__ import annotations

import re
from pathlib import Path

from kb.model import load_claims, load_sources

# разделитель файлов в склеенном raw: переживает normalize и не встречается в цитатах
FILE_SEP = ""

_TIME_LINK = re.compile(r"\[\d{1,2}(?::\d{2}){1,2}\]\(https?://[^)\s]*\)")
_QUOTES = set("«»„“”‟\"'`´‘’‚‹›′″")
_DASHES = set("-‐‑‒–—―−")
_SYMBOLS = set("%$€₽")
_SEPARATORS = set(".,…/")
_SPACES = set(" \u00a0\u2009\u202f")


def _inside_number(s: str, i: int) -> bool:
    """Пробел между разрядами: `1 000`, но не `2020 300`."""
    if not (i > 0 and s[i - 1].isdigit()):
        return False
    j = i
    while j > 0 and s[j - 1].isdigit():
        j -= 1
    if i - j > 3 or (j > 0 and s[j - 1] in ".,"):
        return False
    tail = s[i + 1:i + 5]
    return len(tail) >= 3 and tail[:3].isdigit() and not tail[3:4].isdigit()


def _normalize_map(s: str) -> tuple[str, list[int]]:
    """Нормализованная строка и для каждого её символа — индекс в исходной."""
    skip = [False] * len(s)
    for m in _TIME_LINK.finditer(s):
        for i in range(m.start(), m.end()):
            skip[i] = True
    out: list[str] = []
    idx: list[int] = []

    def put(ch: str, i: int) -> None:
        if ch == " " and (not out or out[-1] == " "):
            return
        out.append(ch)
        idx.append(i)

    for i, c in enumerate(s):
        if skip[i] or c in _QUOTES:
            continue
        if c == FILE_SEP:
            put(" ", i); put(c, i); put(" ", i)
        elif c in _SYMBOLS:
            put(" ", i); put(c, i); put(" ", i)
        elif c in _SEPARATORS:
            between_digits = 0 < i < len(s) - 1 and s[i - 1].isdigit() and s[i + 1].isdigit()
            if between_digits and c in ".,":
                put(".", i)  # 1,5 == 1.5
            else:
                put(" ", i)
        elif c in _SPACES and _inside_number(s, i):
            continue  # 1 000 == 1000
        elif c in _DASHES or c.isspace():
            put(" ", i)
        else:
            for ch in c.lower().replace("ё", "е"):
                if ch.isalnum():
                    put(ch, i)
    if out and out[-1] == " ":
        out.pop(); idx.pop()
    return "".join(out), idx


def normalize(s: str) -> str:
    return _normalize_map(s)[0]


def _locate(raw: str, quote: str) -> tuple[int, int, list[int]] | None:
    nq = normalize(quote.replace(FILE_SEP, " "))
    if not nq:
        return None
    nr, idx = _normalize_map(raw)
    start = nr.find(nq)
    while start != -1:
        end = start + len(nq)
        ok = (start == 0 or nr[start - 1] == " ") and (end == len(nr) or nr[end] == " ")
        # «10» не должно совпасть с «10 %», а «500» — с «$ 500»
        if ok and end + 1 < len(nr) and nr[end + 1] in _SYMBOLS and nq[-1] not in _SYMBOLS:
            ok = False
        if ok and start >= 2 and nr[start - 2] in _SYMBOLS and nq[0] not in _SYMBOLS:
            ok = False
        if ok:
            return start, end, idx
        start = nr.find(nq, start + 1)
    return None


def find_quote(raw: str, quote: str) -> int | None:
    """Позиция цитаты в нормализованном raw или None."""
    loc = _locate(raw, quote)
    return loc[0] if loc else None


def context_around(raw: str, quote: str, chars: int = 2000) -> str | None:
    """Фрагмент исходного raw: `chars` символов до и после цитаты."""
    loc = _locate(raw, quote)
    if loc is None:
        return None
    start, end, idx = loc
    a = max(0, idx[start] - chars)
    b = min(len(raw), idx[end - 1] + 1 + chars)
    return raw[a:b].replace(FILE_SEP, "\n\n---\n\n")


def read_raw(path: Path) -> str:
    """Файл или папка: все *.md по порядку имён, через разделитель файлов."""
    if path.is_dir():
        files = sorted(path.rglob("*.md"))
        return FILE_SEP.join(f.read_text(encoding="utf-8") for f in files)
    return path.read_text(encoding="utf-8")


def quote_problems(root: Path) -> list[str]:
    sources = load_sources(root / "sources.yml")
    cache: dict[str, str | None] = {}
    problems: list[str] = []
    for cid, claim in load_claims(root).items():
        src = sources.get(claim.source)
        if src is None:
            problems.append(f"{cid}: источник {claim.source} не найден в sources.yml")
            continue
        if src.id not in cache:
            p = root / src.raw_path
            cache[src.id] = read_raw(p) if p.exists() else None
        raw = cache[src.id]
        if raw is None:
            problems.append(f"{cid}: файл источника не найден: {src.raw_path}")
        elif find_quote(raw, claim.quote) is None:
            problems.append(f"{cid}: цитата не найдена в {src.raw_path}")
    return problems
