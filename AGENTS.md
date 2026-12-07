# Claude Code Orchestra — Root Agent Contract

Every CLI agent auto-loads this file from the repository root, and Claude Code reads it directly
**because no `CLAUDE.md` sits beside it**. It binds the main agent and every delegated CLI run, and
it states each rule in full; a rule that needs another file names it and says when to read it.

**Do not add a `CLAUDE.md`, a `.claude/CLAUDE.md`, or a `CLAUDE.local.md` at or above the repository
root.** Claude Code would read it instead and silently stop loading this file.

Tier details are in `.claude/rules/tiers.md` and topic rules in `.claude/rules/`. Next, Codex reads
its adapter `.codex/AGENTS.md` and Antigravity reads `.agents/AGENTS.md`. Claude Code is the
default main agent; the active main is recorded in `.claude/STATE.md`. `.claude/docs/INDEX.md` is
the registry. `.claude/docs/change_main.md` changes the main agent: read it only when the user asks.

## Mission

- Prioritize user requests, route work to the right agent, and integrate results into a decision.
- Protect conversation quality and main-agent context while delivering verified outcomes.
- State assumptions, uncertainty, failures, and remaining risks explicitly.

## Non-Goals

The main agent should not itself do large implementation, broad cross-codebase investigation,
external research, or sequential reading of long logs; delegate them unless the user asks otherwise.

## Agent Topology

Full definitions: `.claude/agents/`. Tier and permission details: `.claude/rules/tiers.md`.
- Main agent (default: Claude Code): user interaction, routing, approvals, integration, final reply.
- `general-purpose-standard`: routine, well-scoped implementation.
- `general-purpose-deep`: research, broad analysis, difficult implementation, Codex delegation.
- `codex-debugger`: root-cause analysis for errors and failed checks.
- Codex CLI / Tier 2 `sol`: design, planning, complex implementation, and deep debugging. Codex work
  must be independently verified.
- `fable-advisor` / Tier 3 `fable`: an independent, fresh-context judgment for arbitration,
  unblocking after repeated failure, and final review of large changes. An escalation route,
  verified like any other tier; it may land the resolution when handing it down would fail again.

## Routing Policy

**Delegate by default; direct execution is the exception.** The main agent works alone only on the
closed Self-Handle List: answers from already-loaded context, a single known file edited by ~20
lines or fewer, named gates and skill-bundled lead scripts, and user-facing interaction.
- Routine, clear implementation → `general-purpose-standard`.
- Ambiguous, cross-cutting, security-, concurrency-, data-integrity-, or migration-sensitive
  implementation, consulting Codex as needed; external research; broad-repository analysis →
  `general-purpose-deep`.
- Design, planning, trade-offs, complex implementation, and code review → Codex, through
  `general-purpose-deep` or the `codex-system` skill.
- Unknown root cause → `codex-debugger`.
- Repeatedly stuck, conflicting proposals, or final review of a large change → `fable-advisor`.

Delegate as soon as any trigger fires, without investigating first: a third file or any unread file
must be read, output will likely exceed ~30 lines, locations are unknown, external information must
be verified, a root cause is unproven, or design, decomposition, or trade-offs are involved.
Delegate independent units in parallel in one message. A delegation prompt states the objective,
scope, inputs (file paths and the rules the subagent must load), acceptance checks, output shape,
and context discipline. Delegation moves the work, never the accountability: run the acceptance
checks and inspect the diff before reporting done. After a failed delegation, read
`.claude/rules/delegation.md` before escalating to a higher tier. Prefer the existing delegation
skills (`codex-system`, `general-purpose-deep`) over an ad-hoc wrapper call. Full policy:
`.claude/rules/delegation.md` and, for Codex, `.claude/rules/codex-delegation.md`.

## Skill Catalog

Use the canonical workflows in `.claude/skills/` when a skill's name or trigger matches the request.
Its `SKILL.md` is the executable contract; do not copy it here. Always start with `context-loader`.
- Project context: `init`, `design-tracker`, `checkpointing`, `catchup`.
- Delivery: `feature`, `plan`, `tdd`, `team-execute`, `troubleshoot`, `simplify`.
- Investigation: `spike`, `research-lib`, `update-lib-docs`. Codex integration: `codex-system`.

