"""What the user confirmed decides over the model, for two claims it tends to get wrong.

`settle` runs on a checked Full reply (score_validate.check) before it is stored:

- a requirement that names a certification the user lists as in progress or planned is not "met",
  unless a scored résumé shows it as earned;
- a requirement for an active clearance is not "met" while the user's own answer says eligible,
  expired or not confirmed;
- a hard blocker without evidence stays, marked `evidence_missing`.

A corrected row gets its `status`, `matched: false` and `status_note`, which says why. The score is
the model's and is never touched. A row without a `status` (an older report, a schema of the user's
own) stays as it is, and so does everything when the reading is not clear: "Security+ or CISSP" may
be met by the other one, "ability to obtain a clearance" by being eligible.
"""
import re
import unicodedata

from backend.analyzer.posting_facts import read_clearance, without_lookalikes

NOT_MET, UNVERIFIED = "not_met", "unverified"


def settle(reply: dict, candidate, resumes: dict, blockers: bool = False) -> dict:
    """The reply with its claims corrected. `candidate` is scoring_context.load_candidate()'s
    snapshot (None: turned off), `resumes` the {label: text} the reply is about, and `blockers`
    whether the prompt asked for the evidence of each hard blocker."""
    out = dict(reply)
    rows = reply.get("requirement_mapping")
    if isinstance(rows, list) and isinstance(candidate, dict):
        profile = candidate.get("profile") or {}
        done = [_settled(row, profile, resumes) for row in rows]
        changed = sum(new is not old for new, old in zip(done, rows))
        if changed:
            out["requirement_mapping"] = done
            out["_notes"] = [*(reply.get("_notes") or []),
                             f"{changed} requirement(s) could not count as met by the user's own answers and were corrected"]
    if blockers and isinstance(reply.get("hard_blockers"), list):
        out["hard_blockers"] = [_blocker(b) for b in reply["hard_blockers"]]
    return out


def _settled(row, profile: dict, resumes: dict):
    if not isinstance(row, dict) or row.get("status") != "met" or not isinstance(row.get("requirement"), str):
        return row
    evidence = " ".join(str(row.get(k) or "") for k in ("evidence", "cv_match"))
    found = (_clearance(row["requirement"], profile.get("clearance") or {})
             or _certification(row["requirement"], evidence, profile.get("certifications") or [], resumes))
    if not found:
        return row
    status, why = found
    return {**row, "status": status, "matched": False, "status_note": f"Changed from met: {why}."}


_NOTHING = {"", "none", "null", "nil", "n/a", "na", "-", "unknown", "not stated", "not given"}


def _says_nothing(v) -> bool:
    return v is None or (isinstance(v, str) and v.strip().rstrip(".").lower() in _NOTHING)


def _blocker(b):
    """A blocker with its evidence stays as it is; one without says so. "none" is no blocker."""
    if isinstance(b, str):
        return b if _says_nothing(b) else {"text": b.strip(), "evidence": None, "evidence_missing": True}
    if isinstance(b, dict) and not b.get("evidence_missing") and not _says_nothing(b.get("text")) and _says_nothing(b.get("evidence")):
        return {**b, "evidence": None, "evidence_missing": True}
    return b


# ── Clearance ────────────────────────────────────────────────────────────────

_LATER = (r"obtain\w*|get|gain|acquire|eligib\w*|sponsor\w*|clearable|undergo|qualify"
          r"|(?:able|ability|willing\w*) to (?:hold|have|be cleared)")
_CLEARANCE = r"clearances?|ts\s?/\s?sci|top[\s-]secret|secret|public\s+trust"
_ACTIVE = r"active|current(?:ly)?|existing|in[\s-]scope"
_ASKS_ACTIVE = re.compile(rf"\b(?:{_ACTIVE})\b(?:\W+\w+){{0,5}}?\W+(?:{_CLEARANCE})\b"
                          rf"|\b(?:{_CLEARANCE})\b(?:\W+\w+){{0,4}}?\W+(?:{_ACTIVE})\b", re.I)
