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
vue autocad solidworks revit intune sccm bigquery redshift dynamodb cassandra rabbitmq openshift cloudformation pulumi argocd
istio nginx tomcat wordpress shopify magento twilio pagerduty hashicorp siem devops devsecops mlops sql nosql php html css
selenium cypress playwright junit cucumber webpack nextjs vuejs blockchain cobol fortran sybase teradata informatica alteryx
qlik zapier marketo pardot mailchimp hootsuite semrush ahrefs seo sem canva wireshark nessus qualys tenable sailpoint
cyberark duo zscaler proofpoint sentinelone kibana logstash openshift mulesoft boomi soc2 hipaa pci gdpr sox iso
""".split())
# Ordinary words that are also tools: a claim, and a proof, only with a capital (or as an entry of a list).
TOOL_WORDS = frozenset("""
react spark swift rust ruby spring oracle slack excel chef puppet flask notion asana vault helm go sentry concur greenhouse
""".split())
# What follows, or comes before, one of them when it is only a word: "Go live", "React to", "each Spring".
_WORD_BEFORE = {"go": "live to beyond above forward ahead out through over into back", "react": "to quickly promptly calmly",
                "excel": "at in", "spring": "semester term season break sale cleaning summer loaded", "swift": "response responses resolution action",
                "rust": "proof", "spark": "interest ideas ignition plug plugs", "concur": "with", "slack": "time"}
_WORD_BEFORE = {word: frozenset(after.split()) for word, after in _WORD_BEFORE.items()}
_SEASON_RE = re.compile(r"\b(?:each|every|last|this|next|during|by)\s+$", re.IGNORECASE)
_CREDENTIALS = frozenset("""
pmp capm cissp ccsp sscp cisa cism crisc ceh oscp ccna ccnp ccie ccda cka ckad cks rhce rhcsa mcse mcsa mcitp itil togaf cpa
cfa frm shrm phr sphr csm cspo psm prince2 gsec gcih gpen gcia giac comptia phd mba msc bsc nclex leed
rn lpn lvn np aprn crna cna emt acls bls ccrn md jd dds dvm eit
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
review revenue risk sales scheduling security service services site sku software solution stack stakeholder stakeholders
standard standards strategy success supply support system systems team teams technical technology testing ticket tickets
tool tools training troubleshooting user users vendor vendors web website workflow workflows years year
""".split())
_RANK = frozenset("senior sr principal lead staff head director chief vp vice president executive cto ceo cfo coo ciso cio "
                  "supervisor".split())
# What a job title is made of besides its field. Of the title a copy is written for, only these may
# be used without the résumé showing them: no tool, employer, rank or licensed profession is here.
_ROLE_NOUNS = frozenset("""
administrator admin advisor agent analyst architect assistant associate consultant coordinator dba designer developer engineer
expert generalist intern officer operator planner professional programmer representative researcher scientist specialist
strategist technician technologist tester trainee trainer writer
""".split())
# The ordinary words of job titles. A summary may take them from the title of the job, because they
# name a kind of work. No tool, product, credential, licensed profession or rank belongs here.
_TITLE_WORDS = frozenset("""
academic access accounting acquisition activities actuarial administration administrative admissions advertising aerospace
agriculture animal area art assembly assistance attendant auditor auto automotive bakery bank banking bar barista bartender
benefits biomedical bookkeeper bookkeeping branch brand build building buyer call camp caregiver carpenter case cashier
catering center centre chain channel chat chemical child childcare city civil claims cleaner cleaning clerical clerk clinical
collections commerce commercial community companion computer configuration construction controls conversion cook copywriter
corporate cost counter courier creative credit crew custodian cyber cybersecurity day delivery demand demonstrator dental
department desktop dining dispatcher distribution district diversity document documents driver ecommerce editor editorial
education electrical electronic electronics email embedded employee employment energy entry environment environmental equipment
equity estate events evening event executive expansion export fabrication facilities facility family farm fashion field file
fitness fleet floor food forklift foundation freight front fulfillment functional fund fundraising furniture game games garden
generation graphic grant grants grocery grounds groundskeeper guest handler health healthcare helper help home hospitality host
hostess hotel household housekeeper housekeeping housing human immigration implementation import inbound industrial information
injection innovation inside insight insights inspection inspector installation installer instructional insurance integrations
interior investment investments janitor janitorial junior kitchen lab labor laboratory laborer labour landscape language laundry
leasing learning legal lending liaison library licensing life line load loan loss loyalty machine machinist maintainer
manufacturing material materials mechanic mechanical media medical member membership merchandise merchandiser merchandising
methods mortgage motion museum music natural night nutrition office online optical order orders outbound outdoor outreach
outside overnight packaging packer painter parking part partner partners partnerships parts patient payroll people personal
personnel physical picker plant pre prep presales press prevention pricing private process producer production professional
programs promotions property proposal public publishing quantitative reader real receiver receiving reception receptionist
records recovery recruiter recruitment referral refrigeration regional rehabilitation relationship relationships relations remote
renewable renewals rental repair research reservations residential resource resources respiratory restaurant retail retention
returns robotics route safety scheduler school science seasonal secretary secured sensor server servers setter shift shipping
shop signal simulation social solutions sound sourcing spa space special stock stockroom store storage structural student
studio success supply surgical survey sustainability tax teller telecom territory test textile theater therapy time title tooling
trade traffic transaction transcriptionist transit translation translator transportation travel treasury truck underwriter
underwriting university utilities utility validation value vehicle verification video virtual visual visitor waiter waitress
warranty waste water weekend wealth welder welding wholesale wildlife wind window wireless women wood worker workforce workplace
workshop writing youth
""".split())
# A field of work that is a claim by itself and not in the name of a role: "AI Engineer with 6 years in retail".
_TITLE_FIELDS = frozenset("ai ml bi nlp hvac it hr pr ar vr rf qa ux ui devops devsecops mlops seo sem machine learning data".split())
# Ordinary words that are products as well. The posting writing one in lower case does not make it ordinary.
_PRODUCT_WORDS = frozenset("""
epic unity monday drift stripe square segment sage zoom box canvas unreal cursor blender maya outlook word gusto lever workable
rippling expensify pega informatica amplitude mixpanel braze iterable klaviyo gong toast clover procore relativity
""".split())
_LICENSED_RE = re.compile(
    r"\b(?:registered [a-z]+|licensed(?: [a-z]+)*|certified(?: [a-z]+)*|chartered(?: [a-z]+)*|(?:social|case) worker|nurses?|nursing assistant"
    r"|midwife|physician(?:'s)?(?: assistant)?|doctor|surgeon|dentist|hygienist|pharmacist|pharmacy technician|psychologist|psychiatrist"
    r"|therapist|counsell?or|veterinar\w+|paramedic|radiograph\w+|sonographer|phlebotomist|optometrist|optician|chiropractor"
    r"|attorney|lawyer|solicitor|barrister|paralegal|notary|judge|electrician|plumber|teacher|pilot|broker|realtor|barber|cosmetologist"
    r"|esthetician|surveyor|embalmer)\b", re.IGNORECASE)
# "Software Engineer II", "Backend Engineer (L4)", "Help Desk Analyst Tier 2": the employer's own scale, which says nothing to a reader.
_LEVEL_MARK_RE = re.compile(r"\b(?:(?:[Tt]ier|[Ll]evel|[Gg]rade|[Bb]and|TIER|LEVEL|GRADE|BAND)[ -]?(?:[1-9]|I{1,3}|I?V)|(?:L|T|E|P|IC)[1-9]|I{1,3}|I?V)\b")
_NUMBERED_RE = re.compile(r"\b([A-Za-z]+) ([1-5])(?=\s*(?:$|[,(/|–-]))")
_RANK_LEVELS = {"senior": 1, "sr": 1, "lead": 2, "supervisor": 2, "foreman": 2, "staff": 2, "manager": 3, "principal": 3, "head": 4,
                "director": 4, "vp": 5, "vice president": 5, "president": 6, "chief": 6}

# Two ways to write one thing. The résumé showing either one shows the other.
_SAME = [frozenset(g.split("|")) for g in (
    "aws|amazon web services", "gcp|google cloud platform|google cloud", "kubernetes|k8s", "postgresql|postgres",
    "javascript|js", "typescript|ts", "nodejs|node.js|node", "golang|go", "ml|machine learning", "ai|artificial intelligence",
    "ad|active directory", "bi|business intelligence", "ci|continuous integration", "cd|continuous delivery|continuous deployment",
    "id&v|idv|identity verification|identity check|identity checks", "powerbi|power bi", "m365|o365|office 365|microsoft 365",
    "sso|single sign-on|single sign on", "mfa|2fa|multi-factor authentication|two-factor authentication",
    "sre|site reliability", "dr|disaster recovery", "nlp|natural language processing", "html|html5", "css|css3",
    "bachelor|bachelor's|bachelors|bsc|b.sc|bs|b.s|ba|b.a|beng", "master|master's|masters|msc|m.sc|m.s|m.a|meng", "phd|ph.d|doctorate|doctoral",
    "rest|restful", "vue|vuejs|vue.js", "rn|registered nurse", "ed|er|emergency department|emergency room",
    "md|physician|doctor of medicine", "mds|physicians", "lpn|licensed practical nurse", "np|nurse practitioner", "seo|search engine optimization", "siem|security information and event management", "soc2|soc 2")]
# These letters mean only what _SAME says, or a degree: "Maria Lopez" does not show ML.
_ONE_MEANING = frozenset(name for group in _SAME for name in group if " " not in name) | {"ms", "ma"}
# One way only: PostgreSQL shows SQL, and SQL does not show PostgreSQL.
_SHOWN_BY = {"sql": ("mysql", "postgresql", "postgres", "mariadb", "t-sql", "pl/sql", "snowflake", "bigquery", "redshift"), "nosql": ("mongodb", "dynamodb", "cassandra"),
             "linux": ("ubuntu", "debian", "red hat", "rhel", "centos"), "unix": ("linux",),
             "kubernetes": ("eks", "gke", "aks", "openshift"), "aws": ("ec2", "ecs", "eks", "s3", "rds", "dynamodb", "cloudformation", "redshift"), "gcp": ("gke", "bigquery"),
             "azure": ("aks",), "erp": ("sap", "netsuite", "oracle", "dynamics"), "ehr": ("epic", "cerner", "meditech", "emr"),
             "emr": ("epic", "cerner", "meditech", "ehr"), "crm": ("salesforce", "hubspot", "dynamics", "zoho"),
             "python": ("django", "flask", "fastapi", "pandas", "numpy", "pytest", "pytorch"),
             "javascript": ("react", "angular", "vue", "vue.js", "node.js", "nodejs", "jquery", "typescript"), "java": ("spring", "hibernate"),
             "php": ("laravel", "symfony"), "ruby": ("ruby on rails", "rails")}
# Whose product it is may be said of a product the résumé shows. Only names that mean nothing else:
# "projects" in the résumé does not show Microsoft Project.
_MAKERS = {"microsoft": "excel azure sharepoint powerpoint visio intune power_bi sql_server active_directory",
           "amazon": "aws ec2 ecs eks s3 rds redshift dynamodb", "apache": "kafka spark airflow hadoop cassandra tomcat",
           "google": "bigquery gke gcp", "atlassian": "jira confluence bitbucket", "adobe": "photoshop illustrator indesign",
           "hashicorp": "terraform vault", "oracle": "netsuite"}
_MAKERS = {maker: tuple(p.replace("_", " ") for p in products.split()) for maker, products in _MAKERS.items()}
# Short forms that are looked up as what they stand for, in the résumé and in the new text.
_WRITTEN_OUT = [(re.compile(short), full) for short, full in (
    (r"\bMS(?=[ -](?:Project|Office|Excel|Word|SQL|Teams|Access|Visio|Outlook|PowerPoint|Dynamics|SharePoint|Azure|Windows|365)\b)", "Microsoft"),
    (r"\b[Mm]ed[- ][Ss]urg\b", "medical-surgical"))]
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
_ALSO_GERMAN = _GERMAN | frozenset("um am an auf des dem zu sowie nach durch als".split())
_ENGLISH = frozenset("the and of to with for on by from".split())   # not "at": flatten puts it between title and employer
_ROMANCE = frozenset("de la le les et du des en el los las del con para por une".split())


def written_out(text) -> str:
    text = str(text or "").replace("**", "")
    for short, full in _WRITTEN_OUT:
        text = short.sub(full, text)
    return text


def is_german(text: str) -> bool:
    """Whether a whole résumé or posting is in German, by its small words. One bullet has too few."""
    words = [w.lower() for w in re.findall(r"[^\W\d_]+", text)]
    small = [w for w in words if w in _ALSO_GERMAN]
    enough = len(set(small)) >= 2 or (small and re.search(r"[äöüß]", text, re.IGNORECASE))
    return bool(enough) and len(small) > sum(w in _ENGLISH or w in _ROMANCE for w in words)


def _is_english(text: str) -> bool:
    words = {w.lower() for w in re.findall(r"[^\W\d_]+", text)}
    return len(words & _ENGLISH) >= 2 and not words & _GERMAN


_TOOL_WORD_RE = re.compile(rf"(?<!\w)({'|'.join(sorted(TOOL_WORDS))})(?!\w)", re.IGNORECASE)


def _tool_words(text: str) -> dict:
    """{position: word} of the ordinary words that stand for a tool in `text`: "React screens", not
    "reacted", "React to outages" or "go-live". Without a capital only as an entry of a list."""
    found = {}
    for m in _TOOL_WORD_RE.finditer(text):
        word, after, before = m.group().lower(), text[m.end():m.end() + 14], text[max(0, m.start() - 10):m.start()]
        following = re.match(r"[ \t-]*([^\W_]*)", after).group(1).lower()
        if following in _WORD_BEFORE.get(word, ()) or (word == "spring" and (following[:4].isdigit() or _SEASON_RE.search(before))):
            continue
        entry = re.search(r"(?:^|[,;:(/|•\n])\s*$", before) and re.match(r"\s*(?:[,;)/|\n]|$)", after)
        if m.group()[0].isupper() or (entry and (m.start() < 10 or before.strip())):
            found[m.start()] = word
    return found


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
    tool_words = _tool_words(text)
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
        if low in TOOL_WORDS:
            if m.start() in tool_words:
                out.append((m.start(), m.start() + len(token), token))
            continue
        body = re.sub(r"['’]s?$", "", token)
        coded = any(c.isupper() for c in body[1:]) or (capital and any(c.isdigit() for c in body)) or "#" in body or "+" in body or low.endswith(".js")
        single = len(low) == 1 and (token not in ("R", "C") or text[m.end():m.end() + 1] == "-")
        if (low in _TOOLS or low in _CREDENTIALS or (coded and not single) or (capital and low in foreign)
                or (capital and not first and not single and not loose)):
            out.append((m.start(), m.start() + len(token), token))
    return out


_WHO_RE = re.compile(r"(?:^|[.!?]\s+)([A-Z][\w&.'-]*)\s+(?:is|was|has|runs|builds|makes|offers|provides|helps|powers|operates|delivers|serves)\b"
                     r"(?! (?:required|provided|preferred|expected|needed|necessary|offered|important|key|essential|a must|a plus)\b)", re.MULTILINE)
_NOBODY = frozenset("this that it he she there here what who which where how everyone everything nobody nothing each one our your their "
                    "all candidate applicant position role salary".split())


def posting_names(posting: str, title: str = "", company: str = "") -> frozenset:
    """The names a job posting uses and never writes without a capital: those in mid-sentence, a
    sentence's "Fabrikam runs ...", the company, and what `title` says besides the kind of role.
    Headings are skipped. In German every noun has a capital, so only names with a form of their own count."""
    posting = str(posting or "")[:60_000]
    usual = set(re.findall(r"(?<![^\W_])[a-z][\w+#.&]*", posting))
    german = is_german(posting)
    found = set()
    for line in posting.splitlines():
        words = re.findall(r"[^\W\d_]{2,}", line)
        if len(words) >= 5 and (german or sum(w[0].islower() for w in words) * 2 > len(words)):
            found.update(_low(token) for start, _, token in _names(line, german) if not _starts(line, start))
    if not german:
        found.update(low for low in map(_low, _WHO_RE.findall(posting)) if low not in _NOBODY)
        found.update(_low(token) for token in _TOKEN_RE.findall(str(title or "")) if token[0].isupper() and len(token) > 2)
    found.update(_low(token) for token in _TOKEN_RE.findall(str(company or "")) if token[0].isupper() and len(token) > 2)
    return frozenset(f for f in found if f not in usual and f not in _PLAIN and f not in _ROLE_NOUNS and f not in _RANK)


class JobTitle:
    """What a summary may take from the title of the job it is written for, without the résumé showing it."""

    def __init__(self, title: str = "", company: str = "", posting: str = "", own_titles=()):
        """`own_titles`: the titles the user has had, for the rank."""
        title, posting = str(title or ""), str(posting or "")[:60_000]
        marks = []
        for m in _LEVEL_MARK_RE.finditer(title):
            before = re.findall(r"\w+", title[:m.start()])
            if m.group() == "I":       # only after the title: elsewhere it is the writer
                marks += [rf"(?<=\b{before[-1]} )I\b"] if before else []
            else:
                marks.append(rf"\b{re.escape(m.group())}\b".replace("\\ ", "[ -]?").replace("\\-", "[ -]?"))
        marks += [rf"(?<=\b{word} ){number}\b(?![%.]\d)" for word, number in _NUMBERED_RE.findall(title)]
        self._marks = re.compile("|".join(sorted(marks, key=len, reverse=True))) if marks else None
        others = [m for m in marks if not m.endswith(r" )I\b")]
        self._letter_marks = re.compile("|".join(sorted(others, key=len, reverse=True))) if others else None
        found = {_low(t) for t in _TOKEN_RE.findall(title)} - {""}
        barred = {w for m in _LICENSED_RE.finditer(title) for w in map(_low, _TOKEN_RE.findall(m.group()))}
        barred |= found & {"bilingual", "multilingual", "trilingual"}      # a skill, not a kind of work
        # Claims, also where the posting writes them small, at the start of the summary too.
        self.names = frozenset(barred | found & _PRODUCT_WORDS)
        # A name of one word is the employer's whatever it means; "Acme Solutions" does not take "Solutions".
        name = [_low(t) for t in _TOKEN_RE.findall(re.sub(r"\b(?:inc|corp|ltd|llc|gmbh|plc|co)\b\.?|\bthe\b", "", str(company or ""), flags=re.IGNORECASE))]
        barred |= set(name) if len(name) == 1 else {n for n in name if n not in _TITLE_WORDS and n not in _PLAIN}
        ranks = self._ranks(title)
        barred |= _RANK - {"executive", "staff"} | {"manager", "foreman", "leader"} | ranks
        if re.search(r"\blead generation\b", title, re.IGNORECASE):
            barred.discard("lead")
        usual = set(re.findall(r"(?<![^\W_])[a-z][\w+#.&]*", posting))
        products = _TOOLS | TOOL_WORDS | _CREDENTIALS | _VENDORS | _PRODUCT_WORDS | {"google", "microsoft"}
        self.words = frozenset(w for w in found - barred if w in _TITLE_WORDS or w in _PLAIN or w in _ROLE_NOUNS or w == "staff"
                               or (w in usual and w not in products))
        self.fields = frozenset(w for w in found - barred if w in _TITLE_FIELDS)
        own = max((_RANK_LEVELS.get(r, 0) for t in own_titles if not re.search(r"\bassistant\b|\bassociate\b", str(t), re.IGNORECASE)
                   for r in self._ranks(str(t)) if r != "manager"), default=0)
        self.ranks = frozenset(r for r in ranks if _RANK_LEVELS.get(r, 9) < own)   # a director may be called a manager

    @staticmethod
    def _ranks(title: str) -> set:
        return {m.group(m.lastindex).lower() for m in _RANK_RE.finditer(title)}

    def without_marks(self, text: str, letter: bool = False) -> str:
        """`letter`: a bare "I" stays, for there it is the writer: "As a Software Engineer I have ..."."""
        marks = self._letter_marks if letter else self._marks
        return marks.sub("", text) if marks else text

    def allows(self, text: str, start: int, end: int, claim: bool = False) -> bool:
        """Whether the words at `start` are only the kind of work the title names. A field, such as AI,
        and what is a `claim` by itself, such as data science, only in the name of the role: "AI
        Engineer", and not "6 years of AI"."""
        said = [_low(t) for t in _TOKEN_RE.findall(text[start:end])]
        if said and not claim and all(w in self.words or w in self.ranks for w in said):
            return True
        role = r"\s*(?:[/&-]\s*)?(?:[^\W\d_]+\s+)?(?:" + "|".join(_ROLE_NOUNS) + r")\b"
        return (bool(said) and all(w in self.fields or w in self.words for w in said)
                and (said[-1] in _ROLE_NOUNS or re.match(role, text[end:], re.IGNORECASE) is not None))


