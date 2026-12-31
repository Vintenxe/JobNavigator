"""What a generated cover letter says about the user that nothing shows.

The letter is checked with the rules a tailored résumé is checked with (tailor_claims), against the
document it was written from, the user's notes and preferences, and the posting. Its text is never
changed: what is found goes to `json_data["_claims"]`, a list of {text, where, reason}, for the user
to read before the letter is sent. `text` is a piece of the letter as it stands there, so the editor
can tell when it is gone.

A letter also speaks about the employer, and about what the user hopes to do. So each claim is looked
at in its sentence: "your Kafka platform" and "I would love to learn Kafka" claim nothing, and "I
built Kafka pipelines" does. When in doubt it says nothing about the employer and asks about the
user. Pure.
"""
import re
from datetime import datetime, timezone

from backend.analyzer import tailor_claims as claims
from backend.analyzer.tailor_merge import Check, _quantities, _years_shown, all_text
from backend.resume_document import flatten, visible_document

CLAIMS_KEY = "_claims"
MAX_CLAIMS = 30
MAX_TEXT = 300
MAX_SENTENCE = 2000     # a longer one is no sentence; it is read in pieces, which keeps the time linear

# ── Who a piece of a sentence is about ───────────────────────────────────────

_ME = (r"I|[Mm]y|me|[Mm]ine|[Mm]yself|[Ww]e|[Oo]ur|ours|us|[Ii]ch|[Mm]ein\w*|mir|mich|[Jj]e|[Jj](?=')|[Mm]on|[Mm]es|moi|[Yy]o|mis?")
_YOU = (r"[Yy]ou|[Yy]ours?|(?:[Tt]he|[Tt]his) (?:x+ )*(?:role|position|posting|opening|opportunity|job description)|[Tt]his (?:job|company|team|organi[sz]ation)"
        r"|Sie|Ihr\w*|Ihnen|[Vv]ous|[Vv]otre|[Vv]os|[Uu]sted\w*|[Ss]us?")
# A wish, a feeling, or something read: what follows is no claim of experience.
_WISH_RE = re.compile(
    r"\b(?:hop(?:e|ed|ing)|want(?:ed)?|wish|(?:like|love) to|eager|excit\w+|keen|thrill\w+|look(?:ing)? forward|interest\w*|draw[ns]?|drew"
    r"|attract\w*|to learn|learn(?:ing)? (?:more|about|from|how)|curio\w+|admir\w+|impress\w*|follow(?:ed|ing)?|read(?:ing)?|notic\w+|saw|see"
    r"|appl(?:y|ying|ied) (?:for|to)|applying|motivat\w+|inspir\w+|attention|eye|goal|aim|passion\w*|care (?:about|deeply)|appreciate"
    r"|(?:have|had|do|did|am|was)(?: not|n't)|(?:hold|have|had) no|never|yet to|new to|welcome|join|ready|happy|glad|delighted|understand"
    r"|freue|gerne?|möchte|würde|lernen|interess\w*|souhait\w*|aimerais|voudrais|enthousias\w*|gustaría|quisiera|ilusi\w+)\b", re.IGNORECASE)
_MODAL_RE = re.compile(r"\s*(?:\w+ly |also |then )?(?:would|will|could|may|might|shall)\b|'(?:d|ll)\b", re.IGNORECASE)
_AHEAD_RE = re.compile(r"\b(?:chance|opportunity|prospect|idea|why|reason)\b", re.IGNORECASE)
# "my years of ...": a claim, whatever the sentence began with ("I am excited to bring my Kafka experience").
_MY_WORK_RE = re.compile(r"\s+(?:[\w+#./&'-]+,?\s+){0,4}?(?:experience|background|knowledge|skills?|expertise|work|years?|time|training|career|certifi\w+"
                         r"|degree|projects?|role|erfahrung|expérience|experiencia)\b", re.IGNORECASE)
# "Your posting asks for Kafka, which I have used for years."
_THEN_ME_RE = re.compile(
    r"(?:[^.;]{0,30}?\b(?:which|that|and|something|all of which)"
    r"|(?:(?:,| and)\s[\w ]{1,25}?)?\s+(?:is|are)\s+(?:an? |the |all |both )?(?:\w+ )?(?:tools?|systems?|platforms?|languages?|skills?|programs?)(?: that)?)"
    r" I(?:'ve|\b)(?: have| had)?(?! (?:am|was|would|will|hope|want|look|admire|find|believe|think|like|love)\b)")
