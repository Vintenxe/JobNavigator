"""Merge a tailor reply into a copy of the résumé it was written from, without taking the model's
word for a fact.

The reply may rewrite the summary, the bullets, the role descriptions and the skills. Employers,
titles, dates, places, education and every other section stay as the user wrote them, whatever the
reply says. A text that claims what nothing in the résumé (or the user's notes) shows, be it a
number, a tool, an employer or a certification, is not used (tailor_claims): the user's own text
stays, and the claim goes to a review list on the copy, `json_data["_tailor_review"]`, which is
never printed.

Pure: `base` is not changed.
"""
import copy
import re
from datetime import datetime, timezone
from functools import partial

from backend.analyzer import tailor_claims as claims
from backend.analyzer.tailor_claims import Evidence, terms as _terms
from backend.resume_document import (
    BUILTIN_LABELS, drop_suggestions, flatten, iter_sections, skill_rows, visible_document,
)

REVIEW_KEY = "_tailor_review"
# What a run leaves on a copy. A copy made from that copy starts without it: the score and the
# review are of other text, and the notes and the pasted posting are of another run.
_RUN_KEYS = ("_score", "_tailor")
MAX_SUGGESTIONS = 5           # per role
MAX_SUGGESTION_CHARS = 600
MAX_REVIEW = 100
UNVERIFIED_PREFIX = "Unverified: "


def without_run_state(data) -> dict:
    """A copy of `data` without what an earlier tailor or score left on it: the score, the notes,
    the pasted posting, the review list and the suggestions nobody confirmed."""
    out = {k: copy.deepcopy(v) for k, v in (data or {}).items() if not str(k).startswith(_RUN_KEYS)}
    drop_suggestions(out)
    return out


# What a role is made of. Anything else on an entry (a reference's phone number, the app's own "_"
# keys) is in no prompt.
_ROLE_FIELDS = ("company", "title", "date", "dates", "location", "description", "bullets")


def prompt_sections(base: dict) -> tuple[dict, str]:
    """(the sections the model may rewrite, the custom sections as text for context), both from
    the visible document only."""
    doc = visible_document(base)
    skills = doc.get("skills") or {}
    sections = {
        "summary": doc.get("summary", ""),
        "experience": [{k: v for k, v in e.items() if k in _ROLE_FIELDS} if isinstance(e, dict) else e
                       for e in doc.get("experience") or []],
        "skills": skills if isinstance(skills, dict) else dict(skill_rows(skills)),
    }
    return sections, _custom_text(doc)


def _custom_text(doc: dict) -> str:
    return flatten({"custom_sections": doc.get("custom_sections"),
                    "section_layout": [r for r in doc.get("section_layout") or []
                                       if isinstance(r, dict) and r.get("id") not in BUILTIN_LABELS]})


# ── Numbers ──────────────────────────────────────────────────────────────────

_SCALE = {"k": 1e3, "thousand": 1e3, "m": 1e6, "mm": 1e6, "mn": 1e6, "million": 1e6,
          "b": 1e9, "bn": 1e9, "billion": 1e9}
_WORDS = {w: n for n, w in enumerate(
    "two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
    "seventeen eighteen nineteen twenty".split(), start=2)}
_WORDS.update({"thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
               "hundred": 100, "hundreds": 100, "thousand": 1000, "thousands": 1000, "million": 10**6,
               "millions": 10**6, "billion": 10**9, "billions": 10**9, "dozen": 12, "dozens": 12})
_MULTIPLIERS = ("dozen", "hundred", "thousand", "million", "billion")
_TIMES = {"double": 2, "doubled": 2, "doubling": 2, "twice": 2, "twofold": 2,
          "triple": 3, "tripled": 3, "tripling": 3, "threefold": 3, "quadrupled": 4, "tenfold": 10}
_HALF = ("half", "halved", "halving")
# A digit inside a name (S3, B2B, OAuth2, K-12) is part of the name, not a quantity.
_NUMBER_RE = re.compile(
    r"(?<![A-Za-z\d.])(?<!(?-i:[A-Z])-)(\d+(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)\s*"
    r"(%|percent\b|(?:thousand|million|billion|mm|mn|bn|[kmbx])(?![A-Za-z\d]))?", re.IGNORECASE)
