"""The résumé document: which sections it has, in what order, under what heading, and which are
hidden. The one place that reads `section_layout` and `custom_sections`.

A document is `Resume.json_data` or `Persona.resume_content`. Both keys are optional, and a
document without them prints as it always did: every built-in section, in the built-in order.

    section_layout:  [{"id": "skills", "hidden"?: true, "label"?: "Core skills"}, ...]
    custom_sections: [{"id": "custom:ab12cd34", "title": "Certifications", "items": [
                         {"id": "…", "type": "text",    "text": "…"},
                         {"id": "…", "type": "bullets", "bullets": ["…"]},
                         {"id": "…", "type": "entry", "title"?, "subtitle"?, "date"?, "location"?,
                          "description"?, "bullets"?}]}]

Templates, the Word export, scoring, tailoring, letters and autofill all go through
`iter_sections` or `visible_document`, so a hidden section is left out of all of them.
The editor resolves a layout the same way (frontend/src/resumeLayout.js); both are tested against
backend/tests/fixtures/resume_layout.json. Pure: no database, no settings, nothing is mutated.
"""
import copy
import re
import uuid

BUILTIN_SECTIONS = (
    ("summary", "Summary"), ("experience", "Experience"), ("skills", "Skills"),
    ("education", "Education"), ("projects", "Projects"), ("publications", "Publications"),
)
BUILTIN_LABELS = dict(BUILTIN_SECTIONS)
_EMPTY_CONTENT = {"summary": "", "experience": [], "skills": {}, "education": [], "projects": [],
                  "publications": []}
ENTRY_SECTIONS = ("experience", "education", "projects", "publications")

CUSTOM_ID_RE = re.compile(r"custom:[a-z0-9]{8,64}")
ITEM_ID_RE = re.compile(r"[A-Za-z0-9_:.-]{1,80}")
ITEM_TYPES = ("text", "bullets", "entry")
_ENTRY_FIELDS = ("title", "subtitle", "date", "location", "description")

MAX_CUSTOM_SECTIONS = 30
MAX_ITEMS = 200
MAX_BULLETS = 200
MAX_TEXT = 20_000
MAX_LABEL = 120
_MAX_ROWS = 100
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")


def new_section_id() -> str:
    return f"custom:{uuid.uuid4().hex[:12]}"


def new_item_id() -> str:
    return uuid.uuid4().hex[:12]


def _text(value) -> str:
    return "" if value is None else value if isinstance(value, str) else str(value)


def _list(value) -> list:
    return value if isinstance(value, list) else []


# ── Order, labels and visibility ─────────────────────────────────────────────

def _custom_by_id(data: dict) -> dict:
    found = {}
    for section in _list(data.get("custom_sections")):
        sid = section.get("id") if isinstance(section, dict) else None
        if isinstance(sid, str) and CUSTOM_ID_RE.fullmatch(sid):
            found.setdefault(sid, section)
    return found


def iter_sections(data, include_hidden: bool = False) -> list[dict]:
    """The document's sections in print order, without the header (it is always first).

    Each is {id, kind: "builtin" | "custom", label, custom_label, hidden, content}. `label` is the
    heading; `custom_label` is the user's own one, or "". `content` is the stored value of a
    built-in section and the item list of a custom one, as stored. Empty sections are included.

    Stored rows come first, in their order; an unknown or repeated id is ignored. Built-in
    sections with no row follow in the built-in order, then custom sections with no row."""
    data = data if isinstance(data, dict) else {}
    custom = _custom_by_id(data)
    rows = {}
    for row in _list(data.get("section_layout")):
        sid = row.get("id") if isinstance(row, dict) else None
        if isinstance(sid, str) and (sid in BUILTIN_LABELS or sid in custom):
            rows.setdefault(sid, row)
    for sid in (*BUILTIN_LABELS, *custom):
        rows.setdefault(sid, {})

    out = []
    for sid, row in rows.items():
        hidden = row.get("hidden") is True
        if hidden and not include_hidden:
            continue
        label = row.get("label")
        label = label.strip() if isinstance(label, str) else ""
        section = custom.get(sid)
        if section is None:
            name, content = BUILTIN_LABELS[sid], data.get(sid)
        else:
            name, content = _text(section.get("title")).strip(), _list(section.get("items"))
        out.append({"id": sid, "kind": "custom" if section is not None else "builtin",
                    "label": label or name, "custom_label": label, "hidden": hidden, "content": content})
    return out


