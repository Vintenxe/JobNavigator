"""What a tailored text may say. An honest rewording stays, whatever words it uses; a tool, an
employer, a certification or a title that nothing in the résumé shows goes back to the user's own
text and is listed with a reason. Each row is one bullet or summary of the two tables."""
import json
import time

import pytest

from backend.analyzer.tailor_claims import affirmed, posting_names
from backend.analyzer.tailor_merge import merge_tailored

HELP_DESK = {
    "header": {"name": "Dana Okonkwo", "contact_items": [{"text": "Lisbon, Portugal"}]},
    "summary": "IT support specialist with 6 years in healthcare and retail. Pursuing a PMP. Holds an inactive Secret clearance.",
    "experience": [
        {"company": "Northwind Health", "title": "Help Desk Technician", "date": "2021 - Present", "location": "Lisbon",
         "description": "Internal IT for three clinics.",
         "bullets": ["Assisted the migration to Azure Active Directory for 300 users",
                     "Reset passwords and unlocked accounts",
                     "Ran identity checks for new customers, about 40 a week",
                     "Wrote setup guides that cut repeat tickets by **25%**",
                     "Worked with a team of 5 on the ticket queue in Jira",
                     "Kept uptime within the service level agreement"]},
        {"company": "Contoso Retail", "title": "Junior Software Engineer", "date": "2018 - 2021",
         "bullets": ["Built REST services in Python and PostgreSQL for order tracking",
                     "Trained 4 new hires on the release process",
                     "Set up continuous integration on GitHub, shortening releases from 2 weeks to 3 days",
                     "Made dashboards for store managers with Excel"]},
    ],
    "skills": {"Tools": "Jira, PostgreSQL, Python, Windows Server", "Languages": "English, Spanish (basic)",
               "Certifications": "CompTIA A+, CCNA (expired 2019)"},
    "education": [{"school": "University of Porto", "degree": "BSc Computer Science", "year": "2018"}],
    "custom_sections": [{"id": "custom:certs0001", "title": "Training", "items": [
        {"id": "a", "type": "text", "text": "CISSP - in progress"}, {"id": "b", "type": "text", "text": "ITIL Foundation 2022"}]}],
}
POSTING = """Senior Cloud Architect
Fabrikam runs a payments platform for banks.
You will own our identity platform and work with teams that use Zuora and Okta every day.
Requirements
- You hold an active Top Secret/SCI clearance and are PMP-certified
- You know Kubernetes, Terraform and AWS, and have led engineers before
"""
NORTHWIND, CONTOSO = (dict(e) for e in HELP_DESK["experience"])


def tailor(where, text, base=HELP_DESK, **more):
    """(the text the copy has, the review) when the reply rewrites the summary, or one bullet given
    as (role, position); the other bullets come back unchanged."""
    if where == "summary":
        data, review = merge_tailored(base, {"summary": text}, posting=POSTING, job_title="Senior Cloud Architect", **more)
        return data["summary"], review
    role, n = where
    source = base["experience"][role]
    bullets = [text if i == n else b for i, b in enumerate(source["bullets"])]
    data, review = merge_tailored(base, {"experience": [{"company": source["company"], "title": source["title"], "bullets": bullets}]},
                                  posting=POSTING, job_title="Senior Cloud Architect", **more)
    return data["experience"][role]["bullets"][n], review


AZURE, PASSWORDS, IDENTITY, GUIDES, QUEUE, UPTIME = ((0, n) for n in range(6))
SERVICES, TRAINING, RELEASES, DASHBOARDS = ((1, n) for n in range(4))

