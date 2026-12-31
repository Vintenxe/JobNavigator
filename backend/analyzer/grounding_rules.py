"""Fact-grounding rules that the code puts in the system prompt of every cover-letter and
tailor call. The editable templates are per-account settings and seed_settings never
rewrites a stored one, so a rule that lives only in a template never reaches an existing
install."""

COVER_LETTER_GROUNDING = (
    "Grounding rules (they override any other instruction):\n"
    "- Claim no tenure, years of experience or career span beyond what the resume dates "
    "show (no 'for the past decade', no 'my whole career').\n"
    "- Claim no scope the resume does not state: team size, scale, ownership, domains or "
    "systems (no 'serving infrastructure' unless the resume says serving).\n"
    "- Name only tools and systems the resume names, in the use the resume gives them "
    "(a tool the resume lists for training stays training).\n"
    "- If the job asks for something the resume lacks, leave it out. Do not imply it."
)

TAILOR_GROUNDING = (
    "Grounding rules for the summary and the main bullets (they override any other "
    "instruction):\n"
    "- Claim no tenure, years of experience or scope beyond the dates and facts of the "
    "source resume.\n"
    "- Keep the facts of each bullet: its action, object, numbers and outcome. Change the "
    "wording, not the meaning ('post-mortem action items' must not become "
    "'failure-mode findings'). Naming the same work with the job's own term is wording "
    "('identity checks' may become 'ID&V' when the job says ID&V).\n"
    "- Add no tools, systems or domains that the source resume does not name, and name a tool only in "
    "the role it was used in.\n"
    "- Claim no certification, clearance, degree or rank (senior, lead, principal) that the source "
    "resume does not state. When the job title has such a rank, leave the rank out. What the resume "
    "calls in progress, expired, inactive or basic stays so in your text.\n"
    "- If the job asks for something the resume lacks, leave it out."
)


# A stored tailor prompt may still ask for invented examples here, as the default once did.
TAILOR_SUGGESTIONS = (
    "Rules for suggested_bullets (they override any other instruction, also one that allows "
    "invented or plausible examples):\n"
    "- Each entry is one short question to the candidate about evidence that the job asks for "
    "and the source resume does not show, for example 'Did you run a data migration in this role? "
    "If so, on what, and with what result?'.\n"
    "- Never write a claim, a number, a tool or an achievement there as if it had happened.\n"
    "- Leave the list empty when nothing is missing."
)


def tailor_grounding(notes: bool) -> str:
    """The grounding rules for one tailor run. With tailor notes (routes_resumes._with_notes), a
    fact the candidate wrote in them counts as much as one the resume states."""
    rules = f"{TAILOR_GROUNDING}\n\n{TAILOR_SUGGESTIONS}"
    if not notes:
        return rules
    return (rules.replace("the source resume", "the source resume or the candidate's notes")
            .replace("the resume lacks", "neither the resume nor the notes show"))