_OBTAIN_ACTIVE = re.compile(rf"\b(?:{_LATER})\b(?:[^\w;.]+\w+){{0,6}}?[^\w;.]+(?:{_ACTIVE})\b", re.I)
_OR_LATER = re.compile(rf"(?:\bor\b|/)(?:\W+\w+){{0,5}}?\W+(?:{_LATER})\b", re.I)
_LATER_WORD = re.compile(rf"\b(?:{_LATER}|able|ability|willing\w*|investigation)\b", re.I)
_LAPSED_COUNTS = re.compile(r"\b(?:within|in) the (?:last|past)\b|\bwithin \w+ (?:years?|months?)\b|\bexpired\b|\binactive\b|\breinstat", re.I)
_HOLDS = re.compile(r"\b(?:hold\w*|held|possess\w*|must have|have an?)\b", re.I)


def _clearance(requirement: str, clearance: dict):
    level, status = clearance.get("level"), clearance.get("status")
    if not (level or status) or status in ("active", "current"):
        return None
    text = re.sub(r"\bactive directory\b", " ", requirement, flags=re.I)
    asked = read_clearance(text)
    if asked is None or asked["level"] == "none_required" or _LAPSED_COUNTS.search(text):
        return None
    text = without_lookalikes(text)
    if _ASKS_ACTIVE.search(text):
        if _OR_LATER.search(text) or _OBTAIN_ACTIVE.search(text):
            return None         # being eligible may be enough
        certain = True
    elif _LATER_WORD.search(text):
        return None
    else:
        certain = bool(_HOLDS.search(text))      # "Secret clearance" alone: most likely one that is held
    if status == "eligible":
        why = "your profile says you are eligible for a clearance, not that you hold an active one"
    elif status == "expired":
        why = "your profile says your clearance is expired, so it is not active"
    elif level == "none":
        why = "your profile says you hold no clearance"
    else:
        return UNVERIFIED, "your profile does not confirm that your clearance is active"
    return (NOT_MET if certain else UNVERIFIED), why


# ── Certifications ───────────────────────────────────────────────────────────

# Names of the same certification. The first group is a certification wherever it is named; the
# second needs the word near it: CISA is an agency too, and "A+" a grade.
_SAME = tuple(frozenset(names) for names in (
    ("security+", "sec+"), ("network+", "net+"), ("cysa+", "cybersecurity analyst"), ("pentest+",), ("linux+",), ("server+",),
    ("casp+", "casp", "securityx", "advanced security practitioner"),
    ("cissp", "information systems security professional"), ("cism", "information security manager"),
    ("crisc",), ("ccsp", "cloud security professional"), ("sscp",), ("ceh", "ethical hacker"), ("oscp",),
    ("pmp", "project management professional"), ("capm",), ("ccna", "cisco network associate"), ("ccnp", "cisco network professional"), ("ccie",),
    ("cka", "kubernetes administrator"), ("ckad", "kubernetes application developer"), ("cks",),
    ("rhcsa",), ("rhce",), ("gsec",), ("gcih",)))
_SAME_IN_CONTEXT = tuple(frozenset(names) for names in (
    ("a+",), ("cisa", "information systems auditor"), ("cloud+",), ("data+",), ("project+",), ("tech+",)))
# Spelled out, these are job titles as well: "3 years as a Cybersecurity Analyst" asks for work, and
# the same words in a résumé are a job. They name the certification only beside such a word.
_ALSO_TITLES = frozenset(("cybersecurity analyst", "information security manager", "cloud security professional",
                          "ethical hacker", "kubernetes administrator", "kubernetes application developer",
                          "project management professional", "information systems security professional"))
_CONTEXT = re.compile(r"\bcertif\w*|\bcerts?\b|\blicen[sc]\w*|\bcredential\w*|\baccredit\w*|\bcomptia\b|\bisaca\b", re.I)
_FILLER = {"comptia", "isc", "isc2", "isaca", "giac", "certified", "certification", "certifications", "certificate",
           "certificates", "cert", "certs", "exam", "ce", "the", "a", "an", "in", "of", "for"}
