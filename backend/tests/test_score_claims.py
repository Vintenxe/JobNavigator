"""What the user confirmed against what the model claims (backend/analyzer/score_claims.py)."""
import pytest

from backend.analyzer import score_claims as C
from backend.analyzer import scoring_context as X
from backend.seed import DEFAULT_SETTINGS

FULL = DEFAULT_SETTINGS["scoring_output_full"][0]


def _certs(**kw):
    return [{"name": n.replace("_", " "), "status": s} for n, s in kw.items()]


def _row(requirement, evidence="the résumé", status="met", **kw):
    return {"requirement": requirement, "status": status, "matched": status == "met", "evidence": evidence, **kw}


def _settle(row, profile, resumes=None, **kw):
    reply = {"scores": {"Net": 82}, "best_cv": "Net", "breakdown": {"skills": 16}, "requirement_mapping": [row], "_notes": []}
    out = C.settle(reply, {"profile": profile}, resumes or {"Net": "Routed packets.\n## Skills\nTools: BGP, OSPF"}, **kw)
    assert out["scores"] == {"Net": 82} and out["breakdown"] == {"skills": 16} and out["best_cv"] == "Net"
    return out["requirement_mapping"][0]


SEC = [{"name": "Security+", "status": "in_progress"}]


@pytest.mark.parametrize("name", ["Security+", "CompTIA Security+", "Sec+", "Security Plus", "comptia security+ (SY0-701)",
                                  "CompTIA Security+ CE", "Security+ certification"])
@pytest.mark.parametrize("asked", ["Security+", "CompTIA Security+ certification", "Sec+ required", "Active Security Plus certificate",
                                   "DoD 8570 IAT II (Security+ CE)", "CompTIA security plus", "5 or more years and Security+", "Security + certification"])
def test_a_certification_in_progress_is_not_met_however_it_is_written(name, asked):
    got = _settle(_row(asked, "none"), {"certifications": [{"name": name, "status": "in_progress"}]})
    assert got["status"] == "not_met" and got["matched"] is False, (name, asked)
    assert got["status_note"].startswith("Changed from met: your profile lists") and "in progress" in got["status_note"]


@pytest.mark.parametrize("name, asked", [
    ("CISSP", "Certified Information Systems Security Professional"),
    ("Certified Information Systems Security Professional (CISSP)", "CISSP"),
    ("PMP", "Project Management Professional (PMP) certification"), ("Certified Ethical Hacker", "CEH"),
    ("Cisco Certified Network Associate", "CCNA"), ("CISA", "CISA certification"), ("A+", "CompTIA A+"),
    ("AWS Certified Solutions Architect – Associate", "AWS Solutions Architect Associate certification"),
    ("Certified Scrum Master", "Certified Scrum Master"), ("Microsoft Azure Administrator (AZ-104)", "AZ-104"),
    ("Certified Widget Inspector (CWI)", "CWI certification")])
def test_other_names_of_the_same_certification(name, asked):
    assert _settle(_row(asked, None), {"certifications": [{"name": name, "status": "planned"}]})["status"] == "not_met"


@pytest.mark.parametrize("name, asked", [
    ("Security+", "Network security plus five years of Python"), ("Security+", "Security clearance"), ("Security+", "Information security"),
    ("Security+", "Network+"), ("Network+", "Networking fundamentals"), ("A+", "A strong communicator is a plus"),
    ("A+", "An A+ attitude"), ("AWS", "3 years of AWS experience"), ("Certified Scrum Master", "Experience as a Scrum Master"),
    ("CISA", "Knowledge of CISA directives"), ("CCNA", "CCNP certification"), ("CISSP", "CISM certification"),
    ("AWS Solutions Architect Professional", "AWS Solutions Architect Associate certification"),
    ("Microsoft Azure Administrator (AZ-104)", "AZ-900"), ("Certification", "Any certification"), ("+", "Security+")])
def test_a_name_that_only_looks_alike_changes_nothing(name, asked):
    row = _row(asked, None)
    assert _settle(row, {"certifications": [{"name": name, "status": "in_progress"}]}) == row


@pytest.mark.parametrize("resume, earned", [
    ("## Certifications\nCompTIA Security+ (2023)", True), ("Certifications: CISSP (in progress), Sec+", True),
    ("Certifications: Security+, CCNA", True), ("Security Plus certified since 2020", True),
    ("Certifications: Security+ (in progress)", False), ("CompTIA Security+, expected June 2027", False),
    ("Certifications in progress: Security+, CySA+", False), ("## Certifications in progress\nSecurity+", False),
    ("- Studying for Security+", False), ("- Taught a Security+ course", False), ("Security clearance, Network+", False)])
