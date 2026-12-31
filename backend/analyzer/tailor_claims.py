"""Whether a rewritten text claims something its résumé does not show.

A tailor may reword, reorder and shorten. It may not add a tool, an employer, a school, a
certification, a clearance, a degree, a title or people to lead, and it may not turn a certification
that is in progress, or a clearance that has lapsed, into one that is held. `problems` reads the
new text for such claims and looks each one up in the résumé and the user's notes.

It compares words, so it cannot judge every sentence. A text it is unsure of goes back to the
user's own and into the review list, where the user can read it and decide. Pure.
"""
import re

_TERM_RE = re.compile(r"[^\W_][\w+#.&/]*")


def terms(text) -> set:
    """The words of a text without case and simple endings, for "is this in the résumé"."""
    out = set()
    for term in _TERM_RE.findall(str(text or "").lower().replace("**", "")):
        for part in term.split("/"):
            part = part.rstrip(".&/")
            for ending in ("ing", "ed", "es", "s"):
                if part.endswith(ending) and len(part) > len(ending) + 3:
                    part = part[:-len(ending)]
                    break
            if part and part not in ("and", "or", "of", "the", "in", "for", "with", "to", "a", "on"):
                out.add(part)
    return out


# ── Vocabulary ───────────────────────────────────────────────────────────────

# Tools are claims in any position and any case. Other names are found by their capitals, and the
# first word of a sentence has one anyway, so what a bullet may begin with needs a list.
_TOOLS = frozenset("""
aws azure gcp kubernetes k8s terraform docker podman jenkins ansible splunk okta salesforce servicenow tableau snowflake
python java javascript typescript golang postgresql postgres mysql mariadb mongodb redis kafka hadoop databricks jira
confluence workday netsuite sap hubspot marketo zendesk intercom figma photoshop illustrator powershell linux unix vmware
citrix cisco fortinet crowdstrike sharepoint quickbooks powerbi django nodejs angular graphql elasticsearch datadog
grafana prometheus github gitlab bitbucket airflow dbt looker pytorch tensorflow kotlin scala perl matlab sas stata
autocad solidworks revit intune sccm bigquery redshift dynamodb cassandra rabbitmq openshift cloudformation pulumi argocd
istio nginx tomcat wordpress shopify magento twilio pagerduty hashicorp siem devops devsecops mlops sql nosql php html css
selenium cypress playwright junit cucumber webpack nextjs vuejs blockchain cobol fortran sybase teradata informatica alteryx
qlik zapier marketo pardot mailchimp hootsuite semrush ahrefs seo sem canva wireshark nessus qualys tenable sailpoint
cyberark duo zscaler proofpoint sentinelone kibana logstash openshift mulesoft boomi soc2 hipaa pci gdpr sox iso
""".split())
# Ordinary words that are also tools: a claim only with a capital.
_TOOL_WORDS = frozenset("""
react spark swift rust ruby spring oracle slack excel chef puppet flask notion asana vault helm go sentry concur greenhouse
""".split())
_CREDENTIALS = frozenset("""
pmp capm cissp ccsp sscp cisa cism crisc ceh oscp ccna ccnp ccie ccda cka ckad cks rhce rhcsa mcse mcsa mcitp itil togaf cpa
cfa frm shrm phr sphr csm cspo psm prince2 gsec gcih gpen gcia giac comptia phd mba msc bsc nclex leed
""".split())
# Capitals that name nothing: abbreviations every office uses, and the words of headings and titles
# that a model likes to capitalise. No tool, no title of rank and no credential belongs here.
_PLAIN = frozenset("""
i a api kpi sla slo sli okr roi rca os usd eur gbp chf ui ux qa it hr id url faq sop sme pdf csv us usa uk eu emea apac inc ltd llc am pm
the and or of for with to in on by from at as an
account accounts agile analysis analytics application applications assurance audit automation backend billing budget business
care client clients cloud communication compliance content continuous contract control customer customers data database
delivery deployment design desk development digital documentation efficiency engineering experience finance financial
frontend full growth help impact improvement infrastructure integration internal inventory issue knowledge leadership
logistics maintenance management market marketing migration mobile monitoring network onboarding operation operations
payment payments performance planning platform platforms process processes procurement product production program project
projects purchasing quality recruiting regulatory reliability report reporting requirements research resolution response
review revenue risk sales scheduling security service services site software solution stack stakeholder stakeholders
standard standards strategy success supply support system systems team teams technical technology testing ticket tickets
tool tools training troubleshooting user users vendor vendors web website workflow workflows years year
""".split())
_RANK = frozenset("senior sr principal lead staff head director chief vp vice president executive cto ceo cfo coo ciso cio "
                  "supervisor".split())

