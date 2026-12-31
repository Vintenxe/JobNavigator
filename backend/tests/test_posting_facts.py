"""Facts read out of a posting's text (analyzer/posting_facts.py): clearance, benefits, pay."""
import time

import pytest

from backend.analyzer.posting_facts import (CLEARANCE_LEVELS, MAX_EVIDENCE, read_benefits,
                                            read_clearance, read_pay)

# (text, level, words the evidence must hold)
CLEARANCES = [
    ("Active Secret clearance required.", "secret", "Active Secret"),
    ("Must be able to obtain a Secret clearance.", "secret", "able to obtain"),
    ("Candidate must possess an active TS/SCI with CI polygraph.", "ts_sci", "possess an active"),
    ("Requires an active Top Secret/SCI clearance.", "ts_sci", "Top Secret/SCI"),
    ("Top Secret clearance required; TS/SCI preferred.", "top_secret", "TS/SCI preferred"),
    ("Requires Top Secret clearance with SCI eligibility.", "ts_sci", "SCI eligibility"),
    ("Active Top Secret (TS) clearance is required on day one.", "top_secret", "day one"),
    ("An active TS clearance is needed.", "top_secret", "active TS"),
    ("Current U.S. Secret clearance. Travel 10%.", "secret", "Current U.S. Secret clearance"),
    ("Applicants must obtain and maintain a Public Trust.", "public_trust", "obtain and maintain"),
    ("This is a Moderate Risk Public Trust position.", "public_trust", "Moderate Risk"),
    ("Confidential clearance required.", "confidential", "Confidential clearance"),
    ("Must be eligible for a DoD security clearance.", "unspecified", "eligible"),
    ("Ability to obtain a security clearance.", "unspecified", "Ability to obtain"),
    ("Requires a DOE Q clearance.", "unspecified", "Q clearance"),
    ("Must be clearable.", "unspecified", "clearable"),
    ("No security clearance required.", "none_required", "No security clearance"),
    ("A security clearance is not required for this role.", "none_required", "not required"),
    ("This position does not require a security clearance.", "none_required", "does not require"),
    ("Security Clearance: None", "none_required", "None"),
    # a level that is asked for wins over "none needed to start"
    ("No active clearance required to start, but you must be able to obtain a Secret clearance.", "secret", "obtain"),
    ("No clearance required to start. Must be able to obtain a Secret clearance.", "secret", "able to obtain"),
    ("No active clearance is required, but you must be able to obtain one.", "unspecified", "able to obtain"),
    # required and preferred in one posting
    ("Secret clearance required, TS/SCI preferred.", "secret", "TS/SCI preferred"),
    ("Active Secret clearance required.\nTS/SCI is a plus.", "secret", "Active Secret"),
    ("Secret or Top Secret clearance required.", "secret", "or Top Secret"),
    ("Active Secret clearance with the ability to obtain a TS/SCI.", "ts_sci", "ability to obtain"),
    ("TS/SCI clearance preferred.", "ts_sci", "preferred"),
    # headings and lists
    ("Security Clearance:\nTop Secret", "top_secret", "Security Clearance: Top Secret"),
    ("Security Clearance\n\nNone Required\nTravel: 10%", "none_required", "None Required"),
    ("Clearance Required? No\nRemote: yes", "none_required", "No"),
    ("Security Clearance Required?\nYes", "unspecified", "Yes"),
    ('Department of Energy "Q" clearance required.', "unspecified", "Q"),
    ("DoD clearance", "unspecified", "DoD clearance"),
    ("Clearance\nSecret\nLocation\nDenver", "secret", "Clearance: Secret"),
    ("<p>Requirements</p><ul><li>Active <b>Secret</b> clearance&nbsp;required</li><li>SQL</li></ul>", "secret", "Active Secret clearance"),
    ("We sell trade secrets training. Active Secret clearance required.", "secret", "Active Secret"),
]

NO_CLEARANCE = [
    "", None, "Build APIs in Python.",
    "Our secret sauce is our people.",
    "Security Clearance\nTravel: 10%",
    "Experience with trade secret litigation and security clearance law.",
    "Guard the top secret recipe of our cola.",
    "Customs clearance and import documentation.",
    "Handle customs clearance and protect trade secrets.",
    "Restock clearance items and set up the clearance sale.",
    "Victoria's Secret is hiring a sales associate for the clearance event.",
    "Victoria’s Secret stylist",
    "Protect trade secrets and confidential information.",
    "You will handle confidential data and sign a confidentiality agreement.",
    "Must pass medical clearance and a background check.",
    "Child abuse and FBI clearances are required for teachers.",
    "Rotate Kubernetes secret values and client secret keys with DoD-grade tools.",
    "We work hard to earn and keep the public trust.",
    "Lead 510(k) clearance of medical devices.",
    "The secret to our success is teamwork.",
    "Check overhead clearance before you move the crane.",
    "Work with the U.S. Secret Service liaison office.",
]


@pytest.mark.parametrize("text,level,words", CLEARANCES)
def test_a_stated_clearance_and_its_sentence(text, level, words):
    found = read_clearance(text)
    assert found and found["level"] == level
    assert words in found["evidence"]
    assert found["level"] in CLEARANCE_LEVELS and len(found["level"]) <= 20


