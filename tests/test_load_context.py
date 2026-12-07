from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / ".claude" / "skills" / "context-loader" / "load_context.py"

DESIGN_PLACEHOLDER = (
    "# Design Document\n\n"
    "## 背景・目的 (Background & Purpose)\n\n"
    "<!-- Why does this project exist? What problem does it solve, for whom?\n"
    "     State the business/technical context and the goal in a few sentences. -->\n\n"
    "## スコープ (Scope)\n\n"
    "### In Scope\n\n"
    "- \n"
)

DESIGN_FILLED = (
    "# Design Document\n\n"
    "## 背景・目的 (Background & Purpose)\n\n"
    "<!-- Why does this project exist? -->\n\n"
    "This project is a task inventory service for engineering teams.\n\n"
    "## スコープ (Scope)\n\n"
    "### In Scope\n\n"
    "- Ticket creation\n"
)


def run_load_context(
    project_root: Path, *extra_args: str
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--project-root", str(project_root), *extra_args],
        capture_output=True,
        text=True,
        check=False,
    )


def write_rules(root: Path, stems: list[str]) -> None:
    rules_dir = root / ".claude" / "rules"
    rules_dir.mkdir(parents=True, exist_ok=True)
    for stem in stems:
        (rules_dir / f"{stem}.md").write_text(f"# {stem}\n", encoding="utf-8")


def write_state(root: Path, main_agent_block: str = "\nClaude Code\n") -> None:
    agents_dir = root / ".claude"
    agents_dir.mkdir(parents=True, exist_ok=True)
    text = (
        "# Agent State\n\n"
        "## Main Agent\n"
        f"{main_agent_block}\n"
        "## Repository Identity\n\nSome identity.\n\n"
        "## Progress Tracker\n\nRolling.\n"
    )
    (agents_dir / "STATE.md").write_text(text, encoding="utf-8")


PROGRESS_WITH_ENTRY = (
    "# PROGRESS\n\n"
    "> Auto-maintained by /checkpointing.\n\n"
    "## [2026-07-25-100000](.claude/checkpoints/2026-07-25-100000.md)\n\n"
    "### 何をしたのか\n- Shipped Wave 2.\n"
)


def write_progress(root: Path, text: str = PROGRESS_WITH_ENTRY) -> None:
    (root / "PROGRESS.md").write_text(text, encoding="utf-8")


def test_happy_path_full_context_and_rule_ordering(tmp_path: Path) -> None:
    write_rules(
        tmp_path,
        ["testing", "coding-principles", "zzz-extra", "aaa-extra", "dev-environment"],
    )
    write_state(tmp_path)
    docs_dir = tmp_path / ".claude" / "docs"
    docs_dir.mkdir(parents=True, exist_ok=True)
    (docs_dir / "DESIGN.md").write_text(DESIGN_FILLED, encoding="utf-8")
    write_progress(tmp_path)
    libraries_dir = docs_dir / "libraries"
    libraries_dir.mkdir(parents=True, exist_ok=True)
    (libraries_dir / "duckdb.md").write_text("# DuckDB\n", encoding="utf-8")
    (libraries_dir / "fastapi.md").write_text("# FastAPI\n", encoding="utf-8")

    result = run_load_context(tmp_path, "--task-libraries", "duckdb")

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)

    assert payload["ok"] is True
    # Preferred prefix first (only the ones present, in prefix order), then
    # unrecognised files appended alphabetically.
    assert payload["rules"]["files"] == [
        ".claude/rules/coding-principles.md",
        ".claude/rules/dev-environment.md",
        ".claude/rules/testing.md",
        ".claude/rules/aaa-extra.md",
        ".claude/rules/zzz-extra.md",
    ]
    assert payload["state"]["present"] is True
    assert payload["state"]["main_agent"] == "Claude Code"
    assert payload["design"]["present"] is True
    assert payload["design"]["placeholder"] is False
    assert payload["progress"]["present"] is True
    assert payload["progress"]["entries"] == 1
    assert payload["libraries"]["files"] == ["duckdb.md", "fastapi.md"]
    assert payload["libraries"]["matched"] == ["duckdb.md"]
    assert payload["missing"] == []
    assert payload["unreadable"] == []
    assert payload["warnings"] == []
    # PROGRESS.md is pinned directly after shared state: it carries the
    # session-to-session continuity /feature reads first, and it used to be
    # reported by the script and then left out of the read plan entirely.
    assert payload["read_order"] == [
        ".claude/rules/coding-principles.md",
        ".claude/rules/dev-environment.md",
        ".claude/rules/testing.md",
        ".claude/rules/aaa-extra.md",
        ".claude/rules/zzz-extra.md",
        ".claude/STATE.md",
        "PROGRESS.md",
        ".claude/docs/DESIGN.md",
        ".claude/docs/libraries/duckdb.md",
    ]