_PLUS_FAMILY = r"security|network|sec|net|cysa|casp|pentest|linux|server|cloud|data|project|tech|a"
_EXAM_CODE = re.compile(r"\b[A-Z]{2,3}\d-[A-Z]?\d{2,4}\b")


def _tokens(text: str) -> list:
    text = _EXAM_CODE.sub(" ", unicodedata.normalize("NFKC", str(text or "")))
    # "Security Plus" and "CompTIA security plus", not "security plus five years of Python".
    text = re.sub(rf"\b((?i:{_PLUS_FAMILY}))\s+(?:Plus|PLUS)\b|\b(?!(?i:a)\s)((?i:{_PLUS_FAMILY}))\s+plus(?=\s+(?:cert|exam))"
                  rf"|(?i:(?<=comptia\s)({_PLUS_FAMILY})\s+plus\b)", lambda m: f"{m[1] or m[2] or m[3]}+", text)
    text = re.sub(rf"\b((?i:{_PLUS_FAMILY}))\s\+(?=\s*(?:$|[,;/.)]|(?i:cert|exam)))", r"\1+", text)      # "Security +"
    text = re.sub(r"\(\s*isc\s*\)\s*2?", " ", text, flags=re.I)
    return [t for t in re.findall(r"[a-z0-9]+\+*", text.lower()) if t not in _FILLER]


def _forms(name: str) -> tuple:
    """([token list]: how a text may name this certification, whether the name alone is enough)."""
    outside = re.sub(r"\([^()]*\)", " ", name)
    words = _tokens(outside)
    forms = [words] if words else []
    code = re.search(r"\b[A-Z]{2}-\d{3}\b", name)         # AZ-104: a name of its own
    if code:
        return [*forms, _tokens(code[0])], True
    pieces = [name, outside, *re.findall(r"\(([^()]*)\)", name), *re.split(r"\s+[-–—/|]\s+|:\s", outside)]
    said = {" ".join(_tokens(p)) for p in pieces}
    initials = "".join(w[0] for w in re.findall(r"[A-Za-z]+", outside) if w[0].isupper()).lower()
    forms += [[a.lower()] for a in re.findall(r"\(([A-Z]{3,6})\)", name) if a.lower() == initials]
    for groups, alone in ((_SAME, True), (_SAME_IN_CONTEXT, False)):
        same = set().union(*(g for g in groups if g & said))
        if same:
            return [f for f in forms if " ".join(f) not in same] + [s.split() for s in same], alone
    return forms, False


def _named_as_certified(text: str, form: list) -> bool:
    """Whether a word such as "certified" stands right beside the name: "Cybersecurity Analyst with
    Security+ certification" speaks of another one."""
    name = r"\s+".join(map(re.escape, form))
    return re.search(rf"\b(?:certified|comptia|isaca|isc2|\(isc\)2)\s+{name}\b|\b{name}\s*(?:\([^()]*\)\s*)?(?:certifi\w+|certs?\b|exam\b)",
                     str(text), re.I) is not None


def _names(text: str, forms: list, alone: bool, context: str = "") -> bool:
    """Whether the text names the certification: all words of one form, next to each other. A name
    that is also a job title or a skill ("Scrum Master", "AWS") counts only beside a word such as
    "certified"."""
    if not alone and not _CONTEXT.search(f"{context} {text}"):
        return False
    words = _tokens(text)
    forms = [f for f in forms if " ".join(f) not in _ALSO_TITLES or _CONTEXT.search(context) or _named_as_certified(text, f)]
    return any(words[i:i + len(f)] == f for f in forms for i in range(len(words) - len(f) + 1))


