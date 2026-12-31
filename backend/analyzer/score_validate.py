"""Check a scoring reply before anything of it is stored.

`check(result, labels, depth, standard, schema)` returns the cleaned reply or raises ReplyInvalid with
every problem, worded so the same list can go back to the model for its one correction and to
the user as the reason. The wording never quotes the reply: raw model output stays out of logs,
errors and prompts.

The five 0-20 categories that add up to the total are a rule of the shipped Full schema, not of
scoring. They are enforced only while the configured schema still asks for exactly them
(`is_standard`); with a schema the user rewrote only the shape and the 0-100 range are checked,
and the result is marked "custom". Report fields follow the configured schema too: one that it does
not write as an array is kept in the form the user asked for (`list_keys`).
"""
import math
import re
from typing import Optional

BREAKDOWN_KEYS = ("skills", "experience", "domain", "role", "requirements")
STATUSES = ("met", "partial", "not_met", "unverified")
CLASSIFICATIONS = ("required", "preferred", "duty")

STANDARD, CUSTOM = "standard", "custom"

# Every message of a rejected reply starts with this (UNPARSEABLE_MESSAGE too), which is how the
# sweep tells one from a provider outage (cv_scorer._retry_due).
INVALID_REPLY = "The model's reply"

_LISTS = ("requirement_mapping", "matched_keywords", "missing_keywords", "hard_blockers", "to_verify", "preference_notes")
# What scoring_context.report_addendum asks for beside a schema with requirement_mapping.
_ADDED_LISTS = ("hard_blockers", "to_verify", "preference_notes")


class ReplyInvalid(ValueError):
    """`problems` go back to the model; the message is what the user reads."""
    def __init__(self, problems, message: str = ""):
        self.problems = list(problems)
        super().__init__(message or f"{INVALID_REPLY} was rejected: " + "; ".join(self.problems))


def is_standard(full_schema: str) -> bool:
    """True when the configured Full schema asks for the five default 0-20 categories."""
    m = re.search(r'"breakdown"\s*:\s*\{([^{}]*)\}', full_schema or "")
    if not m:
        return False
    fields = re.findall(r'"([^"]+)"\s*:\s*([^,]*)', m.group(1))
    return ({k for k, _ in fields} == set(BREAKDOWN_KEYS)
            and all(re.fullmatch(r"0\s*[-–]\s*20", v.strip()) for _, v in fields))


# The start of an array in a schema: an example, [...], or JSON Schema, {"type": "array", ...}.
_ARRAY = r"""\[|\{[^{}]*?\b(?:type["']?\s*:\s*\[?\s*["']?array\b|items["']?\s*:\s*\{)"""
# Rows that are plain text, in both notations; and a value that is no array: a text or an object.
_TEXT_ROWS = r"""\[\s*(?:["']|string\b)|\{[^{}]*?\bitems["']?\s*:\s*\{[^{}]*?\btype["']?\s*:\s*["']?string\b"""
_NO_ARRAY = r"""["'{]"""


def _written(key: str, form: str, schema: str) -> bool:
    """Whether `schema` writes the field in this form. Its keys may be quoted or not."""
    return bool(re.search(rf"""(?<!\w){key}["']?\s*:\s*(?:{form})""", schema))


def list_keys(schema: str) -> tuple:
    """The report fields the prompt asks for as an array: those `schema` writes as one, and those
    only the addendum names. A schema that wants "hard_blockers": "one sentence" gets a sentence."""
    schema = schema or ""
    return tuple(k for k in _LISTS if _written(k, _ARRAY, schema)
                 or (k in _ADDED_LISTS and not re.search(rf"\b{k}\b", schema) and "requirement_mapping" in schema))


def has_requirement_rows(schema: str) -> bool:
    """False when `schema` clearly wants something else than one object per requirement: text rows,
    a sentence, an object by topic."""
    schema = schema or ""
    if _written("requirement_mapping", _ARRAY, schema):
        return not _written("requirement_mapping", _TEXT_ROWS, schema)
    return not _written("requirement_mapping", _NO_ARRAY, schema)


def _number(v):
    """v as a number, or None: a bool, a string, NaN and infinity are not numbers."""
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        return None
    return int(v) if float(v).is_integer() else v


def _match_labels(answered, labels) -> dict:
    """{answered label: label of this run}; case and spacing may differ when that is unambiguous."""
    def fold(s):
        return " ".join(str(s).split()).casefold()
    folded: dict = {}
    for label in labels:
        folded.setdefault(fold(label), []).append(label)
    out = {}
    for a in answered:
        same = folded.get(fold(a), [])
        out[a] = a if a in labels else same[0] if len(same) == 1 else None
    return out


