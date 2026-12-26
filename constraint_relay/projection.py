"""Optional tabular format for complete, already selected packets.

Keep the original for legacy readers. After the unchanged safety
prefix, one sources table holds its column names and ordered quote arrays.
Never cut it to fit or recover a prefix from a broken value.
"""
import json

from .assignments import relay_prose
from .brief import EXPIRY, HEADER, WITHHELD
from .engine import safe_json

_COLUMNS = ["turn", "quote", "kind?", "metadata?"]
_NAMED = ["turn", "quote", "metadata?"]
# In brief.entry order. A new field needs a deliberate compatibility decision.
_FIELDS = ("kind", "assignment", "applies_to", "corrects_turn", "user_reports_done_turn",
           "possible_conflict_with_turn", "subject", "scope", "paused_by_turn", "image_omitted")
_MIN_ROWS = 6
_MAX_BYTES = 32768


def _parts(text):
    if (not isinstance(text, str) or not text.startswith(HEADER + "\n") or len(text) > _MAX_BYTES
            or len(text.encode()) > _MAX_BYTES):
        raise ValueError
    # Only check generated notices, in renderer order. Never scan inside a
    # quotation. Unicode line separators can be literal JSON string content.
    lines = text.split("\n")
    i = 1
    for start in (EXPIRY, WITHHELD, "Partial", ("[Check scope: ", "[Scope review: "), "[Verify #"):
        if i < len(lines) and lines[i].startswith(start):
            line = lines[i]
            if relay_prose(line, "header") != (len(line), len(line), "header"):
                raise ValueError
            i += 1
    return lines[:i], lines[i:]


def _citation(row):
    return (isinstance(row, dict) and type(row.get("turn")) is int and row["turn"] > 0
            and isinstance(row.get("quote"), str) and bool(row["quote"].strip()))


def _valid(row):
    if not _citation(row) or list(row) != ["turn", "quote", *(k for k in _FIELDS if k in row)]:
        return False
    if "subject" in row:
        subject = row["subject"]
        if (not _citation(subject) or list(subject) != ["turn", "quote"]
                or subject["turn"] >= row["turn"]):
            return False
    assignment = row.get("assignment", {})
    if "assignment" in row:
        if not isinstance(assignment, dict) or len(assignment) != 1:
            return False
        key, value = next(iter(assignment.items()))
        if (key not in ("package_manager", "response_language")
                or not isinstance(value, str) or not value.strip()):
            return False
    if "applies_to" in row:
        path = row["applies_to"]
        if "package_manager" not in assignment or not isinstance(path, str) or not path.strip():
            return False
    for key, ref in row.items():
        if not key.endswith("_turn"):
            continue
        if type(ref) is not int or ref <= 0:
            return False
        if (ref <= row["turn"] if key == "paused_by_turn" else ref >= row["turn"]):
            return False
    return (("kind" not in row or row["kind"] in ("rule", "note", "change"))
            and ("image_omitted" not in row or row["image_omitted"] is True)
            and ("scope" not in row or row["scope"] == "turn-only"))


def project(text: str) -> str:
    """Opt in only for a capable receiver. Keep short or unfamiliar packets intact."""
    try:
        prefix, lines = _parts(text)
        if len(lines) < _MIN_ROWS:
            return text
        typed, named = [], []
        previous = 0
        for line in lines:
            row = json.loads(line)
            if not _valid(row) or row["turn"] < previous or safe_json(row) != line:
                return text
            previous = row.pop("turn")
            pair = [previous, row.pop("quote")]
            # An absent kind before metadata needs a null placeholder. For
            # annotation-heavy packets keeping all keys can cost fewer bytes.
            named.append(pair + [row] if row else pair)
            values = pair
            if row:
                values = pair + [row.get("kind")]
                extra = {k: v for k, v in row.items() if k != "kind"}
                if extra:
                    values.append(extra)
            typed.append(values)
        width = max(map(len, typed))
        body = safe_json({"sources": [_COLUMNS[:width], *typed]})
        if width == 4:
            alternate = safe_json({"sources": [_NAMED, *named]})
            if len(alternate.encode()) < len(body.encode()):
                body = alternate
        result = "\n".join([*prefix, body])
        return result if len(result.encode()) < len(text.encode()) else text
    except (ValueError, RecursionError):
        return text


def canonical(text: str) -> str:
    """Restore a complete projection exactly. Pass through all other text."""
    try:
        result, lines = _parts(text)
        if len(lines) != 1 or not lines[0].startswith('{"sources":['):
            return text
        table = json.loads(lines[0])["sources"]
        if not isinstance(table, list) or len(table) <= _MIN_ROWS:
            return text
        header = table[0]
        if header not in (_COLUMNS[:2], _COLUMNS[:3], _COLUMNS, _NAMED):
            return text
        for values in table[1:]:
            if not isinstance(values, list) or not 2 <= len(values) <= len(header):
                return text
            row = {"turn": values[0], "quote": values[1]}
            for field, value in zip(header[2:], values[2:]):
                if field == "kind?":
                    if value is not None:
                        row["kind"] = value
                elif isinstance(value, dict) and not row.keys() & value.keys():
                    row.update(value)
                else:
                    return text
            result.append(safe_json(row))
        original = "\n".join(result)
        # Also rejects duplicate keys, noncanonical escaping and foreign schemas.
        return original if project(original) == text else text
    except (ValueError, RecursionError):
        return text