def test_a_resume_that_shows_it_as_earned_wins(resume, earned):
    got = _settle(_row("Security+ certification"), {"certifications": SEC}, {"Other": "Nothing.", "Net": resume})
    assert (got["status"] == "met") is earned


@pytest.mark.parametrize("asked, evidence, status", [
    ("Security+ or CISSP", "CISSP on the résumé", "met"), ("Security+ or CISSP", "CISSP; Security+ in progress", "met"),
    ("Security+ or CISSP", "Security+: in progress, NOT earned", "unverified"), ("Security+ or equivalent", None, "unverified"),
    ("Security+ or higher", "CISSP", "met"), ("Security+ or higher", None, "unverified"),
    ("One of: Security+, CySA+, CASP+", "none", "unverified"), ("A security certification (CISSP, CISM, Security+)", "CISM", "met"),
    ("CISSP/Security+", "CISSP, 2020", "met"), ("Bachelor's or higher and Security+", "BSc", "not_met"),
    ("Security+ and Network+", "Network+", "not_met"), ("Security+ within 6 months of hire", "in progress", "unverified"),
    ("Ability to obtain Security+", "in progress", "unverified")])
def test_alternatives_and_later_dates_are_not_called_a_gap(asked, evidence, status):
    assert _settle(_row(asked, evidence), {"certifications": SEC})["status"] == status


def test_an_earned_alternative_or_a_second_earned_entry_keeps_the_row():
    assert _settle(_row("Security+ or CCNA", None), {"certifications": SEC + _certs(CCNA="earned")})["status"] == "met"
    assert _settle(_row("Security+", None), {"certifications": SEC + [{"name": "CompTIA Security+", "status": "earned"}]})["status"] == "met"
    assert _settle(_row("Security+", None), {"certifications": _certs(CCNA="earned")})["status"] == "met"


ACTIVE = ("Active Secret clearance", "Must hold an active TS/SCI clearance", "Current Top Secret clearance required",
          "Clearance: active Secret", "Secret clearance (active)", "Active Directory and an active Secret clearance",
          "Must possess a Secret clearance", "Must be able to travel; active Secret clearance")
NOT_ACTIVE = ("Ability to obtain a Secret clearance", "Eligible for a Secret clearance", "Active Secret clearance or ability to obtain one",
              "Must obtain and maintain an active Secret clearance", "No clearance required", "Customs clearance experience",
              "Active Directory administration", "Active Secret or eligibility", "Clearance active within the last 2 years",
              "Active listening", "Keep a trade secret")


@pytest.mark.parametrize("asked", ACTIVE)
@pytest.mark.parametrize("clearance, status, said", [
    ({"level": "secret", "status": "eligible"}, "not_met", "eligible for a clearance"),
    ({"level": "ts_sci", "status": "expired"}, "not_met", "is expired"),
    ({"level": "none"}, "not_met", "you hold no clearance"),
    ({"level": "secret", "status": "unknown"}, "unverified", "does not confirm"),
    ({"level": "secret"}, "unverified", "does not confirm")])
def test_an_active_clearance_is_not_met_by_less(asked, clearance, status, said):
    got = _settle(_row(asked), {"clearance": clearance})
    assert (got["status"], got["matched"]) == (status, False) and said in got["status_note"], asked


@pytest.mark.parametrize("asked", NOT_ACTIVE)
def test_a_requirement_that_does_not_ask_for_an_active_one_stays(asked):
    row = _row(asked)
    assert _settle(row, {"clearance": {"level": "secret", "status": "eligible"}}) == row


def test_a_clearance_named_alone_is_open_not_failed():
    got = _settle(_row("Secret clearance"), {"clearance": {"level": "secret", "status": "eligible"}})
    assert got["status"] == "unverified" and "eligible" in got["status_note"]


@pytest.mark.parametrize("asked", ACTIVE)
@pytest.mark.parametrize("clearance", [{"level": "secret", "status": "active"}, {"level": "secret", "status": "current"}, {},
                                       {"confirmed_on": "2026-01-01"}])
def test_a_clearance_that_is_held_or_was_never_answered_stays(asked, clearance):
    row = _row(asked)
    assert _settle(row, {"clearance": clearance}) == row


@pytest.mark.parametrize("row", [
    {"requirement": "Security+", "matched": True}, {"requirement": "Security+", "status": "partial", "matched": False},
    {"requirement": "Security+", "status": "not_met"}, {"requirement": "Security+", "status": "unverified"},
    {"requirement": None, "status": "met"}, {"requirement": ["Security+"], "status": "met"}, {"status": "met"}, "Security+", None])
def test_rows_without_a_met_status_are_not_touched(row):
    reply = {"scores": {"Net": 82}, "requirement_mapping": [row]}
    assert C.settle(reply, {"profile": {"certifications": SEC, "clearance": {"level": "none"}}}, {"Net": ""}) == reply


