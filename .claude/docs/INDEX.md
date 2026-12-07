# Agent Registry (non-normative index)

## Ownership Boundary

| Directory  | Owns                                                                          |
|------------|-------------------------------------------------------------------------------|
| `.claude/` | Main agent runtime: rules, skills, agents, hooks, docs, logs, checkpoints, state, settings |
| `.agents/` | Antigravity's native directory: its runtime adapter                            |
| `.codex/`  | Codex's native directory: adapter contract and native configuration            |

## Entries

| Item                          | Status                | Canonical File                                | Notes                              |
|-------------------------------|-----------------------|-----------------------------------------------|------------------------------------|
| Root agent contract           | normative             | `AGENTS.md`                                   | Mission, routing, catalogs, execution, quality, language, ownership; every normative rule, at most 200 lines |
| CLI agent contract            | normative             | `AGENTS.md`                                   | Same file, second half: response, handoff, cross-CLI invocation, guardrails |
| Tier definitions              | normative             | `.claude/rules/tiers.md`                            | 3-tier hierarchy (default/sol/fable) |
| Delegation-first policy       | normative             | `.claude/rules/delegation.md`                       | Self-handle list, mandatory triggers, route table, subagent prompt contract |
| Antigravity adapter           | normative             | `.agents/AGENTS.md`                           | Headless behaviour, why `--read-only` is refused |
| Codex adapter                 | normative             | `.codex/AGENTS.md`                            | Codex model config, sandbox discipline, enabled skills |
| Shared rules                  | normative             | `.claude/rules/`                              | Path-scoped (`paths:` frontmatter) coding, testing, security, routing, and state rules |
| Shared skills                 | normative             | `.claude/skills/`                             | Workflow and deterministic helper implementations |
| Agent definitions             | normative             | `.claude/agents/`                             | Role-specific executor definitions |
| Shared hooks                  | normative             | `.claude/hooks/`                              | Called directly from `.claude/settings.json` |
| Mutable agent state           | project-owned         | `.claude/STATE.md`                            | Repository identity and cross-session working state |
| Main-agent change runbook     | normative             | `.claude/docs/change_main.md`                      | On-demand procedure for changing the main runtime |
| Project documentation        | project-owned         | `.claude/docs/`                               | Design, research, reviews, and library notes |
| Approved plans                | project-owned         | `.claude/docs/plans/`                         | `/plan` output, consumed by `/team-execute` |
| Consistency checker           | tooling               | `scripts/check.sh`                            | Validates cross-file coherence     |

## Related Canonical Files (outside .claude/docs/)

- **Model configuration**: `.claude/skills/_shared/models.json` is the single source of truth for every model; `.claude/skills/_shared/models.py` (`apply` / `check`) renders it into `.claude/agents/`, `.claude/settings.json` and `.codex/config.toml`. Documents name roles, never models: in the template, `.claude/skills/_shared/models_lint.py` fails on a model name outside the manifest and its reasoned exemptions
- **Claude-to-Codex details**: `.claude/rules/codex-delegation.md`
- **Root bootstrap**: `AGENTS.md` is the single root contract for both the main agent and every CLI runtime; no `CLAUDE.md` and no symlinks are involved
- **Delegation tool reference**: `.claude/skills/_shared/README.md` holds the wrapper and `verify_delegation.py` flags, payload fields, and exit codes that the root contract points to
