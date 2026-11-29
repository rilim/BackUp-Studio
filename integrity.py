"""Backup integrity check: re-read backup files and compare them with the scan index.

Read-only for the backup folder. Every file whose identity, size and timestamps
still match its index entry is read completely; a different SHA-256 means the
content changed without any visible change (disk or transfer fault, bit rot).
Such an index entry is removed, so the next scan reads the file again and shows
it as changed - the file can then be copied from the source once more.

Files changed in the usual way since the last scan, files never indexed and
indexed files that disappeared are reported separately. A report is written to
the activity history.
"""
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import closing
from datetime import datetime
from pathlib import Path
import hashlib
import os
import sqlite3
import stat
import threading
import time
import uuid

from config import Settings, write_json
from file_ops import (BackupError, CHUNK_SIZE, SYSTEM_EXCLUSIONS, Cancelled, _cache_key, _hash_cache, check_cancel,
                      matches, scan_tree, snapshot)
from path_utils import display_data, display_path, display_text, resolve_root
from utils import excluded, normalize_exclusion

PROBLEM_LIMIT = 5000  # Items listed in one report; counts are always complete.


def backup_root(settings: Settings) -> Path:
    if not settings.destination.strip():
        raise BackupError("Pasirinkite atsarginės kopijos aplanką.")
    destination = resolve_root(settings.destination)
    try:
        info = destination.stat()
    except FileNotFoundError:
        raise BackupError(f"Atsarginės kopijos aplanko nėra: {destination}") from None
    except OSError as error:
        raise BackupError(f"Atsarginės kopijos aplankas nepasiekiamas: {error}") from error
    if not stat.S_ISDIR(info.st_mode):
        raise BackupError(f"Atsarginės kopijos kelias nėra aplankas: {destination}")
    return destination


def _exclusions(settings: Settings, destination: Path) -> tuple[str, ...]:
    base = resolve_root(settings.source) if settings.source.strip() else destination
    return tuple(sorted(set(normalize_exclusion(value, base) for value in settings.exclusions)))


def _digest(path: Path, cancel, on_bytes) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while True:
            check_cancel(cancel)
            data = stream.read(CHUNK_SIZE)
            if not data:
                return digest.hexdigest()
            digest.update(data)
            on_bytes(len(data))