# ── What the résumé shows ────────────────────────────────────────────────────

_BECAME_RE = re.compile(r"\bpromoted\b|\b(?:acted|acting|served|worked) as\b", re.IGNORECASE)


class Evidence:
    """The words of some lines of the résumé, or of the user's notes, ready to be looked up."""

    def __init__(self, text: str, person: str = "", role: bool = False):
        """`person` is read too, but the initials of a name stand for nothing: "Ana Ruiz" is no AR.
        `role`: the text is one role, whose bullets speak of other people's titles too."""
        text, person = written_out(text), written_out(person)
        own = len([line for line in text.splitlines() if line.strip()])
        text = f"{text}\n{person}"
        self.lines = [line for line in text.splitlines() if line.strip()]
        self.text = text.lower().replace("’", "'")
        self.titles = [line.lower() for line in self.lines if not (role and line.startswith("- ")) or _BECAME_RE.search(line)]
        self.terms, self.initials, self.acronyms = set(), set(), set()
        self.tool_words = set(_tool_words(text).values())
        self._on = {}   # word → the lines it is on
        for at, line in enumerate(self.lines):
            words = [_low(w) for w in _TOKEN_RE.findall(line)]
            for word in words:
                self.terms.add(word)
                self.terms.update(terms(word))
                self._on.setdefault(word, set()).add(at)
                if len(word) > 3 and word.endswith("s"):
                    self.terms.add(word[:-1])
                    self._on.setdefault(word[:-1], set()).add(at)
            letters = [w[0] for w in words if w] if at < own else []
            for size in (3, 4, 5):
                self.initials.update("".join(letters[n:n + size]) for n in range(len(letters) - size + 1))
            if at < own:   # two letters fit almost anything, so only two capitals side by side, or an entry of a list: "Accounts payable"
                self.initials.update((a + b).lower() for a, b in re.findall(r"\b([A-Z])[a-z]+[ -](?=([A-Z])[a-z])", line))
                self.initials.update((a + b).lower() for a, b in re.findall(r"(?:^|[,;:])\s*([^\W\d_])[^\W\d_]+ ([^\W\d_])[^\W\d_]+(?=\s*(?:[,;(]|$))", line))
            self.acronyms.update(a.lower().replace("&", "") for a in re.findall(r"\b[A-Z][A-Z&]{1,4}\b", line))
        parts = [t for t in self.terms if len(t) <= 60]
        self._ends = {t[n:] for t in parts for n in range(len(t) - 3)}
        self._begins = {t[:n] for t in parts for n in range(6, len(t) + 1)}
        self._said = {}

    def phrase(self, words: str) -> bool:
        if words not in self._said:
            self._said[words] = re.search(rf"(?<!\w){re.escape(words)}(?!\w)", self.text) is not None
        return self._said[words]

    def titled(self, rank: str) -> bool:
        """Whether the user has this rank. "Drafted papers for the audit manager" makes no manager."""
        return any(re.search(rf"(?<!\w){re.escape(rank)}(?!\w)", line) for line in self.titles)

    def says(self, name: str) -> bool:
        """Whether the résumé has this very name. "Go" is not in "go-live", nor React in "reacted"."""
        if name in TOOL_WORDS:
            return name in self.tool_words or (name in ("chef", "greenhouse") and self.phrase(name))   # a cook's word too
        return self.phrase(name)

    def shows(self, token: str, loosely: bool = True) -> bool:
        """`loosely`: a longer or shorter form of the word does too, "Vertriebsgebiet" for "Vertrieb"."""
        low = _low(token).removesuffix(".js")
        names = {low, low[:-1]} if low.endswith("s") else {low}
        if names & TOOL_WORDS:
            names &= TOOL_WORDS
        elif names & self.terms or terms(low) & self.terms or f"{low}.js" in self.terms:
            return True
        if any(self.says(n) for name in names for n in ({name} & TOOL_WORDS) | set(_SHOWN_BY.get(name, ()))):
            return True
        if any(self.says(other) for group in _SAME if names & group for other in group):
            return True
        if names & (_TOOLS | TOOL_WORDS | _CREDENTIALS):
            return False
        letters = (low[:-1] if token.endswith("s") else low).replace("&", "")   # "SLAs", and not "SMS"
        if token[:2].isupper() and 2 <= len(letters) <= 5 and letters not in _ONE_MEANING and letters in self.initials:   # "SLO" for "service level objective"
            return True
        if not loosely:
            return False
        if len(low) >= 4 and low in self._ends:   # "RTOS" for "FreeRTOS"
            return True
        return len(low) >= 6 and (low in self._begins or any(low[:n] in self.terms for n in range(6, len(low))))

    def on_one_line(self, *tokens) -> bool:
        found = sorted((self._on.get(_low(t), set()) for t in tokens), key=len)
        return any(all(at in others for others in found[1:]) for at in found[0])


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
    (r"\b(?:certified|certificated|certifications?|certs?|licensed|licensure|accredited|chartered|certifiée?s?|zertifi\w+|certificad[oa]s?)\b"
     r"|(?<!ssl )(?<!tls )(?<!digital )(?<!server )(?<!client )(?<!gift )\bcertificates?\b",
     r"\bcert|\bzertif|\blicen[cs]|\baccredit|\bcharter|\bregistered nurse\b|\b(?:" + "|".join(sorted(_CREDENTIALS - {"phd", "mba", "msc", "bsc"})) + r")\b"),
    (r"\bph\.?\s?d\b|\bdoctora\w+|\bdoktor\w*|\bpromoviert\w*", None),
    (r"\bmaster'?s (?:degree|in)\b|\bmaster (?:of|in|en)\b|\bmasterabschluss|\bmaestr[ií]a\b|\bma[iî]trise en\b",
     r"\bmaster'?s\b|\bmaster (?:of|in|en)\b|\bmasterabschluss|\bmaestr[ií]a\b|\bma[iî]trise en\b|\bm\.?(?:sc|eng|ba)\b|\bm\.[sa]\b|(?<!\d )\bms\b(?! (?:sql|office|excel|word|teams|project))"),
    (r"\bbachelor", r"\bbachelor|\bb\.?(?:sc|s|a|eng|tech)\b"),
    (r"\bdiplômée?\b|\blicenciad[oa]\b|\blicenciatura\b|\bhochschulabschluss\b|\bdiplom-\w+", r"\bdipl[oô]m|\blicen[cs]|\bmaster|\buniversi|\bhochschul|\bbachelor"),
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
    (r"\bnurses?\b(?! (?:station|call|team))", r"\bnurs|\brn\b"),
    (r"\b(?:attorney|lawyer|solicitor|barrister)\b(?! general)", r"\battorney|\blawyer|\bsolicitor|\bbarrister|\blegal\b|\blaw\b"),
    (r"\b(?:was|were|been|got)\s+(?:\w+\s+)?promoted\b|\bpromoted (?:to|twice)\b", r"\bpromot"),
    (r"\bzero[- ]days?\b|\bvulnerabilit\w+", r"\bvulnerab|\bsecurity\b|\bcves?\b|\bexploit"),
    (r"\b(?:leitung|führung)\s+(?:\w+\s+){0,3}?(?:teams?|mitarbeiter\w*|abteilung)\b", r"\bleit(?:ung|e)|leiter|\bgeleitet|\bführ(?:ung|te)|\bgeführt"),
    (r"\b(?:encadrement|management|direction)\s+(?:\S+\s+){0,2}?(?:d'une )?(?:équipes?|collaborateurs)\b", r"\bencadr|\bmanag|\bdirig|\bdirection\b|\bchef"),
    (r"\b(?:dirección|liderazgo|jefatura)\s+(?:\S+\s+){0,3}?(?:equipos?|personas)\b", r"\bdirig|\bdirección|\blider|\bjef[ea]"),
)]
_ACTIVE_RE = re.compile(r"\b(?:active|current|valid)\b(?! directory)(?=(?:\s+[\w/+-]+){0,3}\s+(?:clearance|certifi\w+|licen[cs]e)\b|\s+(?:top\s+)?secret\b|\s+ts\b)", re.IGNORECASE)
_HELD_RE = re.compile(r"\b(?:active|current|valid)\b(?! directory)", re.IGNORECASE)
_HELD_THING_RE = re.compile(r"\bclearance\b|\bsecret\b|\bcertif|\blicen[cs]|\bts\b", re.IGNORECASE)
_CERTIFIED_IN_RE = re.compile(r"\b([^\W_][\w+#]*)[- ]certified\b|\bcertified\s+((?:in\s+)?[A-Z][\w+#]*)")
_CERTIFICATE_RE = re.compile(r"\b(?:certifications?|certificates?|certs?|zertifikate?|zertifizierung(?:en)?)\b", re.IGNORECASE)
_LISTED_RE = re.compile(r"[\s,/&-]*(?:(?:and|or|und)\b)?[\s,/&-]*")
_RANK_RE = re.compile(
    r"\b(senior|sr|principal|director|vice president|vp|chief|head|president|supervisor|foreman|executive(?= (?:chef|director|editor|producer|vice|manager)))\b(?!\s+(?:stakeholder|leader|manage|executive|staff|officer|office))"
    r"|\b(lead) (?:[a-z]+ )?(?:engineer|developer|architect|analyst|designer|consultant|scientist|administrator)\b"
    r"|\b(?:tech|technical|team|shift|squad|project|engineering)[ -](lead)\b"
    r"|\b(\w*(?<!beg)leiter(?:in)?|geschäftsführer(?:in)?|directeur|directrice|directora|gerente|jef[ea]|chef(?= d['e]))\b"
    r"|\b(staff) (?:software |site |reliability )*(?:engineer|sre|developer|designer|scientist)\b|\b(manager)\b", re.IGNORECASE)
