"""The résumé's sections: order, labels, hidden and custom ones, and who gets to see them.

A résumé without layout keys gives exactly the scoring text it gave before they existed."""
import copy
import json
from pathlib import Path

import pytest

from backend import resume_document as rd
from backend.analyzer.cv_scorer import _flatten_resume

FIXTURES = Path(__file__).parent / "fixtures"
LAYOUT = json.loads((FIXTURES / "resume_layout.json").read_text(encoding="utf-8"))["cases"]
GOLDEN = json.loads((FIXTURES / "resume_golden.json").read_text(encoding="utf-8"))
CERTS, SECRET = "custom:certs0001", "custom:secret001"


def document(**over):
    """A résumé with skills first, two custom sections and two hidden sections."""
    doc = copy.deepcopy(GOLDEN["documents"]["full"])
    doc["experience"][0]["suggested_bullets"] = ["SUGGESTED-ONLY"]
    doc["custom_sections"] = [
        {"id": CERTS, "title": "Certifications", "items": [
            {"id": "a", "type": "entry", "title": "Cloud Practitioner", "subtitle": "Example Cloud", "date": "2023",
             "location": "Online", "description": "Renewed twice", "bullets": ["Score **920**", "  "]},
            {"id": "b", "type": "bullets", "bullets": ["First-aid certificate"]},
            {"id": "c", "type": "text", "text": "A closing note"}]},
        {"id": SECRET, "title": "HIDDEN-TITLE", "items": [{"id": "x", "type": "text", "text": "HIDDEN-BODY"}]}]
    doc["section_layout"] = [{"id": "skills", "label": "Core skills"}, {"id": "experience"}, {"id": CERTS},
                             {"id": "summary"}, {"id": "education", "hidden": True, "label": "HIDDEN-LABEL"},
                             {"id": SECRET, "hidden": True}]
    return {**doc, "_score": {"Tailored": 70}, "future_key": {"kept": [1, 2]}, **over}


# ── resolving a layout ───────────────────────────────────────────────────────

@pytest.mark.parametrize("case", LAYOUT, ids=[c["name"] for c in LAYOUT])
def test_layout_fixture(case):
    before = copy.deepcopy(case["data"])
    got = rd.iter_sections(case["data"], include_hidden=True)
    assert [{k: s[k] for k in ("id", "kind", "label", "hidden")} for s in got] == case["expected"]
    assert [s["id"] for s in rd.iter_sections(case["data"])] == [e["id"] for e in case["expected"] if not e["hidden"]]
    assert case["data"] == before


@pytest.mark.parametrize("data", [None, [], "text", 5])
def test_anything_but_an_object_reads_as_an_empty_document(data):
    assert [s["id"] for s in rd.iter_sections(data)] == [k for k, _ in rd.BUILTIN_SECTIONS]
    assert rd.visible_document(data) == {}
    assert rd.flatten(data) == ""


def test_new_ids_are_valid():
    assert rd.CUSTOM_ID_RE.fullmatch(rd.new_section_id())
    assert rd.ITEM_ID_RE.fullmatch(rd.new_item_id())
    assert rd.new_section_id() != rd.new_section_id()


# ── what may leave the app ───────────────────────────────────────────────────

def test_visible_document_holds_nothing_hidden_or_unconfirmed():
    doc = document()
    before = copy.deepcopy(doc)
    out = rd.visible_document(doc)
    text = json.dumps(out)
    for secret in ("HIDDEN", "SUGGESTED", "University of Porto", "_score", SECRET):
        assert secret not in text
    assert doc == before
    assert out["future_key"] == {"kept": [1, 2]}
    assert out["experience"][0]["bullets"] == doc["experience"][0]["bullets"]
    # The copy resolves to the same visible sections, and education stays hidden in it.
    assert [(s["id"], s["label"]) for s in rd.iter_sections(out)] == [(s["id"], s["label"]) for s in rd.iter_sections(doc)]


