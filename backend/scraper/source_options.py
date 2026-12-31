"""The extra options of a source that has more filters than the common search fields.

They live in one nullable JSON column, `searches.source_options`, so a new source brings no new
columns. NULL means none set. Every write goes through `normalize`, which accepts only the names
and values listed here for the search's mode: whatever is stored can be sent to the source as it
is. The dashboard keeps the USAJOBS choices in `frontend/src/screens/usajobs.jsx`.

USAJOBS (sources/usajobs.py). The codes marked "documented" are quoted in excerpts of the official
API reference; the official site could not be opened when this was written, so the rest is only
sent when the user sets it (docs/vintenxe/USAJOBS.md lists what is verified).
"""
import re
from typing import Optional

# HiringPath, documented values. The official list has more; their codes are not verified, so
# they are not offered. The names are ours, for display.
HIRING_PATHS = {
    "public": "The public",
    "vet": "Veterans",
    "nguard": "National Guard and reserves",
    "disability": "Individuals with a disability",
    "native": "Native Americans",
}
# SecurityClearanceRequired, documented names. Codes 1, 2 and 6 exist in the numbering but their
# names were not in the excerpts: they may be sent, and are shown as a number, never a guessed name.
CLEARANCES = {
    "0": "Not Required",
    "3": "Top Secret",
    "4": "Sensitive Compartmented Information",
    "5": "Q Access Authorization",
    "7": "L Access Authorization",
    "8": "Other",
}
CLEARANCE_CODES = tuple("012345678")
MAX_CODES = 10
MAX_POSTED_DAYS = 60
MAX_PAY = 1_000_000


def _items(value, what: str) -> list:
    """A list, or text with commas, semicolons or spaces between the codes; no repeats."""
    if value is None:
        return []
    if isinstance(value, (str, int)) and not isinstance(value, bool):
        value = re.split(r"[,;\s]+", str(value))
    if not isinstance(value, list) or not all(
            isinstance(v, (str, int)) and not isinstance(v, bool) for v in value):
        raise ValueError(f"{what} must be a list of codes")
    out = list(dict.fromkeys(str(v).strip() for v in value if str(v).strip()))
    if len(out) > MAX_CODES:
        raise ValueError(f"{what}: at most {MAX_CODES}")
    return out


def _codes(value, what: str, pattern: str, example: str) -> list:
    out = list(dict.fromkeys(v.upper() for v in _items(value, what)))
    bad = [v for v in out if not re.fullmatch(pattern, v)]
    if bad:
        raise ValueError(f"{what}: “{bad[0][:20]}” is not a code such as {example}")
    return out


def _choices(value, what: str, allowed) -> list:
    out = _items(value, what)
    bad = [v for v in out if v not in allowed]
    if bad:
        raise ValueError(f"{what}: “{bad[0][:20]}” is not one of {', '.join(allowed)}")
    return [v for v in allowed if v in out]


def _whole(value, what: str, low: int, high: int) -> Optional[int]:
    if value is None or value == "":
        return None
    try:
        if isinstance(value, bool):
            raise ValueError
        text = str(value).strip()
        # A comma or space only where it groups thousands: "45,50" is not 4550.
        n = int(re.sub(r"[,\s]", "", text) if re.fullmatch(r"\d{1,3}(?:[,\s]\d{3})+", text) else text)
    except ValueError:
        raise ValueError(f"{what} must be a whole number") from None
    if not low <= n <= high:
        raise ValueError(f"{what} must be from {low:,} to {high:,}")
    return n


def _usajobs(value: dict) -> dict:
    out = {
        "series": _codes(value.get("series"), "Occupational series", r"[0-9]{4}", "2210"),
        "hiring_paths": _choices(value.get("hiring_paths"), "Hiring paths", tuple(HIRING_PATHS)),
        "clearances": _choices(value.get("clearances"), "Security clearance", CLEARANCE_CODES),
        "agencies": _codes(value.get("agencies"), "Agency", r"[A-Z0-9]{2,8}", "HE38"),
        "pay_min": _whole(value.get("pay_min"), "Lowest yearly pay", 0, MAX_PAY) or None,
        "pay_max": _whole(value.get("pay_max"), "Highest yearly pay", 0, MAX_PAY) or None,
        "posted_within_days": _whole(value.get("posted_within_days"), "Posted within (days)",
                                     0, MAX_POSTED_DAYS) or None,
    }
    if out["pay_min"] and out["pay_max"] and out["pay_min"] > out["pay_max"]:
        raise ValueError("The lowest yearly pay is above the highest")
    return out


_BY_MODE = {"usajobs": (_usajobs, ("series", "hiring_paths", "clearances", "agencies", "pay_min",
                                   "pay_max", "posted_within_days"))}


def takes_options(mode_key) -> bool:
    return mode_key in _BY_MODE


def normalize(mode_key, value) -> Optional[dict]:
    """`value` as stored for a search of this mode, or None when nothing is set. ValueError, with a
    text for the user, for a name or value the mode does not know."""
    if value is None or value == {}:
        return None
    if not takes_options(mode_key):
        raise ValueError("This kind of search has no source options")
    if not isinstance(value, dict):
        raise ValueError("source_options must be an object")
    check, known = _BY_MODE[mode_key]
    unknown = sorted(str(k) for k in value if k not in known)
    if unknown:
        raise ValueError(f"Unknown source option “{unknown[0][:40]}”; one of: {', '.join(known)}")
    return {k: v for k, v in check(value).items() if v} or None


def options_of(search) -> dict:
    value = getattr(search, "source_options", None)
    return value if isinstance(value, dict) else {}
