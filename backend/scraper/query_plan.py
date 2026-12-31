"""What one keyword search asks the job boards: its terms, employment types and the queries
they make.

A search holds either one literal `search_term` / `job_type`, or a list of terms and types
(`search_terms`, `job_types`). `expand(search)` turns both into the same thing, a list of
queries, so the run and the Test ask exactly alike. A stored `search_term` is one query
whatever commas, quotes or OR it holds; only `search_terms` makes several.

`parse_terms` reads text typed into one box. The browser has the same parser, and both are
tested against backend/tests/fixtures/search_terms.json: change them together.
"""
import re
from dataclasses import dataclass, field
from typing import Optional

MAX_TERMS = 25
MAX_TERM_CHARS = 200
MAX_QUERIES = 60                 # one run of one search; every query asks each of its boards
MAX_GROUP_BUDGET = 5000
MAX_CATEGORY_CHARS = 60
MAX_PRIORITY = 999

JOB_TYPES = ("fulltime", "contract", "parttime", "internship")
_ALL = frozenset(JOB_TYPES)
# Which employment types each board filters by, read from python-jobspy 1.4.1. LinkedIn sends
# no such parameter at all; Naukri knows only its internship listing. Any other type is dropped
# with a warning, so a second query for it would repeat the first request. ZipRecruiter has no
# internship filter: it searches for the word and keeps the rows the employer tagged so.
JOB_TYPE_FILTERS = {
    "indeed": _ALL, "zip_recruiter": _ALL, "glassdoor": _ALL, "bayt": _ALL, "bdjobs": _ALL,
    "google": _ALL,
    "naukri": frozenset({"internship"}),
    "linkedin": frozenset(),
}
# Google takes the type as words in the query ("... jobs Contract"): another request, but no filter.
_TYPE_AS_WORDS = frozenset({"google"})

# Spelled out, not \s: Python and JavaScript disagree about which characters \s covers.
_SPACES = re.compile("[ \t\u00a0]+")
_CONTROL = re.compile("[\x00-\x1f\x7f-\x9f]")
# A quoted field: "" inside it is one literal quote.
_QUOTED = re.compile(r'"((?:[^"]|"")*)"(?!")')


