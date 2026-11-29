"""When each source/backup folder pair was last known to be fully backed up or verified.

A pair counts as backed up after a completed backup operation, or after a backup
scan without read errors that found nothing left to copy. Older installations
have no state file yet, so the activity history is used as a fallback.
"""
from datetime import datetime
import json
import os
from pathlib import Path

from config import write_json
from path_utils import display_path, resolve_root

STATE_FILE = "backup_state.json"


def pair_key(source: str, destination: str) -> str:
    def clean(value):
        value = str(value or "").strip()
        try:
            # Same form as the roots recorded in history (mapped drives may resolve to UNC).
            value = display_path(resolve_root(value)) if value else ""
        except (OSError, ValueError, RuntimeError):
            value = display_path(value)
        value = value.rstrip("\\/") or value
        return value.casefold() if os.name == "nt" else value
    return f"{clean(source)}|{clean(destination)}"


def load_state(directory: Path) -> dict:
    try:
        data = json.loads((Path(directory) / STATE_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def record(directory: Path, source: str, destination: str, kind: str, when: datetime | None = None):
    """kind: "backup" or "verify". Errors are returned as text, never raised."""
    if not source or not destination:
        return ""
    data = load_state(directory)
    entry = data.get(pair_key(source, destination))
    entry = entry if isinstance(entry, dict) else {}
    entry[kind] = (when or datetime.now()).isoformat(timespec="seconds")
    data[pair_key(source, destination)] = entry
    try:
        write_json(Path(directory) / STATE_FILE, data)
    except OSError as error:
        return f"Nepavyko išsaugoti kopijos būsenos: {error}"
    return ""


def _parse(value):
    try:
        return datetime.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        return None


def last_from_history(directory: Path, source: str, destination: str) -> datetime | None:
    """Newest completed backup of this pair in the activity history."""
    key = pair_key(source, destination)
    for path in sorted((Path(directory) / "logs").glob("*.json"), reverse=True):
        try:
            report = json.loads(path.read_text(encoding="utf-8"))
            if (report.get("mode") == "sync" and report.get("state") == "completed"
                    and pair_key(report.get("source", ""), report.get("destination", "")) == key):
                return _parse(report.get("finished") or report.get("started"))
        except (OSError, ValueError, AttributeError):
            continue
    return None


def last(directory: Path, source: str, destination: str, kind="backup") -> datetime | None:
    entry = load_state(directory).get(pair_key(source, destination))
    found = _parse(entry.get(kind)) if isinstance(entry, dict) else None
    if kind == "backup":
        history = last_from_history(directory, source, destination)
        if history and (found is None or history > found):
            found = history
    return found


def up_to_date(comparison) -> bool:
    """A backup scan without read errors where no file or folder is left to copy."""
    if comparison is None or comparison.mode != "sync" or comparison.errors:
        return False
    return not any(row.status in ("source_only", "modified", "conflict", "unreadable") for row in comparison.rows)


def stale_message(directory: Path, source: str, destination: str, days: int, now: datetime | None = None) -> str:
    """Reminder text when the last backup is older than `days` (0 disables), else ""."""
    if days <= 0 or not source.strip() or not destination.strip():
        return ""
    now = now or datetime.now()
    when = last(directory, source, destination)
    if when is None:
        return "Šiai aplankų porai dar nėra įrašytos sėkmingos kopijos. Patikrinkite skirtumus ir atnaujinkite kopiją."
    age = (now - when).days
    if age < days:
        return ""
    return (f"Paskutinė sėkminga kopija: {when:%Y-%m-%d} (prieš {age} d.). "
            "Rekomenduojama patikrinti skirtumus ir atnaujinti kopiją.")