def test_visible_document_of_a_legacy_resume_is_the_resume():
    for doc in GOLDEN["documents"].values():
        assert rd.visible_document(doc) == doc
        assert list(rd.visible_document(doc)) == list(doc)


def test_visible_document_survives_malformed_rows():
    out = rd.visible_document({"section_layout": [{"id": "skills", "hidden": True}, {"id": ["x"]}, None],
                               "custom_sections": [{"id": {}}, "x"], "skills": {"a": "b"}})
    assert out["skills"] == {}


# ── normalising ──────────────────────────────────────────────────────────────

@pytest.mark.parametrize("entry,date", [({"date": "2020"}, "2020"), ({"dates": "2019"}, "2019"),
                                        ({"date": "2020", "dates": "2019"}, "2020"), ({"date": "", "dates": "2019"}, "2019"),
                                        ({"date": None}, "")])
def test_a_role_date_is_under_both_keys(entry, date):
    row = rd.normalize({"experience": [{"title": "PM", **entry}]})["experience"][0]
    assert row["date"] == row["dates"] == date


@pytest.mark.parametrize("skills,expected", [
    ({"Tools": "Jira"}, {"Tools": "Jira"}),
    ({"Tools": ["Jira", "SQL"]}, {"Tools": "Jira, SQL"}),
    ([{"category": "Tools", "items": ["Jira", "SQL"]}], {"Tools": "Jira, SQL"}),
    ([{"category": "Tools", "items": "Jira"}, {"category": "Tools", "items": "SQL"}], {"Tools": "Jira, SQL"}),
    (["Go", "SQL"], {"": "Go, SQL"}),
    ({"": ""}, {}), (None, {}), ("Go", {}),
])
def test_skill_shapes(skills, expected):
    assert rd.normalize({"skills": skills})["skills"] == expected


def test_a_section_with_only_blank_entries_is_empty():
    out = rd.normalize({"summary": "  \n", "experience": [{"title": "", "bullets": [""]}, None], "projects": [{}]})
    assert out["summary"] == "" and out["experience"] == [] and out["projects"] == []


def test_printable_marks_the_first_section_that_prints():
    _, sections = rd.printable({"summary": "x", "experience": [{}], "section_layout": [{"id": "experience"}]})
    assert [(s["id"], s["first"]) for s in sections][:2] == [("experience", False), ("summary", True)]
    _, sections = rd.printable(document(custom_sections=[{"id": CERTS, "title": "Empty", "items": [
        {"id": "a", "type": "text", "text": " "}, {"id": "b", "type": "bullets", "bullets": [""]},
        {"id": "c", "type": "video", "text": "unknown type"}]}]))
    assert CERTS not in [s["id"] for s in sections]


# ── text for a model ─────────────────────────────────────────────────────────

@pytest.mark.parametrize("name", GOLDEN["documents"])
def test_flatten_is_unchanged_without_a_layout(name):
    assert _flatten_resume(GOLDEN["documents"][name]) == GOLDEN["flat"][name]


def test_flatten_follows_order_labels_and_visibility():
    text = _flatten_resume(document())
    marks = ["## Core skills", "## Experience", "## Certifications", "## Summary", "## Projects", "## Publications"]
    assert [line for line in text.splitlines() if line.startswith("## ")] == marks
    assert "Cloud Practitioner — Example Cloud (2023) — Online\nRenewed twice\n- Score **920**\n- First-aid certificate\nA closing note" in text
    for secret in ("HIDDEN", "SUGGESTED", "University of Porto", "Tailored"):
        assert secret not in text


def test_flatten_without_contact_leaves_out_the_header():
    doc = {"header": {"name": "Dana", "email": "dana@example.com"}, "summary": "S"}
    assert _flatten_resume(doc) == "Dana\ndana@example.com\n## Summary\nS"
    assert _flatten_resume(doc, contact=False) == "## Summary\nS"


def test_flatten_reads_numbers_where_text_belongs():
    assert "2018" in _flatten_resume({"education": [{"degree": "BS", "school": "X", "location": "Y", "year": 2018}]})


# ── checks ───────────────────────────────────────────────────────────────────