# Two ways to write one thing. The résumé showing either one shows the other.
_SAME = [frozenset(g.split("|")) for g in (
    "aws|amazon web services", "gcp|google cloud platform|google cloud", "kubernetes|k8s", "postgresql|postgres",
    "javascript|js", "typescript|ts", "nodejs|node.js|node", "golang|go", "ml|machine learning", "ai|artificial intelligence",
    "ad|active directory", "bi|business intelligence", "ci|continuous integration", "cd|continuous delivery|continuous deployment",
    "id&v|idv|identity verification|identity check|identity checks", "powerbi|power bi", "m365|o365|office 365|microsoft 365",
    "sso|single sign-on|single sign on", "mfa|2fa|multi-factor authentication|two-factor authentication",
    "sre|site reliability", "dr|disaster recovery", "nlp|natural language processing", "html|html5", "css|css3",
    "bachelor|bachelor's|bachelors|bsc|b.sc|bs|b.s|ba|b.a|beng", "master|master's|masters|msc|m.sc|m.s|m.a|meng", "phd|ph.d|doctorate|doctoral",
    "rest|restful", "seo|search engine optimization", "siem|security information and event management", "soc2|soc 2")]
# One way only: PostgreSQL shows SQL, and SQL does not show PostgreSQL.
_SHOWN_BY = {"sql": ("mysql", "postgresql", "postgres", "mariadb", "t-sql", "pl/sql"), "nosql": ("mongodb", "dynamodb", "cassandra"),
             "linux": ("ubuntu", "debian", "red hat", "rhel", "centos"), "unix": ("linux",),
             "kubernetes": ("eks", "gke", "aks", "openshift"), "aws": ("ec2", "eks", "s3", "rds"), "gcp": ("gke", "bigquery"),
             "azure": ("aks",), "erp": ("sap", "netsuite", "oracle", "dynamics"), "ehr": ("epic", "cerner", "meditech", "emr"),
             "emr": ("epic", "cerner", "meditech", "ehr"), "crm": ("salesforce", "hubspot", "dynamics", "zoho")}
# What a credential is called when it is written out.
_LONG_FORMS = {"cpa": "certified public accountant", "pmp": "project management professional", "cfa": "chartered financial analyst",
               "cissp": "certified information systems security professional", "ccna": "cisco certified network associate"}
# "Google" in one line and "Cloud" in another do not make Google Cloud.
_VENDORS = frozenset("google microsoft oracle apache adobe ibm power active visual red amazon".split())


# ── Status: in progress, lapsed, basic ───────────────────────────────────────

_ALWAYS = {   # these qualify what they stand next to, wherever they stand
    "pending": r"in[- ]progress|pursuing|studying (?:for|towards?)|preparing for|working towards?|eligible for|not yet",
    "lapsed": r"inactive|expired|lapsed",
}
_IN_A_LIST = {   # these only in brackets, at an end of a list item, or in the label of the list
    "pending": r"planned|pending|expected|scheduled|anticipated|eligible|enrolled|studying|" + _ALWAYS["pending"],
    "lapsed": r"former|formerly|previously|ended|" + _ALWAYS["lapsed"],
    "level": r"basics?|beginner|elementary|novice|(?:currently|still) learning|limited|intermediate|conversational|coursework|familiar(?:ity)?(?: with)?"
             r"|exposure(?: to)?|working knowledge(?: of)?|hobby|[ab][12]",
}
_KEPT = {   # any of these in the new text keeps the qualification
    "pending": r"toward|towards|pursu\w+|stud(?:y|ying)|prepar\w+|completing|training|target\w*|candidate|" + _IN_A_LIST["pending"],
    "lapsed": r"held|previous|past|prior|" + _IN_A_LIST["lapsed"],
    "level": r"some|introductory|" + _IN_A_LIST["level"],
}


def _compiled(groups: dict, form: str) -> dict:
    return {name: re.compile(form % words, re.IGNORECASE) for name, words in groups.items()}