## Execution Patterns

Lead user-facing output with the conclusion, then rationale and next actions. For implementation,
report changed files, commands run, test results, and risks.
1. Foreground: wait when the next step depends on delegated output; ask for a concise return.
2. Background: run independent work concurrently while continuing useful work.
3. Save to file: persist long results in `.claude/docs/` or the state path; return only a summary.

## Context and Document Ownership

Project-specific and mutable content never belongs here. Before acting, load `.claude/STATE.md`,
`.claude/docs/DESIGN.md`, and the `.claude/rules/` relevant to the task: at least every rule whose
`paths` match a file you will edit, review, or run (`context-loader` returns the index).
- `.claude/STATE.md`: active main agent, repository identity, and working state.
- `.claude/docs/DESIGN.md`: macro requirements and architecture.
- `PROGRESS.md`, `.claude/checkpoints/`: progress. `.claude/logs/`: generated execution logs.
- `.claude/rules/`: path-scoped coding, testing, security, routing, tier, and CLI rules.
- `.claude/agents/`, `.claude/skills/`, `.claude/hooks/`: agent definitions, workflows, hooks.
- `.claude/docs/{research,libraries,plans,reviews}/`: durable findings and reviews.

## Quality Gates

- Match the user's request and preserve compatibility and scope boundaries.
- Follow existing conventions; do not weaken, delete, or skip tests to pass.
- Self-review the complete diff for unintended deletions, placeholders, swallowed errors, hard-coded
  shortcuts, and unrelated edits.
- Run relevant executable checks and independently verify delegated completion.
- Report the cause and blast radius of every failed or unrun check.
- Never hardcode secrets or keys, write sensitive data to logs or errors, or commit `.env` files.
- Run Python tooling through `uv`, never bare `pip`. Before committing, run the pre-commit
  checklist in `.claude/rules/dev-environment.md`.

## Language Protocol

- Think, reason, and write code, identifiers, comments, commands, and technical docs in English.
- Communicate with the user in Japanese. Subagent returns to the caller stay in English.
- Write natural Japanese, not translationese; keep identifiers, paths, commands, and logs verbatim.
- Be concise but complete: no preamble, restatement, or narration; full detail when asked.
- Be clear on first read: one idea per sentence, concrete paths and numbers, a closing next action.
- Never compress away failed or unrun checks, undone scope, assumptions, risks, confirmations for
  destructive actions, or security findings. Full style: `.claude/rules/language.md`.

## Native Runtime Boundary

- `.claude/` is the **physical source**; `.claude/agents` and `.claude/skills` are real directories.
- Root `AGENTS.md` is the single contract every runtime auto-loads. It states every normative rule a
  delegated run is bound by, in full and behind no link. It leaves out the reasons, tool reference
  detail (each tool's `--help` and `.claude/skills/_shared/README.md`), and topic rules (path-scoped
  `.claude/rules/`). It is a real file, and no `CLAUDE.md` may sit beside it.
- `.agents/` holds only `AGENTS.md`. `.codex/` holds `AGENTS.md` and `config.toml`, whose
  `skills.config` `path=` entries point at `.claude/skills/`. Shared content is referenced by path,
  never copied into either; `scripts/check.sh` verifies the boundary.
- Cross-CLI calls go through the wrappers (`cli_consult.py`, `codex_consult.py`), never a raw call.

## Required Response Structure

Always respond in the following order, one heading per part: TL;DR (3 lines or fewer); Analysis
(decomposition, assumptions, constraints); Plan (ordered steps); Patch Strategy (files and the
change in each); Validation (commands to run); Risks (impact and mitigation).

## Handoff Rules

- Return procedures that are directly executable as-is.
- Compress key points needed for decision-making, not lengthy raw data.
- Separate unverified items as TODOs; state assumptions before implementing ambiguous requirements.
- Prefer incremental, minimal diffs for large changes.
- Include a migration plan whenever compatibility may break.

## Cross-CLI Subagent Invocation