@pytest.mark.parametrize("candidate", [None, {}, {"profile": {}}, {"work_auth": {"work_auth_type": "citizen"}}])
def test_nothing_confirmed_changes_nothing(candidate):
    reply = {"scores": {"Net": 82}, "requirement_mapping": [_row("Security+"), _row("Active Secret clearance")]}
    assert C.settle(reply, candidate, {"Net": ""}) == reply


@pytest.mark.parametrize("report", [{}, {"requirement_mapping": "a sentence"}, {"requirement_mapping": {"skills": 3}}, {"requirement_mapping": []}])
def test_a_report_in_the_users_own_form_is_left_alone(report):
    assert C.settle({"scores": {"Net": 1}, **report}, {"profile": {"certifications": SEC}}, {}, blockers=True) == {"scores": {"Net": 1}, **report}


def test_the_reply_that_came_in_is_not_changed_and_the_run_is_told():
    row = _row("Security+")
    reply = {"scores": {"Net": 82}, "requirement_mapping": [row, _row("BGP")], "_notes": ["x"]}
    out = C.settle(reply, {"profile": {"certifications": SEC}}, {"Net": ""})
    assert row["status"] == "met" and reply["_notes"] == ["x"] and len(out["_notes"]) == 2
    assert "Security" not in out["_notes"][1] and out["requirement_mapping"][1] == _row("BGP")


# ── Hard blockers without evidence ───────────────────────────────────────────

@pytest.mark.parametrize("blocker, marked", [
    ("No clearance", True), ({"text": "No clearance", "evidence": ""}, True), ({"text": "No clearance", "evidence": None, "kind": "clearance"}, True),
    ({"text": "No clearance"}, True), ({"text": "No clearance", "evidence": "N/A"}, True),
    ({"text": "No clearance", "evidence": "attested: none held"}, False), ("none", False), ("", False), ({"text": "", "evidence": ""}, False),
    ({"title": "x"}, False), (3, False)])
def test_a_blocker_without_evidence_is_marked_and_stays(blocker, marked):
    out, = C.settle({"hard_blockers": [blocker]}, None, {}, blockers=True)["hard_blockers"]
    if marked:
        assert out["text"] == "No clearance" and out["evidence"] is None and out["evidence_missing"] is True
        assert out.get("kind") == (blocker.get("kind") if isinstance(blocker, dict) else None)
    else:
        assert out == blocker


def test_blockers_stay_as_they_are_where_no_evidence_was_asked_for():
    reply = {"hard_blockers": ["No clearance"]}
    assert C.settle(reply, None, {}) == reply
    assert C.settle({"hard_blockers": "No clearance."}, None, {}, blockers=True) == {"hard_blockers": "No clearance."}
    assert X.asks_blocker_evidence(FULL)
    assert not X.asks_blocker_evidence('{"scores": {}, "hard_blockers": ["x"]}')              # no table: nothing was added to it
    assert not X.asks_blocker_evidence('{"requirement_mapping": [], "hard_blockers": "one sentence"}')


@pytest.mark.parametrize("name,asked,line,status", [
    ("CySA+", "3+ years as a Cybersecurity Analyst", "SOC Analyst, Acme, 2019-2024", "met"),
    ("CISM", "5+ years as an Information Security Manager", "Head of Security, Acme", "met"),
    ("CySA+", "CySA+ certification required", "Cybersecurity Analyst, Acme, 2019-2024", "not_met"),
    ("CISM", "CISM certification required", "Information Security Manager, Acme, 2017-2024", "not_met"),
    ("CySA+", "3+ years as a Cybersecurity Analyst with Security+ certification", "SOC Analyst, Acme", "met"),
    ("CISM", "5+ years as an Information Security Manager, CISSP certification preferred", "Head of Security", "met"),
    ("CySA+", "CySA+ required", "Cybersecurity analyst with CompTIA Security+ certification.", "not_met"),
    ("CISM", "CISM certification required", "Information security manager, ISO 27001 certified programmes.", "not_met"),
    ("CySA+", "CySA+ required", "CompTIA Cybersecurity Analyst (CySA+) certification, 2023", "met"),
    ("CKA", "Certified Kubernetes Administrator", "Kubernetes Administrator, Acme", "not_met"),
    ("CEH", "CEH required", "Certified Ethical Hacker, 2022", "met")])
def test_a_job_title_is_not_the_certification_of_the_same_words(name, asked, line, status):
    got = _settle(_row(asked), {"certifications": [{"name": name, "status": "in_progress"}]}, {"Net": f"## Experience\n{line}"})
    assert got["status"] == status