_ALWAYS_RE = _compiled(_ALWAYS, r"\b(?:%s)\b")
_BRACKET_RE = _compiled(_IN_A_LIST, r"\b(?:%s)\b")
_START_RE = _compiled(_IN_A_LIST, r"^\W*(?:%s)\b")
_END_RE = _compiled(_IN_A_LIST, r"(?:\s[-–—]|[:,])\s*(?:%s)\b[^-–—:]{0,40}$")
_KEPT_RE = _compiled(_KEPT, r"\b(?:%s)\b")
_ONLY_STATUS_RE = _compiled(_IN_A_LIST, r"^\W*(?:%s)\b[\s\d./]*$")
_CREDENTIAL_RE = re.compile(r"\b(?:certifi\w*|certs?|clearance|licen[cs]\w*|degree|exam)\b", re.IGNORECASE)
_QUALIFIABLE_RE = re.compile(r"\b(?:certifi\w*|clearance|degree|exam)\b", re.IGNORECASE)


def with_their_status(pieces) -> list:
    """`pieces`, with one that is only a status ("PMP", "expected 2027") put back to the one before."""
    out = []
    for piece in pieces:
        if out and any(r.match(piece) for r in _ONLY_STATUS_RE.values()):
            out[-1] += ", " + piece.strip()
        elif piece.strip():
            out.append(piece.strip())
    return out


def cut(text: str, stops: str = r"[,;]") -> list:
    """`text` cut at line ends and at `stops`, but not inside brackets. A piece that is only a
    status stays with the one before it."""
    out = []
    for line in text.splitlines():
        depth, start, pieces = 0, 0, []
        closed = line.count("(") == line.count(")")
        for m in re.finditer(rf"[()]|{stops}", line):
            if m.group() in "()":
                depth = max(0, depth + (1 if m.group() == "(" else -1))
            elif not depth or not closed:
                pieces.append(line[start:m.start()])
                start = m.end()
        out += with_their_status([*pieces, line[start:]])
    return out


def _clauses(text: str) -> list:
    return cut(str(text or "").replace("**", ""), r"[,;•|]|[.!?](?=\s|$)")


def _brackets(text: str) -> str:
    return " ".join(re.findall(r"\(([^()]*)\)", text))


def item_status(item: str, label: str = "") -> str | None:
    """How the résumé qualifies one entry of a list: "pending", "lapsed", "level", or None."""
    if re.search(r"visual basic", item, re.IGNORECASE):
        return None
    inside, credential = _brackets(item), _is_credential(item)
    if credential and re.search(r"\bcandidate\b", item, re.IGNORECASE):   # not "Candidate screening"
        return "pending"
    for name, bracket in _BRACKET_RE.items():
        # "Planned maintenance" is a skill; "Planned CKA" is a plan
        if (bracket.search(inside) or (_START_RE[name].search(item) and (credential or name != "pending")) or _END_RE[name].search(item)
                or (name in _ALWAYS_RE and _ALWAYS_RE[name].search(item)) or (label and bracket.search(label))):
            return name
    return None


def keeps_status(text: str, status: str) -> bool:
    return _KEPT_RE[status].search(text) is not None


# ── Names ────────────────────────────────────────────────────────────────────

_TOKEN_RE = re.compile(r"[^\W_][\w+#.&'’]*")
_ABBREVIATION_RE = re.compile(r"\b(?:e\.g|i\.e|incl|vs|etc|approx)\.$", re.IGNORECASE)
_PERIOD_RE = re.compile(r"[qh][1-4]")
_GERMAN = frozenset("und der die das mit für von bei den im zur zum eine einen".split())


def _starts(text: str, at: int) -> bool:
    """Whether the word at `at` begins a sentence, or a part set off by a dash."""
    before = text[max(0, at - 12):at].rstrip(" \t\"“”'‘*")
    if not before and at <= 12:
        return True
    return ((before[-1:] in tuple(".!?:;•\n") and not _ABBREVIATION_RE.search(before))
            or re.search(r"(?:^|\s)[-–—]$", before) is not None)


def _capitals_mean_nothing(text: str) -> bool:
    """German writes every noun with a capital, and some résumés write every word with one."""
    words = [w for w in re.findall(r"[^\W\d_]+", text) if len(w) > 1]
    if len(_GERMAN.intersection(w.lower() for w in words)) >= 2:
        return True
    long = [w for w in words if len(w) > 3]
    return len(long) >= 4 and sum(w[0].isupper() for w in long) >= 0.7 * len(long)


def _low(token: str) -> str:
    return re.sub(r"['’]s?$", "", token.lower().rstrip(".&'’"))


