"""Facts read out of a posting's own text: the clearance it asks for, its benefits, its pay.

Each reader returns what the text says together with the sentence that says it, or None. Nothing
is inferred from silence: a posting that never mentions a clearance is "not known", which is not
"none required". The columns are filled by scraper/_shared/job_facts.py.

The text is untrusted and can be long, so it is cut at MAX_TEXT, split into bounded sentences
first, and the patterns only ever run over one short sentence.
"""
import html
import re
from bisect import bisect_left
from functools import cached_property
from typing import Optional

from backend.analyzer import salary_extractor as pay

MAX_TEXT = 200_000
MAX_EVIDENCE = 400          # characters of the stored sentence
_WINDOW = 500               # characters read on each side of a word that matters
_MAX_HITS = 60              # words looked at per posting

CLEARANCE_LEVELS = ("none_required", "public_trust", "confidential", "secret", "top_secret",
                    "ts_sci", "unspecified")


class PlainText(str):
    """Text plain_text has already cleaned, and where its sentences end, so the readers of one
    posting work that out once."""

    @cached_property
    def breaks(self) -> tuple:
        """([start of the break], [end of the break])"""
        starts, ends = [], []
        for m in _BREAK.finditer(self):
            a, b = m.span()
            # "U.S. Secret clearance" is one sentence: a single letter before the point ends none
            if self[a] == "." and a and self[a - 1].isalpha() and not (a > 1 and self[a - 2].isalpha()):
                continue
            starts.append(a)
            ends.append(b)
        return starts, ends


def plain_text(description) -> str:
    """The description without tags and entities, line breaks kept, at most MAX_TEXT characters."""
    if isinstance(description, PlainText):
        return description
    text = str(description or "")[:MAX_TEXT]
    if "<" in text and ">" in text:
        text = pay._strip_tags(re.sub(r"(?i)<(?:/p|/li|/h[1-6]|/div|/tr|br\s?/?)>", "\n", text))
    if "&" in text:
        text = html.unescape(text)
    return PlainText(text.replace("\u00a0", " ").replace("\u200b", ""))


# A sentence ends at a line break, a bullet, or . ! ? before a space (PlainText.breaks).
_BREAK = re.compile(r"[\n\r•▪●·]|[.!?](?=\s)")


def _sentence(text: PlainText, start: int, end: int) -> tuple:
    """(start, end) of the sentence around text[start:end], at most _WINDOW to each side."""
    starts, ends = text.breaks
    i = bisect_left(starts, start)          # the first break at or after the word
    left = max(ends[i - 1] if i else 0, start - _WINDOW, 0)
    i = bisect_left(starts, end)
    right = len(text)
    if i < len(starts):
        right = ends[i] if text[starts[i]] in ".!?" else starts[i]
    return left, min(right, end + _WINDOW)


def _line_before(text: str, start: int) -> str:
    """The last non-empty line before `start`, when it is a short heading; else ""."""
    lines = [l.strip() for l in text[max(0, start - 200):start].splitlines() if l.strip()]
    return lines[-1] if lines and len(lines[-1]) <= 70 else ""


def _line_after(text: str, end: int) -> str:
    lines = [l.strip() for l in text[end:end + 200].splitlines() if l.strip()]
    return lines[0] if lines and len(lines[0]) <= 120 else ""


