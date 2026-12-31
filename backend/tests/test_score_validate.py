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


@pytest.mark.parametrize("schema, arrays", [
    ("", set()), ('{"scores": {}}', set()),
    ('{"scores": {}, "matched_keywords": ["a"], "missing_keywords": {"tools": ["a"]}}', {"matched_keywords"}),
    # what the code asks for beside requirement_mapping counts as asked for, unless the schema has its own form
    ('{"requirement_mapping": [{"requirement": "x"}]}',
     {"requirement_mapping", "hard_blockers", "to_verify", "preference_notes"}),
    ('{"requirement_mapping": [{"requirement": "x"}], "hard_blockers": "one sentence"}',
     {"requirement_mapping", "to_verify", "preference_notes"}),
])
def test_only_what_was_asked_for_as_an_array_must_be_one(schema, arrays):
    assert set(V.list_keys(schema)) == arrays


def test_the_shipped_schema_asks_for_every_list():
    assert set(V.list_keys(FULL)) == {"requirement_mapping", "matched_keywords", "missing_keywords", "hard_blockers",
                                      "to_verify", "preference_notes"}
    with pytest.raises(V.ReplyInvalid, match="matched_keywords"):
        V.check({"scores": {"PM": 80}, "breakdown": PARTS, "matched_keywords": {"a": 1}}, ["PM"], "full", True, FULL)


def test_requirement_rows_in_the_users_own_form_are_kept():
    def rows(schema, value):
        return V.check({"scores": {"PM": 80}, "requirement_mapping": value}, ["PM"], "full", False, schema)["requirement_mapping"]
    assert rows('{"requirement_mapping": ["requirement: yes or no"]}', ["Python: yes", " ", {"requirement": "b"}]) == [
        {"requirement": "Python: yes"}, {"requirement": "b"}]
    assert rows('{"requirement_mapping": [{"requirement": "x"}]}', ["junk", {"requirement": "b"}]) == [{"requirement": "b"}]
    # described, not written out: read as the shipped form
    assert rows('{"requirement_mapping": [one object per requirement]}', ["junk", {"requirement": "b"}]) == [{"requirement": "b"}]
    assert rows('{"requirement_mapping": "one paragraph"}', "Most are met.") == "Most are met."


JSON_SCHEMA = ('{"type": "object", "properties": {"scores": {"type": "object"}, "requirement_mapping": {"type": "array", "items": '
               '{"type": "object", "properties": {"requirement": {"type": "string"}, "matched": {"type": "boolean"}}}}%s}}')
UNQUOTED = '{scores: {CV_NAMES_HERE}, best_cv: "CV_NAME", requirement_mapping: [{requirement, matched}], hard_blockers: "one sentence"}'


@pytest.mark.parametrize("schema, arrays, rows", [
    (UNQUOTED, {"requirement_mapping", "to_verify", "preference_notes"}, True),
    (UNQUOTED.replace('"one sentence"', "[string]"), {"requirement_mapping", "hard_blockers", "to_verify", "preference_notes"}, True),
    ("{'requirement_mapping': ['text'], 'hard_blockers': 'one sentence'}", {"requirement_mapping", "to_verify", "preference_notes"}, False),
    ("{requirement_mapping: [string], matched_keywords: [string]}",
     {"requirement_mapping", "matched_keywords", "hard_blockers", "to_verify", "preference_notes"}, False),
    ("{requirement_mapping: {skills: 0-20}}", {"hard_blockers", "to_verify", "preference_notes"}, False),
    (JSON_SCHEMA % "", {"requirement_mapping", "hard_blockers", "to_verify", "preference_notes"}, True),
    (JSON_SCHEMA % ', "hard_blockers": {"type": "string"}', {"requirement_mapping", "to_verify", "preference_notes"}, True),
    (JSON_SCHEMA % ', "hard_blockers": {"description": "x", "type": "array", "items": {"type": "string"}}',
     {"requirement_mapping", "hard_blockers", "to_verify", "preference_notes"}, True),
    ('{"requirement_mapping": {"items": {"type": "object"}, "type": "array"}}',
     {"requirement_mapping", "hard_blockers", "to_verify", "preference_notes"}, True),
    ('{"requirement_mapping": {"type": "array", "items": {"type": "string"}}}',
     {"requirement_mapping", "hard_blockers", "to_verify", "preference_notes"}, False),
    ('{"requirement_mapping": {"type": "string"}}', {"hard_blockers", "to_verify", "preference_notes"}, False),
])
def test_a_schema_may_be_written_in_another_notation(schema, arrays, rows):
    from backend.analyzer.scoring_context import report_addendum
    assert set(V.list_keys(schema)) == arrays and V.has_requirement_rows(schema) is rows
    added = report_addendum(schema)
    assert ('"status": "met"' in added) is rows and ("Each hard_blockers entry" in added) is ("hard_blockers" in arrays)


@pytest.mark.parametrize("schema", [UNQUOTED, JSON_SCHEMA % "", JSON_SCHEMA % ', "hard_blockers": {"type": "string"}'])
def test_a_custom_report_is_not_lost_over_a_field_the_code_added(schema):
    reply = {"scores": {"PM": 80}, "requirement_mapping": [{"requirement": "a"}], "hard_blockers": "No clearance."}
    assert V.check(reply, ["PM"], "full", False, schema)["hard_blockers"] == "No clearance."
    with pytest.raises(V.ReplyInvalid, match="requirement_mapping"):      # the user's own array
        V.check({**reply, "requirement_mapping": "Most are met."}, ["PM"], "full", False, schema)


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
