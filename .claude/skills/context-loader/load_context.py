#!/usr/bin/env python3
"""Deterministically resolve the context-loader skill's read plan.

Enumerates the rule files actually present under ``.claude/rules/``
(recursively, with a stable preferred-order prefix so the order never drifts
from what changes on disk), reports ``.claude/STATE.md`` / ``PROGRESS.md`` /
``.claude/docs/DESIGN.md`` status, and lists library docs -- optionally filtered
to the current task -- so "always start with context-loader" has one
deterministic read order instead of a hand-maintained list in SKILL.md.

Rules are split by their ``paths:`` frontmatter, the same key Claude Code uses
to decide when a rule loads. A rule *with* ``paths`` is path-scoped: it is
listed in ``rules.index`` and deliberately kept out of ``read_order``, so it is
read only when a file it governs is at hand. A rule *without* ``paths`` is
unscoped and is read every task.

Claude Code parses the frontmatter as YAML and loads a rule at every launch
when that YAML is invalid or its ``paths`` is null or empty. This script has no
YAML parser (it is stdlib-only), so it is conservative: it reports a rule as
scoped only when the frontmatter is written in the small YAML subset it reads
with certainty, and reports everything else as unscoped *with a warning*. The
error it must never make is the other one -- calling a rule scoped that Claude
Code loads everywhere. ``scripts/check.sh`` enforces a stricter single
spelling for shipped rules; every file that gate accepts is reported here as
scoped with the same patterns.

``read_order`` is unscoped rules, then ``.claude/STATE.md``, then
``PROGRESS.md``, then ``.claude/docs/DESIGN.md``, then matched library docs.
``PROGRESS.md`` sits directly after shared state because it carries the
session-to-session continuity that ``checkpointing/references/formats.md`` calls
"the first thing `/feature` reads on the next session"; it used to be reported
and never read.

Three states, never two: a file that exists but cannot be read or decoded is
reported in ``unreadable`` rather than in ``missing``, so a permission or
encoding problem does not steer the agent to ``/init``. ``design.placeholder``
is likewise tri-state -- ``true`` (absent, or the untouched template), ``false``
(real prose), ``null`` (the Background & Purpose heading is gone, so emptiness
cannot be judged) -- because the previous boolean reported a renamed heading as
"initialised".

Usage:
    python3 load_context.py
    python3 load_context.py --task-libraries duckdb,fastapi

Exit codes:
    0  ok (rules dir and STATE.md are present and readable; design/progress/
       libraries may legitimately be absent, and a single rule file may be
       unreadable or carry broken frontmatter -- that is reported, not an error)
    1  bad args
    2  .claude/STATE.md is missing or unreadable, or the .claude/rules/
       directory is missing (a rules directory that exists but cannot be
       listed is a warning, exit 0: the index is then incomplete, not absent)
"""

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import NoReturn

PROJECT_ROOT = Path(__file__).parent.parent.parent.parent

# Stable prefix order; any rule file not listed here is appended alphabetically.
# Entries are rule paths relative to ``.claude/rules/`` without the ``.md``
# suffix, so a nested ``team/security.md`` never claims the ``security`` slot.
PREFERRED_RULE_ORDER = [
    "coding-principles",
    "delegation",
    "dev-environment",
    "language",
    "security",
    "testing",
    "tiers",
    "agent-state",
    "codex-delegation",
]

FRONTMATTER_FENCE = "---"

# English parenthetical in the "## 背景・目的 (Background & Purpose)" heading --
# stable regardless of Japanese rendering/encoding, and the first section
# `/init` fills in, so its emptiness is the most direct placeholder signal.
DESIGN_PLACEHOLDER_HEADING_MARKER = "Background & Purpose"

HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)

# A rolling PROGRESS.md entry: `## [2026-07-25-100000](.claude/checkpoints/...)`,
# the shape checkpointing/references/formats.md declares.
PROGRESS_ENTRY_RE = re.compile(
    r"^## \[\d{4}-\d{2}-\d{2}-\d{6}\]\(\.claude/checkpoints/", re.MULTILINE
)

EXIT_OK = 0
EXIT_BAD_ARGS = 1
EXIT_CONTRACT_VIOLATION = 2


def _emit(obj: dict) -> None:
    """Print a single JSON object to stdout."""
    print(json.dumps(obj, ensure_ascii=False))


