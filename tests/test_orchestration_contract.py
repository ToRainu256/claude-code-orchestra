import importlib.util
import os
import re
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
# One root contract: the main-agent orchestration policy and the CLI-executor
# contract were merged into AGENTS.md, and CLAUDE.md was deleted. Claude Code
# reads AGENTS.md directly only while no CLAUDE.md shadows it.
CONTRACT_PATH = REPO_ROOT / "AGENTS.md"
SHADOWING_CLAUDE_FILES = ("CLAUDE.md", ".claude/CLAUDE.md", "CLAUDE.local.md")
SHARED_RUNTIME_DIRS = (
    "rules",
    "skills",
    "agents",
    "hooks",
    "docs",
    "logs",
    "checkpoints",
)

REQUIRED_HEADINGS = (
    "## Mission",
    "## Non-Goals",
    "## Agent Topology",
    "## Routing Policy",
    "## Skill Catalog",
    "## Execution Patterns",
    "## Context and Document Ownership",
    "## Quality Gates",
    "## Language Protocol",
    "## Native Runtime Boundary",
)


def count_headings(content: str, heading: str) -> int:
    """Count `heading` only where it is a real heading line.

    The contract quotes its own section names inline (``see `## Cross-CLI
    Subagent Invocation` below``), so a substring count reads a cross-reference
    as a duplicate section. This mirrors check.sh's `grep -Fxq`.
    """
    return len(re.findall(rf"^{re.escape(heading)}$", content, re.MULTILINE))


def read_repo_file(relative_path: str) -> str:
    return (REPO_ROOT / relative_path).read_text(encoding="utf-8")


def assert_references_in_order(content: str, references: tuple[str, ...]) -> None:
    positions = [content.index(reference) for reference in references]
    assert positions == sorted(positions)


def test_root_contract_is_the_main_agent_orchestration_contract() -> None:
    """The main-agent policy sections used to live in CLAUDE.md; they are now
    the first half of the single root AGENTS.md."""
    assert CONTRACT_PATH.is_file()
    assert not CONTRACT_PATH.is_symlink()
    content = CONTRACT_PATH.read_text(encoding="utf-8")

    for heading in REQUIRED_HEADINGS:
        assert count_headings(content, heading) == 1


def test_root_contract_is_concise_complete_instruction_file() -> None:
    content = read_repo_file("AGENTS.md")

    # Every runtime loads this file in full at every session start, so the
    # ceiling is 200 lines. It carries the normative rules only: reasons live
    # in TEMPLATE_DESIGN_LOG.md, tool reference in each tool's --help and
    # .claude/skills/_shared/README.md, topic rules in path-scoped
    # .claude/rules/. It is a ceiling, not a target.
    assert len(content.splitlines()) <= 200, "AGENTS.md must be at most 200 lines"
    for reference in (
        ".claude/rules/",
        ".claude/skills/",
        ".claude/agents/",
        ".claude/STATE.md",
        ".claude/docs/DESIGN.md",
    ):
        assert reference in content
    assert "Japanese" in content
    assert ".claude/docs/change_main.md" in content
    assert "Claude Code" in content
    assert "verify" in content.lower()
    assert "@orchestra:" not in content
    assert not (REPO_ROOT / ".claude/rules/orchestration.md").exists()


def test_root_contract_catalogs_every_bundled_agent_and_skill() -> None:
    content = read_repo_file("AGENTS.md")
    agent_names = {
        path.stem for path in (REPO_ROOT / ".claude" / "agents").glob("*.md")
    }
    skill_names = {
        path.parent.name
        for path in (REPO_ROOT / ".claude" / "skills").glob("*/SKILL.md")
    }

    assert agent_names
    assert skill_names
    assert all(f"`{name}`" in content for name in agent_names | skill_names)


def test_root_agents_md_is_the_self_contained_cli_contract() -> None:
    """Every CLI runtime auto-loads root AGENTS.md and nothing else. When it was
    a thin router, a delegated Codex run loaded a pointer instead of the
    cross-CLI rules and the completion guardrails it is bound by — so every
    *normative* rule a delegated run is bound by must be stated in this file,
    in full and behind no link.

    What the file deliberately leaves out is everything that is not a rule:
    the reasons (TEMPLATE_DESIGN_LOG.md), tool reference detail such as flag
    explanations, payload fields and exit-code tables (each tool's --help and
    .claude/skills/_shared/README.md), and topic rules (path-scoped
    .claude/rules/, loaded when a matching file is read). That refinement is
    what lets the file stay within its line ceiling without becoming a router
    again.

    The same argument later applied to the main-agent half: CLAUDE.md was merged
    in and deleted, so this file now carries REQUIRED_HEADINGS too. Those
    headings were once asserted *absent* here — the design changed, the check
    was not loosened."""
    assert CONTRACT_PATH.is_file()
    assert not CONTRACT_PATH.is_symlink()
    content = CONTRACT_PATH.read_text(encoding="utf-8")

    for section in (
        "## Required Response Structure",
        "## Handoff Rules",
        "## Cross-CLI Subagent Invocation",
        "## Guardrails (Completion Verification)",
    ):
        assert count_headings(content, section) == 1
    for route in (
        ".agents/AGENTS.md",
        ".codex/AGENTS.md",
        ".claude/rules/tiers.md",
    ):
        assert route in content
    for policy_heading in REQUIRED_HEADINGS:
        assert policy_heading in content


