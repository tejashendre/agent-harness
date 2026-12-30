"""Keep the files an agent reads at the start of every session small.

`check` fails when a startup file is over its byte budget. `archive` moves the oldest
entries of a log into a history file, word for word, or changes nothing.
"""
import os
import re
from pathlib import Path

DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def check(root, config):
    """[(file, size, budget)] for every startup file that is over budget."""
    over = []
    for name, limit in config.get("files", {}).items():
        path = Path(root) / name
        if path.is_file() and path.stat().st_size > limit:
            over.append((name, path.stat().st_size, limit))
    return over


def split(text):
    """(head, entries): entries start at '## ' headings outside code fences. Joining rebuilds the text."""
    parts, fenced = [[]], False
    for line in text.splitlines(keepends=True):
        if line.lstrip().startswith("```"):
            fenced = not fenced
        elif not fenced and line.startswith("## "):
            parts.append([])
        parts[-1].append(line)
    joined = ["".join(p) for p in parts]
    return joined[0], joined[1:]


def plan(text, limit, keep=3):
    """(new log, moved entries), or None when the log fits or has nothing it can move."""
    head, entries = split(text)
    if len(text.encode("utf-8")) <= limit or len(entries) <= keep:
        return None
    dates = [m.group() for e in entries if (m := DATE.search(e.splitlines()[0]))]
    newest_first = len(dates) > 1 and dates[0] > dates[-1]
    ordered = entries if newest_first else entries[::-1]
    size, count = len(head.encode("utf-8")), 0
    for entry in ordered:
        size += len(entry.encode("utf-8"))
        if count >= keep and size > limit:
            break
        count += 1
    if count == len(entries):
        return None
    if newest_first:
        kept, moved = entries[:count], entries[count:]
    else:
        kept, moved = entries[-count:], entries[:-count]
    return head + "".join(kept), "".join(moved)


def archive(path, history, limit, keep=3):
    """Move old entries from `path` to `history`. Returns bytes moved, 0 when nothing moved.

    The history is written first. If the log changed while we worked, the history is put
    back as it was and the log is left alone.
    """
    path, history = Path(path), Path(history)
    before = path.read_bytes()
    result = plan(before.decode("utf-8"), limit, keep)
    if result is None:
        return 0
    new, moved = (part.encode("utf-8") for part in result)
    history.parent.mkdir(parents=True, exist_ok=True)
    start = history.stat().st_size if history.exists() else 0
    with open(history, "ab") as handle:
        handle.write(moved if moved.endswith(b"\n") else moved + b"\n")
    if path.read_bytes() != before:
        with open(history, "r+b") as handle:
            handle.truncate(start)
        return 0
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(new)
    os.replace(temporary, path)
    return len(moved)