class JsonArgumentParser(argparse.ArgumentParser):
    """ArgumentParser that reports usage errors through this tool's own
    JSON-on-stdout / exit-1 contract instead of argparse's default stderr
    text + exit(2) — so an argparse-level failure never masquerades as this
    tool's exit code 2, which means "a canonical file is missing"."""

    def error(self, message: str) -> NoReturn:
        _emit({"ok": False, "error": message})
        sys.exit(EXIT_BAD_ARGS)


def _rel_posix(path: Path, root: Path) -> str:
    """Render *path* as a POSIX-style string relative to *root*."""
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.as_posix()


def _safe_read(path: Path) -> tuple[str | None, str | None]:
    """Read a text file, returning ``(text, error)``.

    ``(None, None)`` means the file does not exist; ``(None, "...")`` means it
    exists but could not be read or decoded. Collapsing those two into one
    ``None`` made a permission-denied STATE.md indistinguishable from an
    un-bootstrapped repository.
    """
    if not path.exists():
        return None, None
    try:
        # Decoded from bytes so line endings arrive untranslated: the rule
        # reader has to tell CRLF from a bare CR, which `read_text` hides.
        return path.read_bytes().decode("utf-8"), None
    except (OSError, UnicodeDecodeError) as exc:
        return None, f"{type(exc).__name__}: {exc}"


def _normalize(name: str) -> str:
    """Normalize a library name for loose matching against filenames."""
    return name.strip().lower().replace("_", "-")


def discover_rule_files(rules_dir: Path) -> tuple[list[Path], list[str]]:
    """Find every ``*.md`` file under *rules_dir*; return ``(files, problems)``.

    Symlinked directories are followed, as Claude Code follows them, and each
    directory is entered once per resolved real path so a link that points back
    up the tree cannot loop. A directory that cannot be listed is reported in
    *problems* instead of being skipped silently: an empty index must never be
    mistaken for "there are no rules".
    """
    found: list[Path] = []
    problems: list[str] = []

    def on_error(exc: OSError) -> None:
        where = exc.filename or str(rules_dir)
        problems.append(f"{where} cannot be listed: {type(exc).__name__}: {exc}")

    seen = {os.path.realpath(rules_dir)}
    for current, dirnames, filenames in os.walk(
        rules_dir, followlinks=True, onerror=on_error
    ):
        kept: list[str] = []
        for dirname in sorted(dirnames):
            real = os.path.realpath(os.path.join(current, dirname))
            if real not in seen:
                seen.add(real)
                kept.append(dirname)
        dirnames[:] = kept
        for filename in filenames:
            path = Path(current) / filename
            if filename.endswith(".md") and path.is_file():
                found.append(path)
    return found, problems


def order_rule_files(rules_dir: Path) -> tuple[list[Path], list[str]]:
    """Order rule files: the stable preferred prefix, then unknowns alphabetically.

    Discovery is recursive, as Claude Code's own is, and each rule is keyed by
    its path relative to *rules_dir* -- keying by bare stem collapsed two
    ``security.md`` files in different subdirectories into one. The second
    element carries the discovery problems of ``discover_rule_files``.
    """
    discovered, problems = discover_rule_files(rules_dir)
    by_key = {
        path.relative_to(rules_dir).with_suffix("").as_posix(): path
        for path in discovered
    }
    ordered: list[Path] = []
    for key in PREFERRED_RULE_ORDER:
        found = by_key.pop(key, None)
        if found is not None:
            ordered.append(found)
    ordered.extend(by_key[key] for key in sorted(by_key))
    return ordered, problems


# --- rule frontmatter -------------------------------------------------------
#
# The reader below accepts a deliberately small YAML subset. Whatever falls
# outside it raises ``ValueError`` and the rule degrades to "unscoped, with a
# warning": a false "unscoped" costs one extra read, a false "scoped" hides a
# rule Claude Code loads at every launch.

# Characters no frontmatter line may carry: C0 controls other than tab, DEL,
# C1 controls (NEL included), the Unicode line and paragraph separators and a
# stray BOM. YAML 1.1 and 1.2 parsers disagree on which of them end a line.
_UNSAFE_CHAR_RE = re.compile("[\x00-\x08\x0a-\x1f\x7f-\x9f  ﻿]")

_KEY_RE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*")

# `|` / `>` with optional indentation and chomping indicators, in either order.
_BLOCK_SCALAR_HEADER_RE = re.compile(r"[|>](?:[1-9][+-]?|[+-][1-9]?)?")