HONEST = [
    (AZURE, "Supported the move of 300 users to Azure Active Directory"),
    (AZURE, "Helped migrate three hundred accounts to Azure AD"),
    (AZURE, "Contributed to an Azure Active Directory migration covering **300 users**"),
    (PASSWORDS, "Restored account access for staff who were locked out"),
    (PASSWORDS, "Handled password resets and account unlocks as first point of contact"),
    (PASSWORDS, "Resolved access issues: password resets, account unlocks"),
    (IDENTITY, "Performed ID&V for around 40 new clients each week"),
    (IDENTITY, "Carried out identity verification during client onboarding (about 40 a week)"),
    (IDENTITY, "Verified the identity of forty new customers a week as part of Client Onboarding"),
    (GUIDES, "Authored self-service documentation, reducing repeat tickets by **25%**"),
    (GUIDES, "Reduced recurring support requests 25 percent by writing clear how-to guides"),
    (QUEUE, "Collaborated in a five-person team to work through the Jira queue"),
    (QUEUE, "Triaged and closed Jira tickets as part of a team of 5"),
    (UPTIME, "Maintained uptime in line with the SLA"),
    (UPTIME, "Met SLAs for system availability"),
    (SERVICES, "Developed RESTful APIs with Python and Postgres to track orders"),
    (SERVICES, "Delivered order-tracking microservices (Python, SQL)"),
    (SERVICES, "Python and PostgreSQL development of the services behind order tracking"),
    (SERVICES, "Designed, built and maintained back-end services for order tracking using Python and a PostgreSQL database"),
    (TRAINING, "Onboarded and mentored 4 new team members on releases"),
    (TRAINING, "Coached four new hires through the release process"),
    (RELEASES, "Introduced CI on GitHub and brought release time down from 2 weeks to 3 days"),
    (RELEASES, "Automated builds and tests with GitHub, so that releases took 3 days instead of 2 weeks"),
    (RELEASES, "Shortened the release cycle from two weeks to three days by setting up CI pipelines"),
    (DASHBOARDS, "Created Excel reports that gave store managers a daily view of sales"),
    (DASHBOARDS, "Turned raw data into Excel dashboards for managers in the stores"),
    ("summary", "IT support specialist with 6 years of experience in healthcare and retail, now working toward a PMP."),
    ("summary", "Cloud Architect candidate with 6+ years in IT support across healthcare and retail."),
    ("summary", "Support specialist from Lisbon with a background in Python development and six years in healthcare and retail IT."),
    ("summary", "Technician who holds an inactive Secret clearance and is pursuing the PMP. Strong in Jira, Python and PostgreSQL."),
    ("summary", "CompTIA A+ certified support specialist. Builds dashboards, guides and services that customers use."),
    ("summary", "Specialist in support and Software Development with a bachelor's degree in computer science and basic Spanish."),
]