def _names(text: str, loose: bool = False, foreign=frozenset()) -> list:
    """[(start, end, token)] of the words that name something: a tool, an employer, a school, a
    credential, a product. `loose`: a plain capital says nothing in this text. `foreign`: names of
    the posting, so that one is seen at the start of a sentence too."""
    if text.isupper():
        text = text.lower()
    out = []
    for m in _TOKEN_RE.finditer(text):
        token = m.group().rstrip(".&'’")
        low = _low(token)
        singular = low[:-1] if low.endswith("s") else low
        plain = low.replace(".", "")
        if not low or low[0].isdigit() or plain in _PLAIN or (singular in _PLAIN and token[:2].isupper()) or _PERIOD_RE.fullmatch(low):
            continue
        capital, first = token[0].isupper(), _starts(text, m.start())
        body = re.sub(r"['’]s?$", "", token)
        coded = any(c.isupper() for c in body[1:]) or (capital and any(c.isdigit() for c in body)) or "#" in body or "+" in body
        single = len(low) == 1 and (token not in ("R", "C") or text[m.end():m.end() + 1] == "-")
        if (low in _TOOLS or low in _CREDENTIALS or (capital and low in _TOOL_WORDS)
                or (coded and not single) or (capital and first and low in foreign)
                or (capital and not first and not single and not loose)):
            out.append((m.start(), m.start() + len(token), token))
    return out


def posting_names(posting: str, title: str = "") -> frozenset:
    """The names a job posting uses, from its running text: words with a capital in mid-sentence
    that it never writes without one. Headings are skipped, and so are the words of the job title."""
    posting = str(posting or "")[:60_000]
    usual = set(re.findall(r"(?<![^\W_])[a-z][\w+#.&]*", posting)) | terms(title)
    found = set()
    for line in posting.splitlines():
        words = re.findall(r"[^\W\d_]{2,}", line)
        if len(words) >= 5 and sum(w[0].islower() for w in words) * 2 > len(words):
            found.update(_low(token) for start, _, token in _names(line) if not _starts(line, start))
    return frozenset(f for f in found if f not in usual and f not in _PLAIN)


# ── What the résumé shows ────────────────────────────────────────────────────

class Evidence:
    """The words of some lines of the résumé, or of the user's notes, ready to be looked up."""

    def __init__(self, text: str):
        text = str(text or "").replace("**", "")
        self.lines = [line for line in text.splitlines() if line.strip()]
        self.text = text.lower().replace("’", "'")
        self.terms, self.initials, self.acronyms = set(), set(), set()
        for line in self.lines:
            words = [_low(w) for w in _TOKEN_RE.findall(line)]
            for word in words:
                self.terms.add(word)
                self.terms.update(terms(word))
                if len(word) > 3 and word.endswith("s"):
                    self.terms.add(word[:-1])
            letters = [w[0] for w in words if w]
            for size in (3, 4, 5):
                self.initials.update("".join(letters[n:n + size]) for n in range(len(letters) - size + 1))
            self.acronyms.update(a.lower().replace("&", "") for a in re.findall(r"\b[A-Z][A-Z&]{1,4}\b", line))

    def phrase(self, words: str) -> bool:
        return re.search(rf"(?<!\w){re.escape(words)}(?!\w)", self.text) is not None

    def shows(self, token: str) -> bool:
        low = _low(token)
        singular = low[:-1] if low.endswith("s") else low
        if {low, singular} & self.terms or terms(low) & self.terms:
            return True
        if any(self.phrase(other) for group in _SAME if low in group for other in group):
            return True
        if any(self.phrase(other) for other in _SHOWN_BY.get(low, ())):
            return True
        if low in _TOOLS or low in _CREDENTIALS:
            return False
        letters = singular.replace("&", "")
        if token[:2].isupper() and 3 <= len(letters) <= 5 and letters in self.initials:   # "SLO" for "service level objective"
            return True
        if len(low) >= 4 and any(t.endswith(low) for t in self.terms):   # "RTOS" for "FreeRTOS"
            return True
        return len(low) >= 6 and any(t.startswith(low) or (len(t) >= 6 and low.startswith(t)) for t in self.terms)

    def on_one_line(self, *tokens) -> bool:
        wanted = [_low(t) for t in tokens]
        return any(all(re.search(rf"(?<!\w){re.escape(w)}", line.lower()) for w in wanted) for line in self.lines)