@pytest.mark.parametrize("text", NO_CLEARANCE)
def test_words_that_only_look_like_a_clearance(text):
    assert read_clearance(text) is None


def test_the_evidence_is_one_sentence_not_the_posting():
    text = "About us. We build radios.\n" * 40 + "You need an active Secret clearance. " + "We offer lunch. " * 40
    assert read_clearance(text)["evidence"] == "You need an active Secret clearance."
    long = "You will " + "design and test systems, " * 60 + "with an active Secret clearance, " + "and more " * 60
    ev = read_clearance(long)["evidence"]
    assert len(ev) <= MAX_EVIDENCE + 1 and "Secret" in ev


BENEFITS = [
    ("Benefits: medical, dental, vision, 401(k) match and PTO.", "dental"),
    ("We offer health insurance and a 401k.", "401k"),
    ("Pay is fair.\nOur package includes paid time off, paid holidays and parental leave.\nApply now.", "parental leave"),
    ("This contract role is not eligible for benefits.", "not eligible"),
    ("W2 contract, no benefits.", "no benefits"),
]


@pytest.mark.parametrize("text,words", BENEFITS)
def test_benefits_sentence(text, words):
    assert words in read_benefits(text)


@pytest.mark.parametrize("text", [
    "", None, "Great culture.", "Process medical and dental insurance claims.",
    "Experience with health, dental and vision insurance products.",
    "Explain health and life insurance benefits to customers.",
    "You will see the benefits of agile delivery.", "Computer vision and dental imaging.",
])
def test_no_benefits_are_read_from_duties_or_silence(text):
    assert read_benefits(text) is None


PAY = [
    ("Salary: $140,000 - $210,000 per year", None, (140000, 210000, "USD", "year")),
    ("Pay range: $45 - $60 per hour", None, (45, 60, "USD", "hour")),
    ("$45.00/hr - $60.50/hr", None, (45, 60.5, "USD", "hour")),
    ("$45 per hour to $60 per hour", None, (45, 60, "USD", "hour")),
    ("£400 - £450 per day", "GB", (400, 450, "GBP", "day")),
    ("$45.50/hr", "US", (45.5, 45.5, "USD", "hour")),
    ("Hourly rate: $45 to $60", None, (45, 60, "USD", "hour")),
    ("Monthly salary: $8,000 - $10,000", None, (8000, 10000, "USD", "month")),
    ("Salary: €60,000 - €80,000 per year", "DE", (60000, 80000, "EUR", "year")),
    ("Salary £55k - £65k", "GB", (55000, 65000, "GBP", None)),
    ("Pay: CAD $40 - $50 per hour", "CA", (40, 50, "CAD", "hour")),
    ("Salary (as posted): TTD 8,000 – 10,000 / month", "TT", (8000, 10000, "TTD", "month")),
    # one amount: a figure, a ceiling or a floor
    ("Salary: $150,000 per year", None, (150000, 150000, "USD", "year")),
    ("Salary up to $150,000 per year", None, (None, 150000, "USD", "year")),
    ("Compensation starting at $120,000 annually", None, (120000, None, "USD", "year")),
    ("Pay: up to $60 per hour", None, (None, 60, "USD", "hour")),
    ("Pay from $60/hour", None, (60, None, "USD", "hour")),
    # a bare "$" outside the US names no currency
    ("Pay range: $45 - $60 per hour", "CA", (45, 60, None, "hour")),
    ("Salary: $140,000 - $160,000 per year", "AU", (140000, 160000, None, "year")),
    ("Salary: USD 140,000 - 160,000 per year", "AU", (140000, 160000, "USD", "year")),
]


@pytest.mark.parametrize("text,country,want", PAY)
def test_pay_in_its_own_unit(text, country, want):
    got = read_pay(text, country)
    assert (got["pay_min"], got["pay_max"], got["pay_currency"], got["pay_period"]) == want


@pytest.mark.parametrize("text", [
    "", None, "Competitive salary.", "We raised $40 million.", "$500 per month wellness stipend",
    "$90 per month phone allowance", "Night differential of $2.50 per hour",
    "Sales quota of €900,000 per year", "Handle £200,000 budgets", "Work 40 hours per week for 401(k)",
    "$34 - $42", "Price is $20 per day for parking",
])
def test_other_amounts_are_not_pay(text):
    assert read_pay(text) is None


@pytest.mark.parametrize("unit", [
    "secret ", "clearance ", "no clearance required ", "top secret / ", "<", "$1,000 - ", "$45 - $60 per hour bonus ",
    "public trust ", "medical dental ", " ", "not required clearance: ", "$", "1,000,000 ", "TS/SCI", "a.b ", "secret\n",
    "clearance :\n", "benefits benefits ", "USD ", "no no no clearance ",
])
def test_hostile_text_stays_quick(unit):
    text = unit * (200_000 // len(unit))
    start = time.perf_counter()
    read_clearance(text), read_benefits(text), read_pay(text)
    assert time.perf_counter() - start < 2.0