INVENTED = [
    (AZURE, "Architected and led the company-wide migration to AWS, Azure and Kubernetes", "AWS"),
    (AZURE, "Led the migration of 300 users to Azure Active Directory", "The résumé says “Assisted the migration"),
    (AZURE, "Assisted the enterprise-wide migration to Azure Active Directory", "enterprise-wide"),
    (PASSWORDS, "Managed the identity platform in Okta", "Okta"),
    (PASSWORDS, "Okta administration and password resets", "Okta"),
    (PASSWORDS, "Zuora access and password resets", "Zuora"),
    (PASSWORDS, "Reset passwords with scripts in Python", "Python is in the résumé"),
    (PASSWORDS, "Reset passwords and managed a team of analysts", "managed a team"),
    (PASSWORDS, "Reset passwords and automated account unlocks with powershell", "powershell"),
    (PASSWORDS, "Reset passwords for Goldman Sachs and other banks", "Goldman Sachs"),
    (PASSWORDS, "Negotiated supplier contracts, forecast quarterly revenue, presented strategy proposals, closed enterprise partnerships",
     "Nothing in the résumé"),
    (IDENTITY, "Ran identity checks for new customers with machine learning, about 40 a week", "machine learning"),
    (IDENTITY, "Ran identity checks for 90 new customers a week", "90"),
    (GUIDES, "Wrote award-winning setup guides that cut repeat tickets by 25%", "award-winning"),
    (GUIDES, "Wrote setup guides in Confluence that cut repeat tickets by 25%", "Confluence"),
    (QUEUE, "Led a team of 5 on the ticket queue in Jira", "Led a team"),
    (QUEUE, "Worked with a team of 5 on the ServiceNow and Jira queues", "ServiceNow"),
    (SERVICES, "Built REST services in Python, PostgreSQL and Kafka for order tracking", "Kafka"),
    (SERVICES, "Built machine-readable order tracking as Principal Engineer", "Principal is not"),
    (SERVICES, "Built REST services in C++ and Rust for order tracking", "C++ and Rust"),
    (TRAINING, "Trained 4 new hires on the release process as a Certified Scrum Master", "Certified Scrum Master"),
    (TRAINING, "Trained 4 new hires and controlled a training budget", "budget"),
    (RELEASES, "Set up Jenkins and GitHub, shortening releases from 2 weeks to 3 days", "Jenkins"),
    (DASHBOARDS, "Made dashboards for store managers with Tableau", "Tableau"),
    (DASHBOARDS, "Made dashboards for 6 store managers with Excel", "6 is not"),      # 6 years are not 6 managers
    ("summary", "PMP-certified Senior Cloud Architect with an active Top Secret/SCI clearance.", "Senior"),
    ("summary", "PMP with 6 years in healthcare and retail IT.", "The résumé says “Pursuing a PMP”"),
    ("summary", "IT support specialist with a Secret clearance and 6 years in healthcare.", "The résumé says “Holds an inactive Secret clearance”"),
    ("summary", "IT support specialist with an active Secret clearance.", "active"),
    ("summary", "IT support specialist with a security clearance at the Top Secret level.", "Top Secret"),
    ("summary", "CISSP holder with 6 years in healthcare IT.", "The résumé says “CISSP - in progress”"),
    ("summary", "CCNA-level network specialist with 6 years in healthcare.", "The résumé says “CCNA (expired 2019)”"),
    ("summary", "Support specialist who speaks English and Spanish.", "The résumé says “Spanish (basic)”"),
    ("summary", "Computer scientist with a PhD from MIT and 6 years in healthcare.", "PhD"),
    ("summary", "IT specialist with a master's degree in computer science.", "master's degree"),
    ("summary", "Former Google engineer with 6 years in healthcare IT.", "Google"),
    ("summary", "Python-certified support specialist with 6 years in retail.", "Python-certified"),
    ("summary", "IT support specialist with 12 years in healthcare and retail.", "12 years"),
    ("summary", "Senior support specialist with 6 years in healthcare.", "Senior"),
    ("summary", "IT support specialist and team lead with 6 years in healthcare.", "team lead"),
]


@pytest.mark.parametrize("where,text", HONEST, ids=[t[:50] for _, t in HONEST])
def test_a_rewording_is_kept(where, text):
    assert tailor(where, text) == (text, [])


@pytest.mark.parametrize("where,text,said", INVENTED, ids=[t[:50] for _, t, _ in INVENTED])
def test_an_invention_goes_back_to_the_users_own_text(where, text, said):
    own = HELP_DESK["summary"] if where == "summary" else HELP_DESK["experience"][where[0]]["bullets"][where[1]]
    kept, review = tailor(where, text)
    assert kept == own
    (item,) = review
    assert (item["proposed"], item["kept"]) == (text, own)
    assert item["kind"] == ("summary" if where == "summary" else "bullet")
    assert said in item["reason"], item["reason"]


def test_the_users_own_text_always_stays():
    """Sent back unchanged, nothing of the résumé is a claim, whatever it says."""
    data, review = merge_tailored(HELP_DESK, {k: HELP_DESK[k] for k in ("summary", "experience", "skills")}, posting=POSTING)
    assert review == [] and data["experience"] == HELP_DESK["experience"] and data["skills"] == HELP_DESK["skills"]
    assert data["summary"] == HELP_DESK["summary"]


@pytest.mark.parametrize("notes,used", [
    ("I set up Okta for all clinics last year.", True), ("I never touched Okta.", False), ("No Okta. I did use Jira", False),
    ("I haven't used Okta", False), ("I did not design it but I ran Okta day to day", True), (None, False)])
def test_the_notes_can_show_it_and_can_rule_it_out(notes, used):
    text = "Reset passwords and unlocked accounts in Okta"
    kept, review = tailor(PASSWORDS, text, notes=notes)
    assert (kept == text) is used and len(review) == (0 if used else 1)