def affirmed(notes) -> str:
    """The user's notes without what they rule out: "I never used Kubernetes" shows no Kubernetes."""
    pieces = re.split(r"[;\n]|\.(?=\s|$)|,?\s+but\s+", str(notes or ""))
    return "\n".join(p for p in pieces
                     if not re.search(r"\b(?:never|not|no|without|avoid)\b|n['’]t\b", p, re.IGNORECASE))


_ACHIEVED_RE = re.compile(r"\b(?:pass(?:ed)?|earned|got|received|obtained|granted|renewed|completed|finished|hold|have|am|is|now|active)\b", re.IGNORECASE)


def qualified(sections: str, prose: str, notes: str = "") -> dict:
    """{word: (status, the résumé's own words)} for what the résumé names only with a
    qualification: a PMP it calls "in progress" everywhere. `sections` is résumé text under
    "## " headings; in `prose` only a credential can be qualified. `notes` can say that it is done."""
    found, plain = {}, set()

    def read(clause, status, words):
        for word in words:
            if status:
                found.setdefault(word, (status, clause))
            else:
                plain.add(word)

    heading = label = ""
    for line in sections.splitlines():
        if line.startswith("## "):
            heading = line[3:]
            continue
        row = re.match(r"([^:,()]{1,60}(?:\([^()]*\))?):\s", line) if heading != "Summary" else None
        label = row.group(1) if row else ""
        for whole in _clauses(line[row.end():] if row else line.removeprefix("- ")):
            for clause in re.split(r"\s+(?:and|&)\s+", whole) if "(" in whole else [whole]:
                if heading == "Summary":
                    status = item_status(clause)
                    if status != "level" and not _is_credential(clause):
                        status = None
                else:
                    status = item_status(clause, f"{heading} {label}")
                read(clause, status, _subjects(clause, everything=heading != "Summary"))
    for line in prose.splitlines():
        for clause in _clauses(line):
            status = next((n for n, r in _ALWAYS_RE.items() if r.search(clause)), None) if _is_credential(clause) else None
            read(clause, status, _subjects(clause))
    for clause in _clauses(notes):
        if _ACHIEVED_RE.search(clause) and not any(r.search(clause) for r in _ALWAYS_RE.values()):
            read(clause, None, _subjects(clause))
    return {word: said for word, said in found.items() if word not in plain}


def _is_credential(clause: str) -> bool:
    return (_QUALIFIABLE_RE.search(clause) is not None
            or any(_low(t) in _CREDENTIALS for t in _TOKEN_RE.findall(clause)))


def _subjects(clause: str, everything: bool = False) -> set:
    named = {_low(token) for _, _, token in _names(clause)}
    if everything:   # a list item begins with its subject
        first = _TOKEN_RE.search(re.sub(r"\([^()]*\)", "", clause))
        if first and first.group()[0].isupper():
            named.add(_low(first.group()))
    status = {w for r in _BRACKET_RE.values() for m in r.finditer(clause) for w in m.group().lower().split()}
    return {n for n in named if n not in status and n not in _PLAIN and len(n) > 1}


# ── Claims that need no name ─────────────────────────────────────────────────

_PEOPLE = (r"(?:teams?|staff|engineers|developers|designers|scientists|analysts|consultants|people|employees|technicians|interns|juniors"
           r"|trainees|agents|representatives|managers|nurses|teachers|clerks|assistants|workers|drivers|operators|volunteers)")
_LEADS = (r"\b(?:led|leads?|leading|managed|manages|managing|supervis\w+|headed|heading|directed|directing|hired|hiring"
          r"|oversaw|overseeing)\b")
_TEACHES = r"\b(?:mentor\w*|coach\w*)\b"
_WHOM = rf"(?:\s+[\w-]+){{0,4}}?\s+{_PEOPLE}\b(?!\s+(?:calendar|site|space|meeting|page))"
_LEADERSHIP_RE = re.compile(rf"{_LEADS}{_WHOM}|\bdirect reports\b|\b(?:team|people) (?:lead|leader|leadership|management)\b", re.IGNORECASE)
_TEACHING_RE = re.compile(_TEACHES + _WHOM, re.IGNORECASE)
_LED_RE = re.compile(rf"{_LEADS}|\b(?:ran|run|running|runs|built|grew|manager|supervisor|head|leader|director|chief|foreman)\b", re.IGNORECASE)
_TAUGHT_RE = re.compile(rf"{_LED_RE.pattern}|{_TEACHES}|\b(?:train\w*|taught|teach\w*|onboard\w*|tutor\w*|lead)\b", re.IGNORECASE)
_PEOPLE_RE = re.compile(rf"\b(?:{_PEOPLE}|team|crew|squad|colleagues|members|direct reports|hires|volunteers|students|reports)\b|\b\d+[- ]person\b", re.IGNORECASE)

