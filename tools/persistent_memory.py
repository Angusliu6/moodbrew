"""Pure, local helpers for the MoodBrew Sheets connector protocol.

No credentials, no network or automatic sync. A host connector must perform
the actual read, append, verification and backup described in the skill.
"""
from __future__ import annotations

from collections import Counter
import json
from copy import deepcopy
from journal import validate_entry, validate_journal, profile_summary

HEADERS = ["entry_id","date","time_local","status","coffee","origin_country","region","farm","variety","process","roast","venue","brew_method","temperature","price","currency","mood_before","mood_desired","mood_after","sweetness","acidity","bitterness","body","finish","after_sweetness","aroma","overall","smoothness","liking","finish_character","notes","evidence","entry_json"]
AXES = HEADERS[19:28]

def canonical(entry):
    validate_entry(entry)
    return json.dumps(entry, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)

def row_for(entry):
    validate_entry(entry)
    c, b, m, r = (entry.get(k, {}) for k in ("coffee", "brew", "mood", "ratings"))
    return [entry["entry_id"], entry["date"], entry.get("time_local"), entry["status"],
            c["name"], c.get("origin_country"), c.get("region"), c.get("farm"),
            c.get("variety"), c.get("process"), c.get("roast"), entry.get("venue"),
            b.get("method"), b.get("temperature"), b.get("price"), b.get("currency"),
            m.get("before"), m.get("desired"), m.get("after"),
            *[r.get(axis) for axis in AXES], entry.get("liking"),
            entry.get("finish_character"), entry.get("notes"), entry.get("evidence"),
            canonical(entry)]

def typed_cells(row):
    """Make Google Sheets REST literal CellData; never evaluation of user strings."""
    return [{"userEnteredValue": {"numberValue": v} if type(v) in (float, int)
             else {"stringValue": str(v)}} if v is not None else {} for v in row]

def from_rows(rows):
    if not rows or rows[0] != HEADERS:
        raise ValueError("invalid journal header")
    result = []
    for row in rows[1:]:
        if not any(v not in (None, "") for v in row):
            continue
        if len(row) != len(HEADERS) or not isinstance(row[-1], str):
            raise ValueError("incomplete journal row")
        entry = json.loads(row[-1])
        def blank(v):
            return None if v in (None, "") else v
        if [blank(v) for v in row[:-1]] != [blank(v) for v in row_for(entry)[:-1]]:
            raise ValueError("index/payload mismatch")
        result.append(entry)
    return validate_journal({"schema_version": "1.1.0", "entries": result})

def plan_append(journal, candidate, *, confirmed_distinct=False):
    """Return a plan, not a remote write. Re-read after any attempted write."""
    validate_journal(journal)
    validate_entry(candidate)
    for old in journal["entries"]:
        if old["entry_id"] == candidate["entry_id"]:
            return "duplicate" if canonical(old) == canonical(candidate) else "conflict"
    def identity(e):
        row = row_for(e)
        return tuple(row[i] for i in (1, 2, 4, 11, 12, 13))
    if not confirmed_distinct and any(identity(e) == identity(candidate) for e in journal["entries"]):
        return "possible_duplicate"
    return "append"

def merge_missing(journal, incoming):
    """Non-destructive legacy/backup import. Conflicts/likely duplicates returned."""
    validate_journal(journal)
    validate_journal(incoming)
    result = deepcopy(journal)
    result["schema_version"] = "1.1.0"
    decisions = []
    for entry in incoming["entries"]:
        action = plan_append(result, entry)
        decisions.append((entry["entry_id"], action))
        if action == "append":
            result["entries"].append(deepcopy(entry))
    return result, decisions

def profile_rows(journal):
    validate_journal(journal)
    s = profile_summary(journal)
    n = s["tasted_entries"]
    rows = [["metric", "mean_or_value", "sample_size", "interpretation"],
            ["total_entries", s["total_entries"], s["total_entries"], "All statuses"],
            ["tasted_entries", n, n, "Only confirmed tasted"]]
    for axis in AXES:
        a = s["rated_axes"].get(axis, {})
        rows.append([axis, a.get("mean"), a.get("sample_size", 0), "Sensory observation; not preference"])
    for origin, count in sorted(s["origin_counts"].items()):
        rows.append(["origin_country: " + origin, count, count, "Tasted count"])
    likes = Counter(e["liking"] for e in journal["entries"]
                    if e["status"] == "tasted" and e.get("liking"))
    for like, count in sorted(likes.items()):
        rows.append(["liking: " + like, count, count, "Explicit reaction"])
    confidence = "no sample" if n == 0 else "tentative" if n <= 2 else "emerging" if n <= 5 else "broader"
    rows.append(["confidence", confidence, n, "Sample strength; not a stable personality"])
    rows.append(["last_entry_id", journal["entries"][-1]["entry_id"] if journal["entries"] else None,
                 int(bool(journal["entries"])), "Profile derived from Journal"])
    return rows

def history(journal, *, status="tasted", origin=None, mood=None):
    validate_journal(journal)
    return sorted([e for e in journal["entries"]
                   if (status is None or e["status"] == status)
                   and (origin is None or e["coffee"].get("origin_country") == origin)
                   and (mood is None or mood in e.get("mood", {}).values())],
                  key=lambda e: (e["date"], e.get("time_local") or "", e["entry_id"]), reverse=True)