def visible_document(data) -> dict:
    """A copy of `data` as it may leave the app: a hidden section's content is gone, so are
    unconfirmed `suggested_bullets` and the app's own "_" keys (scores, tailor notes).
    Everything else, unknown keys included, is as stored. Resolves to the same visible sections."""
    data = data if isinstance(data, dict) else {}
    hidden = {s["id"] for s in iter_sections(data, include_hidden=True) if s["hidden"]}
    out = {k: copy.deepcopy(v) for k, v in data.items() if not str(k).startswith("_")}
    for sid in hidden & BUILTIN_LABELS.keys():
        if sid in out:
            out[sid] = copy.deepcopy(_EMPTY_CONTENT[sid])
    if hidden:
        def is_hidden(row):
            sid = row.get("id") if isinstance(row, dict) else None
            return isinstance(sid, str) and sid in hidden

        if "custom_sections" in out:
            out["custom_sections"] = [s for s in _list(out["custom_sections"]) if not is_hidden(s)]
        # The row of a hidden built-in stays, without its label, so the section stays hidden.
        out["section_layout"] = [{"id": row["id"], "hidden": True} if is_hidden(row) else row
                                 for row in _list(out.get("section_layout"))
                                 if not is_hidden(row) or row["id"] in BUILTIN_LABELS]
    drop_suggestions(out)
    return out


def drop_suggestions(data: dict) -> None:
    """Remove `suggested_bullets` from every entry of `data`, in place."""
    for key in ENTRY_SECTIONS:
        for entry in _list(data.get(key)):
            if isinstance(entry, dict):
                entry.pop("suggested_bullets", None)


# ── Shapes a renderer can rely on ────────────────────────────────────────────

def skill_rows(skills) -> list[tuple[str, str]]:
    """[(category, "a, b")] from any stored shape: {category: text or list}, a list of
    {category, items}, or a list of plain skills (one row without a category)."""
    rows, loose = [], []
    if isinstance(skills, dict):
        pairs = [(k, v) for k, v in skills.items()]
    else:
        pairs = []
        for row in _list(skills):
            if isinstance(row, dict):
                pairs.append((row.get("category") or row.get("name"), row.get("items")))
            elif row is not None:
                loose.append(_text(row))
    for label, value in pairs:
        value = ", ".join(_text(v) for v in value) if isinstance(value, list) else _text(value)
        rows.append((_text(label), value))
    if loose:
        rows.append(("", ", ".join(loose)))
    return rows


def _bullets(value) -> list[str]:
    if isinstance(value, str):
        return [value]
    return [b if isinstance(b, str) else _text(b.get("text") if isinstance(b, dict) else b)
            for b in _list(value)]


def _entry(entry, loose_key: str) -> dict:
    if not isinstance(entry, dict):
        return {loose_key: _text(entry)}
    out = {k: "" if v is None else v for k, v in entry.items()}
    if "bullets" in out:
        out["bullets"] = _bullets(out["bullets"])
    return out


def _blank(value) -> bool:
    if isinstance(value, dict):
        return all(_blank(v) for v in value.values())
    if isinstance(value, list):
        return all(_blank(v) for v in value)
    return not _text(value).strip()


