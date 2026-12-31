"""Take logins, keys and tokens out of a text before it is stored or logged.

Error texts of providers, boards and HTTP libraries are kept in run history, job scores and the
AI call log, and can repeat what was sent: an address with a login or a key in it, a header, the
start of a key. The rest of the text stays, because it says what went wrong.
"""
import re
from typing import Optional

HIDDEN = "***"

# None of these patterns may cost more than a fixed number of steps per character: error texts and
# addresses have no length limit here, and one regex holds up the whole server while it runs. So no
# pattern starts with an open-ended run (it would be scanned again from every hyphen in it), and
# the lookaheads look a fixed distance ahead.

# `scheme://user:password@` before a host.
_LOGIN = re.compile(r"(://)[^\s/@?#]*@")

# A credential by its shape, wherever it stands. The lookaheads keep ordinary words
# ("Bearer authentication", "sk-learn") as they are: a key has a digit or a * in it.
_SHAPES = re.compile(
    r"\b(?:sk|rk|pk)[-_](?=[\w\-*]{0,200}[\d*])[\w\-*]{8,}"    # OpenAI, Anthropic, OpenRouter, Stripe
    r"|\bAIza[\w\-]{20,}|\bya29\.[\w\-.]{10,}|\b1//[\w\-]{20,}"  # Google
    r"|\bgh[pousr]_\w{20,}|\bgithub_pat_\w{20,}"
    r"|\bapify_api_\w{8,}|\bxox[abprs]-[\w\-]{8,}|\bAKIA[0-9A-Z]{16}\b"
    r"|\beyJ[\w\-]{8,1000}\.[\w\-]+(?:\.[\w\-]*)?"                # JWT
    r"|(?<![\d:])\d{8,10}:[\w\-]{30,}")                           # Telegram bot token
_BEARER = re.compile(r"(?i)\b(bearer\s+)(?=\S*\d|\S{24,})[\w\-.~+/=*]{8,}")
_BASIC = re.compile(r"(?i)\b(authorization[\"']?\s*[:=]\s*[\"']?(?:basic|token|apikey)\s+)[^\s\"',;]+")

_NAME = (r"(?:api[_\-]?key|apikey|access[_\-]?key|(?:access|refresh|auth|id|oauth|session)[_\-]?token"
         r"|client[_\-]?secret|secret|password|passwd|session[_\-]?id|jsessionid|li_at|cookie)")
# name=value, with any value; name: value only when the value looks like one ("password: required").
_ASSIGNED = re.compile(rf"(?i)({_NAME}[\"']?\s*=\s*[\"']?)[^\s\"'&,;<>)\]}}]+")
_LABELLED = re.compile(rf"(?i)({_NAME}[\"']?\s*:\s*[\"']?)(?=[^\s\"']{{0,23}}\d|[^\s\"']{{24}})[^\s\"'&,;<>)\]}}]{{6,}}")
# Short names that mean a credential only in the query of an address.
_QUERY = re.compile(r"(?i)([?&](?:key|token|sig|signature|auth|pwd|pass|code)=)[^\s\"'&<>#]+")


def scrub(text) -> Optional[str]:
    """`text` without credentials; None stays None. Scrubbing twice changes nothing more."""
    if text is None:
        return None
    out = _LOGIN.sub(r"\1", str(text))
    out = _BASIC.sub(rf"\g<1>{HIDDEN}", out)
    out = _BEARER.sub(rf"\g<1>{HIDDEN}", out)
    out = _SHAPES.sub(HIDDEN, out)
    for pattern in (_ASSIGNED, _LABELLED, _QUERY):
        out = pattern.sub(rf"\g<1>{HIDDEN}", out)
    return out
