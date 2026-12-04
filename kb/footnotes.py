"""Сноски: определения `[^id]: …` генерируются из утверждений при сборке."""
from __future__ import annotations

import re

from kb.independence import GUEST_PREFIX, OWNER
from kb.model import Author, Claim, Source


class UnknownClaim(Exception):
    def __init__(self, article_path: str, claim_id: str):
        super().__init__(f"статья {article_path}: сноска [^{claim_id}] — утверждения нет")


def _date(iso: str | None) -> str | None:
    if not iso:
        return None
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", iso.strip())
    return f"{m[3]}.{m[2]}.{m[1]}" if m else iso


def _seconds(ref: str) -> int | None:
    ref = ref.strip()
    m = re.fullmatch(r"(?:t=)?(\d+)", ref)
    if m:
        return int(m[1])
    m = re.fullmatch(r"(?:(\d+):)?(\d{1,2}):(\d{2})", ref)
    if m:
        return int(m[1] or 0) * 3600 + int(m[2]) * 60 + int(m[3])
    return None


def _clock(sec: int) -> str:
    h, rest = divmod(sec, 3600)
    m, s = divmod(rest, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def _name(speaker: str, author: Author | None) -> str | None:
    if author is not None:
        return author.name
    if speaker.startswith(GUEST_PREFIX):
        return speaker[len(GUEST_PREFIX):].strip() or None
    if speaker == "зритель":
        return "зритель"
    return None


def footnote_text(claim: Claim, source: Source, author: Author | None) -> str:
    """Текст сноски без дословных цитат."""
    if claim.speaker == OWNER or source.type == "notes":
        return "Мой опыт"
    name = _name(claim.speaker, author)
    date = _date(source.date)
    ref = (claim.ref or "").strip()
    url = source.url

    def join(*parts: str | None) -> str:
        return ", ".join(p for p in parts if p)

    if source.type == "youtube":
        sec = _seconds(ref)
        head = join(name, source.title, date, _clock(sec) if sec is not None else None)
        if not url:
            return head
        link = f"{url}{'&' if '?' in url else '?'}t={sec}" if sec is not None else url
        return f"{head} — [смотреть]({link})"
    if source.type == "telegram":
        head = join(name, f"Telegram {source.title}".strip(), date)
        if not url:
            return head
        link = f"{url.rstrip('/')}/{ref}" if re.fullmatch(r"\d+", ref) else url
        return f"{head} — [пост]({link})"
    if source.type == "book":
        return join(name, f"*{source.title}*", ref)
    # web
    return join(name, f"[{source.title}]({url})" if url else source.title)


_FENCE = re.compile(r"^(```|~~~).*?^\1[^\n]*$", re.S | re.M)
_INLINE = re.compile(r"(`+)(?:(?!\1).)+?\1", re.S)
REF_RE = re.compile(r"\[\^([\w-]+)\](?!:)")
_DEF = re.compile(r"^\s{0,3}\[\^[\w-]+\]:", re.M)


def mask_code(text: str) -> str:
    blank = lambda m: re.sub(r"[^\n]", " ", m.group(0))
    return _INLINE.sub(blank, _FENCE.sub(blank, text))


def render_footnotes(article_md: str, article_path: str, claims: dict[str, Claim],
                     sources: dict[str, Source], authors: dict[str, Author]) -> str:
    masked = mask_code(article_md)
    if _DEF.search(masked):
        raise ValueError(f"статья {article_path}: определения сносок задавать нельзя — их генерирует сборка")
    ids: list[str] = []
    for m in REF_RE.finditer(masked):
        if m[1] not in ids:
            ids.append(m[1])
    if not ids:
        return article_md
    defs = []
    for cid in ids:
        claim = claims.get(cid)
        if claim is None:
            raise UnknownClaim(article_path, cid)
        source = sources.get(claim.source)
        if source is None:
            raise LookupError(f"статья {article_path}: сноска [^{cid}] — источника {claim.source} нет")
        defs.append(f"[^{cid}]: {footnote_text(claim, source, authors.get(claim.speaker))}")
    return article_md.rstrip("\n") + "\n\n" + "\n".join(defs) + "\n"