def test_a_sound_document_passes():
    assert rd.validate_layout(document()) == []
    assert rd.validate_layout({}) == [] and rd.validate_layout({"section_layout": None, "custom_sections": None}) == []


def _items(n):
    return [{"id": str(i), "type": "text", "text": "x"} for i in range(n)]


@pytest.mark.parametrize("data,message", [
    ({"section_layout": {"id": "skills"}}, "section_layout must be a list"),
    ({"section_layout": [{"id": "skills"}, {"id": "skills"}]}, "listed twice"),
    ({"section_layout": [{"id": "header"}]}, "row 1: id must be a section name"),
    ({"section_layout": [{"id": "skills", "hidden": "yes"}]}, "hidden must be true or false"),
    ({"section_layout": [{"id": "skills", "label": 3}]}, "label must be text"),
    ({"section_layout": [{"id": "skills", "label": "x" * 121}]}, "limited to 120 characters"),
    ({"section_layout": [{"id": "skills", "label": "a\nb"}]}, "one line"),
    ({"section_layout": [{"id": f"custom:{i:08d}"} for i in range(101)]}, "100 at most"),
    ({"custom_sections": "x"}, "custom_sections must be a list"),
    ({"custom_sections": [{"id": f"custom:{i:08d}", "title": "t"} for i in range(31)]}, "30 at most"),
    ({"custom_sections": [{"id": CERTS}, {"id": CERTS}]}, "used twice"),
    ({"custom_sections": [{"id": "certs"}]}, "id must be custom:"),
    ({"custom_sections": [{"id": CERTS, "title": ["x"]}]}, "title must be text"),
    ({"custom_sections": [{"id": CERTS, "items": {}}]}, "items must be a list"),
    ({"custom_sections": [{"id": CERTS, "items": _items(201)}]}, "200 at most"),
    ({"custom_sections": [{"id": CERTS, "items": [{"id": "a", "type": "text"}, {"id": "a", "type": "text"}]}]}, "used twice"),
    ({"custom_sections": [{"id": CERTS, "items": [{"id": "<b>", "type": "text"}]}]}, "id must be 1 to 80"),
    ({"custom_sections": [{"id": CERTS, "items": [{"id": "a", "type": "html"}]}]}, "type must be text, bullets or entry"),
    ({"custom_sections": [{"id": CERTS, "items": [{"id": "a", "type": "text", "text": "x" * 20_001}]}]}, "limited to 20000"),
    ({"custom_sections": [{"id": CERTS, "items": [{"id": "a", "type": "entry", "date": 2020}]}]}, "date must be text"),
    ({"custom_sections": [{"id": CERTS, "items": [{"id": "a", "type": "bullets", "bullets": ["x", 1]}]}]}, "list of text"),
    ({"custom_sections": [{"id": CERTS, "items": [{"id": "a", "type": "bullets", "bullets": ["x"] * 201}]}]}, "200 at most"),
])
def test_a_malformed_layout_is_named(data, message):
    errors = rd.validate_layout(data)
    assert len(errors) == 1 and message in errors[0], errors


def test_missing_ids_are_given_and_wrong_ones_are_not_hidden():
    doc = {"custom_sections": [{"title": "Awards", "items": [{"type": "text", "text": "x"}, {"id": "", "type": "text"}]}]}
    out = rd.with_ids(doc)
    assert "id" not in doc["custom_sections"][0]
    assert rd.validate_layout(out) == []
    assert len({i["id"] for i in out["custom_sections"][0]["items"]}) == 2
    assert rd.with_ids(document()) == document()
    assert rd.validate_layout(rd.with_ids({"custom_sections": [{"id": "bad"}]}))


@pytest.mark.parametrize("value", [3.5, True, 7])
@pytest.mark.parametrize("key", ["experience", "skills", "education", "projects", "publications"])
def test_a_number_in_place_of_a_section_is_left_out(key, value):
    from backend.resume_document import flatten
    assert flatten({"summary": "Kept", key: value}) == "## Summary\nKept"