def test_missing_optional_inputs_degrade_gracefully(tmp_path: Path) -> None:
    write_rules(tmp_path, ["coding-principles"])
    write_state(tmp_path)

    result = run_load_context(tmp_path)

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["design"]["present"] is False
    assert payload["design"]["placeholder"] is True
    assert payload["progress"]["present"] is False
    assert payload["libraries"]["present"] is False
    assert payload["libraries"]["files"] == []
    assert payload["libraries"]["matched"] == []
    assert ".claude/docs/DESIGN.md" in payload["missing"]
    assert "PROGRESS.md" in payload["missing"]
    assert any("/init" in w for w in payload["warnings"])
    # Absent files are never dereferenced in the read plan.
    assert ".claude/docs/DESIGN.md" not in payload["read_order"]


def test_missing_rules_dir_exits_2(tmp_path: Path) -> None:
    write_state(tmp_path)

    result = run_load_context(tmp_path)

    assert result.returncode == 2
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert ".claude/rules" in payload["missing"]


def test_missing_state_md_exits_2(tmp_path: Path) -> None:
    write_rules(tmp_path, ["coding-principles"])

    result = run_load_context(tmp_path)

    assert result.returncode == 2
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert ".claude/STATE.md" in payload["missing"]


def test_main_agent_missing_value_parses_to_none(tmp_path: Path) -> None:
    write_rules(tmp_path, ["coding-principles"])
    write_state(tmp_path, main_agent_block="\n")  # heading present, no value line

    result = run_load_context(tmp_path)

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["state"]["present"] is True
    assert payload["state"]["main_agent"] is None


def test_real_repo_design_template_is_detected_as_placeholder(tmp_path: Path) -> None:
    """Regression guard tied to the actual pristine template (see commit
    'Keep distributed DESIGN.md a pristine placeholder'). The distributed
    file is the seed in scripts/scaffold/; this repository's own
    .claude/docs/DESIGN.md is its working design and is not shipped."""
    write_rules(tmp_path, ["coding-principles"])
    write_state(tmp_path)
    docs_dir = tmp_path / ".claude" / "docs"
    docs_dir.mkdir(parents=True, exist_ok=True)
    real_design = (REPO_ROOT / "scripts" / "scaffold" / "DESIGN.md").read_text(
        encoding="utf-8"
    )
    (docs_dir / "DESIGN.md").write_text(real_design, encoding="utf-8")

    result = run_load_context(tmp_path)

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["design"]["present"] is True
    assert payload["design"]["placeholder"] is True
    assert any("/init" in w for w in payload["warnings"])


def test_task_libraries_matches_by_substring(tmp_path: Path) -> None:
    write_rules(tmp_path, ["coding-principles"])
    write_state(tmp_path)
    libraries_dir = tmp_path / ".claude" / "docs" / "libraries"
    libraries_dir.mkdir(parents=True, exist_ok=True)
    (libraries_dir / "duckdb-python.md").write_text(
        "# DuckDB Python\n", encoding="utf-8"
    )
    (libraries_dir / "fastapi.md").write_text("# FastAPI\n", encoding="utf-8")

    result = run_load_context(
        tmp_path, "--task-libraries", " duckdb , nothing-matches "
    )

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["libraries"]["matched"] == ["duckdb-python.md"]
    assert payload["read_order"][-1] == ".claude/docs/libraries/duckdb-python.md"


def test_no_task_libraries_matches_nothing(tmp_path: Path) -> None:
    write_rules(tmp_path, ["coding-principles"])
    write_state(tmp_path)
    libraries_dir = tmp_path / ".claude" / "docs" / "libraries"
    libraries_dir.mkdir(parents=True, exist_ok=True)
    (libraries_dir / "duckdb.md").write_text("# DuckDB\n", encoding="utf-8")

    result = run_load_context(tmp_path)

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["libraries"]["files"] == ["duckdb.md"]
    assert payload["libraries"]["matched"] == []
    assert all(
        not p.startswith(".claude/docs/libraries/") for p in payload["read_order"]
    )


def test_deterministic_across_runs(tmp_path: Path) -> None:
    write_rules(tmp_path, ["coding-principles", "testing"])
    write_state(tmp_path)

    first = run_load_context(tmp_path)
    second = run_load_context(tmp_path)

    assert first.returncode == 0
    assert second.returncode == 0
    assert json.loads(first.stdout) == json.loads(second.stdout)


def test_stdout_is_single_json_line(tmp_path: Path) -> None:
    write_rules(tmp_path, ["coding-principles"])
    write_state(tmp_path)

    result = run_load_context(tmp_path)

    assert result.stdout.count("\n") == 1
    json.loads(result.stdout)


def test_progress_md_is_read_after_state_and_before_design(tmp_path: Path) -> None:
    write_rules(tmp_path, ["coding-principles"])
    write_state(tmp_path)
    write_progress(tmp_path)

    result = run_load_context(tmp_path)

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    order = payload["read_order"]
    assert order.index("PROGRESS.md") == order.index(".claude/STATE.md") + 1
    assert "PROGRESS.md" not in payload["missing"]


def test_progress_md_without_entries_warns_but_stays_ok(tmp_path: Path) -> None:
    write_rules(tmp_path, ["coding-principles"])
    write_state(tmp_path)
    write_progress(tmp_path, "# PROGRESS\n\n> Nothing checkpointed yet.\n")

    result = run_load_context(tmp_path)

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["progress"]["entries"] == 0
    assert any("no checkpoint entries" in w for w in payload["warnings"])