# A plain (unquoted) scalar may not start with one of these.
_PLAIN_FORBIDDEN_FIRST = frozenset(",[]{}#&*!|>'\"%@`")
# These start a plain scalar only when a non-space character follows.
_PLAIN_CONDITIONAL_FIRST = frozenset("-?:")
_FLOW_INDICATORS = frozenset(",[]{}:?")
# YAML 1.1 resolves these to the "value" and "merge" types, not to strings.
_PLAIN_RESERVED = frozenset({"=", "<<"})

# Plain scalars a YAML 1.1 or 1.2 parser resolves to null, a boolean or a
# float keyword rather than a string.
_NON_STRING_WORDS = frozenset(
    {"~", "null", "true", "false", "yes", "no", "on", "off", "y", "n"}
    | {".inf", "+.inf", "-.inf", ".nan"}
)
_SEXAGESIMAL_RE = re.compile(r"[-+]?[0-9][0-9_]*(?::[0-5]?[0-9])+(?:\.[0-9_]*)?")


def _resolves_to_non_string(raw: str) -> bool:
    """Whether YAML reads the plain scalar *raw* as null, a boolean or a number.

    Errs towards True: a glob spelled like a number can simply be quoted.
    """
    if raw.lower() in _NON_STRING_WORDS or _SEXAGESIMAL_RE.fullmatch(raw):
        return True
    digits = raw.replace("_", "")
    for convert in (float, lambda text: int(text, 0)):
        try:
            convert(digits)
        except ValueError:
            continue
        return True
    return False


def _split_commas(value: str, *, quotes: bool) -> list[str]:
    """Split on commas that sit outside ``{}`` braces and outside quotes.

    A glob such as ``**/*.{py,sh}`` carries commas that are part of the
    pattern, so a plain ``split(",")`` would cut it in half. With *quotes*
    (a YAML flow sequence), a quote opens a quoted scalar only as the first
    character of an item: the apostrophe in ``[o'brien/**, src/**]`` is
    literal and the list has two items.
    """
    parts: list[str] = []
    current: list[str] = []
    depth = 0
    quote = ""
    at_item_start = True
    index = 0
    while index < len(value):
        char = value[index]
        if quote:
            if char == quote:
                if quote == "'" and value[index + 1 : index + 2] == "'":
                    current.append(char)  # `''` is an escaped quote
                    index += 1
                else:
                    quote = ""
        elif quotes and at_item_start and char in "\"'":
            quote = char
        elif char == "{":
            depth += 1
        elif char == "}":
            depth = max(depth - 1, 0)
        elif char == "," and depth == 0:
            parts.append("".join(current))
            current = []
            at_item_start = True
            index += 1
            continue
        if char not in " \t":
            at_item_start = False
        current.append(char)
        index += 1
    parts.append("".join(current))
    return parts


def _strip_comment(value: str) -> str:
    """Drop a trailing YAML comment and validate the quoting of what is left.

    A ``#`` starts a comment at the start of the value or after whitespace,
    unless it sits inside quotes. A quote opens a quoted scalar only where one
    can start: as the first character of the value, or, inside a ``[...]``
    flow sequence, as the first character of an item. Anywhere else it is a
    literal character of a plain scalar, as in ``o'brien/**``. Raises
    ``ValueError`` for the two spellings this reader refuses to guess at,
    because Claude Code either rejects the YAML (and then loads the rule at
    every launch) or reads a different string than the one written:

    - a quote that is never closed;
    - a backslash inside double quotes, which YAML treats as an escape
      (``"src/\\q"`` is invalid YAML).
    """
    flow = value.startswith("[")
    quote = ""
    scalar_start = True
    index = 0
    while index < len(value):
        char = value[index]
        if quote == '"':
            if char == "\\":
                raise ValueError(
                    "backslash inside a double-quoted value is a YAML escape; "
                    "use single quotes or drop the backslash"
                )
            if char == '"':
                quote = ""
        elif quote == "'":
            if char == "'":
                if value[index + 1 : index + 2] == "'":
                    index += 1  # `''` is an escaped quote, not the closing one
                else:
                    quote = ""
        elif char in "\"'" and scalar_start:
            quote = char
            scalar_start = False
        elif char == "#" and (index == 0 or value[index - 1] in " \t"):
            return value[:index].strip()
        elif flow and char in "[,":
            scalar_start = True
        elif char not in " \t":
            scalar_start = False
        index += 1
    if quote:
        raise ValueError(f"unclosed {quote} quote in {value.strip()!r}")
    return value.strip()


