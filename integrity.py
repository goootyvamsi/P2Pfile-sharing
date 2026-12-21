"""SHA-256 hashing, safe file names and path helpers."""
import hashlib
import os
import re
from pathlib import Path

_INVALID = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]')
_RESERVED = {"CON", "PRN", "AUX", "NUL"} | {f"COM{i}" for i in range(1, 10)} | {f"LPT{i}" for i in range(1, 10)}


def sha256_file(path, should_cancel=None):
    """Return (hexdigest, size). Streams the file; returns None if cancelled."""
    h = hashlib.sha256()
    total = 0
    with open(path, "rb") as fh:
        while True:
            if should_cancel and should_cancel():
                return None
            chunk = fh.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
            total += len(chunk)
    return h.hexdigest(), total


def safe_filename(name, max_len=150):
    """Reduce an untrusted file name to a harmless base name.

    Strips any directory part (so '../../x' or 'C:\\Windows\\x' become 'x'),
    removes characters Windows forbids, avoids reserved device names.
    """
    name = str(name).replace("\\", "/").split("/")[-1]
    name = _INVALID.sub("_", name).strip().rstrip(". ")
    if name in ("", ".", ".."):
        return "received_file"
    if name.split(".")[0].upper() in _RESERVED:
        name = "_" + name
    if len(name) > max_len:
        stem, ext = os.path.splitext(name)
        name = stem[: max_len - len(ext)] + ext
    return name


def unique_path(directory, name):
    """Return a path in directory that does not exist yet (never overwrites)."""
    directory = Path(directory)
    stem, ext = os.path.splitext(name)
    candidate = directory / name
    n = 1
    while candidate.exists():
        candidate = directory / f"{stem} ({n}){ext}"
        n += 1
    return candidate


def is_within(directory, path):
    """True if path resolves to somewhere inside directory."""
    try:
        Path(path).resolve().relative_to(Path(directory).resolve())
        return True
    except (ValueError, OSError):
        return False


def format_size(n):
    n = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{int(n)} B" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