def _evidence(sentence: str, word: str = "") -> str:
    """The sentence on one line, cut around `word` when it is longer than MAX_EVIDENCE."""
    s = " ".join(sentence.split()).strip(" -*–—\t")
    if len(s) <= MAX_EVIDENCE:
        return s
    at = max(0, s.lower().find(word.lower())) if word else 0
    lo = max(0, min(at - MAX_EVIDENCE // 3, len(s) - MAX_EVIDENCE + 2))
    return ("…" if lo else "") + s[lo:lo + MAX_EVIDENCE - 2].strip() + "…"


# ── Clearance ────────────────────────────────────────────────────────────────

_CLEARANCE_WORD = re.compile(
    r"\b(?:clearances?|clearable|secret|public\s{1,3}trust|ts\s?[/-]\s?sci)\b", re.I)

# Words that look like a clearance and are not one (without_lookalikes takes them out).
_LOOKALIKE = re.compile(
    r"\btrade[\s-]secrets?\b|\bvictoria['’]?s\s+secret\b|\bsecret\s+(?:sauce|recipe|ingredient|weapon|menu|santa"
    r"|shoppers?|service|manager|management|key|store|code|life|garden|society|formula|to(?!\s+(?:ts|top)))\b"
    r"|\b(?:top[\s-]secret)\s+(?:recipes?|sauce|formula|ingredients?|menu)\b"
    r"|\b(?:client|api|shared|kubernetes|k8s|open|dirty|best[\s-]kept|little|big)\s+secret\b(?!\s+clearance)"
    r"|\bstate\s+and\s+federal\s+clearances?\b"      # a teacher's; "background check and federal clearance" is not
    # clearance as in a shop, a warehouse, a hospital, an airport, a licence
    r"|\bclearance\s+(?:sales?|items?|racks?|events?|cent(?:er|re)|merchandise|sections?|prices?|pricing|aisles?"
    r"|stores?|goods|stock|inventory|products?|bins?|outlets?|markdowns?|rates?|heights?|procedures?\s+for\s+customs)\b"
    r"|\b(?:customs?|import|export|cargo|freight|border|medical|health|physical|drug|toxicology|tb|immunization"
    r"|fingerprint|doj|fbi|child\s+abuse|criminal|background(?:\s+check)?|police|pre-?employment|act\s+\d{2,3}"
    r"|state|teacher|credential(?:ing)?|legal|rights|music|copyright|trademark|patent|script|talent|image|fda"
    r"|510\(k\)|regulatory|marketing|market|renal|airway|mucus|surgical|vertical|overhead|height|head|ground"
    r"|vehicle|permit|site|land|tree|snow|debris|building|flight|take-?off|landing|air\s+traffic|payment"
    r"|check|trade|credit|financial|settlement|line|safety|work|utility|environmental|sale|stock|inventory"
    r"|minimum|adequate|sufficient|proper)\s+"
    # "customs and import clearance", but not "a background check and security clearance"
    r"(?:and\s+(?!(?:security|government|gov|federal|dod|doe|dhs|secret|ts|sci|trust|military|personnel|national"
    r"|active|current|interim|[lq])\b)\w{1,15}\s+)?clearances?\b"
    r"|\bclearances?\s+(?:and|&)\s+settlement\b",
    re.I)
# The same words when they do mean one: "an active DoD Secret to start" (not "rotate the active secret
# to a new vault"), "security and background clearance", "Department of State clearance", "Minimum
# clearance required: Secret".
_HOLDER = r"(?:active|current|interim|dod)\s+(?:(?:u\.?s\.?|dod|government|collateral)\s+){0,2}"
_HOLDS_SECRET = re.compile(rf"\b{_HOLDER}$", re.I)
_ELSEWHERE = re.compile(r"\s+(?:an?|the|our|your|its|their|another|each|every|new)\b", re.I)
_LEVEL_FOLLOWS = re.compile(
    r"(?:\s+(?:levels?|is|required|requirements?|needed|to\s+start)){0,3}\s*[:(\-–]?\s*(?:an?\s+)?"
    rf"(?:{_HOLDER})?(?:top[\s-]secret|secret|ts|public\s+trust)\b", re.I)


def without_lookalikes(sentence: str) -> str:
    """The sentence without the words that only look like a clearance: a trade secret, customs
    clearance, the secret to success. scoring_context reads it too."""
    def drop(m):
        word, before = m.group().lower(), sentence[max(0, m.start() - 60):m.start()]
        if word.endswith("to"):
            keep = _HOLDS_SECRET.search(before) and not _ELSEWHERE.match(sentence, m.end())
        elif word.endswith(("clearance", "clearances")):
            keep = (_LEVEL_FOLLOWS.match(sentence, m.end())
                    or word.startswith("state") and re.search(r"\b(?:department|dept\.?)\s+of\s+$", before, re.I)
                    or word.startswith(("background", "fingerprint", "drug"))
                    and re.search(r"\bsecurity\s+(?:and|or|&)\s+$", before, re.I))
        else:
            keep = False
        return m.group() if keep else " ; "
    return _LOOKALIKE.sub(drop, sentence)


_TS_SCI = re.compile(
    r"\bts\s?[/-]\s?sci\b|\btop[\s-]secret\b[^a-z]{0,6}(?:clearance\s+)?(?:(?:with|and|w)\W{1,3})?(?:(?:an?|active|current)\s+)?"
    r"(?:sci\b|sensitive\s+compartmented)|\bts\b\W{1,4}(?:with\s+)?sci\b", re.I)
_TOP_SECRET = re.compile(r"\btop[\s-]secret\b|\bts\b(?=\W{1,3}(?:\w{1,12}\W{1,3}){0,2}clearance)", re.I)
_SECRET = re.compile(r"\bsecret\b", re.I)
_CONFIDENTIAL = re.compile(
    r"\bconfidential(?:[\s-]level)?\W{1,3}(?:(?:or|and|security|government|dod|level|secret)\W{1,3}){0,3}clearance\b"
    r"|\bclearance\b\W{1,3}(?:\w{1,12}\W{1,3}){0,3}confidential\b", re.I)
_PUBLIC_TRUST = re.compile(r"\bpublic\s{1,3}trust\b", re.I)
_PUBLIC_TRUST_CONTEXT = re.compile(
    r"\bclearances?\b|\bposition\s+of\b|\bpublic\s{1,3}trust\s+(?:position|clearance|level|eligib|determination"
    r"|investigation|background|suitability|designation|status|security|certification|screening|tier)"
    r"|\b(?:tier\s*\d|moderate|high)[\s-]risk\b|\bsuitability\b|\bbackground\s+investigation\b"
    r"|\b(?:obtain|adjudicat\w{0,5}|undergo)\b", re.I)
# What makes a bare "secret" a clearance: another security word in the same sentence, or "an active
# Secret" with its capital (an active secret in lower case may be a password).
_SECRET_CONTEXT = re.compile(
    r"\bclearances?\b|\bclearable\b|\bpolygraph\b|\badjudicat|\bsci\b|\bdod\b|\bdoe\b|\bsecurity\s+eligibility\b"
    r"|\bperson(?:nel)?\s+security\b|\btop[\s-]secret\b[^a-z]{0,6}\bsci\b"
    rf"|\b{_HOLDER}(?-i:Secret|SECRET)(?=\s*(?:$|[.,;:/()]|(?:or|to|is|required|needed|preferred|level)\b))", re.I)
_GENERIC = re.compile(
    r"\b(?:security|government|gov['’]?t|federal|dod|doe|dhs|nato|military|personnel|national\s+security|u\.?s\.?"
    r"|active|current|interim|[lq]\W?)\s+clearances?\b|\bclearable\b|\bclearance\s+level\b"
    r"|^\W*(?:required\s+)?clearances?(?:\s+(?:required|requirements?|needed))?\s*[:\-–]"
    r"|\bclearances?\s+(?:from|through|with|by)\s+(?:the\s+)?(?:dod|doe|dhs|government|department)\b"
    r"|\bdep(?:artmen)?t\.?\s+of\s+(?:state|defense|energy|homeland\s+security)\s+clearances?\b", re.I)
_HEADING = re.compile(r"\W*(?:(?:required|minimum|active|government|security|u\.?s\.?)\s+)*clearances?"
                      r"(?:\s+(?:levels?|requirements?|required|needed|status|type))*\s*[:?]?", re.I)
_NONE = re.compile(
    r"\bno\s+(?:\w{1,12}\s+){0,3}clearances?\s*(?:level\s+)?(?:(?:is|are|will\s+be)\s+)?(?:required|needed|necessary)\b"
    r"|\bclearances?\s+(?:is|are)?\s?(?:not|n['’]t)\s+(?:be\s+)?(?:required|needed|necessary)\b"
    r"|\bclearances?\s+isn['’]t\s+(?:required|needed|necessary)\b"
    r"|\b(?:does|do|will)\s?(?:not|n['’]t)\s+(?:require|need)\s+(?:\w{1,12}\s+){0,4}clearances?\b"
    r"|\bclearances?(?:\s+\w{1,12}){0,2}\s*[:\-–]\s*(?:none|no|not\s+required|n/?a)\b", re.I)
_REQUIRED = re.compile(
    r"\b(?:require[sd]?|must|active|current|obtain|maintain|possess|hold(?:s|ing)?|eligib\w{0,6}|need(?:s|ed)?"
    r"|mandatory|necessary|ability\s+to|able\s+to|subject\s+to|clearable|minimum)\b", re.I)
_PREFERRED = re.compile(r"\b(?:prefer(?:red|ably|ence)?|plus|desired|desirable|nice\s+to\s+have|bonus|ideally|advantage"
                        r"|advantageous|an\s+asset|helpful|not\s+(?:required|mandatory|necessary))\b", re.I)

_ORDER = {level: i for i, level in enumerate(
    ("unspecified", "public_trust", "confidential", "secret", "top_secret", "ts_sci"))}


def _mentions(s: str) -> list:
    """[(start, end, level)] of the levels a sentence names, in order; the longer name wins."""
    found = []

    def add(regex, level):
        for m in regex.finditer(s):
            if not any(a < m.end() and m.start() < b for a, b, _l in found):
                found.append((m.start(), m.end(), level))

    add(_TS_SCI, "ts_sci")
    add(_CONFIDENTIAL, "confidential")
    add(_TOP_SECRET, "top_secret")
    if _SECRET_CONTEXT.search(s):
        add(_SECRET, "secret")
    else:
        found = [f for f in found if f[2] != "top_secret"]
    if _PUBLIC_TRUST_CONTEXT.search(s):
        add(_PUBLIC_TRUST, "public_trust")
    return sorted(found)


def _sentence_level(s: str) -> Optional[tuple]:
    """(weight, level) of one sentence: 3 = it asks for the clearance, 2 = it says none is
    needed, 1 = a mention, 0 = only a preference. None when it names no clearance."""
    s = without_lookalikes(s)
    named = _mentions(s)
    none = bool(_NONE.search(s))
    if not named:
        if none:
            # "No active clearance required, but you must be able to obtain one."
            rest = _NONE.sub(" ", s)
            if re.search(r"\b(?:obtain|eligible|able\s+to\s+get|clearable)\b", rest, re.I):
                return 3, "unspecified"
            return 2, "none_required"
        if not _GENERIC.search(s):
            return None
        if _PREFERRED.search(s):
            return 0, "unspecified"
        if _REQUIRED.search(s):
            return 3, "unspecified"
        # "DoD clearance" as a list item; not "experience with security clearance law"
        return (1, "unspecified") if len(s.split()) <= 5 else None
    # "Secret required, TS/SCI preferred": a level whose own clause only prefers it is not asked for.
    asked = []
    for i, (a, b, level) in enumerate(named):
        tail = s[b:named[i + 1][0] if i + 1 < len(named) else len(s)]
        if not _PREFERRED.search(tail):
            asked.append((a, b, level))
    weight = 3 if asked and (_REQUIRED.search(s) or none) else (1 if asked else 0)
    if weight and len(asked) == 1 == len(named) and re.match(r"\W*(?:preferred|desired|nice to have)\b", s, re.I):
        weight = 0
    asked = asked or named
    level = asked[0][2]
    for (_a, b, _l), (a2, _b, nxt) in zip(asked, asked[1:]):
        # "Secret or Top Secret": either will do, so the lower is what is asked for.
        either = re.search(r"\bor\b|^\s*/\s*$", s[b:a2], re.I)
        level = (min if either else max)(level, nxt, key=_ORDER.get)
    return weight, level


def read_clearance(description) -> Optional[dict]:
    """{"level", "evidence"}: the clearance the text asks for and the sentence that says so, or
    None when it names none. The evidence is what tells "active Secret required" from "must be able
    to obtain"; the level alone does not."""
    text = plain_text(description)
    best, read = None, set()
    done = -1
    for n, m in enumerate(_CLEARANCE_WORD.finditer(text)):
        if n >= _MAX_HITS:
            break
        if m.start() < done:
            continue             # the same sentence again
        a, b = _sentence(text, m.start(), m.end())
        done = b
        s = " ".join(text[a:b].split())
        if len(s) > 80:            # a long sentence repeated says it once (a short one may be a heading)
            if s in read:
                continue
            read.add(s)
        if _HEADING.fullmatch(s):      # "Security Clearance:" says nothing; the line under it does
            under = _line_after(text, b)
            s = f"{s.rstrip(':?').strip()}: {under}"
            found = _sentence_level(s) if under and (_mentions(s) or _NONE.search(s) or _REQUIRED.search(under)
                                                     or re.match(r"yes\b", under, re.I)) else None
        else:
            found = _sentence_level(s)
        if found is None and not re.search(r"\bclearance", s, re.I):
            head = _line_before(text, a)     # "Clearance" as a heading, "Secret" under it
            if re.search(r"\bclearance", head, re.I):
                s = f"{head.rstrip(':')}: {s}"
                found = _sentence_level(s)
        if found is None:
            continue
        weight, level = found
        rank = (weight, _ORDER.get(level, 0))
        if best is None or rank > best[0]:
            best = (rank, level, _evidence(s, m.group()))
    return {"level": best[1], "evidence": best[2]} if best else None


# ── Benefits ─────────────────────────────────────────────────────────────────

_BENEFIT_WORD = re.compile(r"\bbenefits?\b|\binsurance\b|\b401\s?\(?k\)?|\bpaid\s+(?:time\s+off|holidays|leave|vacation)\b"
                           r"|\bpto\b|\bdental\b|\bretirement\b|\bparental\s+leave\b", re.I)
_BENEFIT_TERMS = tuple(re.compile(rx, re.I) for rx in (
    r"\b(?:health(?:care)?|medical)\b", r"\bdental\b", r"\bvision\b", r"\b401\s?\(?k\)?|\bretirement\b|\bpension\b|\b403\s?\(?b\)?",
    r"\bpaid\s+(?:time\s+off|vacation|leave)\b|\bpto\b|\bvacation\b", r"\bpaid\s+holidays?\b|\bholidays\b|\bsick\s+(?:leave|time|days)\b",
    r"\b(?:parental|maternity|paternity|family)\s+leave\b", r"\blife\s+insurance\b|\bdisability\b",
    r"\btuition\b|\beducation(?:al)?\s+assistance\b", r"\bhsa\b|\bfsa\b|\bhealth\s+savings\b"))
_BENEFIT_CUE = re.compile(r"\bbenefits?\b|\boffers?\b|\bprovides?\b|\beligible\b|\bincludes?\b|\bincluding\b|\benjoy\b|\bcoverage\b"
                          r"|\binsurance\b|\bperks?\b|\bpackage\b|\bmatch(?:ing)?\b", re.I)
_NO_BENEFITS = re.compile(
    r"\bnot\s+(?:be\s+)?(?:eligible\s+for|include|offer|provide|come\s+with)\s+(?:\w{1,12}\s+){0,3}benefits\b"
    r"|\bno\s+(?:\w{1,12}\s+){0,2}benefits\b|\bwithout\s+benefits\b|\bbenefits\s+(?:are\s+)?not\s+(?:included|offered|provided|available)\b",
    re.I)
# The same words as a duty: a claims processor, a dental assistant, a benefits administrator.
_BENEFIT_DUTY = re.compile(r"\bclaims?\b|\bbilling\b|\bpatients?\b|\bexperience\s+(?:with|in)\b|\bknowledge\s+of\b|\badminist(?:er|ration)\b"
                           r"|\bcustomers?\b|\bclients?\b|\bmembers['’]?\s+benefits\b|\bbeneficiar", re.I)


def read_benefits(description) -> Optional[str]:
    """The sentence that says most about the benefits (or that there are none), or None."""
    text = plain_text(description)
    best, read = None, set()
    done = -1
    for n, m in enumerate(_BENEFIT_WORD.finditer(text)):
        if n >= _MAX_HITS:
            break
        if m.start() < done:
            continue
        a, b = _sentence(text, m.start(), m.end())
        done = b
        s = " ".join(text[a:b].split())
        if s in read:
            continue
        read.add(s)
        if _NO_BENEFITS.search(s):
            return _evidence(s, m.group())
        if not _BENEFIT_CUE.search(s) or _BENEFIT_DUTY.search(s):
            continue
        terms = sum(1 for rx in _BENEFIT_TERMS if rx.search(s))
        if terms < 2:
            continue
        if best is None or terms > best[0]:
            best = (terms, _evidence(s, m.group()))
    return best[1] if best else None


# ── Pay ──────────────────────────────────────────────────────────────────────

_SIGNS = "$€£¥₹₱₦₩₺₪₫฿₽₴₨"
_AMOUNT = r"(\d{1,3}(?:,\d{3}){1,3}|\d{1,8})(?:\.(\d{1,2}))?(?!\d)\s?([kK]\b)?"
_CODES = r"(?:USD|" + pay._NON_USD_CODES + r")"
_MARK = r"(?:(?:" + _CODES + r"\s?)?(?:\b[A-Z]{1,3})?[" + _SIGNS + r"]|\b" + _CODES + r")"
_EACH = r"(?:\s?(?:/|per\s|an?\s)\s?(?:hour|hr|h|day|week|wk|month|mo|year|yr|annum)\b)?"   # "$45/hr - $60/hr"
_PAY = re.compile(_MARK + r"\s?" + _AMOUNT + _EACH + r"(?:\s?(?:[-–—]|to\b|and\b)\s?(?:" + _MARK + r"\s?)?" + _AMOUNT + r")?")
_PAY_CONTEXT = re.compile(r"\b(?:salary|salaries|compensation|pay|paid|wages?|remuneration|rate|earn(?:ings)?|gehalt)\b", re.I)
_NOT_PAY = re.compile(r"\b(?:stipend|allowance|reimburse\w{0,5}|bonus(?:es)?|budget|differential|premium|referral|relocation"
                      r"|tuition|equity|revenue|funding|raised|sales|quota|grant|credit|subsidy|contribution|insured|donat\w{0,4})\b", re.I)
_UP_TO = re.compile(r"\b(?:up\s+to|max(?:imum)?(?:\s+of)?|as\s+much\s+as)\s*(?:USD|US)?\s?$", re.I)
_FROM = re.compile(r"\b(?:from|starting\s+(?:at|from)|starts\s+at|minimum(?:\s+of)?|at\s+least|as\s+low\s+as)\s*(?:USD|US)?\s?$", re.I)
_PERIOD_NAMES = {"HOUR": "hour", "DAY": "day", "WEEK": "week", "MONTH": "month", "YEAR": "year"}
_FLOORS = {"hour": 3, "day": 20, "week": 50, "month": 200, "year": 1000}
_USD_CEILINGS = {"hour": 1000, "day": 10_000, "week": 50_000, "month": 170_000, "year": 2_000_000}


_MONEY_HINT = re.compile("[" + _SIGNS + r"]|\b[A-Z]{3}\b")
_CODE_SET = frozenset(pay._NON_USD_CODES.split("|")) | {"USD"}
_MONEY_REACH = 160          # more than any pattern here or in the extractor looks around an amount


def _around_money(text: str) -> str:
    """The parts of the text near a currency sign or code. A posting has a few; the pay patterns
    then read hundreds of characters instead of the whole of it."""
    parts: list = []
    for m in _MONEY_HINT.finditer(text):
        if len(m.group()) == 3 and m.group() not in _CODE_SET:
            continue
        a, b = max(0, m.start() - _MONEY_REACH), min(len(text), m.end() + _MONEY_REACH)
        if parts and a <= parts[-1][1]:
            parts[-1][1] = b
        else:
            parts.append([a, b])
    return "\n".join(text[a:b] for a, b in parts)


def _value(whole, cents, k) -> float:
    n = float(whole.replace(",", "")) + (float(f"0.{cents}") if cents else 0)
    return n * 1000 if k else n


def _period_of(text: str, start: int, end: int) -> str:
    """The pay period named with the amount at text[start:end] ("hour" … "year"), or ""."""
    named = pay.salary_period(text[start:end])
    if named:
        return _PERIOD_NAMES[named]
    for rx in (pay._PERIOD_AFTER_RE, pay._YEARLY_AFTER_RE):
        m = rx.match(text, end)
        if m:
            return _PERIOD_NAMES.get(pay.salary_period(" " + m.group().strip(" (")), "")
    if pay._period_before(text, start):
        return _PERIOD_NAMES.get(pay.salary_period(text[max(0, start - 60):start]), "")
    return ""


def _bounds(text: str, start: int, end: int, low, high) -> tuple:
    """(min, max) of one amount: "up to $60" states only a maximum, "from $60" and "$60+" only
    a minimum; a plain amount is both."""
    if high is not None:
        return min(low, high), max(low, high)
    before = text[max(0, start - 24):start]
    if _UP_TO.search(before):
        return None, low
    if _FROM.search(before) or re.match(r"\s?(?:\+|and\s+up\b|or\s+more\b)", text[end:end + 10]):
        return low, None
    return low, low


def read_pay(description, country: Optional[str] = None) -> Optional[dict]:
    """The pay the text states, in its own currency and period: job_facts' pay_min / pay_max /
    pay_currency / pay_period, or None. A yearly US figure is read by the salary extractor, so it
    agrees with salary_min / salary_max; the rest is what that one skips (hourly, monthly, foreign).

    `country` is the job's own country code: a bare "$" outside the US names no currency."""
    text = _around_money(plain_text(description)[:30_000])   # the salary extractor's own cap
    if not text:
        return None
    bare_usd = country in (None, "", "US", "PR")
    yearly = pay.extract_salary(text)
    if yearly["salary_source"] == "posting":
        low, high = yearly["salary_min"], yearly["salary_max"]
        currency = "USD" if bare_usd else None
        for m in _PAY.finditer(text):
            if _value(*m.group(1, 2, 3)) in (low, low / 1000):
                if low == high:
                    low, high = _bounds(text, m.start(), m.end(), low, None)
                if pay.currency_code(m.group()) == "USD" or pay._names_usd(text, m.start(), m.end()):
                    currency = "USD"
                break
        return {"pay_min": low, "pay_max": high, "pay_currency": currency, "pay_period": "year"}
    for m in _PAY.finditer(text):
        low = _value(*m.group(1, 2, 3))
        high = _value(*m.group(4, 5, 6)) if m.group(4) else None
        if high is not None and m.group(6) and not m.group(3) and low < 1000:
            low *= 1000            # "€60-80k"
        a, b = m.span()
        period = _period_of(text, a, b)
        near = text[max(0, a - 80):b + 60]
        currency = pay.currency_code(m.group()) or pay.currency_code(text[b:b + 8])
        if not currency and "$" in m.group() and bare_usd:
            currency = "USD"
        if _NOT_PAY.search(near):
            continue
        # Only an hourly or a day rate explains itself; any other amount needs a word such as "salary" by it.
        if period != "hour" and not (period == "day" and low >= 100) and not _PAY_CONTEXT.search(near):
            continue
        if not period and (currency == "USD" or low < pay.UNSTATED_PERIOD_FLOOR):
            continue               # a yearly US amount is the extractor's to accept or refuse
        if low < _FLOORS.get(period, 0) or (currency == "USD" and max(low, high or 0) > _USD_CEILINGS.get(period, 0)):
            continue
        low, high = _bounds(text, a, b, low, high)
        return {"pay_min": low, "pay_max": high, "pay_currency": currency or None, "pay_period": period or None}
    return None
