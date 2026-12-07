# claude-code-orchestra

![Claude Code Orchestra](./summary.png)

Multi-Agent AI Development Environment

> This repository is a fork of
> [DeL-TaiseiOzaki/claude-code-orchestra](https://github.com/DeL-TaiseiOzaki/claude-code-orchestra).
> The install and update commands below pull from this fork.

```
Claude Code (Orchestrator) ─┬─ general-purpose-standard (Routine Implementation)
                             ├─ general-purpose-deep (Research, Analysis, Difficult Implementation)
                             └─ Codex CLI (Planning & Complex Code)
```

## Quick Start

Confirm that both AI CLIs are installed and authenticated first:

```bash
claude --version && codex --version
```

### New Project

Create a repository with GitHub's **Use this template** button, clone it, then run:

```bash
claude
```

Run `/init` inside Claude Code to detect the project stack and populate the project
identity and design document.

The button copies the whole repository, including the state and design this
repository keeps about its own development. Reset both to the pristine seeds
before running `/init`:

```bash
cp scripts/scaffold/STATE.md .claude/STATE.md
cp scripts/scaffold/DESIGN.md .claude/docs/DESIGN.md
rm -f PROGRESS.md
```

### Existing Project

Run this from the root of an existing Git repository:

```bash
template_dir="$(mktemp -d)"
git clone --depth 1 https://github.com/ToRainu256/claude-code-orchestra.git "$template_dir"
bash "$template_dir/scripts/install.sh" . && rm -rf "$template_dir"
```

The installer preserves project-owned files, including `README.md`, `VERSION`, and
existing `AGENTS.md` / `CLAUDE.md` content. It installs the merged content in
`.claude/STATE.md` and installs the root `AGENTS.md` contract. An existing
`CLAUDE.md` is moved aside to `CLAUDE.md.pre-agents-md.bak`, because Claude Code
reads `AGENTS.md` only when no `CLAUDE.md` shadows it. Template-owned path
conflicts stop the install before changes are made. After reviewing the reported
paths, `--force` can be used to back them up under `.orchestra-backup-*/` and
replace them.

A project with no `.claude/STATE.md` or `.claude/docs/DESIGN.md` receives the
pristine seeds from `scripts/scaffold/`, not the files this repository keeps at
those paths for its own development. Existing ones are never replaced, by the
installer or by any later update; `.claude/STATE.md` may only be appended to,
with the migrated content described above. One exception: an updater from
before this change copies this repository's own file into a project that lacks
either, so replace the updater first (see
[Template Update](#template-update)).

An existing `.claude/settings.json` is never overwritten. When a manual merge is
needed, the installer writes `.claude/settings.orchestra.json`; merge the required
settings and delete the candidate before starting Claude Code. The only keys the
installer advances in it are the model keys of the model manifest (see
[Keeping AI CLIs Up to Date](#keeping-ai-clis-up-to-date)); a value you chose
yourself is kept.

Then start Claude Code and run `/init` inside it:

```bash
claude
```

### Claude Code–only Edition

The [`claude-only`](https://github.com/DeL-TaiseiOzaki/claude-code-orchestra/tree/claude-only)
branch is a variant that does not use Codex CLI or Antigravity: Codex's planning,
design, review, and debugging roles are handled by Claude subagents, so only
`claude` needs to be installed. This edition lives in the upstream repository and
is not maintained in this fork, so the command below installs it from upstream.
Install it into an existing Git repository with:

```bash
template_dir="$(mktemp -d)" && git clone --depth 1 --branch claude-only https://github.com/DeL-TaiseiOzaki/claude-code-orchestra.git "$template_dir" && bash "$template_dir/scripts/install.sh" . && rm -rf "$template_dir"
```

For a new project, run the same command in a freshly initialized repository
(`git init`), then start `claude` and run `/init`.

## Prerequisites

### Claude Code

```bash
npm install -g @anthropic-ai/claude-code
claude login
```

### Codex CLI

```bash
npm install -g @openai/codex
codex login
```

### System Tools

The installer and updater require `git` and standard Unix shell tools. Template
updates additionally require `rsync`.

### Codex Plugin for Claude Code (Optional)

A plugin that lets you use Codex directly from Claude Code. Simplifies code review and task delegation.

```bash
# Run inside Claude Code
/plugin marketplace add openai/codex-plugin-cc
/plugin install codex@openai-codex
/reload-plugins
/codex:setup
```

**Available commands:**
- `/codex:review` — Code review
- `/codex:adversarial-review` — Design challenge review
- `/codex:rescue` — Task delegation
- `/codex:status` / `/codex:result` / `/codex:cancel` — Job management

### Keeping AI CLIs Up to Date

Claude Code and Codex CLI both release frequently — model names, flags, and sandbox semantics drift between minor versions. **Update both before each working session.**

```bash
# Claude Code (built-in self-update)
claude update

# Codex CLI
npm install -g @openai/codex@latest
```

Confirm versions afterward:

```bash
claude --version && codex --version
```

Every model the orchestration uses is set in one file,
`.claude/skills/_shared/models.json`: the main-agent model, the default subagent
model, the model of each agent in `.claude/agents/`, and the Codex model and
reasoning effort. To change one, run
`python3 .claude/skills/_shared/models.py set <key> <value>` and then
`python3 .claude/skills/_shared/models.py apply`, which rewrites the generated
copies: the `model:` line of each agent definition, `model` and
`env.CLAUDE_CODE_SUBAGENT_MODEL` in `.claude/settings.json`, and `model` and
`model_reasoning_effort` in `.codex/config.toml`. Do not edit the copies by
hand. In this template `scripts/check.sh` fails on any copy that differs from
the manifest. In an installed project it fails when a copy still holds a value
the template once shipped (it drifted), but a value the project set itself in
`.claude/settings.json` or `.codex/config.toml` is kept and reported as
`custom`, and the check passes. The Codex wrapper
reads the manifest at run time and passes model and effort explicitly;
`--model` and a `CODEX_MODEL` environment variable still override it per call.

| Role | Manifest key | What it does |
|------|--------------|--------------|
| Main agent | `claude.main` | User interaction, routing, integration |
| Default subagent | `claude.subagent_default` | Any subagent or teammate spawned without an agent type |
| `general-purpose-standard` | `claude.agents.general-purpose-standard` | Routine, well-scoped implementation |
| `general-purpose-deep` | `claude.agents.general-purpose-deep` | Research, large-scale analysis, difficult implementation, design judgment |
| `codex-debugger` | `claude.agents.codex-debugger` | Root-cause analysis through Codex |
| `fable-advisor` | `claude.agents.fable-advisor` | Independent fresh-context judgment (escalation) |
| Codex CLI | `codex.model`, `codex.reasoning_effort` | Design, planning, complex implementation |

This README, like every other document here, names roles and never models: the
current assignment is whatever the manifest says, and
`python3 .claude/skills/_shared/models.py get claude.main` (or any key above)
prints it. In this template `scripts/check.sh` also runs
`.claude/skills/_shared/models_lint.py`, which fails on a model name in any file
git tracks or would add, outside the manifest and a short list of reasoned
exemptions (history, test fixtures, the tools that define the names), so a
model change stays a one-file edit with no stale text left behind.

`scripts/update.sh` runs the same `apply` in an installed project, so a model
change reaches it on its next update. In the two project-owned files a key is
advanced only when it is absent or still holds a value the template once
shipped; a value the project chose itself is kept and reported. To override a
single key, or to opt out with `"manage_native_settings": false`, create
`.claude/models.local.json` in the project.

Peer CLI agents are reached through `.claude/skills/_shared/cli_consult.py`,
which supports Claude Code (`--cli claude`) and Antigravity (`--cli
antigravity`, headless `agy -p`). Gemini CLI support was removed.

## Architecture

The normative orchestration policy, the complete agent/skill overview, and the
CLI-agent contract every runtime auto-loads all live in root `AGENTS.md`;
`.claude/rules/tiers.md` carries the stable tier details.
Claude Code is the initial main agent. If the user asks to promote Codex,
Antigravity, or another runtime, follow `.claude/docs/change_main.md`. The diagram
below is a non-normative overview of the default setup.

```
┌─────────────────────────────────────────────────────────────┐
│       Claude Code (Orchestrator)                            │
│       → Context conservation is top priority                │
│       → Handles user interaction, coordination, concise edits│
│                          │                                  │
│  ┌───────────────────────┼──────────────────────────────┐   │
│  │  Tier 1 — Default     │                              │   │
│  │  ┌────────────────────┴─────────────────────────┐    │   │
│  │  │ general-purpose-standard: routine impl.      │    │   │
│  │  │ general-purpose-deep: research / hard impl.  │    │   │
│  │  │ codex-debugger: error analysis               │    │   │
│  │  └──────────────────────────────────────────────┘    │   │
│  │                       │                              │   │
│  │  ┌────────────────────┴─────────────────────────┐    │   │
│  │  │ Tier 2 — Sol                                 │    │   │
│  │  │ Codex CLI  (model, effort: models.json)      │    │   │
│  │  │ → Design, planning, complex code, debugging  │    │   │
│  │  └──────────────────────────────────────────────┘    │   │
│  │                       │                              │   │
│  │  ┌────────────────────┴─────────────────────────┐    │   │
│  │  │ Tier 3 — Fable  (independent judgment)       │    │   │
│  │  │ → Arbitration, stuck problems, final review  │    │   │
│  │  │ → May land the resolution; notes to reviews/ │    │   │
│  │  └──────────────────────────────────────────────┘    │   │
│  └──────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────┘
```

### Context Management (Important)

Use the routing policy and execution patterns in `AGENTS.md`.
Product-specific delegation mechanics remain in `.claude/rules/` and the
corresponding canonical agent or skill definitions.

The posture is **delegation-first**: `.claude/rules/delegation.md` makes direct
execution by the main agent the exception, limited to a closed Self-Handle List,
and names the triggers, route table, and subagent prompt contract that every
skill follows. Delegating moves the work, not the accountability — the caller
still runs the acceptance checks and inspects the diff.

## Directory Structure

`.claude/` is the physical source for the agent runtime: rules, skills, agent
definitions, hooks, project documents, and state. `.agents/` (Antigravity) and
`.codex/` (Codex) are each a runtime's native directory and hold exactly one
thing — that runtime's entry contract. Every shared document lives under
`.claude/` and is referenced by path, never copied. Nothing in the layout is
reached through a symlink.

```
.
├── AGENTS.md                    # Single root contract, auto-loaded by every runtime (at most 200 lines): main-agent mission, routing, catalogs, gates, and the CLI-executor rules
├── README.md
├── PROGRESS.md                  # Generated by the first /checkpointing run; latest 5 summaries
├── LICENSE
├── pyproject.toml               # Python project configuration
├── uv.lock                      # Dependency lock file
├── VERSION                      # Version of this template repository; downstream projects may replace it
│
├── .claude/                     # Main agent runtime (physical source)
│   ├── settings.json            # Claude Code settings; hooks point to .claude/hooks/
│   ├── orchestra-version        # Installed Orchestra version in downstream projects
│   ├── STATE.md                 # Main agent, repository identity, and working state
│   ├── agents/                  # Subagent definitions, auto-discovered by Claude Code
│   ├── skills/                  # Workflow skills and deterministic helpers
│   │   └── _shared/             # Bundled runtime: helpers every skill may depend on
│   ├── hooks/                   # Hook implementations
│   ├── rules/                   # Path-scoped policy (frontmatter `paths:`): delegation, tiers, CLI, coding, testing, security, state
│   ├── docs/                    # INDEX.md registry, change_main.md runbook, design, research, reviews
│   ├── logs/                    # Runtime logs (git-ignored)
│   └── checkpoints/             # Session checkpoints (git-ignored)
│
├── .agents/                     # Antigravity's native directory
│   └── AGENTS.md                # Antigravity adapter: headless behaviour and limits
│
├── .codex/                      # Codex's native directory
│   ├── AGENTS.md                # Codex adapter: model config, sandbox discipline, enabled skills
│   └── config.toml              # Native configuration (never overwritten); skills point to .claude/skills/
│
├── tests/                      # Contract tests for the template's own scripts and docs
│
└── scripts/
    ├── check.sh                # Contract, bootstrap, model, and tier coherence checker
    ├── install.sh              # Conflict-aware installer for existing projects
    ├── update.sh               # Template update script
    ├── scaffold/               # Pristine STATE.md / DESIGN.md seeds a new install receives (never installed as a directory)
    └── rename-roles.py         # Template maintenance only (never installed): the role-rename codemod (check / --apply)
```

Every CLI runtime auto-loads root `AGENTS.md`, and it is the only file loaded at
every session start. It states every *normative* rule a delegated run is bound
by, in full and behind no link: routing, response structure, handoff rules, how
to call another CLI as a subagent, and the completion-verification guardrails.
It deliberately leaves out three things, which is what keeps it at most 200 lines long:

- the **reasons** behind a rule (`TEMPLATE_DESIGN_LOG.md`);
- **tool reference detail** such as flag explanations, JSON payload fields and
  exit-code tables (each tool's `--help` and `.claude/skills/_shared/README.md`);
- **topic rules** (`.claude/rules/`), which are path-scoped: each rule names the
  files it applies to in its `paths:` frontmatter and is loaded when a matching
  file is read, not at launch.

From there each runtime reads its own short adapter (`.codex/AGENTS.md`,
`.agents/AGENTS.md`) only for what is specific to it. No `CLAUDE.md` exists:
Claude Code loads `AGENTS.md` only when none is found.

### Stabilizing Codex Integration

- Use templates from `@.claude/docs/CODEX_HANDOFF_PLAYBOOK.md` to standardize requests to Codex
- `.claude/rules/codex-delegation.md` defines the "Codex-first delegation" policy and exception conditions
- `.codex/config.toml` uses `approval_policy = "never"` to prevent blocking in non-interactive flows, and `sandbox_mode = "danger-full-access"` for unrestricted execution
- The shared wrappers default to the same unrestricted access rather than being quietly stricter than the CLI they wrap, so what an agent may touch does not depend on which path reached it. `--sandbox read-only` (Codex) and `--read-only` (`cli_consult.py`) remain explicit opt-ins for planning and review calls
- Since nothing confines a delegated run, every wrapper call is bracketed by `.claude/skills/_shared/edit_provenance.py` and records the files it created, changed, or deleted — with `caller` and `label` — to `.claude/logs/cli-tools.jsonl`. That log is how you answer "which subagent changed this?"

## Workflow

The main workflow executes two skills in sequence.

```
/feature <feature>   Planning: mode determination → understanding → research & design → plan
    ↓ After user approval (COMPLEX route)
/team-execute        Phase 1: Parallel implementation → Phase 2: Parallel review (Agent Teams)
```

1. **Mode determination**: existing (Codex-direct design) or greenfield (Agent Teams research & design)
2. **`general-purpose-deep` subagent** analyzes the codebase in its own context + **Claude** conducts requirements gathering with the user
3. Existing mode: **Codex** designs, plans, and validates. Greenfield mode: **Agent Teams** — Researcher and Architect (Codex-driven) work in parallel
4. **Claude** integrates research and design, then presents the plan to the user
5. After approval, `/team-execute` runs parallel implementation by module, then parallel review for security, quality, and testing (`--review-only` skips implementation)

## Skills

Each skill is a `SKILL.md` procedure that an agent follows. Steps with exactly
one correct output for a given input — deriving artifact paths, validating
document structure, invoking the Codex CLI, running quality gates — are
delegated to bundled scripts instead of being described in prose, so they cannot
drift between phases or fail silently. Judgment steps stay in markdown. The
boundary and the shared script contract (one JSON object on stdout, a common
exit-code vocabulary, errors never swallowed) are documented in
`.claude/skills/_shared/README.md`.

### Core Workflow

#### `/feature` — Feature Planning & Implementation (unified)

One entry point for feature work, with two modes (merger of the old `/add-feature` and `/start-feature`).

```
/feature user profile editing feature
```

**Modes:**
- **existing** (formerly `/add-feature`) — Codex-first addition to an established codebase: `general-purpose-deep` subagent + Codex scope & impact analysis, then Codex architecture design, implementation plan, and validation
- **greenfield** (formerly `/start-feature`) — large/new feature requiring external research: `general-purpose-deep` subagent codebase analysis, then Agent Teams (Researcher + Architect [Codex]) perform parallel research & design

**Shared complexity-based routing:**
- SIMPLE (1-3 files, <50 LOC) → Direct Codex implementation
- MODERATE (3-5 files) → Codex implementation + `/team-execute --review-only`
- COMPLEX (5+ files) → `/team-execute`

#### `/team-execute` — Parallel Implementation + Review (unified)

Two-phase Agent Teams execution (merger of the old `/team-implement` and `/team-review`). Executes based on the plan approved in `/feature`.

```
/team-execute                 # Phase 1 IMPLEMENT → Phase 2 REVIEW
/team-execute --review-only   # Skip Phase 1; review existing changes
```

**Phase 1 IMPLEMENT:**
- Launches Teammates per module/layer with separated file ownership
- Manages dependencies via shared task list for autonomous coordination
- Each Teammate records a work log to `.claude/logs/agent-teams/` upon completion

**Phase 2 REVIEW (reviewer composition):**
- **Security Reviewer** — Detects security vulnerabilities
- **Quality Reviewer** — Checks code quality & pattern compliance (leveraging Codex)
- **Test Reviewer** — Validates test coverage & quality

#### `/spike` — Technical Investigation & Feasibility Study

A Codex-first, time-boxed technical investigation. Produces a **decision document** (with go/no-go recommendation). Provides decision-making material, not an implementation plan.

```
/spike Should we adopt WebSocket or SSE?
```

**Workflow:**
1. **Claude + Codex** → Frame investigation questions & define constraints
2. **Agent Teams** → Researcher (external research) and Feasibility Analyst (Codex deep analysis) investigate in parallel
3. **Codex** → Synthesize into go/no-go recommendation & produce research report

> After a GO decision, proceed to implementation with `/feature`

### Development

#### `/plan` — Implementation Plan

Breaks down requirements into concrete steps.

```
/plan Add API endpoint
```

**Output:**
- Implementation steps (files, changes, verification methods)
- Dependencies & risks
- Validation criteria

#### `/tdd` — Test-Driven Development

Implements using the Red-Green-Refactor cycle.

```
/tdd user registration feature
```

**Workflow:**
1. Design test cases
2. Write failing tests (Red)
3. Minimal implementation (Green)
4. Refactoring (Refactor)

#### `/simplify` — Code Refactoring

Simplifies code and improves readability.

#### `/troubleshoot` — Error Diagnosis & Fix Planning

Diagnoses errors and creates fix plans through multi-agent coordination centered on Codex.

```
/troubleshoot TypeError: cannot unpack non-iterable NoneType object
```

**Workflow:**
1. **`general-purpose-deep` subagent + Codex** → Error reproduction & context collection
2. **Agent Teams** → Root Cause Analyst (Codex-driven) and Impact Investigator (Codex-assisted) diagnose in parallel
3. **Claude + Codex** → Fix plan integration & user approval

### Agent Delegation

#### `/codex-system` — Codex CLI Integration

Used for design decisions, debugging, and trade-off analysis.

**Trigger examples:**
- "How should this be designed?" "How should I implement this?"
- "Why isn't this working?" "I'm getting an error"
- "Which is better?" "Compare these options"

### Documentation

#### `/design-tracker` — Design Decision Tracking

Detects design decisions during conversation and structurally updates the relevant section of `.claude/docs/DESIGN.md` (機能要件 / 非機能要件 / アーキテクチャ / 技術選定 / 制約 / Key Decisions). Activates proactively and also on explicit requests ("record this", "update DESIGN").

#### `/research-lib` — Library Research

Investigates a library and generates comprehensive documentation in `.claude/docs/libraries/`.

```
/research-lib httpx
```

#### `/update-lib-docs` — Update Library Documentation

Updates existing documentation in `.claude/docs/libraries/` with the latest information.

### Session Management

#### `/checkpointing` — Session Persistence

Records session activity into `.claude/checkpoints/`, regenerates the rolling
`PROGRESS.md`, and compacts stale working blocks in `.claude/STATE.md` while
preserving the main-agent selection, repository identity, and progress link.

```bash
/checkpointing                    # Full recording + pattern discovery
/checkpointing --since "2026-02-08"  # Only since a specific date
/checkpointing --compact-only    # Run only the Compact Phase (old /context-refresh)
```

#### `/init` — Project Initialization

Analyzes the project structure, auto-detects tech stack, commands, and
configuration. Populates `.claude/docs/DESIGN.md` and updates only the thin
`## Repository Identity` section in `.claude/STATE.md`.

#### `/catchup` — Onboarding Guide

Scans the repository (git history, AGENTS.md, project rules, skill catalog, DESIGN.md, research & library notes, checkpoints, agent-team logs) and writes a `GUIDE.md` at the repository root so new or returning contributors can understand past work and resume quickly.

```bash
/catchup
```

## Development

### Template Update

Safely applies template updates to your local project.

```bash
# Update to the latest version
./scripts/update.sh

# Update to a specific version
./scripts/update.sh v0.2.0

# Skip confirmation prompt
./scripts/update.sh --yes
```

When upgrading an installation that still uses an updater from v0.3.0 or earlier,
replace the updater itself before the first run. This prevents the old process from
writing its template version to a project-owned root `VERSION`:

```bash
template_dir="$(mktemp -d)"
git clone --depth 1 https://github.com/ToRainu256/claude-code-orchestra.git "$template_dir"
cp "$template_dir/scripts/install.sh" "$template_dir/scripts/update.sh" scripts/
chmod +x scripts/install.sh scripts/update.sh
rm -rf "$template_dir"
./scripts/update.sh
```

**How it works:**
- `AGENTS.md` (the root contract) is replaced with the template version. A
  pre-2.0 `CLAUDE.md` symlink is removed, and a real `CLAUDE.md` is moved to
  `CLAUDE.md.pre-agents-md.bak` so it cannot shadow `AGENTS.md`.
- `.claude/STATE.md`, project design/research, logs, and checkpoints are
  preserved. Legacy 2/3-zone `AGENTS.md` or `CLAUDE.md` state is migrated into
  `.claude/STATE.md` before the bootstrap is replaced.
- A missing `.claude/STATE.md` or `.claude/docs/DESIGN.md` is seeded from
  `scripts/scaffold/`. An updater from before the scaffold existed copies the
  template's own file instead, so a project that lacks either and still has
  such an updater should replace the updater first (the recipe above).
- Only template-owned runtime subdirectories are atomically synced. Legacy
  runtime paths under `.agents/` and `.codex/` are removed.
- Real legacy `.agents/{docs,logs,checkpoints}` data and `.agents/STATE.md` are
  moved to `.claude/`; collisions are backed up before missing files are merged.
- Known legacy `.agents/hooks/` and `.agents/logs/` references in Claude
  settings are migrated to `.claude/`; other settings differences still require
  manual review.
- `.claude/settings.json` and `.codex/config.toml` are never overwritten; both only show a diff (manual merge required). The one exception is the model keys of the model manifest: the update advances them with `models.py apply`, keeps any value the project chose itself, and changes nothing at all when a file's layout is not one it can edit safely (it says which line to fix)
- The update that first delivers the model manifest is still run by the previous `scripts/update.sh`, which has no apply step: run the update a second time (or `python3 .claude/skills/_shared/models.py apply`) to advance the model keys. Until then `scripts/check.sh` reports the drift
- The installed template version is stored in `.claude/orchestra-version`; a downstream project's root `VERSION` is never modified
- If the update modifies `scripts/update.sh` itself (e.g. a new version adds
  template directories such as `.claude/rules/`), **run `./scripts/update.sh` a second
  time** — the first run still uses the old script's sync list. Newer scripts
  print a reminder when this applies (updating from v0.2.0 does not, so run
  twice when upgrading to v0.3.0)

#### Upgrading to 1.1.0

1.1.0 moves every model choice into `.claude/skills/_shared/models.json` and
renames two subagent roles after what they do. Their old names ended in a model
family; the routine-implementation role is now
`general-purpose-standard`, and the research / analysis / difficult-implementation
role is `general-purpose-deep`. After the update:

- The old agent definitions are gone and the renamed ones are in place. The
  rename itself has no opt-out. Rename any reference to an old role name in
  files your project owns (`.claude/STATE.md`, `.claude/docs/DESIGN.md`, your
  own prompts and scripts): a delegation to an old name fails, because that
  agent no longer exists.
- The main-agent model and the default subagent model now follow the manifest,
  unless your project had set them itself. If your `scripts/update.sh` predates
  the manifest this happens on the second update run (see above).
- `.claude/settings.json` now carries a `model` key, and a project setting
  outranks each developer's own `/model` default. A developer who wants another
  main model sets it in `.claude/settings.local.json`; a project that does not
  want the key managed puts `{"schema_version": 1, "claude": {"main": null}}`
  in `.claude/models.local.json`, or opts both settings files out with
  `"manage_native_settings": false` there.
- To choose your own models, create `.claude/models.local.json` (see the model
  section above). An override that still uses an old role name as a key is
  refused, and one such key blocks the whole apply: no model is written
  anywhere, the agent definitions keep the template's models, and the rest of
  your override is not in effect. The message names the key; rename it (for
  example `"general-purpose-deep"` in place of the old deep-role name) and run
  `python3 .claude/skills/_shared/models.py apply`.

The full release note, with the old → new name table, is in
[`TEMPLATE_DESIGN_LOG.md`](TEMPLATE_DESIGN_LOG.md#110-2026-11-18).

#### Upgrading to 1.2.0

1.2.0 cuts what every session loads at launch. Before, Claude Code loaded 1,263
lines of template text at launch (`AGENTS.md` 382 + 881 lines of rules), and
`context-loader` then read the same 881 rule lines again on the first task:
about 2,100 lines per session including that re-read. Now root `AGENTS.md` is
at most 200 lines and every rule in `.claude/rules/` is path-scoped: it carries a
`paths:` frontmatter and is loaded when a matching file is read instead of at
every session start. No shipped rule was removed and no path changed. The only
manual step applies to a project that added its own files under
`.claude/rules/` (third item below). After the update:

- `AGENTS.md` is the only template text loaded at launch. A session that cannot
  read it directly now starts with no template instructions at all, where it
  used to get the rules. Claude Code
  [lists these sessions](https://code.claude.com/docs/en/memory#when-agents-md-support-is-unavailable):
  a version before v2.1.277, the built-in plugin that reads `AGENTS.md` disabled
  through `/plugin`, and, in some cases, the first session after an upgrade from
  v2.1.276 or earlier (`AGENTS.md` is read from the next session on). Update
  Claude Code and start a new session.
- Every shipped rule now has this shape, starting at the first byte of the
  file, and `scripts/check.sh` (check "Rules are path-scoped") fails on a rule
  without it:

  ```markdown
  ---
  paths:
    - "src/**/*.py"
  ---
  ```

  A glob is printable ASCII without a double quote or a backslash, and nothing
  may precede the first `---` (a UTF-8 BOM included). The gate accepts this one
  spelling because Claude Code loads a rule at every launch when its
  frontmatter is not valid YAML; `context-loader` reads more spellings, and
  reports any it is not certain about as unscoped, with a warning.

- Do not keep project-specific rules in `.claude/rules/`. The directory is
  template-owned: `scripts/update.sh` replaces it wholesale, so a file you added
  there is deleted by the update, and maint distribution stops with
  `local-changes` while a template-owned file differs. Before updating, move
  such content to where project-specific text belongs: working state and
  repository identity in `.claude/STATE.md`, requirements and architecture in
  `.claude/docs/DESIGN.md`.
- A rule that is triggered by an action rather than by a file is named in
  `AGENTS.md` at the point of that action: the pre-commit checklist in
  `.claude/rules/dev-environment.md`, and `.claude/rules/delegation.md` before
  escalating a failed delegation.
- Codex and the other CLI runtimes do not auto-load rules. `context-loader` now
  returns an index of the rules with their `paths` instead of putting every
  rule in the read order, and the agent reads the ones matching the files it
  touches.
- Tool reference that used to sit in `AGENTS.md` (wrapper payload fields, exit
  codes, `verify_delegation.py` flags) is in `.claude/skills/_shared/README.md`
  under "Delegation Tool Reference".

The full release note is in
[`TEMPLATE_DESIGN_LOG.md`](TEMPLATE_DESIGN_LOG.md#120-2026-12-07).

### Tech Stack

| Tool | Purpose |
|--------|------|
| **uv** | Package management (pip is prohibited) |
| **ruff** | Linting & formatting |
| **ty** | Type checking |
| **pytest** | Testing |
| **poethepoet** | Task runner |

### Commands

```bash
# Dependencies
uv add <package>           # Add package
uv add --dev <package>     # Add dev dependency
uv sync                    # Sync dependencies

# Quality checks
poe lint                   # ruff check + format
poe typecheck              # ty
poe test                   # pytest
poe all                    # Run all checks

# Direct execution
uv run pytest -v
uv run ruff check .
```

## Hooks

Automation hooks execute agent coordination and quality checks at the appropriate timing.

| Hook | Trigger | Action |
|--------|----------|------|
| `agent-router.py` | User input | Suggests routing to Codex, `general-purpose-deep`, or `fable-advisor` |
| `lint-on-save.py` | File save | Auto-runs lint |
| `check-codex-before-write.py` | Before file write | Suggests consulting Codex |
| `check-codex-after-plan.py` | After Task execution | Suggests Codex review after planning/design tasks |
| `post-bash-check.py` | Any Bash tool call | Dispatcher: runs error detection, test-failure analysis, and Codex I/O logging in one process (deduped) |
| `error-to-codex.py` | Bash error detected | Suggests codex-debugger subagent (invoked in-process by `post-bash-check.py`) |
| `post-test-analysis.py` | Test/build failure | Suggests debug analysis via Codex (invoked in-process by `post-bash-check.py`) |
| `post-implementation-review.py` | After large implementation | Suggests code review via Codex |
| `log-cli-tools.py` | Codex execution | Records I/O logs (invoked in-process by `post-bash-check.py`; also runs standalone on `TaskCompleted`) |

## Language Rules

- **Code, thinking, and reasoning**: English
- **Responses to users**: Japanese
- **Technical documentation**: English
- **README, etc.**: Japanese permitted

Normative definitions: `AGENTS.md` `## Language Protocol` for which language
goes where, `.claude/rules/language.md` `## Response Style` for how the
user-facing reply reads and how long it runs.