# (a claim in the new text, what may show it in one line of the résumé)
_CLAIMS = [(re.compile(claim, re.IGNORECASE), re.compile(shown or claim, re.IGNORECASE)) for claim, shown in (
    (r"\btop[- ]secret\b|\bts\s?/\s?sci\b|\bts clearance\b", r"\btop[- ]secret\b|\bts\b"),
    (r"(?<!customs )\b(?:security )?clearance\b(?! (?:sale|item|stock))|\b(?:secret|security)[- ]cleared\b", r"\bclearance\b|\bcleared\b"),
    (r"\bpolygraph\b", None),
    (r"\b(?:certified|licensed|licensure|accredited|chartered)\b",
     r"\bcert|\blicen[cs]|\baccredit|\bcharter|\b(?:" + "|".join(sorted(_CREDENTIALS - {"phd", "mba", "msc", "bsc"})) + r")\b"),
    (r"\bph\.?\s?d\b|\bdoctora\w+", None),
    (r"\bmaster'?s (?:degree|in)\b|\bmaster of\b", r"\bmaster'?s\b|\bmaster of\b|\bm\.?(?:sc|eng|ba)\b|\bm\.[sa]\b|(?<!\d )\bms\b(?! (?:sql|office|excel|word|teams|project))"),
    (r"\bbachelor", r"\bbachelor|\bb\.?(?:sc|s|a|eng|tech)\b"),
    (r"(?<![\d-])\b(?:university |college )?degree (?:in|from|holder)\b|\bgraduate of\b",
     r"\bdegree\b|\buniversity\b|\bcollege\b|\bbachelor|\bmaster'?s|\bdiploma\b|\b[bm]\.?(?:sc|s|a|eng|ba)\b|\bph\.?d"),
    (r"\b(?:company|enterprise|organi[sz]ation|firm|nation|world|agency)[- ]?wide\b|\bglobal(?:ly)?\b|\bmultinational\b|\binternational(?:ly)?\b",
     r"wide\b|\bglobal|\bmultinational|\binternational|\b(?:all|every|entire|whole|across|everyone|countries|regions|offices|sites|continents)\b"),
    (r"\baward[- ]winning\b|\b(?:won|received|earned) (?:[\w-]+ ){0,4}awards?\b", r"\baward|\bprize|\bhono[u]?r|\brecogni[sz]|\bwinner"),
    (r"\bpatent(?:s|ed)?\b", None),
    (r"\b(?:co-?)?found(?:er|ed)\b", r"\bfound(?:er|ed|ing)\b|\bstarted\b|\bset up\b|\bestablished\b|\blaunched\b"),
    (r"\bbudgets?\b", r"\bbudget|\bspend|\bcosts?\b|[$€£]|\bp&l\b"),
    (r"\bboard of directors\b|\bc-(?:suite|level)\b", r"\bboard\b|\bexecutive|\bc-|\bc[etfio]o\b|\bleadership\b"),
    (r"\bmachine[- ]learning\b|\bdeep learning\b", r"\b(?:machine|deep)[- ]learning\b|\bml\b"),
    (r"\bartificial intelligence\b|\bgenerative ai\b", r"\bartificial intelligence\b|\bai\b|\bllm|\bmachine learning\b"),
    (r"\bdata scien\w+", r"\bdata scien"),
    (r"\bpenetration test\w*|\bethical hack\w*", r"\bpen(?:etration)?[- ]?test|\bethical hack"),
    (r"\bcitizen(?:ship)?\b|\bgreen card\b", None),
)]
_ACTIVE_RE = re.compile(r"\b(?:active|current|valid)\b(?! directory)(?=(?:\s+[\w/+-]+){0,3}\s+(?:clearance|certifi\w+|licen[cs]e)\b|\s+(?:top\s+)?secret\b|\s+ts\b)", re.IGNORECASE)
_HELD_RE = re.compile(r"\b(?:active|current|valid)\b(?! directory)", re.IGNORECASE)
_HELD_THING_RE = re.compile(r"\bclearance\b|\bsecret\b|\bcertif|\blicen[cs]|\bts\b", re.IGNORECASE)
_CERTIFIED_IN_RE = re.compile(r"\b([^\W_][\w+#]*)[- ]certified\b|\bcertified\s+((?:in\s+)?[A-Z][\w+#]*)")
_RANK_RE = re.compile(
    r"\b(senior|sr|principal|director|vice president|vp|chief|head)\b(?!\s+(?:stakeholder|leader|manage|executive|staff|officer|office))"
    r"|\b(lead) (?:[a-z]+ )?(?:engineer|developer|architect|analyst|designer|consultant|scientist|administrator)\b"
    r"|\b(staff) (?:software |site |reliability )*(?:engineer|sre|developer|designer|scientist)\b|\b(manager)\b", re.IGNORECASE)
