"""Measure which lines of a folder really reached an AI agent, from its session transcript.

The agent is never asked. A line counts as read only when its text came back in a tool
result. What the agent requested is ignored, because a request can fail, be cut short, or
be answered with a preview, and the agent may still say "I read all of it".

How a returned text is matched to a file: both are reduced to their non-blank lines, and
every run of three consecutive lines in the file is looked up in the returned text. This
needs no parsing of commands, so `cat`, `sed`, `Get-Content`, a Read tool or an MCP server
are all handled the same way. A single line from a search result is not a run of three, so
searching does not count as reading.
"""
import json
import os
import re
from collections import defaultdict
from pathlib import Path

RUN = 3
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build", ".next"}
# "   12\ttext", "12→text" and "12:text", as printed by Read tools, cat -n and grep -n.
NUMBERED = re.compile(r"^\s*\d+(?:\t|→|:)")


def tool_results(transcript):
    """Yield the text of every successful tool result in a Claude Code or Codex transcript."""
    with open(transcript, encoding="utf-8", errors="replace") as handle:
        for raw in handle:
            try:
                event = json.loads(raw)
            except ValueError:
                continue
            if not isinstance(event, dict):
                continue
            payload = event.get("payload")
            if isinstance(payload, dict) and str(payload.get("type", "")).endswith("_call_output"):
                yield _text(payload.get("output"))  # Codex
                continue
            message = event.get("message")
            content = message.get("content") if isinstance(message, dict) else None
            for block in content if isinstance(content, list) else []:
                if isinstance(block, dict) and block.get("type") == "tool_result" and not block.get("is_error"):
                    yield _text(block.get("content"))  # Claude Code


def _text(value):
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "\n".join(_text(item) for item in value)
    if isinstance(value, dict):
        return _text(value.get("text") or value.get("content") or value.get("output"))
    return ""


def _lines(text):
    """[(line number, text)] for the non-blank lines."""
    return [(n, line.rstrip()) for n, line in enumerate(text.splitlines(), 1) if line.strip()]


def find_files(folder, extensions):
    for directory, names, files in os.walk(folder):
        names[:] = sorted(n for n in names if n not in SKIP_DIRS)
        for name in sorted(files):
            if name.endswith(tuple(extensions)):
                yield Path(directory) / name


def measure(folder, transcripts, extensions=(".md",)):
    """{path: (non-blank line numbers, unread line numbers)} for every matching file."""
    files, index = {}, defaultdict(list)
    for path in find_files(folder, extensions):
        lines = _lines(path.read_text(encoding="utf-8", errors="replace"))
        files[path] = ([n for n, _ in lines], set())
        size = min(RUN, len(lines))
        for start in range(len(lines) - size + 1) if size else ():
            run = lines[start:start + size]
            index[tuple(t for _, t in run)].append((path, [n for n, _ in run]))

    for transcript in transcripts:
        for text in tool_results(transcript):
            shown = [t for _, t in _lines(text)]
            bare = [NUMBERED.sub("", t, count=1) for t in shown]
            for version in (shown, bare):
                version = [t for t in version if t.strip()]
                for size in range(1, RUN + 1):
                    for start in range(len(version) - size + 1):
                        for path, numbers in index.get(tuple(version[start:start + size]), ()):
                            files[path][1].update(numbers)

    return {p: (all_, [n for n in all_ if n not in seen]) for p, (all_, seen) in files.items()}


def ranges(missing, lines):
    """Unread lines as text. Blank lines between two unread lines do not split a range."""
    after = dict(zip(lines, lines[1:]))
    out = []
    for n in missing:
        if out and after.get(out[-1][1]) == n:
            out[-1][1] = n
        else:
            out.append([n, n])
    return ", ".join(str(a) if a == b else f"{a}-{b}" for a, b in out)


def newest_transcript():
    home = Path.home()
    found = [*home.glob(".claude/projects/*/*.jsonl"), *home.glob(".codex/sessions/**/*.jsonl")]
    return max(found, key=lambda p: p.stat().st_mtime, default=None)