# In "$1M-5M" and "10K-50K" the hyphen stands between two amounts.
_RANGE_RE = re.compile(r"(?<![A-Za-z\d.,])(\d[\d.,]*\s?(?:mm|mn|bn|[kmbx]))-(?=\d[\d.,]*\s?(?:mm|mn|bn|[kmbx])(?![A-Za-z\d]))", re.IGNORECASE)
_WORD_RE = re.compile(r"[a-z]+")
_TENURE_RE = re.compile(rf"\b(\d{{1,2}}|{'|'.join(_WORDS)})\s*\+?\s*(?:-\s*)?(?:years?|yrs?)\b", re.IGNORECASE)


def _quantities(text) -> set:
    """The quantities a text states, as (value, kind): kind is "%", "x" (times), " years" or "".
    `1,200`, `1.2K` and `1200` are the same; `twelve` is 12. Years are a kind of their own: "9 years"
    in the summary does not show "9 clients"."""
    text = str(text or "").replace("**", "").replace("×", "x")
    found = set()
    for number in _TENURE_RE.findall(text):
        found.add((float(number if number.isdigit() else _WORDS[number.lower()]), " years"))
    text = _RANGE_RE.sub(r"\1 - ", _TENURE_RE.sub(" ", text))
    for number, unit in _NUMBER_RE.findall(text):
        value, unit = float(number.replace(",", "")), unit.lower()
        if unit in ("%", "percent"):
            found.add((value, "%"))
        elif unit == "x":
            found.add((value, "x"))
        else:
            found.add((round(value * _SCALE.get(unit, 1), 4), ""))
    amount = 0   # "three hundred" is one number, and so is "twenty-five"
    for word in [*_WORD_RE.findall(_NUMBER_RE.sub(" ; ", text).lower()), ""]:
        value = _WORDS.get(word, 1 if word == "one" else 0)
        if amount and value >= 12 and value > amount and word in _MULTIPLIERS:
            amount *= value
            continue
        if amount in range(20, 91, 10) and 0 < value < 10:
            amount += value
            continue
        if amount > 1:
            found.add((float(amount), ""))
        amount = value
        if word in _TIMES:
            found.add((float(_TIMES[word]), "x"))
        elif word in _HALF:
            found.add((50.0, "%"))
    return found


def _spell(quantities) -> list[str]:
    return [f"{value:,.10g}{kind}" for value, kind in sorted(quantities)]


_YEAR_RE = re.compile(r"\b(?:19|20)\d{2}\b")


def _years_shown(experience) -> int:
    """The span the role dates show, in years: a summary may state it ("9 years in payments")."""
    dates = " ".join(str(e.get("date") or e.get("dates") or "") for e in experience if isinstance(e, dict))
    years = [int(y) for y in _YEAR_RE.findall(dates)]
    if not years:
        return 0
    if re.search(r"present|current|now|today", dates, re.IGNORECASE):
        years.append(datetime.now(timezone.utc).year)
    return max(years) - min(years) + 1


# ── Words ────────────────────────────────────────────────────────────────────

def _shown(skill: str, shown: Evidence, lines: list[set]) -> bool:
    """Whether one line of the résumé holds every word of `skill`. One line, not the whole text:
    "machine" in one bullet and "learning" in another do not make machine learning. "Go-live" does
    not show Go either."""
    words = _terms(skill)
    if any(word in claims.TOOL_WORDS and not shown.says(word) for word in words) and not (len(words) > 1 and shown.phrase(skill.lower())):
        return False
    return not words or any(words <= line for line in lines)