def _parse_scalar(raw: str, *, flow: bool, string_only: bool) -> str:
    """Return the string a comment-free one-line YAML scalar denotes.

    *flow* is True inside a ``[...]`` sequence, where a plain scalar may not
    contain ``,[]{}``. *string_only* rejects what YAML resolves to something
    other than a string (``null``, ``~``, ``true``, ``1``): a ``paths`` entry
    of that kind is not a glob. Raises ``ValueError`` for every spelling that
    is not certainly valid YAML.
    """
    raw = raw.strip()
    if not raw:
        raise ValueError("an empty value is YAML null")
    if raw[0] == '"':
        inner = raw[1:-1]
        if len(raw) < 2 or raw[-1] != '"' or '"' in inner:
            raise ValueError(f"text outside the double quotes in {raw!r}")
        if "\\" in inner:
            raise ValueError(
                "backslash inside a double-quoted value is a YAML escape; "
                "use single quotes or drop the backslash"
            )
        return inner
    if raw[0] == "'":
        inner = raw[1:-1]
        if len(raw) < 2 or raw[-1] != "'" or "'" in inner.replace("''", ""):
            raise ValueError(f"text outside the single quotes in {raw!r}")
        return inner.replace("''", "'")
    if raw[0] in _PLAIN_FORBIDDEN_FIRST or (
        raw[0] in _PLAIN_CONDITIONAL_FIRST and raw[1:2] in ("", " ", "\t")
    ):
        raise ValueError(
            f"an unquoted value cannot start with {raw[0]!r} in YAML; quote it: {raw!r}"
        )
    if raw in _PLAIN_RESERVED:
        raise ValueError(f"YAML reserves the unquoted value {raw!r}; quote it")
    if raw.endswith(":") or ": " in raw or ":\t" in raw:
        raise ValueError(f"unquoted value reads as a YAML mapping; quote it: {raw!r}")
    if flow and (_FLOW_INDICATORS.intersection(raw) or raw[0] in "-?:"):
        raise ValueError(
            f"an unquoted value inside [...] cannot contain , [ ] {{ }} : ? "
            f"or start with -; quote it: {raw!r}"
        )
    if string_only and _resolves_to_non_string(raw):
        raise ValueError(f"YAML does not read {raw!r} as a string; quote it")
    return raw


def _parse_flow_sequence(value: str, *, string_only: bool) -> list[str]:
    """Parse a one-line ``[a, "b"]`` flow sequence of scalars."""
    if not value.endswith("]"):
        raise ValueError("inline list is not closed on the same line")
    inner = value[1:-1]
    if not inner.strip():
        return []
    return [
        _parse_scalar(raw, flow=True, string_only=string_only)
        for raw in _split_commas(inner, quotes=True)
    ]


def _parse_paths_value(value: str, block_items: list[str]) -> list[str]:
    """Resolve a ``paths:`` value in any of the three forms Claude Code accepts.

    An empty value followed by ``- item`` lines is a block list; ``[a, b]`` is
    an inline list; anything else is one scalar holding comma-separated globs.
    Raises ``ValueError`` when the value is none of those or yields no
    pattern: ``paths:`` with nothing under it, ``null``, ``~`` and ``[]`` all
    leave the rule unscoped in Claude Code.
    """
    if value and block_items:
        raise ValueError("`paths` has both an inline value and list items")
    if not value:
        patterns = [
            _parse_scalar(raw, flow=False, string_only=True) for raw in block_items
        ]
    elif value.startswith("["):
        patterns = _parse_flow_sequence(value, string_only=True)
    else:
        scalar = _parse_scalar(value, flow=False, string_only=True)
        patterns = [part.strip() for part in _split_commas(scalar, quotes=False)]
    if not patterns:
        raise ValueError("`paths` is null or empty, so the rule has no scope")
    if not all(patterns):
        raise ValueError("`paths` holds an empty pattern")
    return patterns


def _check_inline_value(value: str) -> None:
    """Validate a one-line value this reader does not interpret."""
    if value.startswith("["):
        _parse_flow_sequence(value, string_only=False)
    else:
        _parse_scalar(value, flow=False, string_only=False)