def normalize(data) -> dict:
    """A copy of `data` in the one shape the renderers read. An experience entry has its date
    under both `date` (the editor, imports) and `dates` (older documents); skills are
    {category: text}; bullets are strings; a section with nothing to print is empty."""
    out = copy.deepcopy(data) if isinstance(data, dict) else {}
    for key, loose_key in (("experience", "description"), ("education", "school"),
                           ("projects", "name"), ("publications", "name")):
        if key in out:
            rows = [_entry(e, loose_key) for e in _list(out[key]) if e is not None]
            out[key] = [] if _blank(rows) else rows
    for entry in out.get("experience") or []:
        entry["date"] = entry["dates"] = _text(entry.get("date") or entry.get("dates"))
    if "summary" in out:
        out["summary"] = "" if _blank(out["summary"]) else _text(out["summary"])
    if "skills" in out:
        skills = {}
        for label, value in skill_rows(out["skills"]):
            # Two rows may share a category in the list shape: join them, lose neither.
            skills[label] = f"{skills[label]}, {value}" if skills.get(label) else value
        out["skills"] = {} if _blank([*skills, *skills.values()]) else skills
    return out


def custom_entries(items) -> list[dict]:
    """The printable items of a custom section: known types only, strings in every field,
    blank bullets and items left out."""
    out = []
    for item in _list(items):
        if not isinstance(item, dict) or item.get("type") not in ITEM_TYPES:
            continue
        clean = {"type": item["type"]}
        if item["type"] == "text":
            clean["text"] = _text(item.get("text")).strip()
        else:
            clean["bullets"] = [b for b in _bullets(item.get("bullets")) if b.strip()]
        if item["type"] == "entry":
            clean.update({f: _text(item.get(f)).strip() for f in _ENTRY_FIELDS})
        if not _blank({k: v for k, v in clean.items() if k != "type"}):
            out.append(clean)
    return out


def printable(data) -> tuple[dict, list[dict]]:
    """(content, sections) for a renderer: the visible, normalised document, and its sections in
    order as {id, kind, name, label, custom_label, first, entries}.

    `name` is the built-in name ("Custom" for a custom section), `first` marks the first section
    with something to print. An empty built-in section stays in the list, and prints nothing; an
    empty custom one is dropped. `entries` holds a custom section's items."""
    content = normalize(visible_document(data))
    sections, first = [], True
    for s in iter_sections(content):
        custom = s["kind"] == "custom"
        entries = custom_entries(s["content"]) if custom else []
        if custom and not entries:
            continue
        filled = custom or not _blank(s["content"])
        sections.append({"id": s["id"], "kind": s["kind"], "name": "Custom" if custom else BUILTIN_LABELS[s["id"]],
                         "label": s["label"], "custom_label": s["custom_label"],
                         "first": filled and first, "entries": entries})
        first = first and not filled
    return content, sections


# ── Plain text for a model ───────────────────────────────────────────────────

def flatten(json_data, contact: bool = True) -> str:
    """The visible document as plain text under "## Heading" lines, empty sections left out.
    `contact=False` leaves out the header: the name and the contact details.

    Scores are compared across runs, so a document without layout keys must keep giving exactly
    the text it always gave."""
    if not json_data or not isinstance(json_data, dict):
        return ""
    parts = []
    header = json_data.get("header") or {}
    if contact and isinstance(header, dict):
        if header.get("name"):
            parts.append(str(header["name"]))
        contact_bits = [str(header[key]) for key in ("email", "phone", "linkedin", "github", "website", "location")
                        if header.get(key)]
        if contact_bits:
            parts.append(" | ".join(contact_bits))
    for section in iter_sections(json_data):
        if not section["content"]:
            continue
        if section["id"] != "summary" and isinstance(section["content"], (int, float)):
            continue      # only a hand-made document has this; it must not stop a scoring pass
        lines = _FLATTENERS.get(section["id"], _flat_custom)(section["content"])
        if section["kind"] == "custom" and not lines:
            continue
        if section["label"]:
            parts.append(f"## {section['label']}")
        parts.extend(lines)
    return "\n".join(p for p in parts if p)


def _flat_summary(summary) -> list[str]:
    return [str(summary)]


