"""Независимость авторов: сколько разных людей подтверждают утверждения; метка проверки."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from kb.model import Author, Claim, claim_hash, load_claims, write_claim

OWNER = "owner"
GUEST_PREFIX = "гость:"


def _group_of(speaker: str, authors: dict[str, Author]) -> str | None:
    """Группа говорящего; None для `зритель`, `неизвестно` и неизвестных slug."""
    if speaker == OWNER:
        return OWNER
    if speaker.startswith(GUEST_PREFIX) and speaker[len(GUEST_PREFIX):].strip():
        return speaker
    author = authors.get(speaker)
    return author.group if author else None


def confirmations(claim_ids: list[str], claims: dict[str, Claim], authors: dict[str, Author]) -> int:
    """Число разных групп среди говорящих утверждений."""
    groups = set()
    for cid in claim_ids:
        if cid not in claims:
            continue
        g = _group_of(claims[cid].speaker, authors)
        if g is not None:
            groups.add(g)
    return len(groups)


def _speaker_label(speaker: str, authors: dict[str, Author]) -> str:
    if speaker == OWNER:
        return "владелец"
    if speaker.startswith(GUEST_PREFIX) and speaker[len(GUEST_PREFIX):].strip():
        return f"{speaker[len(GUEST_PREFIX):].strip()} (гость)"
    author = authors.get(speaker)
    if author:
        return f"{author.name} ({author.group})"
    return f"{speaker} — не считается"


def group_summary(group_id: str, claims: dict[str, Claim], authors: dict[str, Author],
                  groups: dict[str, list[str]]) -> str:
    ids: list[str] = []
    for cid in [*groups.get(group_id, []), *(c.id for c in claims.values() if c.group == group_id)]:
        if cid not in ids and cid in claims:
            ids.append(cid)
    if not ids and group_id not in groups:
        raise LookupError(f"Группа {group_id} не найдена в claims/groups.yml.")
    speakers: list[str] = []
    for cid in ids:
        if claims[cid].speaker not in speakers:
            speakers.append(claims[cid].speaker)
    lines = [f"Группа: {group_id}", f"Утверждения ({len(ids)}):"]
    lines += [f"  {cid} [{claims[cid].speaker}]: {claims[cid].statement}" for cid in ids]
    labels = [_speaker_label(sp, authors) for sp in speakers]
    lines.append("Авторы: " + (", ".join(labels) or "нет"))
    lines.append(f"Подтверждают: {confirmations(ids, claims, authors)}")
    return "\n".join(lines)


def is_verified(claim: Claim) -> bool:
    return claim.verified is not None and claim.verified_hash == claim_hash(claim)


def mark_verified(claim_id: str, root: Path, today: str) -> None:
    claims = load_claims(root)
    if claim_id not in claims:
        raise LookupError(f"Утверждение {claim_id} не найдено.")
    claim = claims[claim_id]
    write_claim(replace(claim, verified=today, verified_hash=claim_hash(claim)), root)