class TermError(ValueError):
    """A list of terms that cannot be stored; `code` names the rule, the text is for the user."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def clean_term(text: str) -> str:
    """The term with its outer spaces cut and runs of spaces joined; everything else as typed."""
    return _SPACES.sub(" ", text).strip(" ")


def parse_terms(text: str) -> list:
    """The terms in typed or pasted text. Commas and line breaks separate them.

    A field in double quotes keeps its commas and loses the quotes ("Engineer, Network"); a
    doubled quote inside it is a literal one. Quotes that do not wrap the whole field stay as
    typed, so `"network engineer" AND linux` is one term, quotes included. A quote that never
    closes on its line is an ordinary character. Empty fields are left out."""
    out = []
    for line in re.split(r"\r\n|\r|\n", text or ""):
        pos = 0
        while pos <= len(line):
            start = pos
            while start < len(line) and line[start] in " \t\u00a0":
                start += 1
            quoted = _QUOTED.match(line, start)
            body = quoted.end() if quoted else start
            end = line.find(",", body)
            end = len(line) if end < 0 else end
            if quoted and not clean_term(line[body:end]):
                term = quoted.group(1).replace('""', '"')
            else:
                term = line[start:end]
            term = clean_term(term)
            if term:
                out.append(term)
            pos = end + 1
    return out


def normalize_terms(value) -> Optional[list]:
    """`search_terms` as stored: [{"term", "enabled"}], or None for "no list, one literal term".

    Takes the stored form, plain strings (enabled), or one typed text (`parse_terms`). Repeats
    are merged without regard to case: the first spelling stays, enabled when any of them was.
    Raises TermError with a text for the user."""
    if value is None:
        return None
    if isinstance(value, str):
        value = parse_terms(value)
    if not isinstance(value, list):
        raise TermError("type", "Search terms must be a list")
    out: dict = {}
    for n, item in enumerate(value, 1):
        enabled = True
        if isinstance(item, dict):
            enabled = item.get("enabled", True)
            item = item.get("term")
        if not isinstance(item, str) or not isinstance(enabled, bool):
            raise TermError("type", f"Search term {n} must be text, turned on or off")
        term = clean_term(item)
        if not term:
            raise TermError("empty", f"Search term {n} is empty")
        if _CONTROL.search(term):
            raise TermError("control", f"Search term {n} has a line break or a control character")
        if len(term) > MAX_TERM_CHARS:
            raise TermError("too_long", f"Search term {n} is longer than {MAX_TERM_CHARS} characters")
        known = out.setdefault(term.lower(), {"term": term, "enabled": enabled})
        known["enabled"] = known["enabled"] or enabled
    if len(out) > MAX_TERMS:
        raise TermError("too_many", f"A search takes at most {MAX_TERMS} terms, not {len(out)}")
    return list(out.values()) or None


def normalize_job_types(value) -> Optional[list]:
    """`job_types` as stored (known types, in the given order, no repeats), or None."""
    if value is None:
        return None
    if not isinstance(value, list) or any(t not in JOB_TYPES for t in value):
        raise ValueError(f"Employment types must be a list of: {', '.join(JOB_TYPES)}")
    return list(dict.fromkeys(value)) or None


def _whole_number(value, what: str, low: int, high: int) -> Optional[int]:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise ValueError(f"{what} must be a whole number from {low} to {high}, or empty")
    return value


def normalize_group_budget(value) -> Optional[int]:
    return _whole_number(value, "The group's limit of new jobs", 1, MAX_GROUP_BUDGET)


def normalize_priority(value) -> Optional[int]:
    return _whole_number(value, "Priority", 0, MAX_PRIORITY)


def normalize_category(value) -> Optional[str]:
    if value is None:
        return None
    text = clean_term(value) if isinstance(value, str) else None
    if text is None or len(text) > MAX_CATEGORY_CHARS or _CONTROL.search(text):
        raise ValueError(f"Category must be one line of at most {MAX_CATEGORY_CHARS} characters")
    return text or None


def primary_term(terms: Optional[list]) -> Optional[str]:
    """What `search_term` holds beside a list: the first enabled term (the first one when all are
    off), so a client or release that reads only `search_term` still runs something sensible."""
    return next((t["term"] for t in terms or [] if t["enabled"]), terms[0]["term"] if terms else None)


# ── Reading a stored search ──────────────────────────────────────────────────

def _listed(search, name: str) -> Optional[list]:
    """The search's `search_terms` / `job_types` when it has any; only keyword searches use them."""
    if (getattr(search, "search_mode", None) or "keyword") != "keyword":
        return None
    value = getattr(search, name, None)
    return value if isinstance(value, list) and value else None


def effective_terms(search) -> list:
    """The terms a run asks for. Empty only when every listed term is turned off."""
    listed = _listed(search, "search_terms")
    if listed is None:
        return [search.search_term or ""]
    return [t["term"] for t in listed if t.get("enabled", True)]


def effective_job_types(search) -> list:
    listed = _listed(search, "job_types")
    return list(listed) if listed is not None else [search.job_type or "fulltime"]


@dataclass(frozen=True)
class Query:
    """One request to the boards: jobspy asks all of `sources` at the same time."""
    term: str
    job_type: str
    sources: tuple

    def type_on(self, source: str) -> Optional[str]:
        """The employment type `source` filters this query by; None = it ignores the filter."""
        return self.job_type if self.job_type in JOB_TYPE_FILTERS.get(source, ()) else None


@dataclass
class Plan:
    queries: list = field(default_factory=list)
    notes: list = field(default_factory=list)      # plain sentences for the user, no terms in them
    terms: list = field(default_factory=list)
    job_types: list = field(default_factory=list)

    @property
    def grouped(self) -> bool:
        """More than one query: the run keeps a per-query account of itself."""
        return len(self.queries) > 1


def _next_turns(mine: list, last: list) -> Optional[list]:
    """The order one board is to be asked its queries in, or None when it is owed nothing.

    `last` is what the board did in the search's last run, in the order it was asked:
    [(query, status)]. What it did not get to then comes first, in that order, and what it
    answered goes to the end, so a board that refuses after a few requests works through every
    term over the runs. The request it refused was not answered either and keeps its place, unless
    it was the only one: a term that a board always refuses must not hold up the others."""
    asked = [q for q, status in last if status not in ("cooldown", "skipped")]
    left = [q for q, status in last if status in ("cooldown", "skipped")]
    if len(asked) > 1 and dict(last)[asked[-1]] == "failed":
        left.insert(0, asked.pop())
    elif not left and not (asked and dict(last)[asked[-1]] == "failed"):
        return None
    turn = {q: n for n, q in enumerate(left + asked)}
    return sorted(mine, key=lambda q: turn.get(q, -1))      # a term added since then goes first


