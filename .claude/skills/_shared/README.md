# _shared/ — Bundled Runtime for Skills

`_shared/` is **NOT a skill** — it is a bundled runtime library of deterministic
helpers. Skills must never invoke other skills, but **MAY** depend on `_shared/`
scripts and format documents.

## Automation Boundary

Skills are markdown because most of what they describe is judgment. Scripts
exist because some of what they describe is not. The split is deliberate:

| Belongs in a script | Stays in `SKILL.md` |
|---------------------|---------------------|
| Deriving names, slugs, and artifact paths | Deciding the mode, route, or priority |
| Reading, writing, and validating document structure | Writing briefs, reports, and prose |
| Invoking external processes | Composing the prompt *content* |
| Collecting inventories and running quality gates | Interpreting the results |

The test: **if a step has exactly one correct output for a given input, it is a
script.** Everything else stays markdown, where an agent can reason about it.

Scripting a judgment step makes the skill rigid and wrong in new situations.
Leaving a mechanical step in prose makes it silently inconsistent — two phases
derive different slugs, a required section is quietly omitted, an error is
swallowed. Both failure modes are worse than the split.

## Contents

| File | Description |
|------|-------------|
| `work-log-format.md` | Canonical work-log template for Agent Teams teammates (format doc, not a script). |
| `workspace.py` | Resolve, create, and verify a skill's slug, team name, and artifact paths. Single source of truth for cross-phase naming. |
| `codex_consult.py` | Invoke the Codex CLI safely: prompt from `--prompt-file`, stdin, or the label's default path; stdin closed; prompt, stdout, and stderr captured to `.claude/logs/codex/` under a collision-free stem; `--sandbox` defaults to the project's own `danger-full-access` and is always sent explicitly; full diagnostics as JSON. |
| `models.json` | The model manifest: the single source of truth for the main-agent model, the default subagent model, each agent's model, and the Codex model and reasoning effort (data, not a script). |
| `models.py` | Read, edit, render, and check the model manifest. `get` / `set` one key; `apply` rewrites the generated copies (agent frontmatter, the model keys of `.claude/settings.json` and `.codex/config.toml`) all-or-nothing, advancing a project-owned key only when it is absent or a value the template once shipped; `check` reports drift and writes nothing, and `check --strict` (the template's own gate) also fails on a value the manifest does not name, a skipped file, or a local override. A refused layout is exit `2` and a failed write exit `3`, so callers tell them apart by the code; an interrupt restores what was written and ends the process with the signal. Findings are repeated one per line on stderr for shell callers. |
| `models_lint.py` | The template's gate that a model is named in the manifest and nowhere else. Scans every file git tracks or would add (the project root must be the top level of a git work tree) and fails with exit `2` on a model ID, a versioned model name, a bare model-family word, a retired role name, a symlink to something unscanned, or a file that is not text, outside the reasoned exemptions listed in the script. A line excused by its inline marker is reported under `allowed`, and the set the template may contain is pinned by a test. Read-only; imports `models.py` for the shared constants. Run by `scripts/check.sh` in the template only. |
| `cli_consult.py` | Invoke a peer CLI agent (Claude Code, Antigravity) as a subagent under the same contract, unrestricted unless `--read-only`. Cross-CLI rules: root `AGENTS.md`. |
| `edit_provenance.py` | Snapshot the repository's dirty set before a delegated run and diff it afterwards, so the consult wrappers can report the files the callee actually created, changed, or deleted — committed work included, pre-existing dirt excluded. |
| `validate_doc.py` | Validate a markdown document (work log, lib doc, plan, brief, diagnosis, guide, checkpoint summary, PROGRESS, spike/bug report) against a named `## ` section contract; `--expect-files N` makes "nobody wrote one" a failure. |
| `append_state_block.py` | Typed writers for `.claude/STATE.md`: `--type feature\|bug-fix\|project` appends a `## Current …` work block, `--type repository-identity` replaces the `## Repository Identity` body `/init` owns. Writer Safety Contract. |
| `update_design.py` | Typed writers for `.claude/docs/DESIGN.md`: rows for Key Decisions, requirements, NFRs, tech choices, and agent roles, plus named section appends. Idempotent; `--require-change` makes a `no-op` exit `2`. Writer Safety Contract. |
| `gather_diff.py` | Collect the review scope of a change — changed files, the full patch, and a lint snapshot of the changed Python files. Includes uncommitted work; an empty scope is `scope_empty: true` + exit `2`, never a clean review. |
| `run_tests.py` | Run one test target and compare the observed outcome against `--expect fail\|pass`, so the TDD Red/Green invariant is an exit code. Distinguishes `failed` from `collection_error` and `no_tests_collected`. |
| `verify_delegation.py` | Collect Guardrail evidence about a delegated run's diff (deletions, placeholders, weakened tests, out-of-scope files). Reports; never accepts — `verdict` is always `needs-review`. |
| `verify.sh` | Run the configured quality gates (ruff check, ruff format, ty, pytest) and report one JSON summary. A failed gate is exit `2`; "no gate could run" is a failure unless `--allow-no-gates`. |

## Shared Script Contract

Every script in `_shared/` follows these conventions, and skill-bundled helpers
follow them too, so callers can handle all of them identically:

- **Exactly one JSON object on stdout** — on every error path without
  exception, including argument errors, which are reported as JSON rather than
  as `argparse` usage text on stderr; and on the success path of every helper
  whose result the caller consumes. Long output goes to a file whose path is
  reported inside that JSON. (`checkpoint.py` is the one helper whose success
  path prints a human-readable report instead: it generates files, and the
  report says what it wrote.)
- **`--project-root DIR`** on every bundled helper, **shell included**, to
  relocate the repository root so the script can be exercised against a fixture
  directory without touching the real project. Every path the script touches
  honours it; no module-level constant may bake in a directory. There is no
  `.sh` carve-out: the old exemption said `gather_diff.sh` and `repro.sh`
  "resolve the root from their own location", but `verify.sh` was shell too and
  accepted the flag, so the carve-out was an omission dressed as a rationale —
  and because no test could invoke those two against a fixture, three real
  defects (invalid JSON on a quoted argument, an empty review scope reported as
  a clean review, and a parsed-then-ignored `--bisect-good`) stayed invisible.
  Both are now `.py`; `verify.sh` is the only remaining shell helper and answers
  `--help` with exit `0` like the rest.
- **`"ok"` on every payload, success included.** Every JSON object on stdout
  carries a top-level boolean `ok`. Without it a caller that branches on
  `payload.ok` reads `None` from a *successful* run and reports success as
  failure — the most likely caller bug in the runtime, and one that five
  scripts used to invite by reporting only `overall`, `issues`, or a bare
  result field.
- **Errors are never swallowed.** A failure surfaces as a JSON field *and* a
  non-zero exit code. Silence always means success.
- **Every filesystem write is guarded.** `mkdir`, `write_text`, and
  `os.replace` are wrapped; an `OSError` becomes `{"ok": false, "error": …}`
  with exit `3`, never a traceback. An unwritable log directory used to print a
  `NotADirectoryError` with *no JSON at all* and exit `1` — which this table
  reads as "bad arguments", sending the caller to fix its own command line.
- **Verified success path.** A script that writes a document or a captured
  response re-reads it and checks it before reporting `ok: true`, and the
  payload says so (`response_verified`, or the named validation the writers
  run). Otherwise a structurally broken document is reported as a success and
  discovered a phase later, after other artifacts were derived from it —
  "Codex answered" and "we saved the answer" are two different claims.
- **Re-run safety.** Running a script twice with the same input must not
  duplicate content; the payload reports `result: applied | no-op | preview`,
  and a log-file name that already exists is never overwritten. Without this,
  re-running a phase after an interruption silently doubles user-owned content
  or destroys a parallel run's evidence.
- **`--now ISO8601`** on every script whose output embeds a date or a
  timestamp, defaulting to the real clock, parsed with
  `datetime.fromisoformat`, unparseable → exit `1`. The clock is read **once
  per run**, so a filename cannot disagree with the header inside it. Without an
  injected clock, timestamped output is untestable and time-derived dedup keys
  cannot be exercised at all. One documented exception:
  `update-lib-docs/lib_inventory.py` keeps `--today YYYY-MM-DD`, because it
  stamps nothing — the date is only compared against a doc's `Last Updated`
  for staleness — and that strict format is pinned by its tests. The exception
  is written down here on purpose; an undocumented carve-out is what the
  `--project-root` clause above is about.
- **`"artifacts": [...]`** — repo-relative POSIX paths of every file the run
  created or modified, `[]` when none. Additive: the domain-specific field
  (`response_file`, `preview_file`, `diff_file`, `log_file`, …) stays as it is
  and keeps its current absolute-or-relative form; `artifacts` is the one
  uniform answer to "which file did you just change?", which on the `--apply`
  path used to be unanswerable from the JSON. A caller cannot log, diff, or
  roll back what it cannot name.
- **Shared exit-code vocabulary**:

  | Code | Meaning |
  |------|---------|
  | `0` | ok / preview / no-op |
  | `1` | bad arguments or unreadable input |
  | `2` | contract violation — missing artifact, invalid structure, missing required section, a failed quality gate, or a violated `--expect-*` expectation |
  | `3` | external failure — subprocess failed or timed out, write failure, concurrent modification |

- **Graceful degradation**: an absent optional path is reported as `null` or an
  empty list and stays exit `0`. Only genuinely broken states are errors.
- **Empty is not success.** "Nothing found" is either an explicit expectation
  failure (`--expect-files`, `--expect fail|pass`, `scope_empty`) or a distinctly
  named state in the payload. It is never a silent exit `0` that reads as "all
  clear" — that single pattern produced a review of nothing reported as a clean
  review, and a validator that passed because no file existed to validate.
- **Standard library only.** No third-party imports, so the scripts run wherever
  `python3` does. A sibling module inside `_shared/` is not a third-party
  dependency and is allowed: Python puts a script's own directory on
  `sys.path`, so the portability this clause protects is unaffected, and the
  alternative — copying a helper into both consult wrappers — is exactly the
  drift the bundled runtime exists to prevent. The sibling must still satisfy
  every other clause here, so it cannot become a back door for an unchecked
  helper.

### Carve-outs

Exactly two clauses have a documented exception:

| Clause | Exception | Why |
|--------|-----------|-----|
| Exactly one JSON object on stdout | `checkpointing/checkpoint.py`'s success path prints a human-readable report | It generates files, and the report says what it wrote. `--json` gives callers the machine-readable form. |
| Injectable clock `--now ISO8601` | `update-lib-docs/lib_inventory.py` keeps `--today YYYY-MM-DD` | It stamps nothing; the date is an *input* it compares against, and the strict format is pinned by its tests. |

**A third carve-out requires a `TEMPLATE_DESIGN_LOG.md` entry**, in the same
commit, naming the clause, the script, and the failure mode the exception does
not reintroduce. This is not ceremony: the `--project-root` exemption for the two
shell scripts was justified in this file by a rationale that was simply untrue of
a sibling shell script, and that undocumented-in-substance carve-out is what kept
three real defects — invalid JSON output, a `bash -c` with no timeout, and a
documented-but-dead flag — untestable and therefore invisible for as long as it
stood. An exception argued in a commit message is forgotten; one argued in the
design log is reviewable.

### What is machine-enforced

`tests/test_shared_script_contract.py` discovers every `.py` and `.sh` helper
under `.claude/skills/` by `rglob` and enforces: the module docstring's `Usage:`
and `Exit codes:`, `--help` exit `0` documenting `--project-root`, one JSON
object with `ok: false` and exit `1` on an unknown flag, one JSON object with a
boolean `ok` that agrees with the exit code on a real invocation, no traceback,
documented exit codes inside the shared vocabulary, `artifacts` present in any
script that creates files, `--now` on any script that reads the clock (exactly
one reading), stdlib-only imports, no bare `except:` / `shell=True` /
`2>/dev/null`, and `codex exec` only through the wrapper. Every script must
also register a success invocation there or name the test file that covers its
success path.

Three clauses stay prose because a generic test of them would pass vacuously:
the *verified success path*, *re-run safety*, and *graceful degradation* are
asserted in each script's own test file, where the input that makes them
meaningful exists. The rule for adding a clause here is that it must be able to
fail: a field named like a guarantee that never carries one is worse than no
field at all.

## Writer Safety Contract

`append_state_block.py`, `update_design.py`, `checkpointing/checkpoint.py`
(root `PROGRESS.md` and the `## Progress Tracker` link),
`checkpointing/refresh_guard.py --mode apply` (compacted `.claude/STATE.md`),
and `catchup/write_guide.py` (root `GUIDE.md`) mutate documents that the user
owns, so they add four guarantees on top of the shared contract:

- **Structured input from a file, never prose from argv.** `--input <file>` holds
  typed JSON for `append_state_block.py`, `update_design.py`, and
  `write_guide.py`; `checkpoint.py` takes the agent-written summary as
  `--summary-file` and validates it against the `checkpoint-summary` contract
  before embedding it; `refresh_guard.py` applies the candidate it composed.
- **Dry-run by default**: without `--apply`, produces a preview file under
  `.claude/logs/` and changes nothing.
- **Atomic replace** on `--apply`: writes to a temp file in the same directory,
  validates the *composed result*, then `os.replace()` over the original. The
  validation is not optional: a writer that replaced first and validated never
  published a malformed table and reported `ok: true`.
- **Concurrent-modification guard**: the content hash is checked before
  replacing; if the file changed since load, the script exits without writing.

Writing a user-owned document by hand with Edit/Write instead of through one of
these writers skips all four guarantees at once. That is why the destructive
steps of `/checkpointing` and `/catchup` are scripts now rather than prose plus
an approval prompt.

## Delegation Tool Reference

Root `AGENTS.md` states the rules a caller is bound by (`## Cross-CLI Subagent
Invocation`, `## Guardrails (Completion Verification)`). It is loaded in full at
every session start, so the reference detail those rules rely on lives here and
in each tool's `--help`: flags, payload fields, exit codes, and the reasons
behind them.

### Consult wrappers (`cli_consult.py`, `codex_consult.py`)

Both wrappers share one contract: the prompt arrives via `--prompt-file` or
`--prompt-stdin` and is passed as a single argv element (no shell), stdin is
closed, the call has a timeout (`--timeout`, default 900 s for `cli_consult.py`),
and the prompt, stdout, and stderr are captured under `.claude/logs/<cli>/`. A
hand-written invocation reintroduces the four failure modes this removes: an
open stdin blocks on EOF (observed as multi-minute hangs in background shells),
redirected-away stderr makes a crashed CLI look like an empty answer, a prompt
containing quotes breaks the shell command, and a stalled call has no deadline.

| Payload field | Meaning |
|---------------|---------|
| `ok`, `exit_code`, `error` | Whether the callee exited `0` and its output was saved and verified; never a statement about the quality of the work |
| `cli` (`cli_consult.py`), `model` | The callee and the model it ran on |
| `sandbox` (`codex_consult.py`), `write_access` | The access that was granted, as sent on the command line |
| `caller`, `label` | Who asked (`--caller` or `ORCHESTRA_CALLER`) and for what (`--label`) |
| `edits` | Files the callee created, changed, or deleted, committed work included; work already uncommitted when the call started is excluded, so it is never misattributed |
| `session_id` (`cli_consult.py --cli claude`) | Pass to `--resume` to continue the same session |
| `timed_out`, `duration_sec` | Whether the deadline fired, and the wall-clock time |
| `prompt_file`, `response_file`, `stderr_file` | Captured prompt, full response, and stderr (non-null whenever the callee wrote to it) |
| `response_verified`, `response_chars`, `response_head` | The saved response was re-read; its size; a ~400-character preview only |
| `artifacts`, `warning` | Log files this run wrote; a non-fatal note (`codex_consult.py`) |

| Exit code | Meaning |
|-----------|---------|
| `0` | The callee exited `0`, reported no error, and its output was saved and verified |
| `1` | Bad arguments: missing or duplicate prompt source, unreadable prompt file, rejected passthrough argument, a flag the chosen CLI does not support, or no model to use (Codex) |
| `2` | The callee CLI is not on `PATH`. For Codex this is "Codex unavailable": substitute per `.claude/rules/codex-delegation.md` |
| `3` | The callee failed, reported an error, or timed out, or a log file could not be written |

Access is always sent explicitly, so what was granted is readable in the command
rather than inherited from a config file. `--cli-arg` refuses the callee's
permission, approval, allowed/disallowed-tools and sandbox flags, so a
passthrough argument cannot replace the access flag the wrapper sends. It can still narrow what the callee does in
other ways (`--cli-arg=--tools --cli-arg Read` limits a Claude Code peer to one
tool), which is not the same as the read-only opt-in:

| Callee | Default (unrestricted) | Read-only opt-in |
|--------|------------------------|------------------|
| Claude Code | `--permission-mode bypassPermissions` | `cli_consult.py --read-only` → `--permission-mode plan` |
| Codex | `codex_consult.py` default `--sandbox danger-full-access` | `--sandbox read-only` (or `workspace-write` for a middle ground) |
| Antigravity | Headless mode auto-approves every tool call; nothing to pass | Not supported: `--read-only` is refused rather than accepted and ignored |

Other flags:

- `--model`: Codex defaults to `$CODEX_MODEL` when it is set, else `codex.model`
  from the project's `.claude/models.local.json`, else `codex.model` in
  `models.json`; omitting it for a peer CLI keeps that CLI's own default.
- `--cli-arg ARG` (`cli_consult.py`, repeatable) forwards one native argument. A
  value that starts with `-` must use the `=` form, which is what argparse can
  read: `--cli-arg=--max-turns --cli-arg 8`.

A wrapper call that runs through Claude Code's Bash tool is appended to
`.claude/logs/cli-tools.jsonl` by the `log-cli-tools.py` hook with `caller`,
`label`, `access`, and `edits`, provided the command line names its prompt
source (`--prompt-file` or `--prompt-stdin`). A `codex_consult.py` call that
passes only `--label` and relies on the default prompt path is valid but leaves
no entry, so always pass the prompt source explicitly. The hook fires on Bash
tool calls only, so a wrapper started any other way (a plain terminal, another
runtime, a script the Bash tool did not launch directly) leaves no entry
either. A direct `codex exec` run
through the Bash tool is logged too, but with all four of those fields `null`:
the missing provenance is one reason the wrapper is mandatory.

### `verify_delegation.py`

| Flag | Meaning |
|------|---------|
| `--base REF` | The ref the delegated work started from. Default `HEAD`, which covers uncommitted work; pass the pre-delegation ref when the callee committed |
| `--expect-files PATH` | Repeatable. A path the task was supposed to change |
| `--forbid-outside PATH` | Repeatable. Restricts the change to these paths |
| `--label SLUG` | Names the captured diff under `.claude/logs/delegation/` |

| Payload field | Meaning |
|---------------|---------|
| `ok` | Evidence collection succeeded. Not an accept |
| `verdict` | Always `needs-review`; there is deliberately no `clean` branch |
| `deletions` | Every file with removed non-blank lines. Reported, never actionable alone |
| `placeholders` | Stubs, `TODO` markers, and swallowed exceptions in added lines (Guardrail b2) |
| `weakened_tests` | Deleted test files, removed assertions, added skips (Guardrail b1) |
| `out_of_scope_files`, `missing_expected_files`, `scope_empty` | Violated `--forbid-outside` / `--expect-files` expectations, and an empty diff |
| `changed_files`, `untracked_files`, `unreadable_files` | The scope that was examined |
| `findings_total`, `actionable_total`, `expectations_violated` | Counts behind the exit code |
| `not_automated` | What no heuristic detects: hard-coded return values (Guardrail b3) |
| `diff_file` | The diff of tracked files against `--base`, uncommitted work included. Untracked files appear as a trailing list of paths only (`# untracked files (scanned as additions)`), without their contents: open each new file to review it |

| Exit code | Meaning |
|-----------|---------|
| `0` | Nothing actionable and no violated expectation. Not an accept |
| `1` | Bad arguments, or a `--base` that does not resolve |
| `2` | An actionable finding (`placeholders`, `weakened_tests`) or a violated expectation |
| `3` | git failed or timed out, or the diff could not be written |

Deletions do not drive the exit code. Any removed non-blank line counts as one,
so a real diff almost always has some; letting them decide the exit status made
`2` the routine outcome, and a check that fails routinely teaches callers that
its failure is noise. Exit `0` is not an accept either: the pattern list is
heuristic, a legitimate test deletion exists, and only the agent that wrote the
prompt knows what the task authorised.