# "Lead daily meetings" shows no Lead Engineer.
_WAS_LEAD_RE = re.compile(r"\b(?:tech|technical|team|shift|squad|project|engineering)[ -]lead(?:er)?\b"
                          r"|\blead(?:\s*[,/–—-]|\s*$|\s+at\s|\s+(?:[a-z]+\s+){0,2}(?:engineer|developer|architect|analyst|designer|consultant|scientist|administrator|nurse)\b)", re.IGNORECASE)
_KEPT_UP_RE = re.compile(r"^\W*(?:maintain\w*|support\w*|fix\w*|monitor\w*|operat\w*|used?|administer\w*)\b", re.IGNORECASE)
_CREATED_RE = re.compile(r"\b(?:architected|founded|pioneered|spearheaded|invented)\b", re.IGNORECASE)
_EMPLOYER_RE = re.compile(r"\b[Bb]ei\s+((?!Bedarf\b)[A-ZÄÖÜ][\w&-]*[^\Wn])(?!\w)")   # "bei Siemens"; a plain noun has an article or a plural in -n
# A summary that names one of these says that the user is one. Working with them does not show it.
_PROFESSIONS = {"nurse": ("nurse", "rn", "lpn", "nursing"), "physician": ("physician", "md"), "surgeon": ("surgeon",), "dentist": ("dentist", "dds"),
                "pharmacist": ("pharmacist", "pharmd"), "attorney": ("attorney", "lawyer", "jd"), "lawyer": ("lawyer", "attorney", "jd")}
