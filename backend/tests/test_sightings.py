"""Which searches and terms found a job (scraper/_shared/sightings.py)."""
from backend.accounts.context import use_account
from backend.models.db import Account, Application, Job, JobSighting, Search
from backend.scraper._shared.sightings import Seen, note_sightings, origin_key


def _search(db, name="S"):
    s = Search(name=name)
    db.add(s)
    db.commit()
    return s


def _job(db, ext="e1", **kw):
    j = Job(external_id=ext, **{"company": "Acme", "title": "Engineer", "url": f"https://x.test/{ext}", **kw})
    db.add(j)
    db.commit()
    return j


def test_two_terms_and_two_boards_are_three_sightings_of_one_job(test_db):
    s, j = _search(test_db), _job(test_db)
    seen = [Seen("e1", "jobspy_indeed", "Network Engineer"), Seen("e1", "jobspy_indeed", "sysadmin"),
            Seen("e1", "jobspy_linkedin", "sysadmin"), Seen("e1", "jobspy_indeed", "network  engineer")]
    note_sightings(test_db, seen, s)
    test_db.commit()
    rows = test_db.query(JobSighting).all()
    assert len(rows) == 3 and {r.job_id for r in rows} == {j.id}
    note_sightings(test_db, seen, s)
    test_db.commit()
    rows = test_db.query(JobSighting).all()
    assert len(rows) == 3 and {r.times_seen for r in rows} == {2}
    assert all(r.last_seen_at >= r.first_seen_at for r in rows)


def test_a_known_job_keeps_everything_the_user_did(test_db):
    s = _search(test_db)
    j = _job(test_db, status="applied", saved=True, seen=True, cv_scores={"a": 80}, best_cv_score=80, search_id=s.id)
    test_db.add(Application(job_id=j.id))
    test_db.commit()
    other = _search(test_db, "Other")
    note_sightings(test_db, [Seen("e1", "jobspy_indeed", "x", facts={"employment_type": "Contract"})], other)
    test_db.commit()
    test_db.refresh(j)
    assert (j.status, j.saved, j.seen, j.cv_scores, j.search_id) == ("applied", True, True, {"a": 80}, s.id)
    assert j.employment_type == "contract" and len(j.applications) == 1


def test_a_job_one_search_filtered_returns_when_another_keeps_it(test_db):
    a, b = _search(test_db, "A"), _search(test_db, "B")
    j = _job(test_db, status="ignored", ignored_reason="filter", search_id=a.id)
    assert note_sightings(test_db, [Seen("e1", "x", kept=False)], b)["promoted"] == 0
    assert note_sightings(test_db, [Seen("e1", "x", kept=True)], a)["promoted"] == 0   # its own filters
    assert note_sightings(test_db, [Seen("e1", "x", kept=True)], b)["promoted"] == 1
    test_db.commit()
    test_db.refresh(j)
    assert j.status == "new" and j.ignored_reason is None and j.content_hash


def test_other_ignored_rows_stay_ignored(test_db):
    b = _search(test_db, "B")
    for i, reason in enumerate((None, "body", "copy", "country")):
        _job(test_db, f"i{i}", status="ignored", ignored_reason=reason, title=f"T{i}")
    out = note_sightings(test_db, [Seen(f"i{i}", "x") for i in range(4)], b)
    assert out["promoted"] == 0
    assert test_db.query(Job).filter(Job.status == "ignored").count() == 4


def test_a_promoted_copy_of_a_known_posting_stays_out_of_the_feed(test_db):
    a, b = _search(test_db, "A"), _search(test_db, "B")
    link = "https://boards.greenhouse.io/acme/jobs/123"
    original = _job(test_db, "orig", url=link)
    copy = _job(test_db, "e2", status="ignored", ignored_reason="filter", search_id=a.id, url=link + "?gh_src=1")
    note_sightings(test_db, [Seen("e2", "x")], b)
    test_db.commit()
    test_db.refresh(copy)
    assert copy.duplicate_of == original.id and copy.status == "ignored"


def test_another_accounts_posting_is_unknown_here(test_db):
    s = _search(test_db)
    member = Account(name="M", role="member")
    test_db.add(member)
    test_db.commit()
    with use_account(member.id):
        theirs = _job(test_db, "e1", status="ignored", ignored_reason="filter")
        their_id = theirs.id
    out = note_sightings(test_db, [Seen("e1", "jobspy_indeed", "secret term")], s)
    test_db.commit()
    assert out == {"sighted": 0, "filled": 0, "promoted": 0}
    with use_account(member.id):
        assert test_db.query(JobSighting).count() == 0
        assert test_db.query(Job).filter(Job.id == their_id).one().status == "ignored"


def test_deleting_the_job_deletes_its_sightings(test_db):
    s, j = _search(test_db), _job(test_db)
    note_sightings(test_db, [Seen("e1", "x")], s)
    test_db.commit()
    test_db.delete(j)
    test_db.commit()
    assert test_db.query(JobSighting).count() == 0


def test_origin_key_ignores_case_and_spaces_only():
    assert origin_key("1", "b", "Net  Eng") == origin_key("1", "b", "net eng")
    assert len({origin_key("1", "b", "x"), origin_key("2", "b", "x"), origin_key("1", "c", "x"),
                origin_key("1", "b", "y"), origin_key("1", "b", None)}) == 5


def test_old_jobs_get_their_first_sighting_once(test_db):
    from backend.seed import migrate_job_sightings
    s = _search(test_db)
    _job(test_db, "a", search_id=s.id, source="jobspy_indeed")
    _job(test_db, "b")     # a company page job names no search
    assert migrate_job_sightings(test_db) == 1
    assert migrate_job_sightings(test_db) == 0
    note_sightings(test_db, [Seen("a", "jobspy_indeed")], s)    # the next run updates the same row
    test_db.commit()
    assert [r.times_seen for r in test_db.query(JobSighting).all()] == [2]