_PENDING = re.compile(
    r"\bin[\s-]progress\b|\bin the process\b|\bpursu\w+|\bstud(?:y|ying|ied)\b|\bprepar\w+|\bplanned\b|\bplan(?:s|ning)? (?:to|on|for)\b|\bexpect\w*"
    r"|\banticipat\w+|\bscheduled\b|\bcandidate\b|\bworking (?:on|towards?)\b|\benrolled\b|\bupcoming\b|\bnot yet\b|\bto be \w+"
    r"|\bcours(?:e|es|ework)\b|\bboot\s?camp\b|\b(?:in training|training (?:for|course|program))\b|\bobjectives\b|\bnot earned\b|\bexam (?:booked|date)\b", re.I)


def _shows_earned(text: str, forms: list, alone: bool) -> bool:
    """Whether a résumé names the certification without saying in the same line, or in the heading
    above it, that it is still to come."""
    heading = ""
    for line in str(text or "").splitlines():
        if line.startswith("## "):
            heading = line
            continue
        # "CISSP (in progress), Security+": the bracket speaks of its own item only.
        line = re.sub(r"[^,;|:()]*\([^()]*\)", lambda m: " " if _PENDING.search(m[0]) and not _names(m[0], forms, True) else m[0], line)
        if _names(line, forms, alone, heading) and not _PENDING.search(f"{heading} {line}"):
            return True
    return False


_ANY_OF = re.compile(r"\b(?:one|any|either|some) of\b|\bat least one\b|\beither\b|\be\.\s?g\b|\bsuch as\b|\bequivalent\b|\bsimilar\b|\bcomparable\b", re.I)
_OR = re.compile(r"\bor\b(?!\s+(?:more|newer|later|within)\b)|/", re.I)
_LEVEL_ONLY = re.compile(r"-level\b|\blevel (?:knowledge|skills|experience|understanding)\b", re.I)
_OBTAIN_LATER = re.compile(r"\b(?:obtain\w*|ability to|able to|willing\w*|pursu\w+|working towards?|in progress)\b|\bof (?:hire|start|employment)\b"
                           r"|\bwithin (?:the )?(?:first )?\w+ (?:days|weeks|months|year)", re.I)


def _is_one_of_several(requirement: str, forms: list) -> bool:
    if _ANY_OF.search(requirement) or _LEVEL_ONLY.search(requirement):
        return True
    if any("," in inside and _names(inside, forms, True) for inside in re.findall(r"\(([^()]*)\)", requirement)):
        return True         # "a security certification (CISSP, CISM, Security+)"
    return any(_OR.search(part) for part in re.split(r"\band\b|;|\.\s", requirement) if _names(part, forms, True))


def _other_evidence(evidence: str, forms: list) -> bool:
    """Whether the evidence says something besides this certification and that it is still to come."""
    parts = [p for p in re.split(r"[;,.()]|\s[-–—]\s|\band\b", evidence) if not _names(p, forms, True) and not _PENDING.search(p)]
    return any(not _says_nothing(p) and re.search(r"[A-Za-z]{2}", p) for p in parts)


def _certification(requirement: str, evidence: str, certifications: list, resumes: dict):
    listed = [(c, *_forms(c["name"])) for c in certifications if isinstance(c, dict) and c.get("name")]
    earned = [(forms, alone) for c, forms, alone in listed if c.get("status") == "earned"]
    for c, forms, alone in listed:
        if c.get("status") not in ("in_progress", "planned") or not _names(requirement, forms, alone):
            continue
        # Listed twice, the earned one counts: an old one that is being renewed.
        if any(form in forms for others, _alone in earned for form in others):
            continue
        if any(_shows_earned(text, forms, alone) for text in resumes.values()):
            continue
        several = _is_one_of_several(requirement, forms)
        if several and (any(_names(requirement, *other) for other in earned) or _other_evidence(evidence, forms)):
            continue            # another of them may be what meets it
        state = "in progress" if c["status"] == "in_progress" else "planned"
        name = " ".join(str(c["name"]).split())[:120]
        return (UNVERIFIED if several or _OBTAIN_LATER.search(requirement) else NOT_MET,
                f"your profile lists {name} as {state}, and no scored résumé shows it as earned")
    return None
