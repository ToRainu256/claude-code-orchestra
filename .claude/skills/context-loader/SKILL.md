---
name: context-loader
description: ALWAYS activate this skill at the start of every task. Resolves the read plan (state, progress, design) plus the index of path-scoped rules in .claude/rules/, so only the rules relevant to the files at hand are read.
---

# Context Loader Skill

## Purpose

Load canonical shared context from `.claude/` plus project-owned design
documentation so every agent runtime uses the same source files, and index the
path-scoped rules in `.claude/rules/` so each is read only when a file it
governs is at hand — not all of them on every task.

## When to Activate

**ALWAYS** - This skill must run at the beginning of every task to load project context.

## Workflow

### Step 1: Resolve the Read Plan

Run `load_context.py` to get a deterministic read order instead of a
hand-maintained file list, so the plan never drifts from what actually exists
on disk:

```bash
python3 .claude/skills/context-loader/load_context.py [--task-libraries name,name]
```

Pass `--task-libraries` (comma-separated) when the task names specific
libraries; the script matches them against `.claude/docs/libraries/` and folds
any hits into the read order.

The JSON reports `{ok, read_order, rules, state, design, progress, libraries,
missing, unreadable, warnings}`. `read_order` is the exact ordered list of
repo-relative paths to read, in this order:

1. any **unscoped** rule file — one with no `paths:` frontmatter, or whose
   frontmatter the script could not read with certainty. The shipped rules are
   all path-scoped, so this is normally empty;
2. `.claude/STATE.md` — the active main agent and current working blocks;
3. `PROGRESS.md` — the rolling record of the latest five checkpoints, and the
   session-to-session continuity `/feature` reads first;
4. `.claude/docs/DESIGN.md` — architecture decisions and constraints;
5. any matched library docs.

Path-scoped rules are **not** in `read_order`. They are listed in `rules.index`
as `{file, title, paths, scoped, error}`, where `file` is relative to
`rules.dir` (`.claude/rules/`) and `paths` holds the glob patterns the rule
governs. `rules.unscoped` and `rules.unreadable` name the rest; `rules.files`
lists every rule that exists.

### Step 2: Read Everything in `read_order`, Then Surface Gaps

Read each path in `read_order`. Do not read the rules in `rules.index` up
front.

Before editing or reviewing a file, read each `rules.index` entry whose `paths`
match it. Claude Code loads matching rules automatically; other runtimes such as
Codex must read them themselves. When delegating, name the matching rules under
Inputs.

Then check the rest of the report:

- **`missing`** — canonical files that do not exist at all (e.g.
  `.claude/docs/DESIGN.md`, `PROGRESS.md`). Report these; do not silently
  proceed as if they were empty.
- **`unreadable`** — files that *do* exist but could not be read or decoded
  (a rule file included; that alone does not change the exit code). This is a
  filesystem or encoding problem, not an un-bootstrapped repository: do not
  respond by suggesting `/init`.
- **`warnings`** — a rule is treated as unscoped and named here when its
  frontmatter is unterminated, is not YAML the script is certain about, or
  gives `paths` no pattern (`paths:` left empty, `null`, `~`, `[]`). Claude
  Code loads a rule at every launch when its frontmatter YAML is invalid or
  `paths` is empty, and the script has no YAML parser, so it errs towards
  "unscoped": an unquoted pattern that starts with a YAML indicator
  (`- **/*.py` is an alias reference), a tab, a control or line-separator
  character, a BOM or blank line before the opening `---`, a duplicate key,
  or nesting deeper than one level are all reported. Fix the frontmatter; the
  shape `scripts/check.sh` requires (`paths:` then `  - "<glob>"` lines) is
  always read as scoped. `design.placeholder` is tri-state: `true` means
  `.claude/docs/DESIGN.md` is absent or still the uninitialised `/init`
  template (its "Background & Purpose" section is empty), `false` means real
  prose, and `null` means the marker heading is gone so the question cannot be
  answered. `progress.entries: 0` means `PROGRESS.md` exists but holds no
  checkpoint entry.
- **`libraries.matched`** vs **`libraries.files`** — `matched` is what
  `read_order` included for the current task; `files` is every doc that
  exists. If a library relevant to the task isn't in `files` at all, its
  documentation simply doesn't exist yet.

Exit code 2 means the `.claude/rules/` directory is missing, or
`.claude/STATE.md` is missing or unreadable — treat this as a hard stop, not a
warning. A rules directory (or a subdirectory of it) that exists but cannot be
listed does not change the exit code: it is reported in `warnings`, and the
index is then incomplete, so resolve it before relying on the index.

### Step 3: Route the Task Before Touching It

AGENTS.md `## Routing Policy` applies from here on: the
default is to delegate, and working alone is the exception. Before the first
`Read`, `Grep`, or `Edit` of the actual task, decide the route out loud:

1. Does the whole task fall on the **Self-Handle List** (answer from loaded
   context · one known file, ~20 lines or fewer · a named gate or a
   skill-bundled lead script · user interaction)? If yes, do it directly.
2. Otherwise name the route from the Routing Policy — `general-purpose-standard`,
   `general-purpose-deep`, `codex-debugger`, Codex, `fable-advisor` — or the
   skill that owns the workflow, and delegate with all six elements of the
   Subagent Prompt Contract.
3. Split independent units and launch them **in one message** so they run in
   parallel.

Deciding the route after investigating is the anti-pattern the policy names: the
investigation was itself the delegable work. When both routes look defensible,
delegate.

### Step 4: Execute or Delegate the Task

With the loaded context, execute the route chosen in Step 3, following:
- The `rules.index` rules that match the files being touched
- Design decisions from DESIGN.md
- Library constraints from docs

If the work was delegated, verification stays here: run the acceptance checks
and inspect the diff before reporting the result as done.

## Key Rules

The always-loaded contract is root `AGENTS.md`; the detailed rules live in the
files `rules.index` enumerates. Restating either here would be a hand-maintained
duplicate of authoritative content, which is the drift this script exists to
prevent. A rule applies to the files its `paths` match — read it when you reach
such a file, not before.

## Output

After loading context, briefly confirm to the user per AGENTS.md
`## Language Protocol`:

- that `.claude/STATE.md` was read, how many rules `rules.index` lists, and
  which unscoped rules (if any) were read — path-scoped rules are indexed, not
  read, at this point;
- the `missing`, `unreadable`, and `warnings` arrays **quoted verbatim** from the
  JSON — not paraphrased, not summarised as "no issues";
- `design.placeholder` and `progress.entries` as reported;
- **the route chosen in Step 3** — the subagent, Codex, or skill that will do
  the work, or, when handling it directly, which Self-Handle List item applies;
- ready to execute the task.
