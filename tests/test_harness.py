import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from agent_harness import budget, cli, coverage, rules


class Case(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.docs = self.root / "docs"
        self.docs.mkdir()

    def write(self, name, lines):
        path = self.docs / name
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return path

    def transcript(self, *results, name="session.jsonl"):
        """Each result is the text a tool returned, or (text, is_error)."""
        path = self.root / name
        with open(path, "w", encoding="utf-8") as handle:
            for item in results:
                text, error = item if isinstance(item, tuple) else (item, False)
                block = {"type": "tool_result", "content": text, "is_error": error}
                handle.write(json.dumps({"message": {"content": [block]}}) + "\n")
        return path

    def unread(self, path, *results):
        return coverage.measure(self.docs, [self.transcript(*results)])[path][1]

    def run_cli(self, *args):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = cli.main([str(a) for a in args])
        return code, out.getvalue()


LINES = [f"line {n} of the document" for n in range(1, 101)]


class Coverage(Case):
    def test_whole_file_returned_is_read(self):
        self.assertEqual(self.unread(self.write("a.md", LINES), "\n".join(LINES)), [])

    def test_line_numbers_added_by_tools_are_ignored(self):
        path = self.write("a.md", LINES)
        for style in ("{:>6}\t{}", "{}→{}", "{}:{}"):
            text = "\n".join(style.format(n, t) for n, t in enumerate(LINES, 1))
            self.assertEqual(self.unread(path, text), [], style)

    def test_a_result_that_was_cut_short_leaves_the_rest_unread(self):
        path = self.write("a.md", LINES)
        cut = "\n".join(LINES[:40] + ["... [50 lines truncated] ..."] + LINES[90:])
        self.assertEqual(self.unread(path, cut), list(range(41, 91)))

    def test_a_failed_read_reads_nothing(self):
        self.assertEqual(len(self.unread(self.write("a.md", LINES), ("\n".join(LINES), True))), 100)

    def test_search_hits_are_not_reading(self):
        self.assertEqual(len(self.unread(self.write("a.md", LINES), f"7:{LINES[6]}\n60:{LINES[59]}")), 100)

    def test_a_file_changed_after_it_was_read_shows_the_new_lines(self):
        path = self.write("a.md", LINES[:50] + ["added later"] + LINES[50:])
        self.assertEqual(self.unread(path, "\n".join(LINES)), [51])

    def test_blank_lines_do_not_matter(self):
        path = self.write("a.md", ["one", "", "", "two", "", "three"])
        self.assertEqual(self.unread(path, "one\ntwo\nthree"), [])

    def test_ranges_run_across_blank_lines(self):
        self.assertEqual(coverage.ranges([1, 4, 9], [1, 4, 6, 9]), "1-4, 9")

    def test_file_shorter_than_a_run(self):
        path = self.write("a.md", ["only line"])
        self.assertEqual(self.unread(path, "something else"), [1])
        self.assertEqual(self.unread(path, "only line"), [])

    def test_subagent_transcripts_add_up(self):
        path = self.write("a.md", LINES)
        parts = [self.transcript("\n".join(LINES[:50]), name="1.jsonl"), self.transcript("\n".join(LINES[50:]), name="2.jsonl")]
        self.assertEqual(coverage.measure(self.docs, parts)[path][1], [])

    def test_codex_transcript(self):
        path = self.write("a.md", LINES)
        session = self.root / "codex.jsonl"
        output = [{"type": "input_text", "text": "\n".join(LINES)}]
        session.write_text(json.dumps({"payload": {"type": "function_call_output", "output": output}}) + "\nnot json\n", encoding="utf-8")
        self.assertEqual(coverage.measure(self.docs, [session])[path][1], [])

    def test_exit_codes(self):
        self.write("a.md", LINES)
        full, part = self.transcript("\n".join(LINES), name="f.jsonl"), self.transcript("\n".join(LINES[:9]), name="p.jsonl")
        self.assertEqual(self.run_cli("coverage", self.docs, "--transcript", full)[0], 0)
        code, out = self.run_cli("coverage", self.docs, "--transcript", part)
        self.assertEqual(code, 1)
        self.assertIn("unread: 10-100", out)
        self.assertEqual(self.run_cli("coverage", self.docs, "--transcript", self.root / "none.jsonl")[0], 2)
        self.assertEqual(self.run_cli("coverage", self.docs, "--transcript", full, "--ext", ".py")[0], 2)


class Rules(Case):
    CONFIG = {"files": ["AGENTS.md", "CLAUDE.md"], "rules": [
        {"name": "secrets", "require": "never commit .*env"},
        {"name": "tone", "require": "plain words", "severity": "low"},
        {"name": "no bypass", "forbid": "skip the tests"}]}

    def files(self, agents, claude):
        (self.root / "AGENTS.md").write_text(agents, encoding="utf-8")
        (self.root / "CLAUDE.md").write_text(claude, encoding="utf-8")

    def test_a_rule_in_one_file_only_is_reported(self):
        self.files("Never commit .env files. Plain words.", "Plain words.")
        self.assertEqual(rules.check(self.root, self.CONFIG), [("critical", "secrets", "CLAUDE.md", "rule is missing")])

    def test_imported_rules_count_and_import_loops_end(self):
        self.files("Never commit .env files. Plain words.\n@CLAUDE.md", "@AGENTS.md")
        self.assertEqual(rules.check(self.root, self.CONFIG), [])

    def test_forbidden_text_and_missing_file(self):
        (self.root / "AGENTS.md").write_text("Never commit .env. Plain words. You may skip the tests.", encoding="utf-8")
        self.assertEqual({(p[1], p[2]) for p in rules.check(self.root, self.CONFIG)}, {("no bypass", "AGENTS.md"), ("file exists", "CLAUDE.md")})

    def test_check_command(self):
        self.assertEqual(self.run_cli("check", self.root)[0], 2)
        self.files("Never commit .env files.", "@AGENTS.md")
        config = {"instructions": self.CONFIG, "budget": {"files": {"AGENTS.md": 1000}}}
        (self.root / "harness.json").write_text(json.dumps(config), encoding="utf-8")
        self.assertEqual(self.run_cli("check", self.root)[0], 0)  # only the low rule is missing
        self.assertEqual(self.run_cli("check", self.root, "--strict")[0], 1)
        config["budget"]["files"]["AGENTS.md"] = 10
        (self.root / "harness.json").write_text(json.dumps(config), encoding="utf-8")
        self.assertEqual(self.run_cli("check", self.root)[0], 1)


class Archive(Case):
    def log(self, days, newline="\n"):
        head = f"# Log{newline}{newline}"
        entries = [f"## 2026-01-{d:02d}{newline}{newline}{'é' * 40} {d}{newline}{newline}" for d in days]
        path = self.root / "LOG.md"
        path.write_bytes((head + "".join(entries)).encode("utf-8"))
        return path, head, entries

    def test_nothing_is_lost_in_either_order(self):
        for days in (range(1, 11), range(10, 0, -1)):
            for newline in ("\n", "\r\n"):
                path, head, entries = self.log(days, newline)
                history = self.root / "old" / "LOG.md"
                history.unlink(missing_ok=True)
                self.assertGreater(budget.archive(path, history, limit=500), 0)
                live, old = path.read_bytes().decode("utf-8"), history.read_bytes().decode("utf-8")
                self.assertTrue(live.startswith(head))
                self.assertLessEqual(len(live.encode("utf-8")), 500)
                self.assertIn("2026-01-10", live)
                self.assertEqual(sorted(budget.split(live)[1] + budget.split(old)[1]), sorted(entries))

    def test_small_log_and_minimum_entries_are_left_alone(self):
        path, _, _ = self.log(range(1, 4))
        before = path.read_bytes()
        self.assertEqual(budget.archive(path, self.root / "h.md", limit=10, keep=3), 0)
        self.assertEqual(path.read_bytes(), before)
        self.assertFalse((self.root / "h.md").exists())

    def test_newest_entries_stay_even_when_they_are_over_the_limit(self):
        path, _, entries = self.log(range(1, 11))
        budget.archive(path, self.root / "h.md", limit=10, keep=3)
        self.assertEqual(budget.split(path.read_bytes().decode("utf-8"))[1], entries[-3:])

    def test_heading_inside_a_code_fence_is_not_an_entry(self):
        self.assertEqual(len(budget.split("# T\n## a\n```\n## not a heading\n```\n## b\n")[1]), 2)

    def test_log_changed_during_the_move_rolls_back(self):
        path, _, _ = self.log(range(1, 11))
        history = self.root / "h.md"
        history.write_bytes(b"earlier\n")
        original = Path.read_bytes
        calls = []

        def racing(self_):
            calls.append(self_)
            if len(calls) == 2:  # another session appends between our read and our check
                with open(self_, "ab") as handle:
                    handle.write(b"## 2026-01-11\n")
            return original(self_)

        Path.read_bytes = racing
        try:
            moved = budget.archive(path, history, limit=500)
        finally:
            Path.read_bytes = original
        self.assertEqual(moved, 0)
        self.assertEqual(history.read_bytes(), b"earlier\n")
        self.assertIn(b"2026-01-11", path.read_bytes())
        self.assertIn(b"2026-01-01", path.read_bytes())


if __name__ == "__main__":
    unittest.main()