def verify_backup(settings: Settings, cache_file: Path, cancel=None, notify=None,
                  log_directory: Path | None = None) -> dict:
    settings.validate()
    destination = backup_root(settings)
    rules = _exclusions(settings, destination)
    automatic = SYSTEM_EXCLUSIONS if os.name == "nt" else ()
    started = datetime.now()
    run_id = started.strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:8]
    entries = {}
    try:
        with closing(_hash_cache(cache_file)) as connection:
            for name, size, mtime, ctime, device, inode, digest in connection.execute(
                    "SELECT relative, size, mtime_ns, ctime_ns, device, inode, digest FROM file_hashes WHERE root=?",
                    (str(destination),)):
                entries[name] = ((size, mtime, ctime, int(device), int(inode)), digest)
    except (OSError, sqlite3.Error, TypeError, ValueError) as error:
        raise BackupError(f"Tikrinimo indeksas nepasiekiamas: {error}") from error
    if not entries:
        raise BackupError("Šiai kopijai dar nėra tikrinimo indekso. Pirmiausia atlikite „Pilna patikra“ "
                          "Kopijavimo skiltyje, tada patikrinkite kopiją.")

    items, issues = scan_tree(destination, rules + automatic, cancel, notify, "destination")
    files = {name: info for name, info in items.items() if info.kind == "file"}
    problems, changed, unindexed = [], [], []
    for issue in issues:
        problems.append({"path": issue.relative or display_path(destination), "status": "failed",
                         "message": display_text(issue.message), "kind": "read_error"})
    work = []
    for name, info in files.items():
        entry = entries.get(name)
        if entry is None:
            unindexed.append(name)
        elif entry[0] != _cache_key(info):
            changed.append(name)
        else:
            work.append((name, info, entry[1]))
    # Indexed files that are gone; excluded or unreadable parts are not "missing".
    unreadable = {issue.relative for issue in issues}
    missing = sorted((name for name in entries if name not in files and not excluded(name, rules + automatic)
                      and not any(name == part or name.startswith(part + "/") for part in unreadable if part)
                      and not (name in items and items[name].kind != "file")), key=str.casefold)
    for name in missing:
        problems.append({"path": name, "status": "failed", "kind": "missing",
                         "message": "Failo kopijoje nebėra, nors jis buvo patikrintas anksčiau."})

    total_bytes = sum(info.size for _, info, _ in work)
    lock = threading.Lock()
    progress = {"done": 0, "bytes": 0}
    begun = time.monotonic()

    def publish(path=""):
        if notify:
            notify({"phase": "verify", "done": progress["done"], "total": len(work), "bytes": progress["bytes"],
                    "total_bytes": total_bytes, "elapsed": time.monotonic() - begun, "path": path})

    def add_bytes(count):
        with lock:
            progress["bytes"] += count

    def check(item):
        name, info, expected = item
        path = destination / name
        actual = _digest(path, cancel, add_bytes)
        after = snapshot(path)
        return actual, matches(after, info)

    corrupted, verified = [], 0
    publish()
    with ThreadPoolExecutor(max_workers=settings.workers) as pool:
        pending, remaining = {}, iter(work)

        def fill():
            for item in remaining:
                pending[pool.submit(check, item)] = item
                if len(pending) >= max(16, settings.workers * 4):
                    break
        fill()
        while pending:
            check_cancel(cancel)
            done, _ = wait(pending, timeout=0.25, return_when=FIRST_COMPLETED)
            for future in done:
                name, info, expected = pending.pop(future)
                try:
                    actual, unchanged = future.result()
                except Cancelled:
                    for other in pending:
                        other.cancel()
                    raise
                except (OSError, BackupError) as error:
                    problems.append({"path": name, "status": "failed", "kind": "read_error",
                                     "message": display_text(f"{display_path(destination / name)}: {error}")})
                else:
                    if not unchanged:
                        changed.append(name)  # Modified while it was being read.
                    elif actual == expected:
                        verified += 1
                    else:
                        corrupted.append(name)
                        problems.append({"path": name, "status": "failed", "kind": "corrupted",
                                         "message": f"Turinys pasikeitė, nors dydis ir laiko žymos tie patys – "
                                                    f"galimas disko ar perkėlimo gedimas. SHA-256 indekse: {expected}, "
                                                    f"dabar: {actual}"})
                progress["done"] += 1
                publish(name)
            fill()
    check_cancel(cancel)

    index_error = ""
    if corrupted:
        # The next scan must read these files again instead of trusting the old digest.
        try:
            with closing(_hash_cache(cache_file)) as connection, connection:
                connection.executemany("DELETE FROM file_hashes WHERE root=? AND relative=?",
                                       [(str(destination), name) for name in corrupted])
        except (OSError, sqlite3.Error) as error:
            index_error = display_text(f"Nepavyko atnaujinti tikrinimo indekso: {error}")

    kinds = {"corrupted": len(corrupted), "missing": len(missing),
             "read_errors": sum(item["kind"] == "read_error" for item in problems)}
    problems.sort(key=lambda item: ({"corrupted": 0, "missing": 1}.get(item["kind"], 2), item["path"].casefold()))
    report = {
        "id": run_id, "mode": "verify", "started": started.isoformat(timespec="seconds"),
        "finished": datetime.now().isoformat(timespec="seconds"),
        "source": display_path(resolve_root(settings.source)) if settings.source.strip() else "",
        "destination": display_path(destination), "archive": "",
        "completed": verified, "failed": len(problems), "skipped": len(changed) + len(unindexed), "cancelled": 0,
        "verified": verified, "changed": len(changed), "unindexed": len(unindexed), "bytes": progress["bytes"],
        **kinds,
        "items": problems[:PROBLEM_LIMIT], "items_truncated": max(0, len(problems) - PROBLEM_LIMIT),
        "state": "errors" if problems else "completed",
    }
    if index_error:
        report["index_error"] = index_error
    report = display_data(report)
    if log_directory is not None:
        try:
            write_json(Path(log_directory) / f"{run_id}.json", report)
        except OSError as error:
            report["log_error"] = display_text(f"Nepavyko išsaugoti galutinio žurnalo: {error}")
    return report


def summary(report: dict) -> str:
    """One-line Lithuanian summary (translated by the GUI)."""
    text = (f"Kopijos patikra: patikrinta {report['verified']}, pažeista {report['corrupted']}, "
            f"dingo {report['missing']}, skaitymo klaidų {report['read_errors']}, "
            f"pakeista po paskutinės patikros {report['changed']}, be indekso {report['unindexed']}.")
    if report["corrupted"]:
        text += " Pažeisti failai bus parodyti kaip pakeisti kitos patikros metu – nukopijuokite juos iš naujo."
    return text