def _flat_experience(experience) -> list[str]:
    parts = []
    for exp in experience:
        if not isinstance(exp, dict):
            parts.append(str(exp))
            continue
        title = exp.get("title", "")
        company = exp.get("company", "")
        # schema field is "date"; keep "dates" as back-compat
        dates = exp.get("date") or exp.get("dates") or ""
        location = exp.get("location", "")
        line = f"{title} at {company} ({dates})".strip(" ()")
        if line:
            parts.append(f"{line} — {location}".strip(" —") if location else line)
        parts.append(_text(exp.get("description")))
        parts.extend(f"- {b}" for b in exp.get("bullets", []) or [])
    return parts


def _flat_skills(skills) -> list[str]:
    if isinstance(skills, dict):
        return [f"{category}: {', '.join(str(i) for i in items) if isinstance(items, list) else items}"
                for category, items in skills.items()]
    return [", ".join(str(s) for s in skills)] if isinstance(skills, list) else []


def _flat_education(education) -> list[str]:
    parts = []
    for edu in education:
        if not isinstance(edu, dict):
            parts.append(str(edu))
            continue
        years = edu.get("years") or edu.get("year") or ""
        tail = " ".join(_text(x) for x in (edu.get("location", ""), years) if x)
        parts.append(f"{edu.get('degree', '')} — {edu.get('school', '')}, {tail}".strip(" —,"))
    return parts


def _flat_projects(projects) -> list[str]:
    parts = []
    for proj in projects:
        if not isinstance(proj, dict):
            parts.append(str(proj))
            continue
        parts.append(f"{proj.get('name', '')}: {proj.get('description', '')}".strip(": "))
        parts.extend(f"- {b}" for b in proj.get("bullets", []) or [])
    return parts


def _flat_publications(publications) -> list[str]:
    parts = []
    for pub in publications:
        if not isinstance(pub, dict):
            parts.append(str(pub))
            continue
        # schema is {title, description}; keep venue/year as back-compat
        detail = pub.get("description") or " ".join(_text(x) for x in (pub.get("venue"), pub.get("year")) if x)
        parts.append(f"{pub.get('title', '')} — {detail}".strip(" —,"))
    return parts


def _flat_custom(items) -> list[str]:
    parts = []
    for item in custom_entries(items):
        if item["type"] == "text":
            parts.append(item["text"])
        if item["type"] == "entry":
            line = " — ".join(x for x in (item["title"], item["subtitle"]) if x)
            line += f" ({item['date']})" if item["date"] else ""
            parts.append(" — ".join(x for x in (line.strip(), item["location"]) if x))
            parts.append(item["description"])
        parts.extend(f"- {b}" for b in item.get("bullets", []))
    return parts


_FLATTENERS = {"summary": _flat_summary, "experience": _flat_experience, "skills": _flat_skills,
               "education": _flat_education, "projects": _flat_projects, "publications": _flat_publications}


# ── Checks on what is stored ─────────────────────────────────────────────────

def with_ids(data: dict) -> dict:
    """`data`, with an id given to each custom section and item that has none (a document
    written by hand or by a tool). An id that is there but wrong is left for `validate_layout`."""
    sections = _list(data.get("custom_sections"))
    missing = any(isinstance(s, dict) and (not s.get("id") or any(
        isinstance(i, dict) and not i.get("id") for i in _list(s.get("items")))) for s in sections)
    if not missing:
        return data
    data = {**data, "custom_sections": copy.deepcopy(sections)}
    for section in data["custom_sections"]:
        if not isinstance(section, dict):
            continue
        if not section.get("id"):
            section["id"] = new_section_id()
        for item in _list(section.get("items")):
            if isinstance(item, dict) and not item.get("id"):
                item["id"] = new_item_id()
    return data


def validate_layout(data) -> list[str]:
    """What is wrong with `section_layout` and `custom_sections`, one readable line each; [] when
    both are fine or absent. Unknown extra keys are allowed and kept."""
    if not isinstance(data, dict):
        return []
    return _layout_errors(data.get("section_layout")) + _custom_errors(data.get("custom_sections"))


