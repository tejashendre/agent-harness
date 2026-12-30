"""Command line: agent-harness coverage | check | archive. Exit 0 = pass, 1 = fail, 2 = cannot tell."""
import argparse
import json
import sys
from pathlib import Path

from . import budget, coverage, rules


def cmd_coverage(args):
    folder = Path(args.folder)
    transcripts = args.transcript or [coverage.newest_transcript()]
    if not folder.is_dir() or not all(t and Path(t).is_file() for t in transcripts):
        print("cannot measure: folder or transcript not found")
        return 2
    result = coverage.measure(folder, transcripts, args.ext or [".md"])
    if not result:
        print("cannot measure: no matching files")
        return 2
    total = unread = 0
    for path, (lines, missing) in result.items():
        total += len(lines)
        unread += len(missing)
        share = 100 * (len(lines) - len(missing)) / len(lines) if lines else 100
        note = f"  unread: {coverage.ranges(missing, lines)}" if missing else ""
        print(f"{'GAP' if missing else 'ok ':3} {share:5.1f}%  {path.relative_to(folder).as_posix()}{note}")
    print(f"\n{len(result)} files, {total} non-blank lines, {unread} never reached the agent")
    print("INCOMPLETE: do not claim this folder was read" if unread else "COMPLETE")
    return 1 if unread else 0


def cmd_check(args):
    root = Path(args.root)
    config_path = root / "harness.json"
    if not config_path.is_file():
        print(f"cannot check: {config_path} not found")
        return 2
    config = json.loads(config_path.read_text(encoding="utf-8"))
    problems = rules.check(root, config.get("instructions", {}))
    for severity, rule, name, problem in problems:
        print(f"{severity.upper():8} {name}: {rule}: {problem}")
    over = budget.check(root, config.get("budget", {}))
    for name, size, limit in over:
        print(f"BUDGET   {name}: {size} bytes, budget {limit}")
    failed = bool(over) or any(args.strict or p[0] == "critical" for p in problems)
    print("FAIL" if failed else "PASS")
    return 1 if failed else 0


def cmd_archive(args):
    moved = budget.archive(args.log, args.history, args.limit, args.keep)
    print(f"moved {moved} bytes to {args.history}" if moved else "nothing moved")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog="agent-harness", description="Checks for work done by AI coding agents.")
    commands = parser.add_subparsers(required=True)

    c = commands.add_parser("coverage", help="which lines really reached the agent")
    c.add_argument("folder")
    c.add_argument("--transcript", action="append", help="session .jsonl; repeat for subagents (default: newest)")
    c.add_argument("--ext", action="append", help="file ending to include, repeatable (default: .md)")
    c.set_defaults(run=cmd_coverage)

    c = commands.add_parser("check", help="instruction rules and startup size, from harness.json")
    c.add_argument("root", nargs="?", default=".")
    c.add_argument("--strict", action="store_true", help="fail on any missing rule, not only critical ones")
    c.set_defaults(run=cmd_check)

    c = commands.add_parser("archive", help="move old log entries out, word for word")
    c.add_argument("log")
    c.add_argument("history")
    c.add_argument("--limit", type=int, default=12000, help="bytes the live log may use (default 12000)")
    c.add_argument("--keep", type=int, default=3, help="entries that always stay (default 3)")
    c.set_defaults(run=cmd_archive)

    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    return args.run(args)


if __name__ == "__main__":
    sys.exit(main())