def _check_block_scalar(nested: list[tuple[int, str]]) -> None:
    """Validate the free text under a ``|`` / ``>`` header.

    Its lines are indented at least as far as the first one. A less-indented
    line can only be a comment, and it ends the scalar. A whitespace-only
    line before the first one may not be longer than that line's indentation.
    """
    base: int | None = None
    ended = False
    widest_leading_blank = 0
    for indent, text in nested:
        if not text:
            if base is None:
                widest_leading_blank = max(widest_leading_blank, indent)
            continue
        if base is None:
            base = indent
            if widest_leading_blank > base:
                raise ValueError("block scalar starts with an over-indented blank line")
        if ended or base == 0:
            raise ValueError(f"unexpected line after a block scalar: {text!r}")
        if indent < base:
            if not text.startswith("#"):
                raise ValueError(f"block scalar line is under-indented: {text!r}")
            ended = True


def _content_lines(nested: list[tuple[int, str]]) -> list[tuple[int, str]]:
    """Drop the blank and comment lines of a nested block."""
    return [(indent, text) for indent, text in nested if text and text[0] != "#"]


def _check_nested_block(nested: list[tuple[int, str]]) -> None:
    """Validate a block list or a one-level mapping nested under a key.

    Every line sits at one indentation and is either ``- <scalar>`` (all of
    them) or ``key: <scalar>`` (all of them, keys unique).
    """
    lines = _content_lines(nested)
    if not lines:
        return
    base = lines[0][0]
    as_list = lines[0][1].startswith("- ")
    keys: set[str] = set()
    for indent, text in lines:
        if indent != base:
            raise ValueError(f"nested lines are not indented alike: {text!r}")
        if as_list:
            if not text.startswith("- "):
                raise ValueError(f"not a list item: {text!r}")
            _check_inline_value(_strip_comment(text[2:].strip()))
            continue
        key, value = _split_key_line(text)
        if key in keys:
            raise ValueError(f"`{key}` is declared twice")
        keys.add(key)
        _check_inline_value(_strip_comment(value))


def _check_other_key(value: str, nested: list[tuple[int, str]]) -> None:
    """Refuse a non-``paths`` entry that is not certainly valid YAML.

    The entry is not interpreted, but one broken key makes the whole
    frontmatter unparseable for Claude Code, and the rule is then loaded at
    every launch whatever its ``paths`` says.
    """
    value = _strip_comment(value)
    if _BLOCK_SCALAR_HEADER_RE.fullmatch(value):
        _check_block_scalar(nested)
    elif value:
        _check_inline_value(value)
        content = _content_lines(nested)
        if content:
            raise ValueError(f"a value continued on the next line: {content[0][1]!r}")
    else:
        _check_nested_block(nested)


def _paths_from_entry(value: str, nested: list[tuple[int, str]]) -> list[str]:
    """Resolve the ``paths`` entry: its inline value, or its ``- item`` lines."""
    items: list[str] = []
    indents: set[int] = set()
    for indent, text in _content_lines(nested):
        if not text.startswith("- "):
            raise ValueError(f"unexpected line under `paths`: {text!r}")
        indents.add(indent)
        items.append(_strip_comment(text[2:].strip()))
    if len(indents) > 1:
        raise ValueError("`paths` items are not indented alike")
    return _parse_paths_value(_strip_comment(value), items)


def _split_key_line(text: str) -> tuple[str, str]:
    """Split a ``key: value`` line; a trailing comment stays in the value."""
    key, separator, value = text.partition(":")
    key = key.rstrip(" ")
    if not separator or not _KEY_RE.fullmatch(key) or (value and value[0] != " "):
        raise ValueError(f"not a plain `key: value` line: {text!r}")
    return key, value.strip()


def _frontmatter_entries(
    block: list[str],
) -> list[tuple[str, str, list[tuple[int, str]]]]:
    """Group frontmatter lines into ``(key, value, nested lines)`` entries.

    A nested line is one that is indented, or a ``- item`` line at column
    zero; it is kept as ``(indent, text)`` and belongs to the key above it.
    Comment lines and whitespace-only lines are kept too (the latter with an
    empty text), because inside a block scalar they are not neutral.
    """
    entries: list[tuple[str, str, list[tuple[int, str]]]] = []
    for raw in block:
        if _UNSAFE_CHAR_RE.search(raw):
            raise ValueError("control or line-separator character in the frontmatter")
        if "\t" in raw:
            # Forbidden as indentation, and parsers disagree on where else a
            # tab may separate tokens.
            raise ValueError("tab character in the frontmatter; use spaces")
        text = raw.strip()
        indent = len(raw) - len(raw.lstrip(" "))
        if not indent and not text:
            continue
        if indent or text.startswith(("#", "- ")) or text == "-":
            if entries:
                entries[-1][2].append((indent, text))
            elif text and not text.startswith("#"):
                raise ValueError(f"nested line before any key: {text!r}")
            continue
        key, value = _split_key_line(text)
        if any(key == seen for seen, _value, _nested in entries):
            raise ValueError(f"`{key}` is declared twice")
        entries.append((key, value, []))
    return entries


