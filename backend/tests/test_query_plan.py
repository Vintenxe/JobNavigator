"""The terms and queries of one keyword search (scraper/query_plan.py). The parse and normalize
cases are shared with the browser's parser: fixtures/search_terms.json."""
import json
from pathlib import Path

import pytest

from backend.models.db import Search
from backend.scraper import query_plan as qp
from backend.scraper.search_modes import config_error
from backend.scraper.targets import search_key

CASES = json.loads((Path(__file__).parent / "fixtures" / "search_terms.json").read_text(encoding="utf-8"))


def _named(cases):
    return [pytest.param(c, id=c["name"]) for c in cases]


def _search(**kw):
    kw.setdefault("search_mode", "keyword")
    kw.setdefault("sources", ["indeed", "linkedin"])
    return Search(name="S", **kw)


def _terms(*names):
    return [{"term": n, "enabled": True} for n in names]


@pytest.mark.parametrize("case", _named(CASES["parse"]))
def test_typed_text(case):
    assert qp.parse_terms(case["input"]) == case["terms"]


@pytest.mark.parametrize("case", _named(CASES["normalize"]))
def test_stored_list(case):
    assert qp.normalize_terms(case["input"]) == case["terms"]
    assert qp.normalize_terms(case["terms"]) == case["terms"], "storing it again changes nothing"


@pytest.mark.parametrize("case", _named(CASES["errors"]))
def test_refused_list(case):
    with pytest.raises(qp.TermError) as e:
        qp.normalize_terms(case["input"])
    assert e.value.code == case["code"]


def test_the_limits_in_the_shared_cases_are_the_real_ones():
    assert CASES["limits"] == {"terms": qp.MAX_TERMS, "characters": qp.MAX_TERM_CHARS, "queries": qp.MAX_QUERIES}


def test_a_stored_single_term_is_one_query_whatever_it_holds():
    text = '"network engineer", OR (sysadmin AND linux)\nx'
    plan = qp.expand(_search(search_term=text, job_type="contract"))
    assert plan.queries == [qp.Query(text, "contract", ("indeed", "linkedin"))]
    assert not plan.grouped and plan.notes == []
    assert qp.expand(_search()).queries == [qp.Query("", "fulltime", ("indeed", "linkedin"))]


def test_the_list_wins_and_disabled_terms_are_left_out():
    s = _search(search_term="old", search_terms=[{"term": "a", "enabled": False}] + _terms("b", "c"))
    assert [q.term for q in qp.expand(s).queries] == ["b", "c"]
    assert qp.primary_term(s.search_terms) == "b"
    assert qp.primary_term([{"term": "a", "enabled": False}]) == "a"


def test_only_keyword_searches_read_the_list():
    s = _search(search_mode="freehire", search_term="x", search_terms=_terms("a", "b"))
    assert qp.effective_terms(s) == ["x"]


def test_a_board_that_ignores_the_type_is_asked_once_per_term():
    s = _search(sources=["linkedin", "indeed", "direct", "naukri"], search_terms=_terms("a", "b"),
                job_types=["fulltime", "contract", "internship"])
    plan = qp.expand(s)
    assert [(q.term, q.job_type, q.sources) for q in plan.queries] == [
        ("a", "fulltime", ("linkedin", "indeed", "naukri")), ("b", "fulltime", ("linkedin", "indeed", "naukri")),
        ("a", "contract", ("indeed",)), ("b", "contract", ("indeed",)),
        ("a", "internship", ("indeed", "naukri")), ("b", "internship", ("indeed", "naukri"))]
    assert plan.queries[0].type_on("linkedin") is None and plan.queries[0].type_on("indeed") == "fulltime"
    assert len(plan.notes) == 1 and plan.notes[0].startswith("LinkedIn and Naukri do not filter")
    assert "unverified" in plan.notes[0]


def test_a_board_that_ignores_the_type_alone_makes_one_query():
    plan = qp.expand(_search(sources=["linkedin"], search_term="a", job_types=["fulltime", "contract"]))
    assert len(plan.queries) == 1 and "LinkedIn does not filter" in plan.notes[0]