_HELPED_RE = re.compile(r"^\W*(?:assist(?:ed|ing|s)?|help(?:ed|ing|s)?|contribut\w+|participat\w+|shadow(?:ed|ing)|support(?:ed|ing|s)|aided|took part)\b", re.IGNORECASE)
_HELPED_ANYWHERE_RE = re.compile(r"\b(?:assist\w*|help\w*|contribut\w+|participat\w+|shadow\w*|support\w*|aid(?:ed|ing)|part (?:of|in)|joined)\b", re.IGNORECASE)
_TOOK_CHARGE_RE = re.compile(r"\b(?:led|leading|architected|spearheaded|directed|headed|managed|owned|drove|oversaw|supervised|founded|pioneered|orchestrated)\b", re.IGNORECASE)


def _spelled(found: list) -> str:
    """"AWS, Azure and Kubernetes are" or "Okta is"."""
    words = [w if w[:1].isupper() or not w[:1].isalpha() else f"“{w}”" for w in dict.fromkeys(found)]
    return f"{words[0]} is" if len(words) == 1 else f"{', '.join(words[:-1])} and {words[-1]} are"


def not_shown(found: list) -> str:
    return f"{_spelled(found)} not in the résumé or your notes"


def _joined(text: str, spans: list) -> list:
    """The names at `spans`, neighbours put back together: "Google", "Cloud" is "Google Cloud"."""
    out = []
    for start, end in sorted(spans):
        if out and not text[out[-1][1]:start].strip(" /-&"):
            out[-1][1] = end
        else:
            out.append([start, end])
    return [text[a:b] for a, b in out]


def problems(text: str, near: list, everywhere: list, pending: dict, *, source: str | None = None,
             used: list | None = None,
             summary: bool = False, title: str = "", foreign=frozenset(), numbers: list = ()) -> str:
    """Why `text` cannot stand, for the user to read, or "" when nothing speaks against it.

    `near` is the evidence for this text (its own role and the sections about the person as a
    whole), `used` the part of it that can show a tool, when that is less, and `everywhere` all of the résumé and the notes. `source` is the text it rewrites, and
    `numbers` the quantities already found to be new. A summary may open with the title of the job
    it is written for (the prompt asks for that), but not with a rank or a tool from it."""
    text = str(text).replace("**", "").replace("’", "'")
    loose = _capitals_mean_nothing(source or "") or (_capitals_mean_nothing(text) and len(_GERMAN & set(text.lower().split())) >= 2)
    where_used = near if used is None else used
    aimed = (terms(title) - _RANK - _TOOLS - _CREDENTIALS) if summary else set()
    named = _names(text, loose, foreign)
    absent, elsewhere = [], []

    for start, end, token in named:
        # A tool in the list of skills was used somewhere, which does not say that it was in this role.
        tool = _low(token) in _TOOLS or _low(token) in _TOOL_WORDS
        if any(e.shows(token) for e in (where_used if tool else near)) or terms(token) & aimed or _abbreviated(text, start, near):
            continue
        (elsewhere if any(e.shows(token) for e in everywhere) else absent).append((start, end))
    for (a, _, one), (b, end, two) in zip(named, named[1:], strict=False):
        if (_low(one) in _VENDORS and text[a + len(one):b] == " " and (a, a + len(one)) not in absent and (b, end) not in absent
                and not any(e.on_one_line(one, two) for e in everywhere)):
            absent += [(a, a + len(one)), (b, end)]

    lines = [line for e in near for line in e.lines]
    for claim, shown in _CLAIMS:
        absent += [m.span() for m in claim.finditer(text)][:1] if claim.search(text) and not any(shown.search(x) for x in lines) else []
    for short, written_out in _LONG_FORMS.items():
        m = re.search(written_out, text, re.IGNORECASE)
        if m and not any(e.phrase(short) or e.phrase(written_out) for e in near):
            absent.append(m.span())
    m = _ACTIVE_RE.search(text)
    if m and not any(_HELD_RE.search(x) and _HELD_THING_RE.search(x) for x in lines):
        absent.append(m.span())
    for claim, shown in ((_LEADERSHIP_RE, _LED_RE), (_TEACHING_RE, _TAUGHT_RE)):
        m = claim.search(text)
        if m and not any(shown.search(x) and _PEOPLE_RE.search(x) for x in lines):
            absent.append(m.span())
    if summary:
        for rank, m in {m.group(m.lastindex).lower(): m for m in _RANK_RE.finditer(text)}.items():
            shown = {"senior", "sr"} if rank in ("senior", "sr") else {rank}
            if rank not in aimed and not any(e.phrase(r) for e in near for r in shown):
                absent.append(m.span(m.lastindex))

    # An overlap ("TS/SCI clearance" and "clearance") is one claim.
    spans = [s for s in set(absent) if not any(o != s and o[0] <= s[0] and s[1] <= o[1] for o in absent)]
    out = []
    if numbers or spans:
        out.append(not_shown([*numbers, *_joined(text, spans)]))
    if elsewhere:
        out.append(f"{_spelled(_joined(text, elsewhere))} in the résumé, but not in this role")
    out += _certified_without_proof(text, lines) if not spans else []
    said = unqualified(text, pending)
    if said:
        out.append(f"The résumé says “{said[:120]}”")
    if source and _HELPED_RE.search(source) and not _TOOK_CHARGE_RE.search(source) and _TOOK_CHARGE_RE.search(text) and not _HELPED_ANYWHERE_RE.search(text):
        out.append(f"The résumé says “{' '.join(source.replace('**', '').split()[:8])}…”, and this claims more")
    if not out and _shares_nothing(text, everywhere):
        out.append("Nothing in the résumé or your notes shows this")
    return ". ".join(out)