def test_a_decimal_in_the_notes_is_one_number():
    text = "Wrote setup guides that cut repeat tickets by 27.5%"
    assert tailor(GUIDES, text, notes="Tickets fell by 27.5%. I used Node.js for it")[0] == text


def test_the_notes_can_finish_a_certification():
    text = "PMP-certified IT support specialist."
    assert tailor("summary", text, notes="I passed the PMP exam in May, so I am PMP certified")[0] == text
    for notes in ("Mention the PMP I am pursuing", "Focus on the PMP"):
        assert tailor("summary", text, notes=notes)[0] == HELP_DESK["summary"]
    assert affirmed("Used Go. Not Rust; some Java but no Scala") == "Used Go\n some Java"


def test_a_description_is_checked_too():
    entry = {"company": "Northwind Health", "title": "Help Desk Technician"}
    for text, kept in (("IT for three clinics", True), ("Internal IT for three clinics, run on ServiceNow", False)):
        data, review = merge_tailored(HELP_DESK, {"experience": [{**entry, "description": text}]})
        assert (data["experience"][0]["description"] == text) is kept
        assert [r["kind"] for r in review] == ([] if kept else ["description"])


@pytest.mark.parametrize("source,text,used", [
    ("Verantwortlich für die Wartung der Server und das Netzwerk", "Zuständig für die Betreuung von Servern und das Netzwerk", True),
    ("Verantwortlich für die Wartung der Server und das Netzwerk", "Zuständig für die Wartung der Server und das Netzwerk mit Kubernetes", False),
    ("Managed The Weekly Payroll For Two Stores", "Processed Weekly Wages For Two Shops", True),
    ("Managed The Weekly Payroll For Two Stores", "Processed Weekly Wages In Workday For Two Shops", False),
    ("RAN THE WEEKLY PAYROLL", "HANDLED WEEKLY PAYROLL RUNS", True)])
def test_where_every_noun_has_a_capital_a_capital_is_no_name(source, text, used):
    kept, review = tailor((0, 0), text, base={"experience": [{"company": "Acme", "title": "Kraft", "bullets": [source]}]})
    assert (kept == text) is used, review


# ── skills ───────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("row,proposed,kept", [
    ("CISSP (in progress), CCNA (expired 2019)", "CISSP, CCNA", "CISSP (in progress), CCNA (expired 2019)"),
    ("Spanish (basic)", "Spanish", "Spanish (basic)"), ("Secret (inactive)", "Secret", "Secret (inactive)"),
    ("PMP - planned, Jira", "Jira, PMP", "Jira, PMP - planned"), ("Basic German, French", "French, German", "French, Basic German"),
    ("CKA, expected 2027", "CKA", "CKA, expected 2027"),
    (["CISSP (in progress)", "Go"], ["Go", "CISSP"], ["Go", "CISSP (in progress)"])])
def test_a_qualification_stays_with_its_skill(row, proposed, kept):
    data, review = merge_tailored({"skills": {"Row": row}}, {"skills": {"Row": proposed}})
    assert data["skills"] == {"Row": kept}
    assert review and all(r["reason"].startswith("The résumé says “") and r["kept"] for r in review)


@pytest.mark.parametrize("row,proposed", [
    ("AWS (EC2, S3), Python (Django)", "Python, AWS"), ("Visual Basic, Excel", "Excel, Visual Basic"),
    ("CISSP (in progress)", "CISSP (pursuing)"), ("Machine Learning, Learning paths", "Learning paths, Machine Learning"),
    ("Spanish (basic), Spanish literature", "Spanish literature"), ("Project planning (Agile)", "Project planning"),
    ("Planned maintenance, Go", "Go, Maintenance"), ("Candidate screening, Interviews", "Interviews, Screening"),
    ("Learning management systems", "Management systems")])
def test_other_details_may_go(row, proposed):
    data, review = merge_tailored({"skills": {"Row": row}, "summary": "Pursuing the CISSP"}, {"skills": {"Row": proposed}})
    assert data["skills"] == {"Row": proposed} and review == []


