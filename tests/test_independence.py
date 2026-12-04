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
    "walling": Author("walling", "Уоллинг", "walling", ""),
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


def test_group_summary_lists_speakers_and_counts_three():
    claims = {
        "p1": make_claim(id="p1", speaker="tabunov", statement="Первое."),
        "p2": make_claim(id="p2", speaker="walling", statement="Второе."),
        "p3": make_claim(id="p3", speaker="гость:Иван", statement="Третье."),
        "p4": make_claim(id="p4", speaker="зритель", statement="Четвёртое."),
        "x1": make_claim(id="x1", speaker="arman", statement="Чужое."),
    }
    groups = {"pricing": ["p1", "p2", "p3", "p4"]}
    text = group_summary("pricing", claims, AUTHORS, groups)
    assert "Первое." in text and "Четвёртое." in text
    assert "Чужое." not in text
    assert "Табунов (tabunov-team)" in text
    assert "Уоллинг (walling)" in text
    assert "Иван (гость)" in text
    assert "зритель — не считается" in text
    assert "Подтверждают: 3" in text


def test_group_summary_owner_shown_as_owner():
    claims = {"o1": make_claim(id="o1", speaker="owner")}
    text = group_summary("pricing", claims, AUTHORS, {"pricing": ["o1"]})
    assert "владелец" in text
    assert "Подтверждают: 1" in text


def test_group_summary_unknown_group_raises():
    import pytest
    with pytest.raises(LookupError, match="pricing"):
        group_summary("pricing", {}, AUTHORS, {})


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


def test_cli_group_unknown_id_is_russian_error(tmp_path: Path, capsys):
    from kb.cli import main
    assert main(["--root", str(tmp_path), "group", "nope"]) == 1
    assert "nope" in capsys.readouterr().err


def test_cli_group_prints_summary(tmp_path: Path, capsys):
    from kb.cli import main
    write_claim(make_claim(id="p1", speaker="tabunov"), tmp_path)
    (tmp_path / "claims" / "groups.yml").write_text("pricing: {claims: [p1]}\n", encoding="utf-8")
    assert main(["--root", str(tmp_path), "group", "pricing"]) == 0
    assert "Подтверждают: 0" in capsys.readouterr().out