def in_turn(plan: Plan, last: list) -> list:
    """`plan.queries` for a run, so that every term gets its turn on a board that did not get to
    all of them last time. `last` is `query_breakdown["queries"]` of the search's last run.

    A board that was not cut short takes any order, so one refusing board changes the order and
    nothing else. Two that are owed different terms are asked in requests of their own: neither
    waits for the other, and the one that refuses soon costs few requests."""
    history: dict = {}
    for e in last or []:
        history.setdefault(e["source"], []).append(((e["term"], e["job_type"]), e["status"]))
    plain = {}      # board -> its queries, as (term, job_type)
    for q in plan.queries:
        for board in q.sources:
            plain.setdefault(board, []).append((q.term, q.job_type))
    owed = {}
    for board, mine in plain.items():
        # The breakdown names the type a board filtered by; a board without the filter was asked
        # each term once, so its term alone says which query it was.
        named = {(q.term, q.type_on(board)): (q.term, q.job_type) for q in plan.queries if board in q.sources}
        done = [(named[key], status) for key, status in history.get(board, []) if key in named]
        turns = _next_turns(mine, done) if done else None
        if turns is not None:
            owed[board] = turns
    if not owed:
        return plan.queries
    lanes: list = []        # [the order, its boards]
    for board, turns in sorted(owed.items(), key=lambda kv: -len(kv[1])):
        lane = next((x for x in lanes if [q for q in x[0] if q in set(turns)] == turns), None)
        if lane is None:
            lanes.append([list(turns), [board]])
        else:
            lane[1].append(board)
    for q in plan.queries:      # the boards without a claim go along with the first order
        if (q.term, q.job_type) not in lanes[0][0] and any(b not in owed for b in q.sources):
            lanes[0][0].append((q.term, q.job_type))
    lanes[0][1].extend(b for b in plain if b not in owed)
    out = []
    for step in range(max(len(order) for order, _ in lanes)):
        for order, boards in lanes:
            if step < len(order):
                sources = tuple(b for b in plain if b in boards and order[step] in plain[b])
                out.append(Query(*order[step], sources))
    return out


def _names(boards) -> str:
    from backend.scraper.orchestrator import source_label
    names = [source_label(b) for b in boards]
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def _type_notes(boards: list, types: list) -> list:
    ignoring = [b for b in boards if any(t not in JOB_TYPE_FILTERS.get(b, ()) for t in types)]
    words = [b for b in boards if b in _TYPE_AS_WORDS]
    notes = []
    if ignoring:
        verb = "does" if len(ignoring) == 1 else "do"
        notes.append(f"{_names(ignoring)} {verb} not filter by every employment type chosen here: each "
                     f"term is asked there once without the filter, and the type of those results is unverified")
    if words:
        notes.append(f"{_names(words)} only gets the employment type as words in the query: the type "
                     f"of its results is unverified")
    return notes


def expand(search) -> Plan:
    """The queries one run of this search makes, in the order it makes them.

    Every term is asked for the first employment type before any is asked for the second, so a
    run that is stopped, or cut at MAX_QUERIES, has still asked for each term. A run then puts
    first what a board did not get to in the run before (`in_turn`)."""
    boards = [s for s in (search.sources or []) if s != "direct"]
    terms, types = effective_terms(search), effective_job_types(search)
    queries, unfiltered = [], set()
    for job_type in types:
        # A board that ignores this type is asked once per term, not once per type.
        asked = [b for b in boards if job_type in JOB_TYPE_FILTERS.get(b, ()) or b not in unfiltered]
        unfiltered.update(b for b in asked if job_type not in JOB_TYPE_FILTERS.get(b, ()))
        if asked or not boards:
            queries.extend(Query(term, job_type, tuple(asked)) for term in terms)
    notes = _type_notes(boards, types) if _listed(search, "job_types") else []
    if len(queries) > MAX_QUERIES:
        notes.append(f"Only the first {MAX_QUERIES} of {len(queries)} queries run: use fewer terms or "
                     f"employment types, or split the search")
        queries = queries[:MAX_QUERIES]
    return Plan(queries, notes, terms, types)