def test_a_skill_that_another_section_qualifies_is_not_added():
    data, review = merge_tailored(HELP_DESK, {"skills": {"Certifications": "CompTIA A+, CISSP, ITIL", "Tools": "Jira, Python"}})
    assert data["skills"] == {"Certifications": "CompTIA A+, ITIL", "Tools": "Jira, Python"}
    assert [(r["proposed"], r["kept"], r["reason"]) for r in review] == [("CISSP", None, "The résumé says “CISSP - in progress”")]


@pytest.mark.parametrize("label", ["Certifications (in progress)", "Planned certifications"])
def test_the_label_of_a_row_can_qualify_it(label):
    base = {"summary": "Engineer.", "skills": {label: "CISSP, CKA", "Tools": "Go"}}
    _, review = merge_tailored(base, {"summary": "Engineer, CISSP."})
    assert [r["kind"] for r in review] == ["summary"]
    data, review = merge_tailored(base, {"skills": {"Tools": "Go, CKA", label: "CKA, CISSP"}})
    assert data["skills"] == {"Tools": "Go", label: "CKA, CISSP"} and [r["proposed"] for r in review] == ["CKA"]


@pytest.mark.parametrize("skill,shown", [("Go", False), ("React", False), ("Spring", False), ("Spring planning", True), ("Excel", True), ("Helm", True)])
def test_an_ordinary_word_is_no_proof_of_a_skill(skill, shown):
    base = {"skills": {"Tools": "excel, Helm"}, "experience": [{"company": "Shop", "title": "Clerk", "bullets": [
        "Supported the go-live", "Reacted to outages", "Did the spring planning"]}]}
    data, _ = merge_tailored(base, {"skills": {"Tools": f"{skill}, excel"}})
    assert (skill in data["skills"]["Tools"].split(", ")) is shown


# ── names that a word of the résumé seems to show ────────────────────────────

ANA = {"header": {"name": "Ana Ruiz Moreno"}, "summary": "Clerk with 4 years.", "skills": {"Areas": "Accounts payable, Filing, Stock management", "Tools": "Java"},
       "experience": [{"company": "Shop", "title": "Clerk", "bullets": [
           "Worked with physicians and registered nurses", "Drafted papers for the audit manager", "Planned the spring gala", "Lead daily meetings"]},
           {"company": "Bistro Nord", "title": "Sous Chef", "bullets": ["Ran a grill", "Maintained the menu"]}]}


@pytest.mark.parametrize("where,text,said", [
    ("summary", "Clerk with 4 years in AR and AP.", "AR is not"), ("summary", "Clerk with 4 years in AP.", ""),   # her initials; "Accounts payable"
    ((0, 0), "Sent SMS to physicians and nurses", "SMS is not"),
    ("summary", "MD with 4 years.", "MD"), ("summary", "Registered nurse with 4 years.", "nurse"),              # she worked with them
    ("summary", "Audit manager with 4 years.", "manager"), ("summary", "Lead engineer with 4 years.", "Lead"),
    ("summary", "Chef with 4 years in kitchens.", ""), ("summary", "Executive Chef with 4 years.", "Executive"),
    ((0, 0), "Partnered with MDs and nurses", ""), ((0, 2), "Planned the annual Spring Gala", ""), ((0, 2), "Planned the gala in Spring Boot", "Spring"),
    ((0, 1), "Drafted papers in Java for the audit manager", "but not in this role"),
    ((1, 1), "Pioneered the menu", "claims more"), ((1, 1), "Maintained and extended the menu", "")])
def test_what_a_word_of_the_resume_shows(where, text, said):
    kept, review = tailor(where, text, base=ANA)
    assert (kept == text) is (said == "") and said in (review[0]["reason"] if review else "")


def test_a_tool_of_the_skills_is_that_of_the_only_role():
    base = {**ANA, "experience": ANA["experience"][:1]}
    text = "Drafted papers in Java for the audit manager"
    assert tailor((0, 1), text, base=base)[0] == text
    assert tailor((0, 1), text.replace("Java", "Python"), base=base)[0] != text


def test_the_company_of_the_job_is_no_experience():
    """At the start of a sentence a capital says nothing, so the name has to be known."""
    for text, used in (("Contoso clerk with 4 years.", False), ("Contented clerk with 4 years.", True)):
        data, _ = merge_tailored(ANA, {"summary": text}, posting="We sell things.", job_title="Clerk", company="Contoso Ltd")
        assert (data["summary"] == text) is used