_PROFESSION_RE = re.compile(rf"\b({'|'.join(_PROFESSIONS)})\b(?!-)", re.IGNORECASE)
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
    return [text[a:b] for a, b in joined_spans(text, spans)]


def joined_spans(text: str, spans: list) -> list:
    """The names at `spans`, neighbours put back together: "Google", "Cloud" is "Google Cloud"."""
    out = []
    for start, end in sorted(spans):
        if out and not text[out[-1][1]:start].strip(" /-&"):
            out[-1][1] = end
        else:
            out.append([start, end])
    return out


def problems(text: str, near: list, everywhere: list, pending: dict, *, source: str | None = None,
             used: list | None = None,
             summary: bool = False, german: bool = False, foreign=frozenset(), numbers: list = (),
             title: JobTitle | None = None) -> str:
    """Why `text` cannot stand, for the user to read, or "" when nothing speaks against it.

    `near` is the evidence for this text (its own role and the sections about the person as a
    whole), `used` the part of it that can show a tool, when that is less, and `everywhere` all of the résumé and the notes. `source` is the text it rewrites, and
    `numbers` the quantities already found to be new. `german`: the résumé is. A summary may open
    with the `title` of the job it is written for (the prompt asks for that): the kind of work it names
    needs no proof, but its tools, credentials, licensed professions and names do, and so does a rank
    above the user's own."""
    title = title or JobTitle()
    text = title.without_marks(written_out(text).replace("’", "'"))
    where_used = near if used is None else used
    named = named_in(text, source, german, foreign)
    absent, elsewhere = unsupported(text, near, everywhere, used=where_used, named=named, loose=is_loose(text, source, german),
                                    summary=summary, title=title)
    lines = [line for e in near for line in e.lines]
    out = []
    if numbers or absent:
        out.append(not_shown([*numbers, *_joined(text, absent)]))
    if elsewhere:
        out.append(f"{_spelled(_joined(text, elsewhere))} in the résumé, but not in this role")
    out += [not_shown([said]) for said in certified_without_proof(text, named, lines)] if not absent else []
    said = unqualified(text, pending)
    if said:
        out.append(f"The résumé says “{said[:120]}”")
    if source and claims_more(text, source):
        out.append(f"The résumé says “{' '.join(source.replace('**', '').split()[:8])}…”, and this claims more")
    if not out and shares_nothing(text, everywhere):
        out.append("Nothing in the résumé or your notes shows this")
    return ". ".join(out)