_CLAUSE_RE = re.compile(r"[,;:–—]|\s-\s")
_SENTENCE_RE = re.compile(r"(?<=[.!?])[\"”')]*\s+(?=[^\W\d_a-zß-öø-ÿ]|\d|[\"“(])")
_SHORT_RE = re.compile(r"\b(?:e\.g|i\.e|inc|ltd|co|corp|dr|mr|mrs|ms|st|sr|jr|vs|no|approx|u\.s)\.$", re.IGNORECASE)

# ── Words that claim nothing in a letter ─────────────────────────────────────

_ORDINARY = frozenset("""
monday tuesday wednesday thursday friday saturday sunday january february march april may june july august september october november
december i'm i've i'd i'll hiring recruitment cv resume résumé letter linkedin zoom sincerely regards english ps
""".split())
_NUMBER = r"(?:\d+|two|three|four|five|six|seven|eight|nine|ten)"
_CASUAL_RE = re.compile(
    rf"\b{_NUMBER}[ -](?:key |main |other |more |big |specific |concrete |core )?(?:reasons?|things?|ways|strengths|qualities|examples?|areas|points|lessons|words|paragraphs|traits|parts)\b"
    r"|\b\d+[- ]?(?:minutes?|min)\b(?=[^.]{0,24}\b(?:call|chat|conversation|meeting|talk)\b)"
    rf"|\bfirst {_NUMBER} (?:days|weeks|months)\b|\b24/7\b|\b(?:double|triple)[- ]check\w*|\bthink twice\b|\btwice\b(?! (?:as|the)\b)"
    r"|(?<!in )(?<!by )\bhalf\b", re.IGNORECASE)
_JOBS_RE = re.compile(rf"\b({_NUMBER}) (?:[\w-]+ ){{0,2}}?(?:roles|companies|employers|jobs|positions|firms|workplaces)\b", re.IGNORECASE)
_DECADE_RE = re.compile(r"\b(?:(two|three|four)\s+|an?\s+|one\s+)?decades?\b", re.IGNORECASE)
_THE_ROLE_RE = re.compile(r"\b(?:the|this|your|an?|for)\s+((?:[A-ZÀ-Þ0-9][\w+#./&-]*,?\s+(?:(?:of|and|for|the)\s+)?){1,7})(?=(?:role|position|opening|opportunity|job|vacancy|posting|team)\b)")
# "As a CPA with ten years, I would ...", "Having led it at Acme, I understand ...": the opening is a fact.
_OPENING_RE = re.compile(r"(As an?|Having|Using|Drawing on|With|After|Over|During|Throughout)\b[^;:]*?(?=,\s+(?:I|[Mm]y)\b)")
# "As a senior engineer", "I was team lead": the user's own rank. "I reported to the director" is not.
_IDENTITY_RE = re.compile(r"(?:\bas (?:an?|the)|\bas(?= [A-ZÀ-Þ])|\bI(?:'m| am| was| have been)(?: currently| now)?(?: an?| the)?|\bbecame(?: an?| the)?|\b(?:served|serving|work(?:ed|ing)?|acted|hired|role|years|time) as(?: an?| the)?|\bals|\ben tant que)"
                          r"\s+(?:[\w'-]+\s+){0,3}$", re.IGNORECASE)
_LICENSE_RE = re.compile(r"\b(?:hold|have|earned|obtained|got|received|with)\s+((?:[\w'-]+\s+){0,4}?licen[cs]e)\b(?<!driver's license)(?<!driving licence)", re.IGNORECASE)
_WORK_RE = re.compile(r"\bI(?:'ve| have)?(?: \w+ly)? (?:led|built|managed|designed|negotiated|launched|ran|delivered|developed|created|grew|closed|won|directed|planned"
                      r"|implemented|introduced|oversaw|produced|taught|trained|wrote|sold|organi[sz]ed|secured|drove)\b")
_EMPLOYED_RE = re.compile(r"\b(?:work(?:ed)?|interned|employed|consulted|contracted|years?|time|tenure|career|stint|internship|experience)\s+(?:[\w-]+\s+){0,2}(?:at|for)\s+(?:the\s+)?$"
                          r"|\b(?:former|ex)[ -]$", re.IGNORECASE)
