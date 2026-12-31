"""How the check of a tailored text does over whole résumés: every invention of the table is
caught, and at least nine of ten honest rewordings stay. The rows are in tailor_claims_cases.py."""
import pytest

from backend.analyzer.tailor_merge import merge_tailored
from backend.tests.tailor_claims_cases import HONEST, INVENTED, NOT_KEPT


def _rows(table):
    for name, (base, title, posting, rows) in table.items():
        for where, text, *own in rows:
            yield pytest.param(base, where, text, own[0] if own else title, posting, id=f"{name}: {text[:70]}")


def _review(base, where, text, title, posting):
    if where == "summary":
        reply = {"summary": text}
    else:
        role = base["experience"][where[0]]
        bullets = [text if n == where[1] else b for n, b in enumerate(role["bullets"])]
        # the other roles come back as they are, so that two at one company stay apart
        reply = {"experience": [{**r, "bullets": bullets} if r is role else r for r in base["experience"]]}
    data, review = merge_tailored(base, reply, posting=posting, job_title=title)
    has = data["summary"] if where == "summary" else data["experience"][where[0]]["bullets"][where[1]]
    assert (has == text) is (review == [])      # a text that is not used is always listed, and no other one
    return review


@pytest.mark.parametrize("base,where,text,title,posting", _rows(INVENTED))
def test_an_invention_is_caught(base, where, text, title, posting):
    assert _review(base, where, text, title, posting)


@pytest.mark.parametrize("base,where,text,title,posting", _rows(HONEST))
def test_an_honest_rewording_stays(base, where, text, title, posting):
    review = _review(base, where, text, title, posting)
    assert [r["reason"] for r in review] == [] or text in NOT_KEPT


def test_the_rate_of_honest_rewordings():
    results = [(text, _review(base, where, text, title, posting)) for base, where, text, title, posting in (p.values for p in _rows(HONEST))]
    lost = {text for text, review in results if review}
    assert lost == NOT_KEPT and len(lost) <= 0.1 * len(results)
    for name, (base, title, posting, rows) in HONEST.items():      # and in no trade or language much worse than that
        kept = sum(not _review(base, where, text, own[0] if own else title, posting) for where, text, *own in rows)
        assert kept >= 0.75 * len(rows), name