def claims_more(text: str, source: str) -> bool:
    """Whether `text` took charge of what its source only helped with, or created what it kept up."""
    return bool((_HELPED_RE.search(source) and not _TOOK_CHARGE_RE.search(source) and _TOOK_CHARGE_RE.search(text) and not _HELPED_ANYWHERE_RE.search(text))
                or (_KEPT_UP_RE.search(source) and _CREATED_RE.search(text) and not _CREATED_RE.search(source)))


def is_loose(text: str, source: str | None, german: bool) -> bool:
    return (_capitals_mean_nothing(source or "") or (german and not _is_english(text))
            or (_capitals_mean_nothing(text) and len(_GERMAN & set(text.lower().split())) >= 2))


def named_in(text: str, source: str | None, german: bool, foreign) -> list:
    return _names(text, is_loose(text, source, german), foreign)


def unsupported(text: str, near: list, everywhere: list, *, named: list, loose: bool = False, used: list | None = None,
                summary: bool = False, title: JobTitle | None = None) -> tuple[list, list]:
    """([(start, end)] of the claims in `text` that nothing in `near` shows, [(start, end)] of the
    tools that only another role shows). `named` is what `named_in` found in it."""
    title = title or JobTitle()
    where_used = near if used is None else used
    words = [(m.start(), _low(m.group())) for m in _TOKEN_RE.finditer(text)]
    position = {start: n for n, (start, _) in enumerate(words)}
    absent, elsewhere, made_by = [], [], set()

    for start, end, token in named:
        low = _low(token)
        # A tool in the list of skills was used somewhere, which does not say that it was in this role.
        tool = low in _TOOLS or low in TOOL_WORDS or low.endswith(".js")
        proof = where_used if tool else near
        if low in _MAKERS and _names_a_product(text[end:end + 30], _MAKERS[low], where_used):
            made_by.add(start)
            continue
        if low in TOOL_WORDS and position[start] + 1 < len(words) and any(e.phrase(f"{low} {words[position[start] + 1][1]}") for e in near):
            continue   # "Spring Gala" where the résumé has "the spring gala"
        if any(e.shows(token) for e in proof) or (summary and low in _ROLE_NOUNS) or title.allows(text, start, end) or _abbreviated(words, position.get(start), near):
            continue
        (elsewhere if any(e.shows(token, loosely=False) for e in everywhere) else absent).append((start, end))
    gone = set(absent)
    for (a, _, one), (b, end, two) in zip(named, named[1:], strict=False):
        if (_low(one) in _VENDORS and a not in made_by and text[a + len(one):b] == " " and (a, a + len(one)) not in gone and (b, end) not in gone
                and not any(e.on_one_line(one, two) for e in everywhere)):
            absent += [(a, a + len(one)), (b, end)]
    if loose:
        absent += [m.span(1) for m in _EMPLOYER_RE.finditer(text) if not any(e.shows(m.group(1)) for e in near)]

    lines = [line for e in near for line in e.lines]
    for claim, shown in _CLAIMS:
        said = [m.span() for m in claim.finditer(text) if not title.allows(text, *m.span(), claim=True)]
        absent += said if said and not any(shown.search(x) for x in lines) else []
    for short, full in _LONG_FORMS.items():
        m = re.search(full, text, re.IGNORECASE)
        if m and not any(e.phrase(short) or e.phrase(full) for e in near):
            absent.append(m.span())
    m = _ACTIVE_RE.search(text)
    if m and not any(_HELD_RE.search(x) and _HELD_THING_RE.search(x) for x in lines):
        absent.append(m.span())
    for claim, shown in ((_LEADERSHIP_RE, _LED_RE), (_TEACHING_RE, _TAUGHT_RE)):
        said = [m.span() for m in claim.finditer(text)]
        absent += said if said and not any(shown.search(x) and _PEOPLE_RE.search(x) for x in lines) else []
    if summary:
        for rank, m in {m.group(m.lastindex).lower(): m for m in _RANK_RE.finditer(text)}.items():
            shown = {"senior", "sr"} if rank in ("senior", "sr") else {rank}
            if rank not in title.ranks and not (any(_WAS_LEAD_RE.search(x) for x in lines) if rank == "lead" else any(e.titled(r) for e in near for r in shown)):
                absent.append(m.span(m.lastindex))
        for name, m in {m.group().lower(): m for m in _PROFESSION_RE.finditer(text)}.items():
            if not any(e.titled(n) for e in near for n in _PROFESSIONS[name]):
                absent.append(m.span())

    # An overlap ("TS/SCI clearance" and "clearance") is one claim.
    spans, reach = [], -1
    for start, end in sorted(set(absent), key=lambda s: (s[0], -s[1])):
        if end > reach:
            spans.append((start, end))
            reach = end
    return spans, elsewhere