def test_an_unreadable_state_md_is_unreadable_not_missing(tmp_path: Path) -> None:
    """A permission/encoding fault must not be reported as an un-bootstrapped
    repository, which would steer the agent to /init instead of the filesystem."""
    write_rules(tmp_path, ["coding-principles"])
    state = tmp_path / ".claude" / "STATE.md"
    state.parent.mkdir(parents=True, exist_ok=True)
    state.write_bytes(b"# Agent State\n\n\xff\xfe not utf-8 \xff\n")

    result = run_load_context(tmp_path)

    assert result.returncode == 2
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert payload["unreadable"] == [".claude/STATE.md"]
    assert ".claude/STATE.md" not in payload["missing"]
    assert any("unreadable" in w for w in payload["warnings"])


def test_design_placeholder_is_null_when_the_marker_heading_is_gone(
    tmp_path: Path,
) -> None:
    write_rules(tmp_path, ["coding-principles"])
    write_state(tmp_path)
    docs_dir = tmp_path / ".claude" / "docs"
    docs_dir.mkdir(parents=True, exist_ok=True)
    (docs_dir / "DESIGN.md").write_text(
        "# Design Document\n\n## Overview\n\nRenamed away from the template.\n",
        encoding="utf-8",
    )

    result = run_load_context(tmp_path)

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["design"]["placeholder"] is None
    assert any("cannot be determined" in w for w in payload["warnings"])


def test_placeholder_fixture_itself_is_detected(tmp_path: Path) -> None:
    """Sanity-check the DESIGN_PLACEHOLDER/DESIGN_FILLED fixtures used above."""
    write_rules(tmp_path, ["coding-principles"])
    write_state(tmp_path)
    docs_dir = tmp_path / ".claude" / "docs"
    docs_dir.mkdir(parents=True, exist_ok=True)
    (docs_dir / "DESIGN.md").write_text(DESIGN_PLACEHOLDER, encoding="utf-8")

    result = run_load_context(tmp_path)

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["design"]["placeholder"] is True


# --- path-scoped rules --------------------------------------------------------


def write_rule(root: Path, name: str, text: str) -> Path:
    path = root / ".claude" / "rules" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def index_by_file(payload: dict) -> dict[str, dict]:
    return {entry["file"]: entry for entry in payload["rules"]["index"]}


def test_a_path_scoped_rule_is_indexed_but_not_in_the_read_order(
    tmp_path: Path,
) -> None:
    """The point of the split: a scoped rule is read when a file it governs is
    at hand, not on every task."""
    write_state(tmp_path)
    write_rule(
        tmp_path,
        "testing.md",
        '---\npaths:\n  - "tests/**"\n  - "**/{test_*,*_test}.py"\n---\n\n# Testing\n',
    )
    write_rule(tmp_path, "always.md", "# Always\n")

    result = run_load_context(tmp_path)

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert ".claude/rules/testing.md" not in payload["read_order"]
    assert payload["read_order"] == [".claude/rules/always.md", ".claude/STATE.md"]
    # `files` keeps listing every rule that exists.
    assert payload["rules"]["files"] == [
        ".claude/rules/testing.md",
        ".claude/rules/always.md",
    ]
    assert payload["rules"]["unscoped"] == ["always.md"]
    assert payload["rules"]["unreadable"] == []
    assert index_by_file(payload) == {
        "testing.md": {
            "file": "testing.md",
            "title": "Testing",
            "paths": ["tests/**", "**/{test_*,*_test}.py"],
            "scoped": True,
            "error": None,
        },
        "always.md": {
            "file": "always.md",
            "title": "Always",
            "paths": [],
            "scoped": False,
            "error": None,
        },
    }
    assert not any("rules" in w for w in payload["warnings"])


def test_paths_is_read_in_block_inline_and_comma_string_forms(tmp_path: Path) -> None:
    write_state(tmp_path)
    write_rule(
        tmp_path,
        "block.md",
        "---\n# a comment\npaths:\n  - \"src/**\"\n  - 'lib/*.py'\n  - docs/x.md\n---\n# Block\n",
    )
    write_rule(
        tmp_path,
        "inline.md",
        "---\npaths: [\"**/*.{ts,tsx}\", 'a,b.txt', plain/**]\n---\n# Inline\n",
    )
    write_rule(
        tmp_path,
        "comma.md",
        '---\nother: value\npaths: "**/*.{py,sh}, tests/**"\n---\n# Comma\n',
    )
    write_rule(tmp_path, "bare.md", "---\npaths: src/**, lib/**\n---\n# Bare\n")

    payload = json.loads(run_load_context(tmp_path).stdout)

    index = index_by_file(payload)
    assert index["block.md"]["paths"] == ["src/**", "lib/*.py", "docs/x.md"]
    # A comma inside braces or quotes belongs to the pattern.
    assert index["inline.md"]["paths"] == ["**/*.{ts,tsx}", "a,b.txt", "plain/**"]
    assert index["comma.md"]["paths"] == ["**/*.{py,sh}", "tests/**"]
    assert index["bare.md"]["paths"] == ["src/**", "lib/**"]
    assert all(entry["scoped"] and entry["error"] is None for entry in index.values())
    assert payload["rules"]["unscoped"] == []
    assert payload["read_order"] == [".claude/STATE.md"]
    assert payload["warnings"] == [
        "DESIGN.md is still the uninitialised /init template; run /init to populate it"
    ]