def _layout_errors(layout) -> list[str]:
    if layout is None:
        return []
    if not isinstance(layout, list):
        return ["section_layout must be a list"]
    if len(layout) > _MAX_ROWS:
        return [f"section_layout has {len(layout)} rows, {_MAX_ROWS} at most"]
    errors, seen = [], set()
    for n, row in enumerate(layout, start=1):
        where = f"section_layout row {n}"
        sid = row.get("id") if isinstance(row, dict) else None
        if not isinstance(sid, str) or not (sid in BUILTIN_LABELS or CUSTOM_ID_RE.fullmatch(sid)):
            errors.append(f"{where}: id must be a section name or custom:<8 or more of a-z, 0-9>")
            continue
        if sid in seen:
            errors.append(f"{where}: {sid} is listed twice")
        seen.add(sid)
        if not isinstance(row.get("hidden", False), bool):
            errors.append(f"{where}: hidden must be true or false")
        errors += _label_errors(row.get("label"), f"{where}: label")
    return errors


def _label_errors(value, where: str) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, str):
        return [f"{where} must be text"]
    if len(value) > MAX_LABEL:
        return [f"{where} is limited to {MAX_LABEL} characters"]
    return [f"{where} must be one line"] if _CONTROL_RE.search(value) else []


def _custom_errors(sections) -> list[str]:
    if sections is None:
        return []
    if not isinstance(sections, list):
        return ["custom_sections must be a list"]
    if len(sections) > MAX_CUSTOM_SECTIONS:
        return [f"{len(sections)} custom sections, {MAX_CUSTOM_SECTIONS} at most"]
    errors, seen = [], set()
    for n, section in enumerate(sections, start=1):
        where = f"Custom section {n}"
        if not isinstance(section, dict):
            errors.append(f"{where} must be an object")
            continue
        sid = section.get("id")
        if not isinstance(sid, str) or not CUSTOM_ID_RE.fullmatch(sid):
            errors.append(f"{where}: id must be custom:<8 or more of a-z, 0-9>")
        elif sid in seen:
            errors.append(f"{where}: the id {sid} is used twice")
        else:
            seen.add(sid)
        errors += _label_errors(section.get("title"), f"{where}: title")
        items = section.get("items")
        if items is not None and not isinstance(items, list):
            errors.append(f"{where}: items must be a list")
        elif items and len(items) > MAX_ITEMS:
            errors.append(f"{where}: {len(items)} items, {MAX_ITEMS} at most")
        else:
            errors += _item_errors(items or [], where)
    return errors


def _item_errors(items: list, section: str) -> list[str]:
    errors, seen = [], set()
    for n, item in enumerate(items, start=1):
        where = f"{section}, item {n}"
        if not isinstance(item, dict):
            errors.append(f"{where} must be an object")
            continue
        iid = item.get("id")
        if not isinstance(iid, str) or not ITEM_ID_RE.fullmatch(iid):
            errors.append(f"{where}: id must be 1 to 80 letters, digits or _ : . -")
        elif iid in seen:
            errors.append(f"{where}: the id {iid} is used twice")
        else:
            seen.add(iid)
        if item.get("type") not in ITEM_TYPES:
            errors.append(f"{where}: type must be text, bullets or entry")
        for field in ("text", *_ENTRY_FIELDS):
            value = item.get(field)
            if value is not None and not isinstance(value, str):
                errors.append(f"{where}: {field} must be text")
            elif value and len(value) > MAX_TEXT:
                errors.append(f"{where}: {field} is limited to {MAX_TEXT} characters")
        bullets = item.get("bullets")
        if bullets is None:
            continue
        if not isinstance(bullets, list) or not all(isinstance(b, str) for b in bullets):
            errors.append(f"{where}: bullets must be a list of text")
        elif len(bullets) > MAX_BULLETS:
            errors.append(f"{where}: {len(bullets)} bullets, {MAX_BULLETS} at most")
        elif any(len(b) > MAX_TEXT for b in bullets):
            errors.append(f"{where}: a bullet is limited to {MAX_TEXT} characters")
    return errors