def _parse_frontmatter_paths(block: list[str]) -> list[str]:
    """Extract ``paths`` from the lines between the two frontmatter fences.

    This is a deliberately small reader, not a YAML parser. It accepts
    top-level ``key: value`` lines with unique keys, whole-line comments and
    blanks, and under a key one of: ``- item`` lines at one indentation, a
    one-level ``key: value`` mapping, or the text of a ``|`` / ``>`` block
    scalar. Only ``paths`` is interpreted; the other keys are checked, because
    one broken key invalidates the whole block. Everything else raises
    ``ValueError`` so the caller degrades to "unscoped": a tab or a control
    character anywhere, a line that is not ``key: value`` at column zero, a
    value outside the scalar subset of ``_parse_scalar``, deeper nesting.
    """
    paths: list[str] = []
    for key, value, nested in _frontmatter_entries(block):
        if key == "paths":
            paths = _paths_from_entry(value, nested)
            continue
        try:
            _check_other_key(value, nested)
        except ValueError as exc:
            raise ValueError(f"key `{key}`: {exc}") from exc
    return paths


def _split_lines(text: str) -> list[str]:
    """Split on LF and CRLF only.

    ``str.splitlines`` also splits on form feed, NEL and U+2028/U+2029, which
    would cut a line where Claude Code's YAML parser sees one string. A bare
    CR is left in the line and rejected as a control character.
    """
    return [line.removesuffix("\r") for line in text.split("\n")]


def _frontmatter_bounds(lines: list[str]) -> tuple[int | None, str | None]:
    """Locate the closing fence; return ``(closing_index, error)``.

    ``(None, None)`` means the file has no frontmatter. Frontmatter starts at
    the first byte of the file with a ``---`` line; a file that only looks
    like it has one (BOM, blank line or indentation before the fence) has
    none for Claude Code, and the rule is reported unscoped with the reason.
    """
    first = lines[0] if lines else ""
    if first.rstrip(" \t") != FRONTMATTER_FENCE:
        opener = next((line for line in lines if line.strip("﻿ \t")), "")
        looks_fenced = (
            opener.strip("﻿ \t") == FRONTMATTER_FENCE
            or first.split("\r", 1)[0].strip("﻿ \t") == FRONTMATTER_FENCE
        )
        if not looks_fenced:
            return None, None
        return None, (
            "the frontmatter fence `---` is not the first line of the file "
            "byte-for-byte (BOM, blank line, indentation or bare CR before it)"
        )
    for index in range(1, len(lines)):
        if lines[index].strip(" \t") == FRONTMATTER_FENCE:
            if lines[index][0] != "-":
                return None, "the closing `---` fence is indented"
            return index, None
    return None, "frontmatter is not terminated by a closing `---` line"


def parse_rule(text: str) -> tuple[list[str], str | None, str | None]:
    """Return ``(paths, title, error)`` for a rule file's text.

    *paths* is empty for an unscoped rule. *error* is set when a frontmatter
    block is opened but unterminated, or is not written in the YAML subset
    this reader is certain about; the rule is then treated as unscoped, which
    is what Claude Code does with frontmatter it cannot parse. *title* is the
    first ``# `` heading after the frontmatter block.
    """
    lines = _split_lines(text)
    paths: list[str] = []
    closing, error = _frontmatter_bounds(lines)
    body_start = 0
    if closing is not None:
        body_start = closing + 1
        try:
            paths = _parse_frontmatter_paths(lines[1:closing])
        except ValueError as exc:
            error = f"frontmatter could not be parsed: {exc}"
    elif error is not None:
        # The title scan starts after the line that was meant as the fence.
        body_start = next(
            (
                index + 1
                for index, line in enumerate(lines)
                if line.strip("﻿ \t") == FRONTMATTER_FENCE
            ),
            0,
        )
    title = next(
        (
            line.strip("﻿ \t")[2:].strip()
            for line in lines[body_start:]
            if line.strip("﻿ \t").startswith("# ")
        ),
        None,
    )
    return paths, title, error