def test_frontmatter_without_paths_is_unscoped_without_a_warning(
    tmp_path: Path,
) -> None:
    write_state(tmp_path)
    write_rule(tmp_path, "nopaths.md", "---\ndescription: x\n---\n\n# No Paths\n")
    write_rule(tmp_path, "plain.md", "# Plain\n")

    payload = json.loads(run_load_context(tmp_path).stdout)

    assert payload["rules"]["unscoped"] == ["nopaths.md", "plain.md"]
    index = index_by_file(payload)
    assert index["nopaths.md"]["title"] == "No Paths"
    assert index["nopaths.md"]["error"] is None
    assert not any("frontmatter" in w for w in payload["warnings"])


def test_unterminated_or_unparseable_frontmatter_is_unscoped_with_a_warning(
    tmp_path: Path,
) -> None:
    """Claude Code silently always-loads a rule whose frontmatter is invalid;
    mirror that, but say so."""
    write_state(tmp_path)
    write_rule(
        tmp_path, "open.md", '---\npaths:\n  - "src/**"\n\n# Never Closed\n\nBody.\n'
    )
    write_rule(tmp_path, "broken.md", '---\npaths: ["src/**"\n---\n# Broken\n')
    write_rule(tmp_path, "garbage.md", "---\nnot a mapping line\n---\n# Garbage\n")

    result = run_load_context(tmp_path)

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["rules"]["unscoped"] == ["broken.md", "garbage.md", "open.md"]
    assert payload["read_order"][:3] == [
        ".claude/rules/broken.md",
        ".claude/rules/garbage.md",
        ".claude/rules/open.md",
    ]
    index = index_by_file(payload)
    for name in ("open.md", "broken.md", "garbage.md"):
        assert index[name]["scoped"] is False
        assert index[name]["paths"] == []
        assert index[name]["error"]
        assert any(
            w.startswith(f".claude/rules/{name}:") and "unscoped" in w
            for w in payload["warnings"]
        )
    assert "not terminated" in index["open.md"]["error"]
    assert index["open.md"]["title"] == "Never Closed"


def test_yaml_comments_are_stripped_from_paths(tmp_path: Path) -> None:
    """A trailing `# comment` is not part of the glob, and `paths: # note`
    still introduces a block list; a `#` inside quotes or a word stays."""
    write_state(tmp_path)
    write_rule(
        tmp_path,
        "item.md",
        '---\npaths:\n  - "src/**" # source\n  - lib/**   # plain\n'
        "  # a whole-line comment\n  - 'docs/#notes/**'\n  - a#b/**\n---\n# Item\n",
    )
    write_rule(tmp_path, "key.md", '---\npaths: # source\n  - "src/**"\n---\n# Key\n')
    write_rule(
        tmp_path, "inline.md", '---\npaths: ["a/**", "b/*.{py,sh}"] # two\n---\n# I\n'
    )
    write_rule(tmp_path, "string.md", '---\npaths: "a/**, b/**" # two\n---\n# S\n')

    result = run_load_context(tmp_path)

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    index = index_by_file(payload)
    assert index["item.md"]["paths"] == ["src/**", "lib/**", "docs/#notes/**", "a#b/**"]
    assert index["key.md"]["paths"] == ["src/**"]
    assert index["inline.md"]["paths"] == ["a/**", "b/*.{py,sh}"]
    assert index["string.md"]["paths"] == ["a/**", "b/**"]
    assert payload["rules"]["unscoped"] == []
    assert not any(".claude/rules/" in w for w in payload["warnings"])


@pytest.mark.parametrize(
    ("frontmatter", "reason"),
    [
        pytest.param('paths:\n  - "src/**\n', "unclosed", id="unclosed-block-item"),
        pytest.param("paths:\n  - 'src/**\n", "unclosed", id="unclosed-single"),
        pytest.param('paths: "src/**\n', "unclosed", id="unclosed-value"),
        pytest.param('paths: ["src/**]\n', "unclosed", id="unclosed-inline-list"),
        pytest.param('paths:\n  - "src/\\q"\n', "backslash", id="backslash-item"),
        pytest.param('paths: "src\\\\lib/**"\n', "backslash", id="backslash-value"),
    ],
)
def test_an_unclosed_quote_or_a_double_quoted_backslash_is_unscoped_with_a_warning(
    tmp_path: Path, frontmatter: str, reason: str
) -> None:
    """Both are YAML Claude Code cannot be trusted to read as written: an
    unclosed quote and an invalid escape such as `"src/\\q"` fail to parse, and
    the rule is then loaded at every launch."""
    write_state(tmp_path)
    write_rule(tmp_path, "bad.md", f"---\n{frontmatter}---\n# Bad\n")

    result = run_load_context(tmp_path)

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    entry = index_by_file(payload)["bad.md"]
    assert entry["scoped"] is False
    assert entry["paths"] == []
    assert reason in entry["error"]
    assert payload["rules"]["unscoped"] == ["bad.md"]
    assert payload["read_order"][0] == ".claude/rules/bad.md"
    assert any(
        w.startswith(".claude/rules/bad.md:") and reason in w and "unscoped" in w
        for w in payload["warnings"]
    )


