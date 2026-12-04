from dataclasses import replace
from pathlib import Path

from kb.independence import confirmations, group_summary, is_verified, mark_verified
from kb.model import Author, Claim, claim_hash, load_claim, write_claim


def make_claim(**kw) -> Claim:
    base = dict(
        id="yt-abc-001", source="yt-abc", speaker="tabunov", ref="12:30",
        quote="пример дословной цитаты", type="правило", questions=["q1"],
        conditions="", example="", group=None,
        statement="Первым делом проверяй спрос.", verified=None, verified_hash=None,
    )
    base.update(kw)
    return Claim(**base)


AUTHORS = {
    "tabunov": Author("tabunov", "Табунов", "tabunov-team", ""),
    "arman": Author("arman", "Арман", "tabunov-team", ""),
    "walling": Author("walling", "Уолling", "walling", ""),
}


def claims_by_speaker(*speakers: str) -> dict[str, Claim]:
    return {f"c{i}": make_claim(id=f"c{i}", speaker=s) for i, s in enumerate(speakers)}


def test_same_team_counts_once():
    claims = claims_by_speaker("tabunov", "arman", "walling")
    assert confirmations(list(claims), claims, AUTHORS) == 2


def test_viewer_not_counted():
    claims = claims_by_speaker("tabunov", "arman", "walling", "зритель")
    assert confirmations(list(claims), claims, AUTHORS) == 2


def test_unknown_and_unknown_slug_not_counted():
    claims = claims_by_speaker("walling", "неизвестно", "nobody")
    assert confirmations(list(claims), claims, AUTHORS) == 1


def test_owner_counts_as_own_group():
    claims = claims_by_speaker("tabunov", "owner")
    assert confirmations(list(claims), claims, AUTHORS) == 2


def test_owner_repeated_counts_once():
    claims = claims_by_speaker("owner", "owner", "tabunov")
    assert confirmations(list(claims), claims, AUTHORS) == 2


def test_guest_counts_as_own_group():
    claims = claims_by_speaker("tabunov", "гость:Иван", "гость:Иван", "гость:Мария")
    assert confirmations(list(claims), claims, AUTHORS) == 3


def test_guest_and_owner_distinct_from_authors():
    claims = claims_by_speaker("owner", "гость:Иван", "arman")
    assert confirmations(list(claims), claims, AUTHORS) == 3


def test_group_summary_lists_claims_and_authors_and_count():
    claims = claims_by_speaker("tabunov", "arman", "walling")
    text = group_summary("tabunov-team", claims, AUTHORS, {"tabunov-team": ["c0", "c1"]})
    assert "c0" in text and "c1" in text
    assert "c2" not in text
    assert "Табунов" in text and "Арман" in text
    assert "Подтверждают: 1" in text


def test_is_verified_false_after_edit(tmp_path: Path):
    write_claim(make_claim(), tmp_path)
    mark_verified("yt-abc-001", tmp_path, "2026-12-04")
    claim = load_claim(tmp_path / "claims" / "yt-abc" / "yt-abc-001.md")
    assert is_verified(claim)
    edited = replace(claim, statement="Другое утверждение.")
    assert not is_verified(edited)


def test_is_verified_false_when_not_marked():
    assert not is_verified(make_claim())


def test_mark_verified_writes_date_and_hash_preserving_fields(tmp_path: Path):
    original = make_claim(group="g1", conditions="только B2B")
    write_claim(original, tmp_path)
    mark_verified("yt-abc-001", tmp_path, "2026-12-04")
    claim = load_claim(tmp_path / "claims" / "yt-abc" / "yt-abc-001.md")
    assert claim.verified == "2026-12-04"
    assert claim.verified_hash == claim_hash(claim)
    assert replace(claim, verified=None, verified_hash=None) == original
