"""Checking a scoring reply (backend/analyzer/score_validate.py)."""
import pytest

from backend.analyzer import score_validate as V
from backend.seed import DEFAULT_SETTINGS

FULL = DEFAULT_SETTINGS["scoring_output_full"][0]
PARTS = {"skills": 18, "experience": 16, "domain": 14, "role": 16, "requirements": 16}      # 80


def _problems(result, labels=("PM",), depth="light", standard=True):
    with pytest.raises(V.ReplyInvalid) as e:
        V.check(result, labels, depth, standard)
    return "; ".join(e.value.problems)


def test_only_the_five_default_categories_make_a_standard_schema():
    assert V.is_standard(FULL)
    assert not V.is_standard("")
    assert not V.is_standard('{"scores": {}}')
    assert not V.is_standard(FULL.replace('"role": 0-20', '"culture": 0-20'))
    assert not V.is_standard(FULL.replace('"role": 0-20, ', ""))
    assert not V.is_standard(FULL.replace('"skills": 0-20', '"skills": 0-40'))      # the user's own weights


@pytest.mark.parametrize("scores, why", [
    ({"PM": 101}, "outside 0-100"), ({"PM": -1}, "outside 0-100"), ({"PM": "80"}, "not a number"),
    ({"PM": True}, "not a number"), ({"PM": float("nan")}, "not a number"), ({"PM": float("inf")}, "not a number"),
    ({"PM": None}, "not a number"), ({"PM": 72.5}, "not a whole number"), ({"Other": 80}, '"PM" is missing'),
    ({"PM": 80, "Made up": 90}, "not one of the résumés"),
])
def test_bad_scores(scores, why):
    assert why in _problems({"scores": scores})


def test_problems_never_quote_the_reply():
    text = _problems({"scores": {"SECRET RESUME LINE": 80}})
    assert "SECRET" not in text


def test_a_missing_resume_fails_the_whole_reply():
    assert 'the score of "TPM" is missing' in _problems({"scores": {"PM": 80}}, ("PM", "TPM"))


def test_a_custom_schema_may_answer_fractions_and_skips_the_sum():
    out = V.check({"scores": {"PM": 72.5}, "breakdown": {"craft": 3}}, ["PM"], "full", False)
    assert out["scores"] == {"PM": 72.5} and out["breakdown"] == {"craft": 3}


def test_a_label_may_differ_in_case_and_spacing_only():
    assert V.check({"scores": {" pm –  platform": 80.0}}, ["PM – Platform"], "light", True)["scores"] == {"PM – Platform": 80}
    assert "not one of" in _problems({"scores": {"pm": 80}}, ("PM", "Pm"))      # ambiguous


def test_ties_and_a_wrong_best_are_settled_the_same_way_every_time():
    labels = ["A", "B", "C"]
    tied = {"C": 80, "B": 80, "A": 70}
    assert V.check({"scores": tied, "best_cv": "C"}, labels, "light", True)["best_cv"] == "C"
    assert V.check({"scores": tied, "best_cv": "A"}, labels, "light", True)["best_cv"] == "B"      # first in the prompt's order
    out = V.check({"scores": {"A": 70, "B": 80, "C": 10}, "best_cv": "A"}, labels, "light", True)
    assert out["best_cv"] == "B" and "corrected" in out["_notes"][0]
    assert V.check({"scores": {"A": 1, "B": 2, "C": 3}, "best_cv": "Z"}, labels, "light", True)["_notes"]


@pytest.mark.parametrize("breakdown, why", [
    (None, "missing"), ({**PARTS, "skills": 17}, "adds up to 79, not to the best résumé's score of 80"),
    ({**PARTS, "skills": 21}, '"breakdown.skills" is not a whole number'), ({**PARTS, "role": 16.5}, "breakdown.role"),
    ({k: v for k, v in PARTS.items() if k != "role"}, "breakdown.role"), ({**PARTS, "extra": 0}, "fields other than"),
])
def test_the_breakdown_must_add_up_to_the_best_score(breakdown, why):
    assert why in _problems({"scores": {"PM": 80, "B": 60}, "best_cv": "PM", "breakdown": breakdown}, ("PM", "B"), "full")


def test_the_breakdown_belongs_to_the_real_best():
    """The model named the lower résumé best and broke that one down: the sum check catches it."""
    assert "adds up to 80" in _problems({"scores": {"A": 80, "B": 90}, "best_cv": "A", "breakdown": PARTS}, ("A", "B"), "full")


def test_report_lists_must_be_lists():
    base = {"scores": {"PM": 80}, "breakdown": PARTS}
    assert '"hard_blockers" is not a list' in _problems({**base, "hard_blockers": "none"}, depth="full")
    assert V.check({**base, "hard_blockers": None}, ["PM"], "full", True)["hard_blockers"] == []


def test_a_status_decides_matched_and_an_unreadable_one_is_unverified():
    rows = V.check({"scores": {"PM": 80}, "breakdown": PARTS, "requirement_mapping": [
        {"requirement": "a", "status": "met", "matched": False, "classification": "Required"},
        {"requirement": "b", "status": "not met", "matched": True},
        {"requirement": "c", "status": "who knows", "classification": "vibes"},
        {"requirement": "d", "status": None}, {"requirement": "legacy", "matched": False}, "junk",
    ]}, ["PM"], "full", True)["requirement_mapping"]
    assert [r.get("status") for r in rows] == ["met", "not_met", "unverified", "unverified", None]
    assert [r["matched"] for r in rows] == [True, False, False, False, False]
    assert rows[0]["classification"] == "required" and "classification" not in rows[2]
    assert rows[4] == {"requirement": "legacy", "matched": False}


def test_nan_is_not_json():
    import json
    from backend.analyzer.model_json import parse_model_json
    with pytest.raises(json.JSONDecodeError):
        parse_model_json('{"scores": {"PM": NaN}}')