def test_a_backslash_or_apostrophe_outside_double_quotes_is_literal(
    tmp_path: Path,
) -> None:
    """Single-quoted and plain scalars have no escapes, and an apostrophe in
    the middle of a plain scalar does not open a quote."""
    write_state(tmp_path)
    write_rule(
        tmp_path,
        "ok.md",
        "---\npaths:\n  - 'src/\\[a\\]/**'\n  - o'brien/**\n  - 'it''s/**'\n---\n# Ok\n",
    )

    payload = json.loads(run_load_context(tmp_path).stdout)

    entry = index_by_file(payload)["ok.md"]
    assert entry["error"] is None
    assert entry["paths"] == ["src/\\[a\\]/**", "o'brien/**", "it's/**"]


def test_crlf_line_endings_do_not_hide_the_frontmatter(tmp_path: Path) -> None:
    write_state(tmp_path)
    rules = tmp_path / ".claude" / "rules"
    rules.mkdir(parents=True)
    text = '---\npaths:\n  - "src/**"\n---\n\n# Windows Rule\n\nBody.\n'
    (rules / "crlf.md").write_bytes(text.replace("\n", "\r\n").encode())

    result = run_load_context(tmp_path)

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    entry = index_by_file(payload)["crlf.md"]
    assert entry["paths"] == ["src/**"]
    assert entry["title"] == "Windows Rule"
    assert entry["error"] is None
    assert payload["rules"]["unscoped"] == []


@pytest.mark.parametrize(
    "data",
    [
        pytest.param(
            b'\xef\xbb\xbf---\npaths:\n  - "src/**"\n---\n\n# Odd\n', id="bom"
        ),
        pytest.param(
            b'\xef\xbb\xbf---\r\npaths:\r\n  - "src/**"\r\n---\r\n\r\n# Odd\r\n',
            id="bom-crlf",
        ),
        pytest.param(b'\n---\npaths:\n  - "src/**"\n---\n\n# Odd\n', id="blank-line"),
        pytest.param(b'  ---\npaths:\n  - "src/**"\n---\n\n# Odd\n', id="indented"),
        pytest.param(b'---\rpaths:\r  - "src/**"\r---\r\r# Odd\r', id="bare-cr"),
    ],
)
def test_a_fence_that_is_not_the_first_bytes_of_the_file_is_unscoped_with_a_warning(
    tmp_path: Path, data: bytes
) -> None:
    """Frontmatter starts at byte 0 with `---`. Whether Claude Code looks past
    a BOM, a blank line or a bare CR is not something this reader can know, so
    it reports the rule as unscoped and says why; check.sh rejects the same
    files."""
    write_state(tmp_path)
    rules = tmp_path / ".claude" / "rules"
    rules.mkdir(parents=True)
    (rules / "odd.md").write_bytes(data)

    result = run_load_context(tmp_path)

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    entry = index_by_file(payload)["odd.md"]
    assert entry["scoped"] is False
    assert entry["paths"] == []
    assert "not the first line" in entry["error"]
    assert payload["rules"]["unscoped"] == ["odd.md"]
    assert any(
        w.startswith(".claude/rules/odd.md:") and "unscoped" in w
        for w in payload["warnings"]
    )


