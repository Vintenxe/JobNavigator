"""Merge a tailor reply into a copy of the résumé it was written from, without taking the model's
word for a fact.

The reply may rewrite the summary, the bullets, the role descriptions and the skills. Employers,
titles, dates, places, education and every other section stay as the user wrote them, whatever the
reply says. A number or a skill that nothing in the résumé (or the user's notes) shows is not used:
it goes to a review list on the copy, `json_data["_tailor_review"]`, which is never printed.

Pure: `base` is not changed.
"""
import copy
import re
from datetime import datetime, timezone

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


def prompt_sections(base: dict) -> tuple[dict, str]:
    """(the sections the model may rewrite, the custom sections as text for context), both from
    the visible document only."""
    doc = visible_document(base)
    skills = doc.get("skills") or {}
    sections = {
        "summary": doc.get("summary", ""),
        "experience": list(doc.get("experience") or []),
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
_TIMES = {"double": 2, "doubled": 2, "doubling": 2, "twice": 2, "twofold": 2,
          "triple": 3, "tripled": 3, "tripling": 3, "threefold": 3, "quadrupled": 4, "tenfold": 10}
_HALF = ("half", "halved", "halving")
# A digit inside a name (S3, B2B, OAuth2) is part of the name, not a quantity.
_NUMBER_RE = re.compile(
    r"(?<![A-Za-z\d.])(\d+(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)\s*"
    r"(%|percent\b|(?:thousand|million|billion|mm|mn|bn|[kmbx])(?![A-Za-z\d]))?", re.IGNORECASE)
_WORD_RE = re.compile(r"[a-z]+")


def _quantities(text) -> set:
    """The quantities a text states, as (value, kind): kind is "%", "x" (times) or "". `1,200`,
    `1.2K` and `1200` are the same; `twelve` is 12."""
    text = str(text or "").replace("**", "").replace("×", "x")
    found = set()
    for number, unit in _NUMBER_RE.findall(text):
        value, unit = float(number.replace(",", "")), unit.lower()
        if unit in ("%", "percent"):
            found.add((value, "%"))
        elif unit == "x":
            found.add((value, "x"))
        else:
            found.add((round(value * _SCALE.get(unit, 1), 4), ""))
    for word in _WORD_RE.findall(_NUMBER_RE.sub(" ", text).lower()):
        if word in _WORDS:
            found.add((float(_WORDS[word]), ""))
        elif word in _TIMES:
            found.add((float(_TIMES[word]), "x"))
        elif word in _HALF:
            found.add((50.0, "%"))
    return found


def _spell(quantities) -> str:
    return ", ".join(f"{value:,.10g}{kind}" for value, kind in sorted(quantities))


_YEAR_RE = re.compile(r"\b(?:19|20)\d{2}\b")
_TENURE_RE = re.compile(r"(\d+)\s*\+?\s*(?:-\s*)?years?\b", re.IGNORECASE)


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

_TERM_RE = re.compile(r"[^\W_][\w+#.&/]*")


def _terms(text) -> set:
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


def _shown(skill: str, lines: list[set]) -> bool:
    """Whether one line of the résumé holds every word of `skill`. One line, not the whole text:
    "machine" in one bullet and "learning" in another do not make machine learning."""
    words = _terms(skill)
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


def merge_tailored(base: dict, reply, notes: str | None = None) -> tuple[dict, list[dict]]:
    """(the tailored document, the review list).

    A review item is {kind, where, proposed, kept, reason}: kind is "summary", "bullet",
    "description", "skill" or "role"; `proposed` is the text that was not used and `kept` what the
    copy has instead (null when nothing took its place)."""
    data = without_run_state(base)
    reply = reply if isinstance(reply, dict) else {}
    review: list[dict] = []

    def flag(kind, where, proposed, kept, reason):
        if len(review) < MAX_REVIEW:
            review.append({"kind": kind, "where": where, "proposed": proposed, "kept": kept, "reason": reason})

    doc = visible_document(base)
    source = flatten(doc, contact=False)
    noted = str(notes or "")
    everywhere = _quantities(source) | _quantities(noted)
    common = _quantities(doc.get("summary")) | _quantities(noted) | _quantities(
        " ; ".join(f"{k}: {v}" for k, v in skill_rows(doc.get("skills"))))
    visible = {s["id"] for s in iter_sections(base)}

    summary = reply.get("summary")
    if "summary" in visible and isinstance(summary, str) and summary.strip():
        new = _quantities(summary) - everywhere
        span = _years_shown(doc.get("experience") or [])
        new -= {(float(n), "") for n in _TENURE_RE.findall(summary) if int(n) <= span}
        if new:
            flag("summary", "Summary", summary, data.get("summary") or "", _not_shown(_spell(new)))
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
            _merge_role(data["experience"][matched[j]], entry, common, flag)

    if "skills" in visible and isinstance(reply.get("skills"), (dict, list)):
        lines = [_terms(line) for line in (source + "\n" + noted).splitlines()]
        skills = _merge_skills(data.get("skills"), reply["skills"], lines, flag)
        if skills:
            data["skills"] = skills

    if review:
        data[REVIEW_KEY] = review
    return data, review


def _not_shown(what: str) -> str:
    return f"{what} is not in the résumé or your notes"


def _role_name(entry: dict) -> str:
    return " · ".join(str(entry[k]) for k in ("company", "title") if entry.get(k)) or "role"


def _merge_role(role: dict, entry: dict, common: set, flag) -> None:
    """Rewrite one role's bullets and description in place; nothing else of it changes."""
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
            new = _quantities(text) - allowed
            if origin is None:
                flag("bullet", where, text, None, "This bullet has no source in the role")
            elif new:
                flag("bullet", where, text, source[origin], _not_shown(_spell(new)))
                bullets.append(source[origin])
            else:
                bullets.append(text)
        if bullets:
            role["bullets"] = bullets

    description = entry.get("description")
    if isinstance(description, str) and _key(description) and str(role.get("description") or "").strip():
        new = _quantities(description) - allowed
        if new:
            flag("description", where, description, role["description"], _not_shown(_spell(new)))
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


_ITEM_SPLIT_RE = re.compile(r"[,;\n](?![^()]*\))")


def _merge_skills(base, reply, lines: list[set], flag) -> dict:
    """The reply's skills without the ones nothing shows, as {category: text}, or {category: list}
    where the résumé has a list. A category that loses all of its items keeps what it had."""
    stored = {label.strip().lower(): (label, value) for label, value in
              (base.items() if isinstance(base, dict) else skill_rows(base))}
    out = {}
    pairs = reply.items() if isinstance(reply, dict) else skill_rows(reply)
    for label, value in pairs:
        if not isinstance(label, str) or not isinstance(value, (str, list)):
            continue
        items = _strings(value) if isinstance(value, list) else [i.strip() for i in _ITEM_SPLIT_RE.split(value) if i.strip()]
        kept = [i for i in items if _shown(i, lines)]
        old_label, old_value = stored.get(label.strip().lower(), (label, None))
        for item in items:
            if item not in kept:
                flag("skill", f"Skills · {old_label}" if old_label else "Skills", item, None, _not_shown(item))
        if not kept:
            if old_value:
                out[old_label] = copy.deepcopy(old_value)
            continue
        if isinstance(old_value, list) or (old_value is None and isinstance(value, list)):
            out[old_label] = kept
        else:
            out[old_label] = value if isinstance(value, str) and len(kept) == len(items) else ", ".join(kept)
    return out