RULES_DIR = REPO_ROOT / ".claude" / "rules"
# Printable ASCII without `"` or a backslash, the same set check.sh's awk
# accepts. Inside double quotes YAML reads a backslash as an escape, and an
# invalid one makes the frontmatter unparseable, which loads the rule at every
# launch; control and non-ASCII characters are read differently by different
# parsers.
RULE_PATTERN_LINE = re.compile(rb'  - "([ !#-\[\]-~]+)"')
# A rule matching one of these would load whenever the session reads its own
# state, which is every session: the scoping would exist on paper only.
ALWAYS_READ_FILES = (".claude/STATE.md", "PROGRESS.md", ".claude/docs/DESIGN.md")
CATCH_ALL_PATTERNS = ("**", "*.md", "**/*.md", ".claude/**")


def shipped_rules() -> list[Path]:
    rules = sorted(RULES_DIR.rglob("*.md"))
    assert rules, "no rule found under .claude/rules"
    return rules


def rule_path_patterns(rule: Path) -> list[str] | None:
    """Return the `paths:` globs of a rule, or None when its frontmatter is not
    exactly `---`, `paths:`, one or more `  - "<glob>"` lines, `---`.

    The shape is strict on purpose: scripts/check.sh validates the same thing
    with awk, and a second accepted spelling would let the two disagree. It
    works on bytes, as `LC_ALL=C awk` does: lines end at LF, one trailing CR
    is dropped, and nothing may precede the first `---` (a BOM included)."""
    lines = [line.removesuffix(b"\r") for line in rule.read_bytes().split(b"\n")]
    if lines[:2] != [b"---", b"paths:"]:
        return None
    patterns: list[str] = []
    for line in lines[2:]:
        match = RULE_PATTERN_LINE.fullmatch(line)
        if match:
            patterns.append(match.group(1).decode("ascii"))
            continue
        return patterns if line == b"---" and patterns else None
    return None


def expand_braces(pattern: str) -> list[str]:
    """Expand every `{a,b}` alternation (not nested) into plain patterns."""
    match = re.search(r"\{([^{}]*)\}", pattern)
    if not match:
        return [pattern]
    expanded: list[str] = []
    for option in match.group(1).split(","):
        expanded.extend(
            expand_braces(pattern[: match.start()] + option + pattern[match.end() :])
        )
    return expanded


def glob_to_regex(pattern: str) -> re.Pattern[str]:
    """Translate one brace-free glob: `**/` spans zero or more directories,
    `**` anything, `*` and `?` stay inside one path segment."""
    parts: list[str] = []
    index = 0
    while index < len(pattern):
        if pattern.startswith("**/", index):
            parts.append("(?:.*/)?")
            index += 3
        elif pattern.startswith("**", index):
            parts.append(".*")
            index += 2
        elif pattern[index] == "*":
            parts.append("[^/]*")
            index += 1
        elif pattern[index] == "?":
            parts.append("[^/]")
            index += 1
        else:
            parts.append(re.escape(pattern[index]))
            index += 1
    return re.compile("".join(parts))


def glob_matches(pattern: str, path: str) -> bool:
    """Match as Claude Code does (gitignore semantics): a pattern without a `/`
    is compared with the basename, so it matches at any depth; a pattern with
    one is compared with the whole path. A leading `/` anchors the pattern at
    the repository root: `/*.md` is the `.md` files directly in it."""
    basename = path.rsplit("/", 1)[-1]
    for candidate in expand_braces(pattern):
        anchored = "/" in candidate
        candidate = candidate.removeprefix("/")
        if glob_to_regex(candidate).fullmatch(path if anchored else basename):
            return True
    return False


def test_glob_helper_matches_like_a_path_scoped_rule() -> None:
    """The helper decides whether a rule is scoped, so it is pinned first: a
    helper that matched nothing would make the test below pass vacuously."""
    assert glob_matches("**/*.py", "src/pkg/mod.py")
    assert glob_matches("**/*.py", "mod.py")
    assert glob_matches("*.md", "PROGRESS.md")
    assert glob_matches("**/*.md", ".claude/STATE.md")
    assert glob_matches(".claude/**", ".claude/docs/DESIGN.md")
    assert glob_matches(".claude/{STATE,OTHER}.md", ".claude/STATE.md")
    assert glob_matches("tests/test_?.py", "tests/test_a.py")
    assert not glob_matches("tests/test_?.py", "tests/test_ab.py")
    assert not glob_matches(".claude/skills/**", ".claude/STATE.md")
    assert not glob_matches("src/*.py", "src/pkg/mod.py")