# Frontmatter that YAML rejects or reads as something other than a non-empty
# list of strings. Claude Code loads such a rule at every launch, so reporting
# it as scoped would hide it. The second element is a fragment of the reason.
NOT_CERTAINLY_SCOPED = [
    pytest.param("paths:\n", "null or empty", id="paths-empty"),
    pytest.param("paths: null\n", "not read", id="paths-null"),
    pytest.param("paths: ~\n", "not read", id="paths-tilde"),
    pytest.param("paths: []\n", "null or empty", id="paths-empty-list"),
    pytest.param('paths: ""\n', "empty pattern", id="paths-empty-string"),
    pytest.param("paths: true\n", "not read", id="paths-bool"),
    pytest.param("paths: 1\n", "not read", id="paths-int"),
    pytest.param("paths: |\n", "cannot start with", id="paths-block-scalar"),
    pytest.param("paths: **/*.py\n", "cannot start with", id="value-alias"),
    pytest.param("paths:\n  - **/*.py\n", "cannot start with", id="item-alias"),
    pytest.param("paths:\n  - *.py\n", "cannot start with", id="item-star"),
    pytest.param("paths:\n  - &a src/**\n", "cannot start with", id="item-anchor"),
    pytest.param("paths:\n  - !tag src/**\n", "cannot start with", id="item-tag"),
    pytest.param("paths:\n  - | \n", "cannot start with", id="item-literal"),
    pytest.param("paths:\n  - >\n", "cannot start with", id="item-folded"),
    pytest.param("paths:\n  - %src/**\n", "cannot start with", id="item-percent"),
    pytest.param("paths:\n  - @src/**\n", "cannot start with", id="item-at"),
    pytest.param("paths:\n  - `src/**`\n", "cannot start with", id="item-backtick"),
    pytest.param("paths:\n  - {a,b}.py\n", "cannot start with", id="item-brace"),
    pytest.param("paths:\n  - [a-z]*.py\n", "cannot start with", id="item-bracket"),
    pytest.param("paths:\n  - - src/**\n", "cannot start with", id="item-nested"),
    pytest.param("paths:\n  -\n", "unexpected line", id="item-null"),
    pytest.param("paths:\n  - null\n", "not read", id="item-null-word"),
    pytest.param("paths:\n  - src/a: b\n", "mapping", id="item-mapping"),
    pytest.param('paths:\n  - "src/**"x\n', "outside the double", id="item-trailing"),
    pytest.param(
        "paths:\n  - 'src/**'x\n", "outside the single", id="item-trailing-sq"
    ),
    pytest.param('paths:\n\t- "src/**"\n', "tab", id="tab-indent"),
    pytest.param('paths:\n \t- "src/**"\n', "tab", id="space-tab-indent"),
    pytest.param('paths:\n  - "a/**"\n    - "b/**"\n', "alike", id="uneven-items"),
    pytest.param('paths:\n  - "a/**"\n  more\n', "unexpected line", id="non-item"),
    pytest.param('paths: "a/**"\n  - "b/**"\n', "both", id="value-and-items"),
    pytest.param('paths: "a/**"\npaths: "b/**"\n', "twice", id="paths-twice"),
    pytest.param("paths: [**/*.py, src/*]\n", "cannot start with", id="flow-alias"),
    pytest.param('paths: ["a/**", b/*.{py,sh}]\n', "inside [...]", id="flow-brace"),
    pytest.param('paths: ["a/**", ]\n', "empty value", id="flow-trailing-comma"),
    pytest.param('paths: ["a/**"] x\n', "not closed", id="flow-trailing-text"),
    pytest.param('paths: "a/**\x0cb"\n', "control", id="form-feed"),
    pytest.param('paths:\n  - "a/\u2028b"\n', "control", id="line-separator"),
    pytest.param('paths:\n  - "a/\x85b"\n', "control", id="next-line"),
    pytest.param('bad: [\npaths: "src/**"\n', "key `bad`", id="other-key-open-list"),
    pytest.param('bad: {a: 1}\npaths: "src/**"\n', "key `bad`", id="other-key-map"),
    pytest.param('bad: *x\npaths: "src/**"\n', "key `bad`", id="other-key-alias"),
    pytest.param('a: 1\na: 2\npaths: "src/**"\n', "twice", id="other-key-twice"),
    pytest.param(
        'meta:\n  tags:\n    - "t/**"\npaths: "src/**"\n',
        "key `meta`",
        id="other-key-deep-nesting",
    ),
    pytest.param(
        'note: first\n  second\npaths: "src/**"\n',
        "key `note`",
        id="other-key-multiline-plain",
    ),
    pytest.param(
        'note: |\n    deep\n  shallow\npaths: "src/**"\n',
        "key `note`",
        id="other-key-block-scalar-dedent",
    ),
    pytest.param(
        'other:\n  - "a"\n  k: v\npaths: "src/**"\n',
        "key `other`",
        id="other-key-mixed-block",
    ),
    pytest.param("paths: [a?.py, src/**]\n", "inside [...]", id="flow-question"),
    pytest.param("paths:\n  - =\n", "reserves", id="item-value-type"),
    pytest.param('"paths": "src/**"\n', "key: value", id="quoted-key"),
    pytest.param('paths:"src/**"\n', "key: value", id="no-space-after-colon"),
    pytest.param('  paths: "src/**"\n', "before any key", id="indented-root"),
    pytest.param('- "src/**"\n', "before any key", id="root-sequence"),
    pytest.param('paths: "src/**"\n  ---\n', "indented", id="indented-closing-fence"),
]


@pytest.mark.parametrize(("frontmatter", "reason"), NOT_CERTAINLY_SCOPED)
def test_frontmatter_that_is_not_certainly_valid_yaml_is_unscoped_with_a_warning(
    tmp_path: Path, frontmatter: str, reason: str
) -> None:
    write_state(tmp_path)
    write_rule(tmp_path, "bad.md", f"---\n{frontmatter}---\n# Bad\n")

    result = run_load_context(tmp_path)

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    entry = index_by_file(payload)["bad.md"]
    assert entry["scoped"] is False
    assert entry["paths"] == []
    assert reason in entry["error"], entry["error"]
    assert payload["rules"]["unscoped"] == ["bad.md"]
    assert payload["read_order"][0] == ".claude/rules/bad.md"
    assert any(
        w.startswith(".claude/rules/bad.md:") and "unscoped" in w
        for w in payload["warnings"]
    )