def test_google_gets_each_type_as_words_and_its_results_stay_unverified():
    plan = qp.expand(_search(sources=["google"], search_term="a", job_types=["fulltime", "contract"]))
    assert len(plan.queries) == 2 and "words in the query" in plan.notes[0]


def test_one_run_makes_at_most_60_queries_and_says_so():
    s = _search(sources=["indeed"], search_terms=_terms(*(f"t{i}" for i in range(25))), job_types=list(qp.JOB_TYPES))
    plan = qp.expand(s)
    assert len(plan.queries) == qp.MAX_QUERIES
    assert {q.term for q in plan.queries} == {f"t{i}" for i in range(25)}, "every term is asked at least once"
    assert "first 60 of 100" in plan.notes[-1]


def test_a_search_with_every_term_off_cannot_run():
    s = _search(search_term="a", search_terms=[{"term": "a", "enabled": False}])
    assert qp.expand(s).queries == []
    assert "turned off" in config_error(s)
    s.search_terms = _terms("a")
    assert config_error(s) is None


def test_the_key_of_a_one_query_search_has_not_changed():
    s = _search(sources=["linkedin", "indeed", "direct"], search_term=" Network  Engineer", location="Austin, TX",
                is_remote=True)
    assert search_key(s) == ("keyword", ("indeed", "linkedin"), "network engineer", "austin, tx", "usa", "fulltime", True)
    listed = _search(sources=["indeed", "linkedin"], search_term="x", search_terms=_terms("network engineer"),
                     location="Austin, TX", is_remote=True, job_types=["fulltime"])
    assert search_key(listed) == search_key(s)


def test_groups_that_differ_in_a_later_term_have_their_own_keys():
    import uuid
    a, b = (_search(id=uuid.uuid4(), search_terms=_terms("x", t)) for t in ("y", "z"))
    assert search_key(a) == ("keyword", "own", str(a.id)) != search_key(b)


@pytest.mark.parametrize("value", [["w2"], "contract", [1], {"a": 1}])
def test_unknown_employment_types_are_refused(value):
    with pytest.raises(ValueError, match="fulltime, contract"):
        qp.normalize_job_types(value)


def test_employment_types_keep_their_order_without_repeats():
    assert qp.normalize_job_types(["contract", "fulltime", "contract"]) == ["contract", "fulltime"]
    assert qp.normalize_job_types([]) is None and qp.normalize_job_types(None) is None


@pytest.mark.parametrize("normalize,good,bad", [
    (qp.normalize_group_budget, [1, 5000, None], [0, 5001, -1, True, "10", 1.5]),
    (qp.normalize_priority, [0, 999, None], [-1, 1000, False, "1"]),
    (qp.normalize_category, ["Core", None], ["x" * 61, "a\nb", 5]),
])
def test_the_other_fields_have_bounds(normalize, good, bad):
    for value in good:
        assert normalize(value) == value
    for value in bad:
        with pytest.raises(ValueError):
            normalize(value)
    assert qp.normalize_category("  ") is None


def test_the_board_table_agrees_with_the_installed_jobspy():
    """A jobspy upgrade that adds or drops a filter must change JOB_TYPE_FILTERS."""
    import inspect
    from importlib import import_module
    from jobspy import SCRAPER_MAPPING
    from backend.scraper.search_modes import JOBSPY_BOARDS
    assert set(qp.JOB_TYPE_FILTERS) == set(JOBSPY_BOARDS) - {"direct"}
    for site, scraper in SCRAPER_MAPPING.items():
        board = site.value
        if board not in qp.JOB_TYPE_FILTERS:
            continue
        source = inspect.getsource(scraper)
        if board == "google":
            assert "job_type_mapping[self.scraper_input.job_type]" in source
        elif board == "linkedin":
            assert "job_type" not in inspect.getsource(scraper._search_params)
        elif board == "naukri":
            assert "JobType.INTERNSHIP" in source and "job_type_codes" not in source
        else:
            codes = import_module(scraper.__module__ + ".constant").job_type_codes
            taken = {t.value for t in codes} & set(qp.JOB_TYPES)
            if board == "zip_recruiter":
                assert "JobType.INTERNSHIP" in source
                taken.add("internship")
            assert taken == qp.JOB_TYPE_FILTERS[board], board