def test_a_pattern_without_a_slash_matches_the_basename_at_any_depth() -> None:
    """`STATE.md` in a rule's `paths:` matches `.claude/STATE.md`, so the
    always-read check below must see that match; a full-path comparison would
    let such a pattern through."""
    assert glob_matches("STATE.md", ".claude/STATE.md")
    assert glob_matches("DESIGN.md", ".claude/docs/DESIGN.md")
    assert glob_matches("*.md", ".claude/STATE.md")
    assert glob_matches("{STATE,PROGRESS}.md", ".claude/STATE.md")
    assert glob_matches("STATE.*", ".claude/STATE.md")
    assert not glob_matches("STATE.md", ".claude/OTHER.md")
    assert not glob_matches("STATE", ".claude/STATE.md")
    # A slash anchors the pattern to the whole path again.
    assert not glob_matches("docs/STATE.md", ".claude/STATE.md")
    assert not glob_matches("./STATE.md", ".claude/STATE.md")
    assert any(
        glob_matches("STATE.md", always_read) for always_read in ALWAYS_READ_FILES
    )


def test_a_leading_slash_anchors_a_pattern_at_the_repository_root() -> None:
    """`/PROGRESS.md` names the root file, so the always-read check must see
    it; comparing the pattern with its slash against a relative path matched
    nothing and let such a rule through."""
    assert glob_matches("/PROGRESS.md", "PROGRESS.md")
    assert glob_matches("/*.md", "PROGRESS.md")
    assert glob_matches("/.claude/STATE.md", ".claude/STATE.md")
    assert glob_matches("/.claude/**", ".claude/docs/DESIGN.md")
    assert glob_matches("/{PROGRESS,OTHER}.md", "PROGRESS.md")
    assert glob_matches("{/PROGRESS.md,src/**}", "PROGRESS.md")
    # Anchored means anchored: the root pattern does not match deeper files.
    assert not glob_matches("/STATE.md", ".claude/STATE.md")
    assert not glob_matches("/*.md", ".claude/STATE.md")
    assert not glob_matches("/docs/DESIGN.md", ".claude/docs/DESIGN.md")


def write_fixture_rule(tmp_path: Path, data: bytes) -> Path:
    rule = tmp_path / "rule.md"
    rule.write_bytes(data)
    return rule


def test_rule_shape_reader_rejects_a_backslash_and_other_spellings(
    tmp_path: Path,
) -> None:
    """Pins `rule_path_patterns` itself, so the shipped-rule test cannot pass
    because the reader accepts everything."""
    valid = b'---\npaths:\n  - "src/**"\n  - "*.{py,sh}"\n---\n\n# T\n'
    assert rule_path_patterns(write_fixture_rule(tmp_path, valid)) == [
        "src/**",
        "*.{py,sh}",
    ]
    for invalid in (
        b'---\npaths:\n  - "src/\\q"\n---\n',
        b'---\npaths:\n  - "src/**\n---\n',
        b"---\npaths:\n  - src/**\n---\n",
        b'---\npaths:\n  - "src/**" # note\n---\n',
        b"---\npaths:\n---\n",
        b"# No frontmatter\n",
    ):
        assert rule_path_patterns(write_fixture_rule(tmp_path, invalid)) is None


CHECK_SH = REPO_ROOT / "scripts" / "check.sh"


def check_sh_shell_options() -> str:
    """The `set -...` line check.sh itself runs under, read from the script so
    the harness cannot drift from it."""
    lines = [
        line
        for line in CHECK_SH.read_text(encoding="utf-8").splitlines()
        if line.startswith("set -")
    ]
    assert lines == ["set -euo pipefail"], lines
    return lines[0]


