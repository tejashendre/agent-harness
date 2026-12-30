# agent-harness

Three checks for work done by AI coding agents such as Claude Code and Codex. Python standard library only.

| Check | The question it answers |
|---|---|
| `coverage` | Which lines of this folder really reached the agent? |
| `check` | Does every agent's instruction file still carry the rules that matter, and is it small enough to load every session? |
| `archive` | Can old log entries be moved out without losing a word? |

Each one exists because an agent failed in real use.

## Why

I run AI agents every day across more than a dozen projects. On 13 September 2026 an agent told me three times that it had read a whole folder. It had not. After the third claim, 4,159 lines were still unread.

So I had a checker written that reads the session transcript instead of asking the agent. It worked, and it had the same flaw as the agent: it counted what was **requested**, not what **came back**. When I measured 381 of my own session files, 76 of 4,903 file reads had failed and 5 whole-file reads came back cut short, 3,175 lines missing. The first checker could have counted all of those as read.

This version counts a line only when its text appears in a tool result.

| Same session, two files of 100 lines | First checker | This version |
|---|---|---|
| Read was cut off after line 40 | 0 unread | 60 unread |
| Read failed | 0 unread | 100 unread |

## Use it

```bash
pip install git+https://github.com/tejashendre/agent-harness
```

**Prove a folder was read.** With no `--transcript`, the newest Claude Code or Codex session on the machine is used.

```console
$ agent-harness coverage docs
ok  100.0%  architecture.md
GAP  40.0%  runbook.md  unread: 41-100

2 files, 200 non-blank lines, 60 never reached the agent
INCOMPLETE: do not claim this folder was read
```

**Check instruction files.** Claude Code reads `CLAUDE.md` and Codex reads `AGENTS.md`, so a safety rule added to one file protects only one agent. Mine did: a rule keeping agents out of a folder with API keys was in a single file. List the rules in `harness.json` ([example](examples/harness.json)) and run the check in CI:

```bash
agent-harness check .
```

**Archive a log that agents load every session.**

```bash
agent-harness archive AUDIT_LOG.md _ARCHIVE/AUDIT_LOG.md --limit 12000
```

Exit codes: `0` pass, `1` fail, `2` could not measure. "Could not measure" is never reported as a pass.

## How coverage works

```mermaid
flowchart LR
  T[Session transcript] --> R[Tool results only, failed ones dropped]
  F[Files on disk] --> I[Index of every 3 consecutive lines]
  R --> M{Same 3 lines?}
  I --> M
  M -->|yes| S[Lines count as read]
  M -->|no| U[Lines reported as unread]
```

| Decision | Reason | Cost |
|---|---|---|
| Match returned text, do not parse commands | Works the same for `cat`, `sed`, PowerShell, Read tools and MCP servers | Needs the files as they are now. A line edited after it was read shows as unread |
| Require three lines in a row | One search hit is not reading | Files under three lines can match by chance |
| Ignore blank lines | They carry no content | Counts are of non-blank lines |
| Fail when unsure | A false "all read" is the failure being prevented | Long lines cut by a tool show as unread |

## What it does not prove

- That the agent understood or used what it was given. It proves the text arrived.
- Identical text in two files counts for both, so short boilerplate can show a few percent on a file nobody opened.
- Files attached to a prompt, rather than read with a tool, are not counted.
- Transcript formats are not a public contract. A format change would show up as unread lines, not as a false pass.

If you want line coverage with LCOV and HTML reports, Trail of Bits' [agentcov](https://github.com/trailofbits/agentcov) does that. This project is smaller, and pairs coverage with the rule and context checks I need beside it.

## Tests

```bash
python -m unittest discover -s tests
```

21 tests, run on Windows and Linux. I also broke the code on purpose in 14 places to see whether the tests noticed. The first round caught 13, the missing test was added, and all 14 are now caught.

## How it was built

I found the failures, set the requirements and decided what counts as proof. AI agents (Claude Code) wrote the code and tests. It is a personal tool, not a product with outside users.

Tejas Hendre · [tejashendre.com](https://www.tejashendre.com) · [LinkedIn](https://www.linkedin.com/in/tejashendre) · MIT licence