def test_a_bullet_may_begin_with_a_word_of_the_job_title():
    text = "Build and restock the grill"
    data, review = merge_tailored(ANA, {"experience": [ANA["experience"][0], {**ANA["experience"][1], "bullets": [text, "Maintained the menu"]}]},
                                  posting="Travel is required.", job_title="Build Engineer")
    assert (data["experience"][1]["bullets"][0], review) == (text, [])
    assert merge_tailored(ANA, {"summary": "Build engineer with 4 years."}, posting="Travel is required.", job_title="Build Engineer")[1] == []
    assert merge_tailored(ANA, {"summary": "Pega engineer with 4 years."}, posting="Travel is required.", job_title="Pega Engineer")[1]


@pytest.mark.parametrize("title,company,posting,summary,said", [
    ("Barista", "", "As a barista you make coffee.", "Barista with 4 years in shops.", ""),         # not on the list, but the posting writes it small
    ("Epic Analyst", "", "This is an epic chance.", "Epic Analyst with 4 years.", "Epic is not"),     # a product all the same
    ("Zwiebel Analyst", "", "Join us.", "Zwiebel Analyst with 4 years.", "Zwiebel is not"),           # a name nobody knows
    ("Solutions Clerk", "Acme Solutions", "", "Solutions Clerk with 4 years.", ""),
    ("Field Clerk", "Field Inc.", "", "Field Clerk with 4 years.", "Field is not"),                   # the employer's name
    ("AI Engineer", "", "", "Engineer with 4 years of AI work.", "AI is not"),                        # a field, outside the title
    ("AI Engineer", "", "", "AI Engineer with 4 years.", ""),
    ("DevOps Engineer", "", "", "DevOps Engineer with 4 years.", ""),
    ("Data Scientist", "", "", "Data Scientist with 4 years.", ""),
    ("Data Scientist", "", "", "Data Scientist with 4 years in data science.", "data science"),
    ("Data Analyst", "", "", "Data Scientist with 4 years.", "Data Scientist"),
    ("Power BI Developer", "", "", "Power BI Developer with 4 years.", "Power"),
    ("Electrician II", "", "", "Electrician II with 4 years.", "Electrician is not"),
    ("Social Worker", "", "we help social workers", "Social Worker with 4 years.", "Social Worker is not"),
    ("Clerk, Tier 2", "", "", "Clerk (Tier 2) with 4 years.", ""), ("Clerk 3", "", "", "Clerk 3 with 4 years.", ""),
    ("Clerk 3", "", "", "Clerk with 4 years and 3 awards.", "3"),                                     # only the mark itself
    ("Clerk II", "", "", "Clerk III with 4 years.", "III"),
    ("Senior Clerk", "", "", "Senior Clerk with 4 years.", "Senior"),
    ("Clerk", "", "", "", "")])
def test_what_a_summary_may_take_from_the_title_of_the_job(title, company, posting, summary, said):
    kept, review = merge_tailored(ANA, {"summary": summary}, posting=posting, job_title=title, company=company)
    assert bool(review) is bool(said) and said in (review[0]["reason"] if review else ""), review


@pytest.mark.parametrize("own,title,used", [
    ("Director of Operations", "Operations Manager", True), ("Head of Support", "Senior Support Specialist", True),
    ("Product Manager", "Senior Support Specialist", False), ("Assistant to the Director", "Operations Manager", False),
    ("Principal Engineer", "Director of Engineering", False), ("Team Lead", "Team Supervisor", False)])
def test_a_rank_below_the_users_own_may_be_used(own, title, used):
    base = {"summary": "Office professional with 6 years.", "experience": [{"company": "Shop", "title": own, "date": "2018 - 2024", "bullets": ["Ran the office"]}]}
    assert (merge_tailored(base, {"summary": f"{title} with 6 years."}, job_title=title)[1] == []) is used


