"""Which sentences ask for a clearance or a work authorization, and which only use the same words.
The two readers share the list of lookalikes (posting_facts.without_lookalikes), so one table holds
both: scoring_context.raises_authorization decides whether the user's answers go into the prompt,
posting_facts.read_clearance fills the job's clearance."""
import pytest

from backend.analyzer.posting_facts import read_clearance
from backend.analyzer.scoring_context import build_candidate_context, raises_authorization

# (a sentence that asks, the clearance level read out of it)
ASKS = [
    ("Must be able to pass a background check and security clearance.", "unspecified"),
    ("Ability to pass a background check and security clearance is required.", "unspecified"),
    ("Successful background check and government clearance required.", "unspecified"),
    ("Must be able to obtain a medical and security clearance.", "unspecified"),
    ("Candidates must complete a drug and security clearance.", "unspecified"),
    ("Must pass a background and Secret clearance.", "secret"),
    ("Must pass a background check and Public Trust clearance.", "public_trust"),
    ("Requires a background check and TS/SCI clearance.", "ts_sci"),
    ("Must pass a background check & security clearance.", "unspecified"),
    ("Must pass a background check and/or security clearance.", "unspecified"),
    ("Must pass a background check or government clearance.", "unspecified"),
    ("Must pass security and background clearance.", None),
    ("An active DoD Secret to be maintained.", "secret"),
    ("Must have an active DoD Secret to start.", "secret"),
    ("Candidates must hold an active Secret to be considered.", "secret"),
    ("Active Secret to start, TS/SCI later.", "ts_sci"),
    ("Interim Secret to start; final Secret clearance within a year.", "secret"),
    ("Current Secret to begin work on site.", "secret"),
    ("Active U.S. Secret to start.", "secret"),
    ("Active Secret required.", "secret"),
    ("Minimum clearance: Secret.", "secret"),
    ("Minimum Clearance Required to Start: TS/SCI.", "ts_sci"),
    ("Minimum clearance required: Top Secret", "top_secret"),
    ("Requires a Department of Defense clearance.", "unspecified"),
    ("Must be able to obtain a Department of State clearance.", "unspecified"),
    ("Active Secret clearance required.", "secret"),
    ("Ability to obtain and maintain a Secret clearance.", "secret"),
    ("Active TS/SCI with CI polygraph.", "ts_sci"),
    ("Top Secret clearance with SCI eligibility required.", "ts_sci"),
    ("Must be eligible for a Public Trust clearance.", "public_trust"),
    ("Requires a DOE Q clearance.", "unspecified"),
    ("Regulatory clearance experience and an active security clearance.", "unspecified"),
    ("Handle customs clearance; an active Secret clearance is required.", "secret"),
    ("Must be a U.S. citizen.", None),
    ("U.S. citizenship is required.", None),
    ("Applicants must be authorized to work in the United States.", None),
    ("We are unable to sponsor visas for this role.", None),
    ("Visa sponsorship is not available.", None),
    ("Must not require sponsorship now or in the future.", None),
    ("We cannot offer corporate sponsorship for this role.", None),
    ("Corporate sponsorship is not available for this position.", None),
    ("Green card holders and US citizens only.", None),
    ("This position is subject to ITAR.", None),
    ("Must be a U.S. person under export control rules.", None),
    ("H-1B transfers are welcome.", None),
    ("Proof of eligibility to work is required.", None),
    ("Must have the legal right to work in the United States.", None),
    ("This role does not offer sponsorship programs.", None),
    ("Background check and federal clearance required.", "unspecified"),
    ("Government client Secret clearance required.", "secret"),
    ("Active DoD Secret or higher.", "secret"),
    ("Must hold a current government Secret, with the ability to upgrade.", "secret"),
    ("Security Clearance: None", "none_required"),
    ("No security clearance required.", "none_required"),
]

ASKS_NOTHING = [
    "Prepare customs clearance documents.",
    "Customs and import clearance for ocean freight.",
    "Coordinate cargo clearance at the port.",
    "Airport security and customs clearance procedures.",
    "Must pass a background check.",
    "A background check and drug screen are required.",
    "Employment is contingent on a background check.",
    "Background check clearance is handled by HR.",
    "Must obtain a criminal background clearance.",
    "Child abuse and FBI clearances are required.",
    "Fingerprint clearance card required.",
    "Act 33 and Act 34 clearances.",
    "Must pass medical clearance.",
    "Medical and dental clearance before surgery.",
    "Restock clearance items.",
    "Work the clearance sale.",
    "Clearance racks and seasonal inventory.",
    "Lead 510(k) and FDA clearance.",
    "Check overhead clearance before you move the crane.",
    "Maintain adequate clearance around machinery.",
    "Minimum clearance of 36 inches.",
    "Trade clearance and settlement.",
    "Music and rights clearance for film.",
    "Legal and regulatory clearance of ads.",
    "The secret to our success is teamwork.",
    "Learn the secret to great coffee.",
    "Rotate the active secret to a new vault.",
    "Rotate Kubernetes secrets and API secret keys.",
    "Protect trade secrets.",
    "State and federal clearances are required for teachers.",
    "Get medical clearance to start.",
    "Health and safety clearance for contractors.",
    "Corporate sponsorship experience is a plus for this role.",
    "Our secret sauce is people.",
    "Guard the top secret recipe.",
    "Manage event sponsorship.",
    "Sell corporate sponsorship packages.",
    "Negotiate sports sponsorship deals.",
    "Executive sponsorship of the program.",
    "Track sponsorship budgets.",
    "We do not offer event sponsorship to outside groups.",
    "Accept Visa and Mastercard.",
    "Integrate Visa Direct payments.",
    "Support citizen developers.",
    "Care for senior citizens.",
    "Be a good corporate citizen.",
    "Strengthen the public trust.",
    "Eligible to work remotely.",
    "All applicants are considered without regard to citizenship or national origin.",
]


@pytest.mark.parametrize("text, level", ASKS)
def test_a_sentence_that_asks_is_recognised(text, level):
    assert raises_authorization(text) and raises_authorization(f"We build radios. {text} We offer lunch.")
    found = read_clearance(text)
    assert (found and found["level"]) == level


@pytest.mark.parametrize("text", ASKS_NOTHING)
def test_the_same_words_about_something_else_are_not(text):
    assert not raises_authorization(text)
    assert read_clearance(text) is None


@pytest.mark.parametrize("text", [
    "Must be able to pass a background check and security clearance.", "Must have an active DoD Secret to start.",
    "Candidates must hold an active Secret to be considered.",
])
def test_the_users_clearance_reaches_the_prompt(text):
    user = {"profile": {"clearance": {"level": "secret", "status": "active"}}, "work_auth": {"work_auth_type": "citizen"}}
    facts = {f["key"]: f["value"] for f in build_candidate_context(user, text)}
    assert facts["clearance"] == "Secret, active" and facts["work_auth_type"] == "citizen"