def build_rules_info(root: Path, rules_dir: Path) -> tuple[dict, list[str]]:
    """Classify every rule as path-scoped, unscoped or unreadable.

    Returns the ``rules`` report object and the warnings it produced. ``files``
    keeps its original meaning (every rule, repo-relative, in read-plan order);
    ``index``, ``unscoped`` and ``unreadable`` name rules by their path relative
    to the rules directory.
    """
    present = rules_dir.is_dir()
    files: list[str] = []
    index: list[dict] = []
    unscoped: list[str] = []
    unreadable: list[str] = []
    warnings: list[str] = []
    ordered: list[Path] = []
    if present:
        ordered, problems = order_rule_files(rules_dir)
        warnings.extend(
            f"{problem}; rules below it are missing from the index"
            for problem in problems
        )
    for path in ordered:
        repo_rel = _rel_posix(path, root)
        name = path.relative_to(rules_dir).as_posix()
        files.append(repo_rel)
        text, read_error = _safe_read(path)
        if text is None:
            # Not listed as unscoped: there is nothing to read, and whether it
            # was meant to be scoped cannot be known.
            error = read_error or "file disappeared while it was being read"
            unreadable.append(name)
            warnings.append(f"{repo_rel} exists but is unreadable: {error}")
            index.append(
                {
                    "file": name,
                    "title": None,
                    "paths": [],
                    "scoped": False,
                    "error": error,
                }
            )
            continue
        paths, title, error = parse_rule(text)
        if error:
            warnings.append(f"{repo_rel}: {error}; treating the rule as unscoped")
        if not paths:
            unscoped.append(name)
        index.append(
            {
                "file": name,
                "title": title,
                "paths": paths,
                "scoped": bool(paths),
                "error": error,
            }
        )
    info = {
        "dir": _rel_posix(rules_dir, root),
        "present": present,
        "files": files,
        "index": index,
        "unscoped": unscoped,
        "unreadable": unreadable,
    }
    return info, warnings


def _extract_heading_value(text: str, heading: str) -> str | None:
    """Return the first non-blank line under an exact ``## {heading}`` line."""
    lines = text.splitlines()
    target = f"## {heading}"
    for idx, line in enumerate(lines):
        if line.strip() != target:
            continue
        for candidate in lines[idx + 1 :]:
            stripped = candidate.strip()
            if not stripped:
                continue
            return None if stripped.startswith("#") else stripped
        return None
    return None


def _extract_section_body(text: str, heading_marker: str) -> str | None:
    """Return the body between a ``## `` heading containing *heading_marker*
    and the next ``## `` heading (or EOF); None if no such heading exists."""
    lines = text.splitlines()
    start: int | None = None
    for idx, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("## ") and heading_marker in stripped:
            start = idx + 1
            break
    if start is None:
        return None

    end = len(lines)
    for idx in range(start, len(lines)):
        if lines[idx].strip().startswith("## "):
            end = idx
            break
    return "\n".join(lines[start:end])


def _is_design_placeholder(text: str) -> bool | None:
    """Whether DESIGN.md is still the fresh /init template.

    ``True`` when the Background & Purpose section holds only its instructional
    HTML comment, ``False`` when real prose was added, and ``None`` when the
    marker heading is absent altogether — emptiness cannot be judged then, and
    reporting ``False`` (the old behaviour) claimed the document was initialised.
    """
    body = _extract_section_body(text, DESIGN_PLACEHOLDER_HEADING_MARKER)
    if body is None:
        return None
    return HTML_COMMENT_RE.sub("", body).strip() == ""


def build_state_info(root: Path) -> dict:
    """Report STATE.md presence and its ``## Main Agent`` value."""
    path = root / ".claude" / "STATE.md"
    text, error = _safe_read(path)
    return {
        "present": text is not None,
        "path": _rel_posix(path, root),
        "error": error,
        "main_agent": _extract_heading_value(text, "Main Agent") if text else None,
    }


def build_design_info(root: Path) -> dict:
    """Report DESIGN.md presence and whether it is still the /init placeholder."""
    path = root / ".claude" / "docs" / "DESIGN.md"
    text, error = _safe_read(path)
    return {
        "present": text is not None,
        "path": _rel_posix(path, root),
        "error": error,
        # Absent means definitively uninitialised; unreadable means unknowable.
        "placeholder": _is_design_placeholder(text)
        if text is not None
        else (None if error else True),
    }