def test_a_certificate_may_be_named_by_the_short_name_of_its_issuer():
    base = {**ANA, "custom_sections": [{"id": "custom:certs0001", "title": "Certifications", "items": [
        {"id": "a", "type": "text", "text": "Solutions Architect - Associate, Amazon Web Services"}]}]}
    assert merge_tailored(base, {"summary": "Clerk with 4 years and an AWS certification."})[1] == []
    assert merge_tailored(base, {"summary": "Clerk with 4 years and an Azure certification."})[1]


def test_a_word_that_is_only_alike_is_not_said_to_be_in_the_resume():
    base = {"summary": "Clerk.", "experience": [{"company": "Customershop", "title": "Clerk", "bullets": ["Filed papers"]},
                                                            {"company": "Alpha", "title": "Clerk", "bullets": ["Answered phones"]}]}
    (item,) = tailor((1, 0), "Answered phones for Customershopping", base=base)[1]
    assert item["reason"] == "Customershopping is not in the résumé or your notes"


# ── the rest ─────────────────────────────────────────────────────────────────

def test_the_names_of_a_posting():
    assert posting_names(POSTING, "Senior Cloud Architect") >= {"zuora", "okta"}
    assert not {"requirements", "you", "cloud"} & posting_names(POSTING, "Senior Cloud Architect")
    assert posting_names("", "") == frozenset() and posting_names(None) == frozenset()


def test_long_and_odd_documents_are_read_quickly():
    text = "Kept (the Azure ledger, and-then-some-" * 2000
    base = {"summary": text, "skills": {"A": text, "B": [None, 5, {"x": 1}]}, "header": "x",
            "experience": [{"company": "Acme", "title": "T", "bullets": [text, None, 7]}, None, "x"]}
    started = time.perf_counter()
    merge_tailored(base, {"summary": text + " Okta", "experience": [{"company": "Acme", "bullets": [text[:9000] + " Okta"]}],
                          "skills": {"A": "Okta"}}, notes=text, posting=text)
    assert time.perf_counter() - started < 20
    assert json.dumps(merge_tailored({}, {"summary": "Okta", "skills": {"a": "b"}}))


def test_the_time_grows_with_the_length_only():
    """Thousands of names, all different, as no résumé has them. Looking each one up in the whole
    text took 20 seconds and more."""
    def names(ending, n=8000):
        return " ".join(f"with N{''.join(chr(97 + int(d)) for d in str(i))}{ending}" for i in range(n))

    started = time.perf_counter()
    for summary, posting in ((names("a"), ""), (names("b"), names("b")), (names("c") + " certification", ""), ("Go React Spring " * 8000, "")):
        base = {"summary": names("z") + "\ncertified" * 4000, "experience": [{"company": "Acme", "title": "T", "bullets": ["x"]}]}
        assert merge_tailored(base, {"summary": summary}, posting=posting)[1]
    assert time.perf_counter() - started < 20


@pytest.mark.parametrize("text,amounts", [
    ("three hundred users", {300}), ("twenty-five and thirty", {25, 30}), ("two dozen shops, one hundred staff", {24, 100}),
    ("two to three days", {2, 3}), ("$1M-5M", {10**6, 5 * 10**6}), ("10K-50K rows", {10_000, 50_000}), ("$1.5MM-2MM", {1_500_000, 2 * 10**6}),
    ("K-12, COVID-19, S3, 3M-8210 and B2B-5", {3 * 10**6}), ("$1M-$5M", {10**6, 5 * 10**6}), ("5-10", {5, 10}),
    ("hundreds of users", {100}), ("two thousand five hundred", {2000, 500}), ("one user", set())])
def test_numbers_in_words(text, amounts):
    from backend.analyzer.tailor_merge import _quantities
    assert _quantities(text) == {(float(a), "") for a in amounts}


@pytest.mark.parametrize("title", ["Bilingual Customer Service Representative", "Bilingual Teller"])
def test_a_title_shows_no_language_skill(title):
    base = {"summary": "Support agent with 6 years.", "experience": [{"company": "Acme", "title": "Support Agent", "bullets": ["Answered calls"]}]}
    data, review = merge_tailored(base, {"summary": f"{title} with 6 years."}, posting="We answer calls.", job_title=title)
    assert data["summary"] == base["summary"] and "Bilingual" in review[0]["reason"]
