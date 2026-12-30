"""Check that every agent instruction file still carries the rules that matter.

Claude Code reads CLAUDE.md, Codex reads AGENTS.md, other tools read their own file. A
safety rule added to one of them protects only the agents that read that one.
"""
import re
from pathlib import Path


def load(path, seen=()):
    """File text with Claude-style `@other.md` import lines replaced by the imported file."""
    path = Path(path).resolve()
    out = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        name = line.strip()
        target = (path.parent / name[1:]).resolve() if name.startswith("@") and len(name) > 1 else None
        if target and target.is_file() and target not in (*seen, path):
            out.append(load(target, (*seen, path)))
        else:
            out.append(line)
    return "\n".join(out)


def check(root, config):
    """[(severity, rule name, file, problem)]"""
    problems = []
    for name in config.get("files", []):
        path = Path(root) / name
        if not path.is_file():
            problems.append(("critical", "file exists", name, "file is missing"))
            continue
        text = load(path)
        for rule in config.get("rules", []):
            severity = rule.get("severity", "critical")
            if "require" in rule and not re.search(rule["require"], text, re.I):
                problems.append((severity, rule["name"], name, "rule is missing"))
            if "forbid" in rule and re.search(rule["forbid"], text, re.I):
                problems.append((severity, rule["name"], name, "forbidden text is present"))
    return problems