def _likeness(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


# ── Roles ────────────────────────────────────────────────────────────────────

def _key(value) -> str:
    text = re.sub(r"[^\w]+", " ", str(value or "").lower()).strip()
    return "" if text in ("unchanged", "null", "none") else text


def _company(value) -> str:
    return re.sub(r"\b(inc|corp|corporation|ltd|llc|gmbh|plc)$", "", _key(value)).strip()


def _identity(entry: dict) -> tuple:
    return _company(entry.get("company")), _key(entry.get("title")), _key(entry.get("date") or entry.get("dates"))


def _role_terms(entry: dict) -> set:
    return _terms(" ".join(_strings(entry.get("bullets"))))


def _match_roles(base: list, reply: list) -> dict:
    """{index in the reply: index in the base}. By company, title and date first, then company and
    title, then the one role left with that company (or that title, when no company is named). The
    position decides only for an entry that names neither. An entry that matches nothing is not in the result."""
    keys = {i: _identity(e) for i, e in enumerate(base) if isinstance(e, dict)}
    wanted = {j: _identity(e) for j, e in enumerate(reply) if isinstance(e, dict)}
    matched, free = {}, set(keys)

    def take(j, i):
        matched[j] = i
        free.discard(i)

    for size in (3, 2):
        for j, key in wanted.items():
            if j not in matched and (key[0] or key[1]):
                same = [i for i in sorted(free) if keys[i][:size] == key[:size]]
                if same:   # two stints under one title: the one whose bullets it rewrites
                    words = _role_terms(reply[j])
                    take(j, max(same, key=lambda i: _likeness(words, _role_terms(base[i]))))
    for j, key in wanted.items():
        if j in matched or not key[0]:
            continue
        same = [i for i in free if keys[i][0] == key[0]]
        rivals = [k for k in wanted if k not in matched and wanted[k][0] == key[0]]
        if len(same) == 1 and len(rivals) == 1:
            take(j, same[0])
    for j, key in wanted.items():
        if j in matched or key[0]:
            continue
        titled = [i for i in free if keys[i][1] == key[1]]
        if key[1] and len(titled) == 1:
            take(j, titled[0])
        elif not key[1] and j in free:
            take(j, j)
    return matched


# ── The merge ────────────────────────────────────────────────────────────────

def _strings(value) -> list[str]:
    """The texts of a reply list; anything that is not text is left out."""
    if not isinstance(value, list):
        return []
    texts = (v.get("text") if isinstance(v, dict) else v for v in value)
    return [t.strip() for t in texts if isinstance(t, str) and t.strip()]


def _suggestions(value) -> list[str]:
    """The questions for one role. A line that is not a question states something nobody
    confirmed, so it is labelled as such."""
    out = []
    for text in _strings(value)[:MAX_SUGGESTIONS]:
        text = text[:MAX_SUGGESTION_CHARS]
        if not text.rstrip("*_ ").endswith("?") and not text.lower().startswith("unverified"):
            text = UNVERIFIED_PREFIX + text
        out.append(text)
    return out


class _Check:
    """What the résumé and the notes show, and whether a rewritten text stays inside it."""

    def __init__(self, doc: dict, notes: str, posting: str, job_title: str, company: str):
        roles = [e for e in doc.get("experience") or [] if isinstance(e, dict)]
        header = doc.get("header")
        self.notes = claims.affirmed(notes)
        sections = flatten({**doc, "experience": []}, contact=False)
        self.common = Evidence("\n".join([_with_heading(sections), self.notes]), person=_all_text(header))
        self._roles = {id(e): Evidence(_role_text(e), role=True) for e in roles}
        self.everywhere = [self.common, *self._roles.values()]
        self.pending = claims.qualified(sections, "\n".join(_role_text(e) for e in roles), self.notes)
        self._noted = Evidence(self.notes)
        self.german = claims.is_german(flatten(doc, contact=False))
        # A pasted posting has no title of its own; its first line is one, or a sentence about the company.
        title = job_title or next((line.strip() for line in str(posting or "").splitlines() if line.strip()), "")[:120]
        self.foreign = claims.posting_names(posting, company=company)
        # Only the summary opens with the title. A bullet may well begin with "Build" for a Build Engineer.
        self.title = claims.JobTitle(title, company, posting, [e.get("title") for e in roles])
        self.aimed_at = claims.posting_names(posting, title, company) | self.title.names

    def summary(self, text: str, numbers: set) -> str:
        return claims.problems(text, self.everywhere, self.everywhere, self.pending, summary=True, german=self.german,
                               foreign=self.aimed_at, numbers=_spell(numbers), title=self.title)

    def role(self, role: dict, text: str, numbers: set, source: str) -> str:
        """What the résumé says about the person as a whole (summary, skills, education, added
        sections) may be used in any role, except a tool, which has to be one of this role. Only
        where there is no other role can a tool of the skills not belong to another."""
        own = self._roles[id(role)]
        used = [own, self.common] if len(self._roles) == 1 else [own, self._noted]
        return claims.problems(text, [own, self.common], self.everywhere, self.pending, source=source, used=used,
                               german=self.german, foreign=self.foreign, numbers=_spell(numbers))


def _role_text(role: dict) -> str:
    return flatten({"experience": [role]}).partition("\n")[2]


def _with_heading(sections: str) -> str:
    """The lines of a section such as "Certifications" each say so, because a line is looked at by
    itself."""
    out, heading = [], ""
    for line in sections.splitlines():
        if line.startswith("## "):
            heading = line[3:] if re.search(r"certif|licen[cs]|clearance|credential|education", line, re.IGNORECASE) else ""
        out.append(f"{heading}: {line}" if heading else line)
    return "\n".join(out)


def _all_text(value) -> str:
    if isinstance(value, dict):
        value = list(value.values())
    return "\n".join(_all_text(v) for v in value) if isinstance(value, list) else str(value or "")


def merge_tailored(base: dict, reply, notes: str | None = None, *, posting: str = "", job_title: str = "",
                   company: str = "") -> tuple[dict, list[dict]]:
    """(the tailored document, the review list).

    A review item is {kind, where, proposed, kept, reason}: kind is "summary", "bullet",
    "description", "skill" or "role"; `proposed` is the text that was not used and `kept` what the
    copy has instead (null when nothing took its place). `posting`, `job_title` and `company` are what the
    copy is written for: they show nothing about the user, but tell a name from an ordinary word."""
    data = without_run_state(base)
    reply = reply if isinstance(reply, dict) else {}
    review: list[dict] = []

    def flag(kind, where, proposed, kept, reason):
        if len(review) < MAX_REVIEW:
            review.append({"kind": kind, "where": where, "proposed": proposed, "kept": kept, "reason": reason})

    doc = visible_document(base)
    source = flatten(doc, contact=False)
    check = _Check(doc, str(notes or ""), posting, job_title, company)
    everywhere = _quantities(source) | _quantities(check.notes)
    common = _quantities(doc.get("summary")) | _quantities(check.notes) | _quantities(
        " ; ".join(f"{k}: {v}" for k, v in skill_rows(doc.get("skills"))))
    visible = {s["id"] for s in iter_sections(base)}

    summary = reply.get("summary")
    if "summary" in visible and isinstance(summary, str) and summary.strip():
        span = _years_shown(doc.get("experience") or [])
        new = {q for q in _quantities(check.title.without_marks(summary)) - everywhere if not (q[1] == " years" and q[0] <= span)}
        problem = check.summary(summary, new)
        if problem:
            flag("summary", "Summary", summary, data.get("summary") or "", problem)
        else:
            data["summary"] = summary

    if "experience" in visible and isinstance(reply.get("experience"), list) and isinstance(data.get("experience"), list):
        matched = _match_roles(data["experience"], reply["experience"])
        for j, entry in enumerate(reply["experience"]):
            if not isinstance(entry, dict):
                continue
            if j not in matched:
                name = _role_name(entry)
                flag("role", "Experience", name, None, "This role is not in the résumé")
                continue
            i = matched[j]
            _merge_role(data["experience"][i], entry, common, partial(check.role, doc["experience"][i]), flag)

    if "skills" in visible and isinstance(reply.get("skills"), (dict, list)):
        skills = _merge_skills(data.get("skills"), reply["skills"], Evidence(source + "\n" + check.notes), check.pending, flag)
        if skills:
            data["skills"] = skills

    if review:
        data[REVIEW_KEY] = review
    return data, review


def _role_name(entry: dict) -> str:
    return " · ".join(str(entry[k]) for k in ("company", "title") if entry.get(k)) or "role"


def _merge_role(role: dict, entry: dict, common: set, problem, flag) -> None:
    """Rewrite one role's bullets and description in place; nothing else of it changes.
    `problem(text, new numbers, source text)` says why a text cannot be used, or ""."""
    where = f"Experience · {_role_name(role)}"
    source = [b if isinstance(b, str) else str(b) for b in role.get("bullets") or [] if b is not None]
    allowed = common | _quantities(" ; ".join(
        [*source, *(str(role.get(k) or "") for k in ("company", "title", "date", "dates", "location", "description"))]))

    proposed = _strings(entry.get("bullets"))
    if proposed:
        pairs = _source_bullets(proposed, source)
        bullets = []
        for n, text in enumerate(proposed):
            origin = pairs.get(n)
            if origin is None:
                flag("bullet", where, text, None, "This bullet has no source in the role")
                continue
            reason = "" if text == source[origin] else problem(text, _quantities(text) - allowed, source[origin])
            if reason:
                flag("bullet", where, text, source[origin], reason)
            bullets.append(source[origin] if reason else text)
        if bullets:
            role["bullets"] = bullets

    description = entry.get("description")
    if isinstance(description, str) and _key(description) and str(role.get("description") or "").strip():
        reason = "" if description == role["description"] else problem(
            description, _quantities(description) - allowed, str(role["description"]))
        if reason:
            flag("description", where, description, role["description"], reason)
        else:
            role["description"] = description

    suggested = _suggestions(entry.get("suggested_bullets"))
    if suggested:
        role["suggested_bullets"] = suggested


def _source_bullets(proposed: list[str], source: list[str]) -> dict:
    """{index of a proposed bullet: index of the bullet it rewrites}, each source used once.
    The most alike pairs first, with a head start for the same position when both lists are as
    long; what is left pairs in order. More bullets than the source has leaves some without one."""
    new, old = [_terms(t) for t in proposed], [_terms(t) for t in source]
    head_start = 0.2 if len(new) == len(old) else 0.0
    scored = sorted(((_likeness(a, b) + (head_start if n == m else 0.0), -n, -m)
                     for n, a in enumerate(new) for m, b in enumerate(old)), reverse=True)
    pairs, taken = {}, set()
    for likeness, n, m in scored:
        if likeness > 0 and -n not in pairs and -m not in taken:
            pairs[-n] = -m
            taken.add(-m)
    left = [m for m in range(len(source)) if m not in taken]
    for n in range(len(proposed)):
        if n not in pairs and left:
            pairs[n] = left.pop(0)
    return pairs


def _items(value) -> list[str]:
    return _strings(value) if isinstance(value, list) else claims.cut(str(value or ""))


def _merge_skills(base, reply, shown: Evidence, pending: dict, flag) -> dict:
    """The reply's skills without the ones nothing shows, as {category: text}, or {category: list}
    where the résumé has a list. A category that loses all of its items keeps what it had. A
    skill the résumé qualifies ("CISSP (in progress)") stays as the résumé has it."""
    lines = [_terms(line) for line in shown.lines]
    stored = {label.strip().lower(): (label, value) for label, value in
              (base.items() if isinstance(base, dict) else skill_rows(base))}
    own = [(item, claims.item_status(item)) for _, value in stored.values() for item in _items(value)]
    as_stored = {key: {i.lower() for i in _items(value)} for key, (_, value) in stored.items()}
    # Under "Certifications in progress" an entry is qualified by its label, so only there it stays as it is.
    anywhere = {i for key, (label, _) in stored.items() if not claims.item_status("", label) for i in as_stored[key]}
    out = {}
    pairs = reply.items() if isinstance(reply, dict) else skill_rows(reply)
    for label, value in pairs:
        if not isinstance(label, str) or not isinstance(value, (str, list)):
            continue
        items = _items(value)
        old_label, old_value = stored.get(label.strip().lower(), (label, None))
        where = f"Skills · {old_label}" if old_label else "Skills"
        known = anywhere | as_stored.get(label.strip().lower(), set())
        kept = []
        for item in items:
            use, reason = item, ""
            if not _shown(item, shown, lines):
                use, reason = None, claims.not_shown([item])
            elif item.lower() not in known:
                full = next((i for i, status in own if status and _terms(item) and _terms(item) < _terms(i)
                             and not claims.keeps_status(item, status)), None)
                said = full or claims.unqualified(item, pending)
                if said:
                    use, reason = full, f"The résumé says “{said[:120]}”"
            if reason:
                flag("skill", where, item, use, reason)
            if use and use not in kept:
                kept.append(use)
        if not kept:
            if old_value:
                out[old_label] = copy.deepcopy(old_value)
            continue
        if isinstance(old_value, list) or (old_value is None and isinstance(value, list)):
            out[old_label] = kept
        else:
            out[old_label] = value if isinstance(value, str) and kept == items else ", ".join(kept)
    return out