def _abbreviated(text: str, start: int, near: list) -> bool:
    """Whether the name at `start` is part of what the résumé has as letters: "Know Your Customer"
    where it says KYC. Not for a tool, whose letters can stand for anything."""
    words = [(m.start(), _low(m.group())) for m in _TOKEN_RE.finditer(text)]
    at = next((n for n, (s, _) in enumerate(words) if s == start), None)
    if at is None or words[at][1] in _TOOLS or words[at][1] in _CREDENTIALS:
        return False
    for size in (3, 4, 5, 2):
        for first in range(max(0, at - size + 1), min(at, len(words) - size) + 1):
            window = [w for _, w in words[first:first + size]]
            if all(window) and not _TOOLS & set(window) and any("".join(w[0] for w in window) in e.acronyms for e in near):
                return True
    return False


def _certified_without_proof(text: str, lines: list) -> list:
    """"AWS-certified" needs a line about the certificate; AWS in a list of tools is not one."""
    for m in _CERTIFIED_IN_RE.finditer(text):
        what = re.sub(r"^in\s+", "", m.group(1) or m.group(2))
        low = _low(what)
        if low in _CREDENTIALS or low in ("a", "the", "is", "was", "fully", "and", "in", "professional", "professionals"):
            continue
        proof = re.compile(rf"(?<!\w){re.escape(low)}(?!\w)", re.IGNORECASE)
        if not any(proof.search(x) and _CREDENTIAL_RE.search(x) for x in lines):
            return [not_shown([m.group()])]
    return []


def unqualified(text: str, pending: dict) -> str:
    """The résumé's own words for something `text` names without the qualification it has there."""
    if not pending:
        return ""
    for short, written_out in _LONG_FORMS.items():
        text = re.sub(written_out, short.upper(), text, flags=re.IGNORECASE)
    for clause in _clauses(text):
        for m in _TOKEN_RE.finditer(clause):
            low = _low(m.group())
            named = m.group()[0].isupper() or low in _TOOLS or low in _CREDENTIALS or "clearance" in clause.lower()
            if low in pending and named and not keeps_status(clause, pending[low][0]):
                return pending[low][1]
    return ""


def _shares_nothing(text: str, everywhere: list) -> bool:
    """A long text without one word of the résumé is about something else. A short one may just be
    in other words."""
    words = {w[:5] for w in re.findall(r"[^\W\d_]{5,}", text.lower())}
    words -= {"prese", "curre"}   # the dates of a role say "Present"
    return len(words) >= 8 and not any(w in words for e in everywhere for w in {t[:5] for t in e.terms})