def build_progress_info(root: Path) -> dict:
    """Report PROGRESS.md presence and how many checkpoint entries it holds."""
    path = root / "PROGRESS.md"
    text, error = _safe_read(path)
    entries = len(PROGRESS_ENTRY_RE.findall(text)) if text is not None else 0
    return {
        "present": text is not None,
        "path": _rel_posix(path, root),
        "error": error,
        "entries": entries,
    }


def build_libraries_info(root: Path, task_libraries: list[str]) -> dict:
    """List library docs, optionally filtered to names relevant to the task."""
    libraries_dir = root / ".claude" / "docs" / "libraries"
    present = libraries_dir.is_dir()
    files = sorted(p.name for p in libraries_dir.glob("*.md")) if present else []

    matched: list[str] = []
    if task_libraries:
        wanted = [_normalize(name) for name in task_libraries]
        for filename in files:
            stem = _normalize(filename[: -len(".md")])
            if any(w in stem or stem in w for w in wanted):
                matched.append(filename)

    return {
        "dir": _rel_posix(libraries_dir, root),
        "present": present,
        "files": files,
        "matched": matched,
    }


def build_report(root: Path, task_libraries: list[str]) -> tuple[dict, int]:
    """Assemble the full load_context.py JSON report; return (report, exit_code)."""
    rules_dir = root / ".claude" / "rules"
    rules, rule_warnings = build_rules_info(root, rules_dir)
    rules_present = rules["present"]

    state = build_state_info(root)
    design = build_design_info(root)
    progress = build_progress_info(root)
    libraries = build_libraries_info(root, task_libraries)

    # Path-scoped rules are indexed, not read: only unscoped rules are in the
    # per-task read plan.
    read_order = [_rel_posix(rules_dir / name, root) for name in rules["unscoped"]]
    if state["present"]:
        read_order.append(state["path"])
    if progress["present"]:
        read_order.append(progress["path"])
    if design["present"]:
        read_order.append(design["path"])
    libraries_dir = root / ".claude" / "docs" / "libraries"
    read_order.extend(
        _rel_posix(libraries_dir / name, root) for name in libraries["matched"]
    )

    missing: list[str] = []
    unreadable: list[str] = []
    if not rules_present:
        missing.append(_rel_posix(rules_dir, root))
    for info in (state, progress, design):
        if info["present"]:
            continue
        (unreadable if info["error"] else missing).append(info["path"])
    unreadable.extend(
        _rel_posix(rules_dir / name, root) for name in rules["unreadable"]
    )

    warnings: list[str] = list(rule_warnings)
    for info in (state, progress, design):
        if info["error"]:
            warnings.append(f"{info['path']} exists but is unreadable: {info['error']}")
    if design["placeholder"] is True:
        warnings.append(
            "DESIGN.md is still the uninitialised /init template; run /init to populate it"
        )
    elif design["present"] and design["placeholder"] is None:
        warnings.append(
            "DESIGN.md has no heading containing "
            f"'{DESIGN_PLACEHOLDER_HEADING_MARKER}', so whether it is still a "
            "placeholder cannot be determined"
        )
    if progress["present"] and progress["entries"] == 0:
        warnings.append(
            "PROGRESS.md holds no checkpoint entries; run /checkpointing to populate it"
        )

    ok = rules_present and state["present"]
    report = {
        "ok": ok,
        "read_order": read_order,
        "rules": rules,
        "state": state,
        "design": design,
        "progress": progress,
        "libraries": libraries,
        "missing": missing,
        "unreadable": unreadable,
        "warnings": warnings,
    }
    return report, (EXIT_OK if ok else EXIT_CONTRACT_VIOLATION)


def main() -> int:
    parser = JsonArgumentParser(
        description="Resolve the context-loader skill's read plan (JSON to stdout)",
    )
    parser.add_argument("--project-root", type=Path, default=PROJECT_ROOT)
    parser.add_argument(
        "--task-libraries",
        default=None,
        help="Comma-separated library names to match against docs/libraries/",
    )
    args = parser.parse_args()

    task_libraries = (
        [name.strip() for name in args.task_libraries.split(",") if name.strip()]
        if args.task_libraries
        else []
    )

    report, exit_code = build_report(args.project_root, task_libraries)
    _emit(report)
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
