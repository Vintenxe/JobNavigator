"""When a search that did not bring a job in may have it scored, and against which résumés."""
from datetime import datetime, timedelta, timezone

import pytest

from backend.accounts.settings import set_setting
from backend.analyzer import cv_scorer
from backend.models.db import Company, Job, JobSighting, Resume, Search


def _setup(db, days, kept):
    quiet, scoring = Search(name="Quiet", auto_scoring_depth="off"), Search(name="Scoring", auto_scoring_depth="full")
    db.add_all([quiet, scoring])
    db.flush()
    job = Job(external_id=f"e{days}{kept}", company="Zeta", title="T", description="d " * 60, status="new", search_id=quiet.id,
              discovered_at=datetime.now(timezone.utc) - timedelta(days=days))
    db.add(job)
    db.flush()
    db.add(JobSighting(job_id=job.id, search_id=scoring.id, origin_key="k", kept=kept))
    db.commit()
    return job, scoring


@pytest.mark.parametrize("days,kept,due", [(1, True, True), (40, True, False), (1, None, False), (1, False, False)])
def test_a_later_finder_scores_only_a_recent_job_it_kept(test_db, days, kept, due):
    """40 days: the first scrapes after an upgrade list every old posting again, and scoring them
    would spend money nobody asked for. None: the finder's own filters never ran."""
    job, _scoring = _setup(test_db, days, kept)
    assert cv_scorer.pass_due(0) is due
    assert (len(cv_scorer.finders_of(test_db, [job])[job.id]) == 2) is (kept is True)


def test_the_search_that_brought_the_job_in_scores_it_at_any_age(test_db):
    job, scoring = _setup(test_db, 40, True)
    job.search_id = scoring.id
    test_db.commit()
    assert cv_scorer.pass_due(0) is True


def test_a_company_that_only_holds_the_default_leaves_the_choice_to_the_search(test_db):
    general, contract, special = (Resume(name=n, is_base=True, json_data={"summary": n}) for n in ("General", "Contract", "Special"))
    test_db.add_all([general, contract, special])
    test_db.flush()
    set_setting(test_db, "default_resume_id", str(general.id))
    company = Company(name="Zeta", selected_resume_ids=[str(general.id)])      # as the app creates it
    search = Search(name="S", auto_scoring_depth="full", selected_resume_ids=[str(contract.id)])
    test_db.add_all([company, search])
    test_db.commit()
    assert list(cv_scorer._texts_for_job(test_db, company, [search])) == ["Contract"]
    assert list(cv_scorer._texts_for_job(test_db, company, [])) == ["General"]
    set_setting(test_db, "default_resume_id", str(special.id))                 # a newer default
    company.resumes_chosen = False
    test_db.commit()
    assert list(cv_scorer._texts_for_job(test_db, company, [search])) == ["Contract"]
    company.resumes_chosen = None
    company.selected_resume_ids = [str(general.id)]                            # as the user chose it
    test_db.commit()
    assert list(cv_scorer._texts_for_job(test_db, company, [search])) == ["General"]


def test_the_user_may_choose_the_default_for_a_company(api_client, test_db):
    a, b = (Resume(name=n, is_base=True, json_data={"summary": n}) for n in "AB")
    test_db.add_all([a, b])
    test_db.flush()
    set_setting(test_db, "default_resume_id", str(a.id))
    company, search = Company(name="Q"), Search(name="S", selected_resume_ids=[str(b.id)])
    test_db.add_all([company, search])
    test_db.commit()
    cid, ids = str(company.id), [str(a.id)]
    assert api_client.patch(f"/api/companies/{cid}", json={"notes": "x", "selected_resume_ids": []}).json()["resumes_chosen"] is None
    assert api_client.patch(f"/api/companies/{cid}", json={"selected_resume_ids": ids}).json()["resumes_chosen"] is True
    test_db.refresh(company)
    assert list(cv_scorer._texts_for_job(test_db, company, [search])) == ["A"]