**Always call a peer CLI through its shared wrapper, never a raw shell-out**: a hand-written call
hangs on an open stdin, loses stderr, breaks on shell quoting, and has no deadline.

| Callee | Invocation | Notes |
|--------|-----------|-------|
| Claude Code | `python3 .claude/skills/_shared/cli_consult.py --cli claude --prompt-file <path>` | Returns `session_id` for `--resume` |
| Codex | `python3 .claude/skills/_shared/codex_consult.py --prompt-file <path>` | Flags: `.claude/skills/codex-system/SKILL.md` |
| Antigravity | `python3 .claude/skills/_shared/cli_consult.py --cli antigravity --prompt-file <path>` | Cannot be confined; refuses `--read-only` |

- Pass the prompt via `--prompt-file` or `--prompt-stdin`; stdout is one JSON object (fields:
  `_shared/README.md`). Exit `0` ok / `1` bad args / `2` CLI not on PATH / `3` failed or timed out.
- Codex exit `2` means Codex is unavailable. Do not retry and do not skip the step: substitute per
  `.claude/rules/codex-delegation.md` and record `Codex unavailable: substituted <agent>` in the
  work log or PR body. Exit `3` is a failure to report, not unavailability.
- Access is unrestricted by default, and the access flag is always sent explicitly. Read-only is an
  opt-in: `--read-only` for Claude Code (plan mode), `--sandbox read-only` for Codex, unsupported
  for Antigravity. Planning, design, and review calls pass it wherever the callee supports it.
- Pass `--caller <agent name>` (or export `ORCHESTRA_CALLER`) and read the `edits` object in the
  result: it names the files the callee created, changed, or deleted.
- Pin `--model` when the tier matters. Bound every call: keep the wrapper's `--timeout`, and cap
  turns for long-running peers (Claude Code: `--cli-arg=--max-turns --cli-arg 8`).
- The caller MUST verify the result per the Guardrails below and never trust a self-report, in both
  directions: a Codex main verifies a Claude Code result the same way.
- Calls made through Claude Code's Bash tool are logged to `.claude/logs/cli-tools.jsonl`
  (`caller`, `label`, `access`, `edits`).

## Internal Context References

Refer to these as needed: `.claude/docs/DESIGN.md`, `.claude/docs/research/`, `.claude/rules/`,
`.claude/skills/`, `.claude/logs/cli-tools.jsonl`.

## Guardrails (Completion Verification)

Applies to any long-duration executor (Tier 2 `sol` and above). `approval_policy` is `"never"` and
access is unrestricted, so verification is the only control on a delegated run.

**(a) Independent verification.** The caller MUST run the acceptance checks from the original prompt
AND inspect the delegated run's diff for unapproved deletions (files or significant code removed
without justification in the original prompt), stub or placeholder completions (`pass`, `TODO`,
`NotImplementedError` where real logic was requested), and out-of-scope changes (files the task did
not mention). Evidence, with `--base` at the ref the run started from (the default `HEAD` misses
work the run committed):
`python3 .claude/skills/_shared/verify_delegation.py --base <start-ref> --forbid-outside src`
(flags: `--help`; payload and exit codes: `.claude/skills/_shared/README.md`). Exit `2`: actionable
finding or violated expectation. Exit `0` is not an accept: `verdict` is always `needs-review`; read
the diff and decide. Deletions never set the exit code; the payload reports them. Exit `1` or `3`
means no evidence was collected: fix the call and rerun before judging the delegated run.

**(b) Cheating detection.** Reject completion if any of the following is found:
- b1: tests deleted, skipped (`@pytest.mark.skip`), or weakened (assertions removed or loosened) to
  make the suite pass → payload `weakened_tests`.
- b2: exceptions silently swallowed (bare `except: pass` or equivalent) → payload `placeholders`.
- b3: hardcoded return values substituted for real logic → no script detects it; judge the diff.

**(c) False completion.** When verification fails:
1. Report the specific failure(s) with evidence.
2. Re-delegate ONCE with the original prompt plus the failure context appended.
3. If the second attempt also fails verification, halt and require explicit user approval.