def run_rules_gate(
    root: Path, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    """Run check.sh's `check_rules_path_scoped` alone against *root*.

    The function is lifted out of the script text rather than re-implemented,
    so the fixtures exercise the shipped bash and awk. It runs as it does in
    production: under check.sh's own shell options and through check.sh's own
    `check` wrapper, so a branch that only fails closed because of `pipefail`
    or `errexit` behaves here as it does there."""
    script = (
        f"{check_sh_shell_options()}\n"
        "PASS=0\nFAIL=0\n"
        'eval "$(sed -n \'/^check() {$/,/^}$/p\' "$1")"\n'
        'eval "$(sed -n \'/^check_rules_path_scoped() {$/,/^}$/p\' "$1")"\n'
        "declare -F check check_rules_path_scoped >/dev/null\n"
        'ROOT="$2"\n'
        'check "Rules are path-scoped" check_rules_path_scoped\n'
        'exit "${FAIL}"\n'
    )
    return subprocess.run(
        ["bash", "-c", script, "bash", str(CHECK_SH), str(root)],
        capture_output=True,
        text=True,
        check=False,
        env=env,
        timeout=120,
    )


VALID_RULE = '---\npaths:\n  - "src/**"\n  - "**/*.{py,sh}"\n---\n\n# Title\n'


@pytest.mark.parametrize(
    ("data", "passes"),
    [
        pytest.param(VALID_RULE.encode(), True, id="valid-lf"),
        pytest.param(VALID_RULE.replace("\n", "\r\n").encode(), True, id="valid-crlf"),
        pytest.param(b'---\npaths:\n  - "src/\\q"\n---\n', False, id="backslash"),
        pytest.param(b'---\npaths:\n  - "src/**\n---\n', False, id="unclosed-quote"),
        pytest.param(b"---\npaths:\n---\n", False, id="no-pattern"),
        pytest.param(b'---\npaths:\n  - "src/**"\n', False, id="unterminated"),
        pytest.param(b"# No frontmatter\n", False, id="no-frontmatter"),
    ],
)
def test_check_sh_rules_gate_accepts_only_the_scoped_shape(
    tmp_path: Path, data: bytes, passes: bool
) -> None:
    rules = tmp_path / ".claude" / "rules"
    rules.mkdir(parents=True)
    (rules / "rule.md").write_bytes(data)

    result = run_rules_gate(tmp_path)

    assert (result.returncode == 0) is passes, result.stdout + result.stderr
    assert ("PASS: Rules are path-scoped" in result.stdout) is passes
    if not passes:
        assert ".claude/rules/rule.md" in result.stdout


def load_context_module():
    script = REPO_ROOT / ".claude" / "skills" / "context-loader" / "load_context.py"
    spec = importlib.util.spec_from_file_location("load_context_for_contract", script)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def frontmatter_rule(body: str) -> bytes:
    return f"---\n{body}---\n\n# Title\n".encode()


ONE = ["src/**"]
# One table for the three readers of a rule's frontmatter. Each row is
# (file bytes, what the check.sh gate and its test mirror must return, what
# load_context.py must report). `None` means "not path-scoped".
#
# The invariant: whatever the gate accepts, load_context.py reports as scoped
# with the same patterns. The gate is the strict shipping policy, so the
# reverse does not hold (rows with `None` for the gate and a list for the
# loader). The disagreement that must never appear is a gate pass for a file
# Claude Code would load at every launch.
RULE_SHAPE_CASES = [
    pytest.param(frontmatter_rule('paths:\n  - "src/**"\n'), ONE, ONE, id="valid"),
    pytest.param(
        frontmatter_rule('paths:\n  - "src/**"\n  - "**/*.{py,sh}"\n'),
        ["src/**", "**/*.{py,sh}"],
        ["src/**", "**/*.{py,sh}"],
        id="valid-two",
    ),
    pytest.param(
        frontmatter_rule('paths:\n  - "a b/it\'s #1/[x]^~!/**"\n'),
        ["a b/it's #1/[x]^~!/**"],
        ["a b/it's #1/[x]^~!/**"],
        id="valid-every-punctuation",
    ),
    pytest.param(
        frontmatter_rule('paths:\n  - "src/**"\n').replace(b"\n", b"\r\n"),
        ONE,
        ONE,
        id="crlf",
    ),
    pytest.param(b'---\npaths:\n  - "src/**"\n---', ONE, ONE, id="no-final-newline"),
    # --- rejected by every reader -------------------------------------------
    pytest.param(
        b"\xef\xbb\xbf" + frontmatter_rule('paths:\n  - "src/**"\n'),
        None,
        None,
        id="bom",
    ),
    pytest.param(
        b"\n" + frontmatter_rule('paths:\n  - "src/**"\n'),
        None,
        None,
        id="leading-blank-line",
    ),
    pytest.param(
        frontmatter_rule('paths:\n  - "src/**"\n').replace(b"\n", b"\r"),
        None,
        None,
        id="bare-cr-line-endings",
    ),
    pytest.param(
        frontmatter_rule('paths:\n  - "a\x0cb/**"\n'), None, None, id="form-feed"
    ),
    pytest.param(
        frontmatter_rule('paths:\n  - "a\u2028b/**"\n'), None, None, id="u2028"
    ),
    pytest.param(frontmatter_rule('paths:\n  - "a\x85b/**"\n'), None, None, id="nel"),
    pytest.param(
        frontmatter_rule('paths:\n  - "a\rb/**"\n'), None, None, id="cr-in-pattern"
    ),
    pytest.param(
        frontmatter_rule('paths:\n  - "a\x00b/**"\n'), None, None, id="nul-in-pattern"
    ),
    pytest.param(b'---\npaths:\n  - "a\xffb/**"\n---\n', None, None, id="invalid-utf8"),
    pytest.param(
        frontmatter_rule('paths:\n  - "src/\\q"\n'), None, None, id="backslash"
    ),
    pytest.param(
        frontmatter_rule('paths:\n  - "src/**\n'), None, None, id="unclosed-quote"
    ),
    pytest.param(
        frontmatter_rule('paths:\n  - "src/**"x\n'), None, None, id="text-after-quote"
    ),
    pytest.param(
        frontmatter_rule("paths:\n  - **/*.py\n"), None, None, id="unquoted-alias"
    ),
    pytest.param(
        frontmatter_rule('paths:\n\t- "src/**"\n'), None, None, id="tab-indent"
    ),
    pytest.param(frontmatter_rule("paths: null\n"), None, None, id="null"),
    pytest.param(frontmatter_rule("paths: ~\n"), None, None, id="tilde"),
    pytest.param(frontmatter_rule("paths:\n"), None, None, id="empty"),
    pytest.param(frontmatter_rule("paths: []\n"), None, None, id="empty-list"),
    pytest.param(frontmatter_rule("description: x\n"), None, None, id="no-paths"),
    pytest.param(
        frontmatter_rule('paths:\n  - "a/**"\n    - "b/**"\n'),
        None,
        None,
        id="uneven-indent",
    ),
    pytest.param(b'---\npaths:\n  - "src/**"\n', None, None, id="unterminated"),
    pytest.param(b"# No frontmatter\n", None, None, id="no-frontmatter"),
    pytest.param(b"", None, None, id="empty-file"),
    # --- valid YAML the gate refuses because it ships one spelling only -----
    pytest.param(
        frontmatter_rule('paths:\n  - "\u65e5\u672c/**"\n'),
        None,
        ["\u65e5\u672c/**"],
        id="non-ascii-pattern",
    ),
    pytest.param(
        frontmatter_rule('paths:\n  - "src/**" # note\n'), None, ONE, id="comment"
    ),
    pytest.param(
        frontmatter_rule('# note\npaths:\n  - "src/**"\n'),
        None,
        ONE,
        id="comment-line",
    ),
    pytest.param(
        frontmatter_rule("paths:\n  - src/**\n"), None, ONE, id="unquoted-plain"
    ),
    pytest.param(
        frontmatter_rule("paths:\n  - 'src/**'\n"), None, ONE, id="single-quoted"
    ),
    pytest.param(
        frontmatter_rule('paths:\n    - "src/**"\n'), None, ONE, id="four-space-indent"
    ),
    pytest.param(
        frontmatter_rule('paths:\n- "src/**"\n'), None, ONE, id="column-zero-item"
    ),
    pytest.param(
        frontmatter_rule('paths:\n  - "src/**"\n\n'), None, ONE, id="blank-line-inside"
    ),
    pytest.param(frontmatter_rule('paths: ["src/**"]\n'), None, ONE, id="inline-list"),
    pytest.param(frontmatter_rule('paths: "src/**"\n'), None, ONE, id="string"),
    pytest.param(
        frontmatter_rule('other:\n  - "b/**"\npaths:\n  - "src/**"\n'),
        None,
        ONE,
        id="other-key-before",
    ),
    pytest.param(
        frontmatter_rule('paths:\n  - "src/**"\nother:\n  - "b/**"\n'),
        None,
        ONE,
        id="other-key-after",
    ),
]


@pytest.mark.parametrize(("data", "gate", "loader"), RULE_SHAPE_CASES)
@pytest.mark.parametrize("locale", ["C", "en_US.UTF-8", None])
def test_the_gate_its_mirror_and_load_context_agree_on_rule_frontmatter(
    tmp_path: Path,
    data: bytes,
    gate: list[str] | None,
    loader: list[str] | None,
    locale: str | None,
) -> None:
    """The gate's verdict must not depend on the caller's locale (BWK awk
    compares strings with `strcoll` unless LC_ALL=C), so each row runs under
    `C`, a UTF-8 locale, and the inherited environment."""
    rules = tmp_path / ".claude" / "rules"
    rules.mkdir(parents=True)
    rule = rules / "rule.md"
    rule.write_bytes(data)
    env = dict(os.environ)
    if locale is not None:
        env.pop("LANG", None)
        env["LC_ALL"] = locale

    gate_result = run_rules_gate(tmp_path, env)
    mirror = rule_path_patterns(rule)
    try:
        parsed, _title, error = load_context_module().parse_rule(data.decode("utf-8"))
    except UnicodeDecodeError:
        parsed, error = [], "unreadable"  # load_context.py lists it as unreadable

    # Pinned expectation per reader.
    assert (gate_result.returncode == 0) is (gate is not None), (
        gate_result.stdout + gate_result.stderr
    )
    assert mirror == gate
    assert (parsed or None) == loader
    # An unscoped verdict on a file that declares `paths` always says why.
    if loader is None and b"paths" in data:
        assert error
    # The invariant, stated on its own so a wrong table row cannot hide it:
    # gate pass => loader scoped with identical patterns => mirror identical.
    if gate_result.returncode == 0:
        assert parsed and error is None
        assert parsed == mirror


def test_load_context_and_the_gate_mirror_read_the_same_shipped_patterns() -> None:
    parse_rule = load_context_module().parse_rule
    for rule in shipped_rules():
        parsed, _title, error = parse_rule(rule.read_bytes().decode("utf-8"))
        assert error is None, rule.name
        assert parsed == rule_path_patterns(rule), rule.name


def test_check_sh_rules_gate_checks_regular_files_and_follows_symlinks(
    tmp_path: Path,
) -> None:
    """A directory named `x.md` is not a rule and must not be handed to awk; a
    rule reached through a symlinked directory is one, and is checked."""
    rules = tmp_path / ".claude" / "rules"
    (rules / "team.md").mkdir(parents=True)
    (rules / "team.md" / "nested.md").write_text(VALID_RULE, encoding="utf-8")
    (rules / "top.md").write_text(VALID_RULE, encoding="utf-8")

    result = run_rules_gate(tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stderr == ""

    shared = tmp_path / "shared"
    shared.mkdir()
    (shared / "unscoped.md").write_text("# Unscoped\n", encoding="utf-8")
    (rules / "linked").symlink_to(shared, target_is_directory=True)

    result = run_rules_gate(tmp_path)
    assert result.returncode != 0
    assert ".claude/rules/linked/unscoped.md" in result.stdout
    assert "top.md" not in result.stdout


def test_check_sh_rules_gate_fails_when_there_is_no_rule(tmp_path: Path) -> None:
    (tmp_path / ".claude" / "rules" / "only-a-dir.md").mkdir(parents=True)

    result = run_rules_gate(tmp_path)

    assert result.returncode != 0
    assert "Could not find any rule" in result.stdout


def test_check_sh_rules_gate_fails_when_the_rules_directory_is_missing(
    tmp_path: Path,
) -> None:
    result = run_rules_gate(tmp_path)

    assert result.returncode != 0
    assert ".claude/rules is not a directory" in result.stdout


@pytest.mark.skipif(
    not hasattr(os, "geteuid") or os.geteuid() == 0,
    reason="permission bits do not restrict this user",
)
def test_check_sh_rules_gate_fails_by_name_on_an_unreadable_subdirectory(
    tmp_path: Path,
) -> None:
    """A directory find cannot enter may hold an unscoped rule. The gate used
    to fail here only as a `pipefail` side effect, with the message for an
    empty rules directory."""
    rules = tmp_path / ".claude" / "rules"
    locked = rules / "locked"
    locked.mkdir(parents=True)
    (locked / "hidden.md").write_text("# Unscoped\n", encoding="utf-8")
    (rules / "top.md").write_text(VALID_RULE, encoding="utf-8")

    locked.chmod(0o000)
    try:
        result = run_rules_gate(tmp_path)
    finally:
        locked.chmod(0o755)

    assert result.returncode != 0, result.stdout + result.stderr
    assert "Could not list every rule" in result.stdout
    assert str(locked) in result.stdout
    assert "Could not find any rule" not in result.stdout
    assert "FAIL: Rules are path-scoped" in result.stdout


def test_check_sh_rules_gate_names_a_symlink_loop_or_passes_it(tmp_path: Path) -> None:
    """`find -L` differs by platform on a link that points back up the tree:
    BSD find skips it silently and exits 0, GNU find reports a file system
    loop and exits non-zero. The gate follows find: it passes when find lists
    the tree cleanly, and otherwise fails naming the loop, never with the
    misleading "Could not find any rule"."""
    rules = tmp_path / ".claude" / "rules"
    (rules / "team").mkdir(parents=True)
    (rules / "team" / "rule.md").write_text(VALID_RULE, encoding="utf-8")
    (rules / "team" / "up").symlink_to(rules, target_is_directory=True)
    find = subprocess.run(
        ["find", "-L", str(rules), "-type", "f", "-name", "*.md"],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )

    result = run_rules_gate(tmp_path)

    assert "Could not find any rule" not in result.stdout
    if find.returncode == 0:
        assert result.returncode == 0, result.stdout + result.stderr
        assert "PASS: Rules are path-scoped" in result.stdout
    else:
        assert result.returncode != 0
        assert "Could not list every rule" in result.stdout
        assert "symlink loop" in result.stdout
        assert str(rules / "team" / "up") in result.stdout


def test_rule_shape_reader_ignores_list_items_under_other_keys(tmp_path: Path) -> None:
    """The reader accepts `paths` as the only key, so another key's items can
    neither pass as patterns nor be appended to them."""
    for data in (
        b'---\nother:\n  - "b/**"\npaths:\n  - "a/**"\n---\n',
        b'---\npaths:\n  - "a/**"\nother:\n  - "b/**"\n---\n',
        b'---\nother:\n  - "b/**"\n---\n',
    ):
        assert rule_path_patterns(write_fixture_rule(tmp_path, data)) is None


def test_every_shipped_rule_is_path_scoped() -> None:
    """Claude Code loads a rule without `paths:` frontmatter in full at every
    launch. Scoping every rule is what keeps the session-start context to root
    AGENTS.md alone; scripts/check.sh enforces the same shape."""
    unscoped = [
        str(rule.relative_to(REPO_ROOT))
        for rule in shipped_rules()
        if rule_path_patterns(rule) is None
    ]

    assert unscoped == []


def test_no_rule_pattern_matches_the_always_read_files() -> None:
    """A pattern that matches the state files every session loads, or one that
    matches everything, turns a path-scoped rule back into an always-loaded
    one."""
    violations: list[str] = []
    for rule in shipped_rules():
        name = str(rule.relative_to(REPO_ROOT))
        for pattern in rule_path_patterns(rule) or []:
            if pattern in CATCH_ALL_PATTERNS:
                violations.append(f"{name}: catch-all pattern {pattern!r}")
            for always_read in ALWAYS_READ_FILES:
                if glob_matches(pattern, always_read):
                    violations.append(f"{name}: {pattern!r} matches {always_read}")

    assert violations == []


def test_security_rule_covers_security_relevant_config_files() -> None:
    """The security checklist is path-scoped, so a file it does not match is
    edited without it. Credentials and execution policy live in config files
    as much as in source: MCP servers, package-registry and netrc credentials,
    the Codex sandbox setting, CI definitions."""
    patterns = rule_path_patterns(RULES_DIR / "security.md")
    assert patterns

    for path in (
        "src/app.py",
        "scripts/check.sh",
        ".env",
        "deploy/.env.production",
        ".claude/settings.json",
        ".claude/settings.local.json",
        ".codex/config.toml",
        ".mcp.json",
        "services/api/.mcp.json",
        ".npmrc",
        ".pypirc",
        "home/.netrc",
        ".github/workflows/ci.yml",
        ".github/actions/setup/action.yml",
        ".gitlab-ci.yml",
        "docker-compose.yml",
        "deploy/docker-compose.prod.yaml",
        "pyproject.toml",
    ):
        assert any(glob_matches(pattern, path) for pattern in patterns), path


def test_sol_guardrails_rule_points_at_the_root_contract() -> None:
    """The completion guardrails are stated once, in root AGENTS.md. The rule
    used to carry a second copy, which is how the two drifted; it now holds a
    pointer and nothing a reader could mistake for the definition."""
    content = read_repo_file(".claude/rules/codex-delegation.md")
    body = content.split("\n## Sol Guardrails\n", 1)[1].split("\n## ", 1)[0]
    non_blank = [line for line in body.splitlines() if line.strip()]

    assert len(non_blank) <= 4
    assert "Guardrails (Completion Verification)" in body


def test_no_claude_md_shadows_the_root_contract() -> None:
    """Claude Code loads root AGENTS.md directly only while no CLAUDE.md sits in
    the working directory or above it. It reads the first CLAUDE.md it finds
    instead and silently stops loading AGENTS.md — no warning, no error — so the
    main agent would run without its contract. This invariant is what makes the
    single-root-contract design work."""
    for relative_path in SHADOWING_CLAUDE_FILES:
        path = REPO_ROOT / relative_path
        assert not path.exists(), f"{relative_path} shadows root AGENTS.md"
        assert not path.is_symlink(), f"{relative_path} shadows root AGENTS.md"


def test_contract_files_are_real_files_not_symlinks() -> None:
    """The layout is symlink-free by design: a checkout on a filesystem or CI
    runner that does not honour symlinks must still carry every contract."""
    for relative_path in (
        "AGENTS.md",
        ".agents/AGENTS.md",
        ".codex/AGENTS.md",
        ".claude/STATE.md",
        ".claude/rules/tiers.md",
        ".claude/docs/INDEX.md",
        ".claude/docs/change_main.md",
    ):
        path = REPO_ROOT / relative_path
        assert path.is_file()
        assert not path.is_symlink()


def test_shared_runtime_content_is_canonical_under_claude() -> None:
    for directory_name in SHARED_RUNTIME_DIRS:
        canonical = REPO_ROOT / ".claude" / directory_name
        assert canonical.is_dir()
        assert not canonical.is_symlink()


def test_main_agent_change_runbook_is_present_but_not_mandatory_read() -> None:
    content = read_repo_file(".claude/docs/change_main.md")

    for heading in (
        "## Meaning of Main Agent",
        "## Invariants",
        "## Change Procedure",
        "## Validation",
        "## Rollback",
    ):
        assert heading in content
    # The template default lives in the seed a new installation receives; the
    # live .claude/STATE.md records only this repository's own main agent.
    assert "Claude Code" in read_repo_file("scripts/scaffold/STATE.md")


def test_subagent_schema_directories_hold_no_runtime_content() -> None:
    """`.agents/` and `.codex/` are Antigravity's and Codex's native
    directories. Each holds that runtime's entry contract and nothing else:
    shared policy lives under `.claude/` and is referenced by path."""
    agents_entries = {path.name for path in (REPO_ROOT / ".agents").iterdir()}
    assert agents_entries == {"AGENTS.md"}

    codex_entries = {path.name for path in (REPO_ROOT / ".codex").iterdir()}
    assert codex_entries == {"config.toml", "AGENTS.md"}

    claude_entries = {path.name for path in (REPO_ROOT / ".claude").iterdir()}
    assert claude_entries <= {
        "settings.json",
        "settings.local.json",
        "settings.orchestra.json",
        "orchestra-version",
        "STATE.md",
        "agents",
        "skills",
        "rules",
        "hooks",
        "docs",
        "logs",
        "checkpoints",
        # Claude Code's checkouts for worktree-isolated agents: git-ignored
        # runtime state, allowed by check.sh for the same reason.
        "worktrees",
    }
    # Nothing in the runtime layout is reached through a link.
    for directory in (".claude", ".agents", ".codex"):
        assert not any(path.is_symlink() for path in (REPO_ROOT / directory).iterdir())


def test_native_settings_reference_canonical_claude_paths_directly() -> None:
    claude_settings = read_repo_file(".claude/settings.json")
    codex_config = read_repo_file(".codex/config.toml")

    assert ".claude/hooks/" in claude_settings
    assert ".agents/hooks/" not in claude_settings
    assert ".claude/skills/context-loader" in codex_config
    assert ".claude/skills/design-tracker" in codex_config
    assert ".codex/skills/" not in codex_config


def test_shared_runtime_docs_use_canonical_claude_paths() -> None:
    stale_paths = (
        ".agents/skills/",
        ".agents/rules/",
        ".agents/agents/",
        ".agents/docs/",
        ".agents/logs/",
        ".agents/checkpoints/",
        ".agents/STATE.md",
    )
    violations: list[str] = []
    reviews_dir = REPO_ROOT / ".claude" / "docs" / "reviews"
    logs_dir = REPO_ROOT / ".claude" / "logs"
    worktrees_dir = REPO_ROOT / ".claude" / "worktrees"
    checker = REPO_ROOT / "scripts" / "check.sh"
    for path in list((REPO_ROOT / ".agents").rglob("*")) + list(
        (REPO_ROOT / ".claude").rglob("*")
    ):
        if not path.is_file() or path.suffix not in {".md", ".py", ".sh"}:
            continue
        # The consistency checker has to name the legacy paths it rejects, and
        # the updater has to name the ones it migrates; quoting a path is the
        # opposite of relying on it.
        if path == checker:
            continue
        # Review notes are evidence records, not runtime documentation: an audit
        # finding has to be able to quote the legacy path it found, and a
        # proposal has to be able to name a script that does not exist yet.
        # Same rationale as check.sh's logs/checkpoints/research exclusions.
        if reviews_dir in path.parents:
            continue
        # Run logs are generated evidence, not runtime documentation, and are
        # gitignored. check.sh excludes them from its own doc scan for the same
        # reason: a migration inventory has to quote the paths it migrated away
        # from.
        if logs_dir in path.parents:
            continue
        # An agent worktree is a second checkout of this repository, not part
        # of this one's runtime documentation; its copy is checked from inside
        # that checkout.
        if worktrees_dir in path.parents:
            continue
        content = path.read_text(encoding="utf-8")
        if any(stale_path in content for stale_path in stale_paths):
            violations.append(str(path.relative_to(REPO_ROOT)))

    assert violations == []


def test_skills_do_not_treat_the_root_contract_as_mutable_state() -> None:
    violations: list[str] = []
    for path in (REPO_ROOT / ".claude" / "skills").rglob("*.md"):
        content = path.read_text(encoding="utf-8")
        if "AGENTS.md Zone" in content or "@orchestra:repo-boundary" in content:
            violations.append(str(path.relative_to(REPO_ROOT)))

    assert violations == []


def test_state_tools_write_canonical_claude_state_file() -> None:
    tool_paths = (
        ".claude/skills/_shared/append_state_block.py",
        ".claude/skills/checkpointing/checkpoint.py",
        ".claude/skills/checkpointing/refresh_guard.py",
        ".claude/skills/init/detect_stack.py",
    )
    for tool_path in tool_paths:
        content = read_repo_file(tool_path)
        assert ' / ".claude" / "STATE.md"' in content
        if not tool_path.endswith("detect_stack.py"):
            assert ' / "CLAUDE.md"' not in content


def test_runtime_adapters_defer_to_the_root_contract() -> None:
    """Each adapter adds only what is specific to its runtime and points back at
    the root contract; neither restates it, which is how they used to drift."""
    for adapter_path in (".agents/AGENTS.md", ".codex/AGENTS.md"):
        adapter = read_repo_file(adapter_path)
        assert "AGENTS.md" in adapter
        assert ".claude/rules/tiers.md" in adapter
        assert ".claude/rules/orchestration.md" not in adapter
        # The contract lives in one place: an adapter that grew its own copy of
        # a root section is the drift this check exists to catch.
        for section in ("## Required Response Structure", "## Handoff Rules"):
            assert section not in adapter


def test_cross_cli_invocation_routes_through_the_shared_wrappers() -> None:
    """Regression guard: the cross-CLI section used to hand callers a raw
    `codex exec "<prompt>" < /dev/null` idiom, contradicting the rule (enforced
    by tests/test_shared_script_contract.py) that Codex is reached only through
    the wrapper — and leaving `claude -p` / `agy -p` with no hardened path
    at all."""
    content = read_repo_file("AGENTS.md")
    section = content.split("\n## Cross-CLI Subagent Invocation\n", 1)[1].split(
        "\n## ", 1
    )[0]

    for wrapper in (
        ".claude/skills/_shared/cli_consult.py",
        ".claude/skills/_shared/codex_consult.py",
    ):
        assert wrapper in section, f"cross-CLI section does not route through {wrapper}"
    for raw_idiom in ('codex exec "', 'claude -p "', 'agy -p "'):
        assert raw_idiom not in section, (
            f"cross-CLI section still recommends the raw idiom {raw_idiom!r}"
        )
    # Access must be stated per callee, in both directions.
    assert "read-only" in section.lower()
    assert "--read-only" in section

    # The main-agent half of the same contract names the wrapper as well, so a
    # caller that only read the Native Runtime Boundary section still finds it.
    assert "cli_consult.py" in read_repo_file("AGENTS.md")


def test_registry_marks_main_agent_contract_as_normative() -> None:
    content = read_repo_file(".claude/docs/INDEX.md")
    matching_lines = [
        line for line in content.splitlines() if "Root agent contract" in line
    ]

    assert len(matching_lines) == 1
    assert "normative" in matching_lines[0]


def test_consistency_checker_validates_contract_and_bootstraps() -> None:
    content = read_repo_file("scripts/check.sh")

    assert "check_root_contract" in content
    assert "check_bootstrap_references" in content
    assert "check_native_boundaries" in content