_MOVE_RE = re.compile(r"\b(?:relocat\w+|mov(?:e|ed|ing)|based|commut\w+|liv(?:e|ing))\s+(?:[\w-]+\s+){0,2}(?:to|in|from|near)\s+(?:the\s+)?$", re.IGNORECASE)


def letter_claims(paragraphs, document: dict, *, notes: str = "", preferences=None, posting: str = "",
                  job_title: str = "", company: str = "") -> list[dict]:
    """[{text, where, reason}] for the body of a letter written from `document` for this job."""
    checker = _Letter(document, notes, preferences, posting, job_title, company)
    out, seen = [], set()
    for n, paragraph in enumerate(paragraphs if isinstance(paragraphs, list) else [], start=1):
        for sentence in _sentences(str(paragraph or "")[:20_000]):
            for text, reason in checker.sentence(sentence):
                key = text.lower()
                if key not in seen and len(out) < MAX_CLAIMS:
                    seen.add(key)
                    out.append({"text": text, "where": f"Paragraph {n}", "reason": reason})
    return out


def without_claims(json_data) -> dict:
    """A letter's document as it may leave the editor: without the list, or any other "_" key."""
    return {k: v for k, v in (json_data or {}).items() if not str(k).startswith("_")}


def _sentences(text: str) -> list[str]:
    out = []
    for line in text.splitlines():
        for piece in _SENTENCE_RE.split(line):
            if out and _SHORT_RE.search(out[-1]):
                out[-1] += " " + piece
            elif piece.strip():
                out.append(piece.strip())
    return [s[n:n + MAX_SENTENCE] for s in out for n in range(0, len(s), MAX_SENTENCE)]


def _blank(pattern, text: str, keep=lambda m: False, group: int = 0) -> str:
    """`text` with each match replaced by a word of the same length that means nothing."""
    def filler(m):
        if keep(m):
            return m.group()
        a, b = m.span(group)
        return text[m.start():a] + re.sub(r"\S", "x", text[a:b]) + text[b:m.end()]
    return pattern.sub(filler, text)


def _same_text(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("**", "").replace("’", "'")).lower()


def _short(text: str) -> str:
    """At most MAX_TEXT characters, ending with a whole word: the editor looks for it as words."""
    text = text.strip()
    if len(text) <= MAX_TEXT:
        return text
    return re.sub(r"\W+$", "", text[:MAX_TEXT + 1].rsplit(None, 1)[0])