def test_a_quote_opens_a_scalar_only_at_the_start_of_an_inline_list_item(
    tmp_path: Path,
) -> None:
    """`[o'brien/**, src/**]` is two plain scalars. A splitter that opened a
    quote at the apostrophe swallowed the comma and produced one pattern that
    matches nothing."""
    write_state(tmp_path)
    write_rule(tmp_path, "a.md", "---\npaths: [o'brien/**, src/**]\n---\n# A\n")
    write_rule(
        tmp_path,
        "b.md",
        "---\npaths: ['it''s, a/**', \"x,y/**\", z/** ]  # note\n---\n# B\n",
    )
    write_rule(tmp_path, "c.md", "---\npaths: o'brien/**, 'lib/**\n---\n# C\n")

    payload = json.loads(run_load_context(tmp_path).stdout)

    index = index_by_file(payload)
    assert index["a.md"]["paths"] == ["o'brien/**", "src/**"]
    assert index["b.md"]["paths"] == ["it's, a/**", "x,y/**", "z/**"]
    # In a plain scalar a quote is a literal character wherever it stands.
    assert index["c.md"]["paths"] == ["o'brien/**", "'lib/**"]
    assert all(entry["error"] is None for entry in index.values())


def test_list_items_under_another_key_never_leak_into_paths(tmp_path: Path) -> None:
    """`in_paths` ends at the next top-level key. Were it to leak, another
    key's items would widen or replace the scope with `error: None`."""
    write_state(tmp_path)
    write_rule(
        tmp_path,
        "after.md",
        '---\npaths:\n  - "a/**"\nexclude:\n  - "b/**"\n  - c/**\n---\n# After\n',
    )
    write_rule(
        tmp_path,
        "before.md",
        '---\nexclude:\n  - "b/**"\npaths:\n  - "a/**"\n---\n# Before\n',
    )
    write_rule(
        tmp_path,
        "column0.md",
        '---\nother:\n- "b/**"\npaths:\n- "a/**"\nlast:\n- "c/**"\n---\n# Column\n',
    )
    write_rule(
        tmp_path,
        "mapping.md",
        '---\nmetadata:\n  owner: x\n  tags: ["t/**"]\npaths: "a/**"\n'
        "description: >-\n  - folded/**\n  text\n---\n# Mapping\n",
    )
    write_rule(
        tmp_path,
        "only-other.md",
        '---\nglobs:\n  - "b/**"\n---\n# Only Other\n',
    )

    result = run_load_context(tmp_path)

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    index = index_by_file(payload)
    for name in ("after.md", "before.md", "column0.md", "mapping.md"):
        assert index[name]["paths"] == ["a/**"], name
        assert index[name]["error"] is None, name
    assert index["only-other.md"]["paths"] == []
    assert index["only-other.md"]["error"] is None
    assert payload["rules"]["unscoped"] == ["only-other.md"]


def test_rules_in_a_symlinked_directory_are_discovered(tmp_path: Path) -> None:
    """Claude Code follows symlinks under `.claude/rules/`, so a rule shared
    through one is a real rule and belongs in the index."""
    write_state(tmp_path)
    write_rule(tmp_path, "local.md", '---\npaths: "src/**"\n---\n# Local\n')
    shared = tmp_path / "shared-rules"
    (shared / "deep").mkdir(parents=True)
    (shared / "scoped.md").write_text(
        '---\npaths: "lib/**"\n---\n# Shared\n', encoding="utf-8"
    )
    (shared / "deep" / "plain.md").write_text("# Plain\n", encoding="utf-8")
    rules = tmp_path / ".claude" / "rules"
    (rules / "shared").symlink_to(shared, target_is_directory=True)
    (rules / "linked-file.md").symlink_to(shared / "scoped.md")

    result = run_load_context(tmp_path)

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    index = index_by_file(payload)
    assert sorted(index) == [
        "linked-file.md",
        "local.md",
        "shared/deep/plain.md",
        "shared/scoped.md",
    ]
    assert index["shared/scoped.md"]["paths"] == ["lib/**"]
    assert payload["rules"]["unscoped"] == ["shared/deep/plain.md"]
    assert payload["read_order"][0] == ".claude/rules/shared/deep/plain.md"


def test_a_symlink_cycle_under_rules_terminates(tmp_path: Path) -> None:
    write_state(tmp_path)
    write_rule(tmp_path, "team/rule.md", '---\npaths: "src/**"\n---\n# Team\n')
    rules = tmp_path / ".claude" / "rules"
    (rules / "team" / "up").symlink_to(rules, target_is_directory=True)
    (rules / "self").symlink_to(rules / "team", target_is_directory=True)

    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--project-root", str(tmp_path)],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    # Each real directory is entered once, so the rule is listed exactly once.
    assert [entry["file"] for entry in payload["rules"]["index"]] in (
        ["team/rule.md"],
        ["self/rule.md"],
    )
    assert result.stdout == run_load_context(tmp_path).stdout