def _names_a_product(after: str, products: tuple, used: list) -> bool:
    """Whether what follows a maker's name is a product of theirs that the résumé shows: "Amazon ECS"."""
    after = after.lower()
    return any(re.match(rf"\s+{re.escape(p)}(?!\w)", after) and any(e.says(p) for e in used) for p in products)


def _abbreviated(words: list, at: int | None, near: list) -> bool:
    """Whether the name at `at` in `words` is part of what the résumé has as letters: "Know Your Customer"
    where it says KYC. Not for a tool, whose letters can stand for anything."""
    if at is None or words[at][1] in _TOOLS or words[at][1] in _CREDENTIALS:
        return False
    for size in (3, 4, 5, 2):
        for first in range(max(0, at - size + 1), min(at, len(words) - size) + 1):
            window = [w for _, w in words[first:first + size]]
            if all(window) and not _TOOLS & set(window) and any("".join(w[0] for w in window) in e.acronyms for e in near):
                return True
    return False


def certified_without_proof(text: str, named: list, lines: list) -> list:
    """[the first such claim without proof]: "AWS-certified" and "AWS and Terraform certifications" need
    a line about the certificate; AWS in a list of tools is not one."""
    claimed = [(re.sub(r"^in\s+", "", m.group(1) or m.group(2)), m.group()) for m in _CERTIFIED_IN_RE.finditer(text)]
    for m in _CERTIFICATE_RE.finditer(text):
        at = m.start()
        for start, end, token in reversed([n for n in named if n[1] <= m.start()]):
            if not _LISTED_RE.fullmatch(text[end:at]):
                break
            claimed.append((token, f"{token} {m.group()}"))
            at = start
        of = re.match(r"\s+(?:in|for|on|from|with)\s+", text[m.end():])
        at = m.end() + of.end() if of else len(text)
        for start, end, token in named:
            if start >= at and _LISTED_RE.fullmatch(text[at:start]):
                claimed.append((token, f"{m.group()}{of.group()}{token}"))
                at = end
    proof = [line for line in lines if _CREDENTIAL_RE.search(line)] if claimed else []
    held = {_low(t) for line in proof for t in _TOKEN_RE.findall(line)}
    held |= {name for group in _SAME for name in group if any(re.search(rf"(?<!\w){re.escape(other)}(?!\w)", line.lower())
                                                              for other in group if " " in other for line in proof)}
    for what, said in claimed:
        low = _low(what)
        if low in _CREDENTIALS or low in ("a", "the", "is", "was", "fully", "and", "in", "professional", "professionals", "ssl", "tls", "x.509"):
            continue
        if low not in held:
            return [said]
    return []


def unqualified(text: str, pending: dict) -> str:
    """The résumé's own words for something `text` names without the qualification it has there."""
    return next((said for _, said in without_status(text, pending)), "")


def without_status(text: str, pending: dict):
    """(the word, the résumé's own words) for each such thing."""
    if not pending:
        return
    for short, full in _LONG_FORMS.items():
        text = re.sub(full, short.upper(), text, flags=re.IGNORECASE)
    for clause in _clauses(text):
        for m in _TOKEN_RE.finditer(clause):
            low = _low(m.group())
            named = m.group()[0].isupper() or low in _TOOLS or low in _CREDENTIALS or "clearance" in clause.lower()
            if low in pending and named and not keeps_status(clause, pending[low][0]):
                yield m.group(), pending[low][1]


def shares_nothing(text: str, everywhere: list) -> bool:
    """A long text without one word of the résumé is about something else. A short one may just be
    in other words."""
    words = {w[:5] for w in re.findall(r"[^\W\d_]{5,}", text.lower())}
    words -= {"prese", "curre"}   # the dates of a role say "Present"
    return len(words) >= 8 and not any(w in words for e in everywhere for w in {t[:5] for t in e.terms})