class _Letter:
    """One letter's evidence, and the check of its sentences."""

    def __init__(self, document, notes, preferences, posting, job_title, company):
        doc = visible_document(document)
        self.check = Check(doc, str(notes or ""), posting, job_title, company)
        self.preferences = all_text(preferences or {}).lower()
        self.evidence = self.check.everywhere
        self.lines = [line for e in self.evidence for line in e.lines]
        self.bullets = [(line, claims.terms(line)) for line in self.lines if line.startswith("- ")]
        roles = [e for e in doc.get("experience") or [] if isinstance(e, dict)]
        self.jobs = len(roles)
        self.span = _years_shown(roles)
        self.shown = _quantities(flatten(doc, contact=False)) | _quantities(self.check.notes)
        years = [int(v) for v, kind in self.shown if not kind and 1950 <= v <= 2100]
        self.since = min(years, default=0)
        self.posting = f"{posting or ''}\n{job_title or ''}\n{company or ''}".lower()
        self.title = str(job_title or "").strip()
        name = re.sub(r",?\s+(?:inc|corp|corporation|ltd|llc|gmbh|plc|co)\b\.?\s*$", "", str(company or "").strip(), flags=re.IGNORECASE)
        self.company = {claims._low(t) for t in claims._TOKEN_RE.findall(name)} - {"", "the"}
        you = _YOU
        if name:
            first = name.split()[0]
            known = {name} | ({first} if len(first) > 3 and first.lower() not in claims._PLAIN | claims._TITLE_WORDS else set())
            you += "|" + "|".join(sorted(map(re.escape, known), key=len, reverse=True))
        self._who = re.compile(rf"(?<!\w)(?:(?P<me>{_ME})|(?P<you>{you}))(?!\w)")

    # ── one sentence ─────────────────────────────────────────────────────────

    def sentence(self, sentence: str):
        """(the words of the letter, the reason) for each claim in it."""
        text = self.check.title.without_marks(claims.written_out(sentence).replace("’", "'"), letter=True)
        text = _blank(_THE_ROLE_RE, text, lambda m: not self._of_the_posting(m.group(1)), group=1)
        if self.title:
            text = _blank(re.compile(re.escape(self.title), re.IGNORECASE), text, lambda m: _IDENTITY_RE.search(text[:m.start()]) is not None)
        speakers = list(self._who.finditer(text))
        found = {span: claims.not_shown([text[span[0]:span[1]]]) for span in [*self._unsupported(text, speakers), *self._numbers(text, speakers)]}
        for word, said in claims.without_status(text, self.check.pending):
            self._add(found, text, speakers, word, f"The résumé says “{said[:120]}”")
        if not found:
            m = claims._TOOK_CHARGE_RE.search(text)
            source = m and self._is_claim(text, *m.span(), speakers) and self._source(text)
            if source and claims.claims_more(text, source):
                found[m.span()] = f"The résumé says “{' '.join(source.removeprefix('- ').split()[:10])}…”, and this claims more"
        if not found and _WORK_RE.search(text) and not _WISH_RE.search(text) and claims.shares_nothing(text, self.evidence):
            found[(0, len(text))] = "Nothing in the résumé or your notes shows this"
        whole = _same_text(sentence)
        for (start, end), reason in sorted(found.items()):
            said = text[start:end].strip()
            if self._preferred(said):
                continue
            # A piece that reads otherwise in the letter ("MS Excel") could not be found there again.
            yield _short(said if _same_text(said) in whole else sentence), reason

    def _preferred(self, said) -> bool:
        """Whether the preferences say it: a notice period, a place, who referred the user. They are
        what the user wants, so they show no tool, credential or rank."""
        words = {claims._low(t) for t in claims._TOKEN_RE.findall(said)}
        return (not words & (claims._TOOLS | claims.TOOL_WORDS | claims._CREDENTIALS | claims._RANK | claims._RANK_LEVELS.keys())
                and re.search(rf"(?<!\w){re.escape(said.lower())}(?!\w)", self.preferences) is not None)

    def _add(self, found, text, speakers, said, reason):
        at = re.search(rf"(?<!\w){re.escape(said)}(?!\w)", text, re.IGNORECASE)
        span = at.span() if at else (0, len(text))
        if self._is_claim(text, *(span if at else (len(text), len(text))), speakers) and span not in found:
            found[span] = reason

    def _unsupported(self, text, speakers) -> list:
        loose = claims.is_loose(text, None, self.check.german)
        named = claims.named_in(text, None, self.check.german, self.check.foreign)
        spans, _ = claims.unsupported(text, self.evidence, self.evidence, named=named, loose=loose, summary=True, title=self.check.title)
        if not any(re.search(r"\blicen[cs]", line, re.IGNORECASE) for line in self.lines):
            spans += [m.span(1) for m in _LICENSE_RE.finditer(text)]
        spans = [s for s in claims.joined_spans(text, spans) if self._counts(text, *s) and self._is_claim(text, *s, speakers)]
        if not spans:
            for said in claims.certified_without_proof(text, named, self.lines):
                at = text.find(said)
                if at >= 0 and self._is_claim(text, at, at + len(said), speakers):
                    spans.append([at, at + len(said)])
        return [self._whole(text, *s) for s in spans]

    @staticmethod
    def _whole(text, start, end) -> tuple:
        """The span with what belongs to it: "AWS certification", "shift lead"."""
        if re.match(r"certif", text[start:end], re.IGNORECASE):
            named = re.search(r"(?:[A-Z][\w+#-]*\s+){1,3}$", text[:start])
            return (named.start() if named else start, end + re.match(r"(?:\s+[A-Z][\w+#-]*)*", text[end:]).end())
        return next((m.span() for m in claims._RANK_RE.finditer(text) if m.start() <= start and end <= m.end()), (start, end))

    def _counts(self, text, start, end) -> bool:
        """Whether these words can be a claim at all: not a weekday, another person's rank, or a name of
        the employer, unless the user says to have worked there."""
        words = [claims._low(t) for t in claims._TOKEN_RE.findall(text[start:end])]
        if all(w in _ORDINARY for w in words):
            return False
        if all(w in self.company for w in words):
            return _EMPLOYED_RE.search(text[:start]) is not None
        if all(w in claims._RANK or w in claims._RANK_LEVELS or w in claims._ROLE_NOUNS or w in claims._PROFESSIONS or w in claims._PLAIN for w in words):
            return _IDENTITY_RE.search(text[:start]) is not None
        return not (_MOVE_RE.search(text[:start]) and self._of_the_posting(text[start:end]))

    def _of_the_posting(self, words: str) -> bool:
        return all(re.search(rf"(?<!\w){re.escape(claims._low(t))}(?!\w)", self.posting) for t in claims._TOKEN_RE.findall(words))

    def _numbers(self, text, speakers) -> list:
        text = _blank(_JOBS_RE, _blank(_CASUAL_RE, text), lambda m: max((v for v, _ in _quantities(m.group(1))), default=1) > self.jobs)
        new = {q for q in self._amounts(text) - self.shown
               if not (q[1] == " years" and q[0] <= self.span) and not (not q[1] and self.since and self.since <= q[0] <= datetime.now(timezone.utc).year)}
        words, spans = list(re.finditer(r"\S+", text)), []
        for size in (1, 2, 3, 4):
            for first in range(len(words) - size + 1) if new else ():
                a, b = words[first].start(), words[first + size - 1].end()
                if any(a < end and start < b for start, end in spans):
                    continue
                a, b = a + len(text[a:b]) - len(text[a:b].lstrip("(\"“'~")), a + len(text[a:b].rstrip(".,;:!?)\"”'"))
                if self._amounts(text[a:b]) & new:
                    spans.append((a, b))
        return [s for s in spans if self._is_claim(text, *s, speakers)]

    @staticmethod
    def _amounts(text) -> set:
        return _quantities(_DECADE_RE.sub(lambda m: f"{ {'two': 20, 'three': 30, 'four': 40}.get((m.group(1) or '').lower(), 10)} years", text))

    def _source(self, text) -> str:
        """The bullet of the résumé this sentence retells: most of its words are here."""
        words = claims.terms(text)
        near = max(self.bullets, key=lambda b: len(b[1] & words) / (len(b[1]) or 1), default=("", set()))
        return near[0] if len(near[1]) >= 3 and len(near[1] & words) >= 0.6 * len(near[1]) else ""

    # ── whom it is about ─────────────────────────────────────────────────────

    def _is_claim(self, text, start, end, speakers) -> bool:
        """Whether what stands at `start` is said of the user, and as a fact."""
        before = [m for m in speakers if m.end() <= start]
        if not before and not _THEN_ME_RE.match(text, end):
            after = next((m for m in speakers if m.start() >= end), None)
            if after is None:
                return not self._of_the_posting(text[start:end])
            opening = _OPENING_RE.match(text)
            if opening and opening.end() >= end and after.start() >= opening.end() and not _WISH_RE.search(opening.group()):
                known = claims._TOKEN_RE.findall(self.title) if opening.group(1).startswith("As ") else ()
                loosely = opening.group(1) in ("With", "After", "Over", "During", "Throughout") and self._of_the_posting(text[start:end])
                if not loosely and not set(claims._TOKEN_RE.findall(text[start:end])) <= set(known):
                    return True
            if self._of_the_posting(text[start:end]) and not re.search(r",\s*$", text[end:after.start()]):
                return False                    # "Keeping 120 clinics running is work that matters, and I ..."
            until = text[:after.end() + 40]
            return after["me"] is not None and not (_WISH_RE.search(until) or _AHEAD_RE.search(until) or _MODAL_RE.match(text, after.end()))
        who = before[-1] if before else None
        if who is None or who["you"]:
            return _THEN_ME_RE.match(text, end) is not None
        between = text[who.end():start]
        if who["me"].lower() not in ("i", "me", "we", "us") and _MY_WORK_RE.match(text, who.end()):
            return _WISH_RE.search(between) is None
        cuts = [m.end() for m in _CLAUSE_RE.finditer(text, 0, who.start())]
        clause = cuts[-1] if cuts else 0
        if len(before) > 1 and who["me"].lower() not in ("me", "us", "mich", "mir", "moi", "myself"):   # these need no verb of their own
            clause = max(clause, before[-2].end())
        return not (_WISH_RE.search(text[clause:start]) or _MODAL_RE.match(text, who.end()))
