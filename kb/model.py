"""Модель данных: утверждения, источники, авторы; чтение/запись md с YAML-frontmatter."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any, Literal

import yaml


@dataclass
class Claim:
    id: str
    source: str
    speaker: str
    ref: str
    quote: str
    type: str
    questions: list[str] = field(default_factory=list)
    conditions: str = ""
    example: str = ""
    group: str | None = None
    statement: str = ""
    verified: str | None = None
    verified_hash: str | None = None


@dataclass
class Source:
    id: str
    type: Literal["youtube", "telegram", "book", "web", "notes"]
    url: str | None
    title: str
    date: str | None
    raw_path: str


@dataclass
class Author:
    slug: str
    name: str
    group: str
    about: str


def split_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    """Разбирает `---\\n<yaml>\\n---\\n\\n<тело>`; без frontmatter — ({}, text)."""
    if not text.startswith("---\n"):
        return {}, text
    end = text.find("\n---", 4)
    if end == -1:
        return {}, text
    meta = yaml.safe_load(text[4:end]) or {}
    body = text[end + 4:].lstrip("\n")
    return meta, body.rstrip("\n")


def dump_frontmatter(meta: dict[str, Any], body: str) -> str:
    y = yaml.safe_dump(meta, allow_unicode=True, sort_keys=False, width=1000)
    return f"---\n{y}---\n\n{body}\n"


_BODY_FIELD = "statement"


def load_claim(path: Path) -> Claim:
    meta, body = split_frontmatter(path.read_text(encoding="utf-8"))
    meta[_BODY_FIELD] = body
    names = {f.name for f in fields(Claim)}
    return Claim(**{k: v for k, v in meta.items() if k in names})


def write_claim(claim: Claim, root: Path) -> Path:
    path = root / "claims" / claim.source / f"{claim.id}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    meta = {f.name: getattr(claim, f.name) for f in fields(Claim) if f.name != _BODY_FIELD}
    path.write_text(dump_frontmatter(meta, claim.statement), encoding="utf-8")
    return path


def load_claims(root: Path) -> dict[str, Claim]:
    out: dict[str, Claim] = {}
    for p in sorted((root / "claims").glob("*/*.md")):
        c = load_claim(p)
        out[c.id] = c
    return out


_CITATION_FIELDS = ("source", "speaker", "ref")


def load_citations(path: Path) -> dict[str, Claim]:
    """citations.yml: данные для сносок без цитат и текста утверждений."""
    data = _load_yaml(path) or {}
    return {cid: Claim(id=cid, quote="", type="", **{k: str(d.get(k) or "") for k in _CITATION_FIELDS})
            for cid, d in data.items()}


def write_citations(claims: list[Claim], path: Path) -> None:
    data = {c.id: {k: getattr(c, k) for k in _CITATION_FIELDS} for c in sorted(claims, key=lambda c: c.id)}
    head = "# Генерирует `kb build`: источник, говорящий и место для сносок. Руками не править.\n"
    path.write_text(head + yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")


def _load_yaml(path: Path) -> Any:
    if not path.exists():
        return None
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def load_sources(path: Path) -> dict[str, Source]:
    data = _load_yaml(path) or {}
    return {
        sid: Source(
            id=sid,
            type=d["type"],
            url=d.get("url"),
            title=d.get("title", ""),
            date=str(d["date"]) if d.get("date") is not None else None,
            raw_path=d["raw_path"],
        )
        for sid, d in data.items()
    }


def load_authors(dir: Path) -> dict[str, Author]:
    out: dict[str, Author] = {}
    for p in sorted(dir.glob("*.md")):
        meta, body = split_frontmatter(p.read_text(encoding="utf-8"))
        out[p.stem] = Author(
            slug=p.stem,
            name=meta.get("name", p.stem),
            group=meta.get("group", p.stem),
            about=body,
        )
    return out


def _group_entries(path: Path) -> dict[str, tuple[list[str], list[str]]]:
    data = _load_yaml(path) or {}
    out: dict[str, tuple[list[str], list[str]]] = {}
    for gid, v in data.items():
        if isinstance(v, list):
            out[gid] = (list(v), [])
        else:
            v = v or {}
            out[gid] = (list(v.get("claims") or []), list(v.get("disputes") or []))
    return out


def load_groups(path: Path) -> dict[str, list[str]]:
    """group_id -> id утверждений. Принимает `{claims, disputes}` или просто список."""
    return {g: c for g, (c, _) in _group_entries(path).items()}


def load_disputes(path: Path) -> dict[str, list[str]]:
    """group_id -> group_id групп, с которыми есть спор."""
    return {g: d for g, (_, d) in _group_entries(path).items()}


def claim_hash(claim: Claim) -> str:
    parts = [claim.statement, claim.quote, claim.ref, claim.speaker, claim.source]
    return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()[:12]