@pytest.mark.skipif(
    not hasattr(os, "geteuid") or os.geteuid() == 0,
    reason="permission bits do not restrict this user",
)
def test_an_unlistable_rules_directory_warns_instead_of_reading_as_empty(
    tmp_path: Path,
) -> None:
    write_state(tmp_path)
    write_rule(tmp_path, "top.md", '---\npaths: "src/**"\n---\n# Top\n')
    write_rule(tmp_path, "locked/hidden.md", "# Hidden\n")
    rules = tmp_path / ".claude" / "rules"
    locked = rules / "locked"

    locked.chmod(0o000)
    try:
        nested = run_load_context(tmp_path)
    finally:
        locked.chmod(0o755)
    rules.chmod(0o000)
    try:
        whole = run_load_context(tmp_path)
    finally:
        rules.chmod(0o755)

    assert nested.returncode == 0, nested.stderr
    payload = json.loads(nested.stdout)
    assert [entry["file"] for entry in payload["rules"]["index"]] == ["top.md"]
    assert any("locked" in w and "cannot be listed" in w for w in payload["warnings"])

    # The directory exists, so this is not the "missing rules dir" exit 2; the
    # empty index is explained rather than passed off as "no rules".
    assert whole.returncode == 0, whole.stderr
    payload = json.loads(whole.stdout)
    assert payload["rules"]["present"] is True
    assert payload["rules"]["index"] == []
    assert any(
        ".claude/rules" in w and "cannot be listed" in w for w in payload["warnings"]
    )


def test_title_is_the_first_heading_after_the_frontmatter(tmp_path: Path) -> None:
    write_state(tmp_path)
    write_rule(
        tmp_path,
        "titled.md",
        '---\n# comment that looks like a heading\npaths:\n  - "a/**"\n---\n\n'
        "Intro prose.\n\n# Real Title\n\n# Second\n",
    )
    write_rule(tmp_path, "untitled.md", "Just prose, no heading.\n")

    index = index_by_file(json.loads(run_load_context(tmp_path).stdout))

    assert index["titled.md"]["title"] == "Real Title"
    assert index["untitled.md"]["title"] is None


def test_an_unreadable_rule_is_recorded_and_does_not_fail_the_run(
    tmp_path: Path,
) -> None:
    write_state(tmp_path)
    write_rule(tmp_path, "good.md", '---\npaths: "src/**"\n---\n# Good\n')
    bad = tmp_path / ".claude" / "rules" / "bad.md"
    bad.write_bytes(b"---\npaths: x\n---\n\xff\xfe not utf-8 \xff\n")

    result = run_load_context(tmp_path)

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["rules"]["unreadable"] == ["bad.md"]
    assert payload["unreadable"] == [".claude/rules/bad.md"]
    assert payload["rules"]["unscoped"] == []
    assert ".claude/rules/bad.md" not in payload["read_order"]
    entry = index_by_file(payload)["bad.md"]
    assert entry["error"]
    assert entry["title"] is None
    assert entry["scoped"] is False
    assert any(
        w.startswith(".claude/rules/bad.md") and "unreadable" in w
        for w in payload["warnings"]
    )


def test_same_filename_in_two_subdirectories_is_not_collapsed(tmp_path: Path) -> None:
    write_state(tmp_path)
    write_rule(tmp_path, "security.md", "# Root Security\n")
    write_rule(tmp_path, "backend/security.md", "# Backend Security\n")
    write_rule(
        tmp_path,
        "frontend/security.md",
        '---\npaths:\n  - "web/**"\n---\n# Frontend Security\n',
    )

    payload = json.loads(run_load_context(tmp_path).stdout)

    # Only the top-level file owns the preferred `security` slot; nested ones
    # follow in relative-path order.
    assert payload["rules"]["files"] == [
        ".claude/rules/security.md",
        ".claude/rules/backend/security.md",
        ".claude/rules/frontend/security.md",
    ]
    assert payload["rules"]["unscoped"] == ["security.md", "backend/security.md"]
    assert {e["file"]: e["title"] for e in payload["rules"]["index"]} == {
        "security.md": "Root Security",
        "backend/security.md": "Backend Security",
        "frontend/security.md": "Frontend Security",
    }
    assert payload["read_order"] == [
        ".claude/rules/security.md",
        ".claude/rules/backend/security.md",
        ".claude/STATE.md",
    ]


def test_preferred_rule_order_names_only_rules_that_exist() -> None:
    """A stale entry (the deleted `cli-execution`) is silently skipped at run
    time, so nothing but this test notices the list drifting from disk."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("load_context_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    rules_dir = REPO_ROOT / ".claude" / "rules"
    on_disk = {
        path.relative_to(rules_dir).with_suffix("").as_posix()
        for path in rules_dir.rglob("*.md")
    }
    assert len(set(module.PREFERRED_RULE_ORDER)) == len(module.PREFERRED_RULE_ORDER)
    assert set(module.PREFERRED_RULE_ORDER) <= on_disk


def test_the_shipped_rules_are_all_path_scoped() -> None:
    """Every shipped rule declares `paths`, so none is re-read on every task."""
    result = run_load_context(REPO_ROOT)

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["rules"]["unscoped"] == []
    assert payload["rules"]["unreadable"] == []
    assert all(
        entry["scoped"] and entry["title"] for entry in payload["rules"]["index"]
    )
    assert not any(p.startswith(".claude/rules/") for p in payload["read_order"])