def check(result, labels, depth: str, standard: bool, schema: Optional[str] = None) -> dict:
    """The reply with only known labels and clean numbers, `best_cv` settled and, for a Full run,
    its report fields normalized. `schema` is the configured Full schema (None: the shipped form of
    the report). `_notes` lists what was corrected. Raises ReplyInvalid."""
    labels = list(labels)
    if not isinstance(result, dict):
        raise ReplyInvalid(["the JSON is not an object"])
    raw = result.get("scores")
    if not isinstance(raw, dict) or not raw:
        raise ReplyInvalid(['"scores" is missing, empty or not an object'])

    problems, notes, scores = [], [], {}
    known = _match_labels(raw, labels)
    strangers = sum(1 for v in known.values() if v is None)
    if strangers:
        problems.append(f'"scores" has {strangers} label(s) that are not one of the résumés given')
    for answered, value in raw.items():
        label = known[answered]
        if label is None:
            continue
        n = _number(value)
        if n is None:
            problems.append(f'the score of "{label}" is not a number')
        elif not 0 <= n <= 100:
            problems.append(f'the score of "{label}" is outside 0-100')
        elif standard and not isinstance(n, int):
            problems.append(f'the score of "{label}" is not a whole number')
        else:
            scores[label] = n
    problems += [f'the score of "{label}" is missing' for label in labels if label not in set(known.values())]
    if problems:
        raise ReplyInvalid(problems)

    # Same order as the prompt, so a tie never depends on how the model ordered its answer.
    scores = {label: scores[label] for label in labels}
    top = max(scores.values())
    named = result.get("best_cv")
    named = _match_labels([named], labels)[named] if isinstance(named, str) else None
    best = named if named is not None and scores[named] == top else next(k for k, v in scores.items() if v == top)
    if best != named:
        notes.append("best_cv was not the highest score and was corrected" if named else "best_cv was missing or unknown and was set")
    out = {**result, "scores": scores, "best_cv": best, "_notes": notes}

    if depth == "full":
        if standard:
            problems += _check_breakdown(result.get("breakdown"), scores[best], out)
        for key in _LISTS if schema is None else list_keys(schema):
            if key in result and result[key] is None:
                out[key] = []
            elif key in result and not isinstance(result[key], list):
                if not standard and schema is not None and not _written(key, _ARRAY, schema):
                    continue      # only the code asked for it: no reason to lose the user's report
                problems.append(f'"{key}" is not a list')
        if problems:
            raise ReplyInvalid(problems)
        rows = out.get("requirement_mapping")
        if isinstance(rows, list):
            # Rows the user's schema wants as plain text become the one field every reader shows.
            as_text = schema is not None and not has_requirement_rows(schema)
            rows = [{"requirement": r.strip()} if as_text and isinstance(r, str) and r.strip() else r for r in rows]
            out["requirement_mapping"] = [_requirement(r) for r in rows if isinstance(r, dict)]
    return out


def _check_breakdown(breakdown, total, out) -> list:
    if not isinstance(breakdown, dict):
        return ['"breakdown" is missing or not an object']
    problems, clean = [], {}
    for key in BREAKDOWN_KEYS:
        n = _number(breakdown.get(key))
        if not isinstance(n, int) or not 0 <= n <= 20:
            problems.append(f'"breakdown.{key}" is not a whole number from 0 to 20')
        else:
            clean[key] = n
    if set(breakdown) - set(BREAKDOWN_KEYS):
        problems.append('"breakdown" has fields other than the five asked for')
    if not problems and sum(clean.values()) != total:
        problems.append(f"the breakdown adds up to {sum(clean.values())}, not to the best résumé's score of {total}")
    out["breakdown"] = clean
    return problems


def _requirement(row: dict) -> dict:
    """One requirement_mapping row. A valid `status` decides `matched`, which older clients read.
    An unknown one becomes "unverified": never a confirmed gap. Without a status (a schema or a
    report from before it existed) the row stays as it is."""
    row = dict(row)
    if "status" in row:
        status = str(row["status"] or "").strip().lower().replace(" ", "_").replace("-", "_")
        row["status"] = status if status in STATUSES else "unverified"
        row["matched"] = row["status"] == "met"
    if "classification" in row:
        kind = str(row["classification"] or "").strip().lower()
        if kind in CLASSIFICATIONS:
            row["classification"] = kind
        else:
            del row["classification"]
    return row


def correction(problems) -> str:
    """What the one corrective retry adds to the prompt: the problems, not the rejected reply."""
    return ("YOUR PREVIOUS REPLY WAS REJECTED\n" + "\n".join(f"- {p}" for p in problems)
            + "\nAssess again and return the complete JSON object, corrected, and nothing else.")
