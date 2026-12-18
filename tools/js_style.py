"""JavaScript style checks for web/js without Node tooling (ADR-0006, docs/spec/13_ENGINEERING_STANDARDS.md).

Two rules, checked by `tests/test_code_documentation.py` and runnable directly:

1. Every named function, class and method has a description comment on the line
   above it: a `/** ... */` block, or a `//` comment that is not a section divider.
2. Code fits in 120 columns. Text inside string and template literals (interpolations
   included) does not count: wrapping HTML markup would change it, which mirrors the
   `ignoreStrings` / `ignoreTemplateLiterals` options of common JavaScript linters.

The lexer below is deliberately small but exact for this codebase: nested template
literals, regular-expression literals and comments are tokenized, so neither rule is
fooled by code-like text inside a template.

    python tools/js_style.py            # check every first-party module, exit 1 on findings
"""

from __future__ import annotations

import argparse
import bisect
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAX_LINE = 120

_PUNCTUATORS = sorted(
    """>>>= ... === !== **= <<= >>= >>> ?. ?? ??= &&= ||= => == != <= >= && || ++ -- += -= *= /= %= &= |= ^= ** << >>
    { } ( ) [ ] ; , < > + - * / % & | ^ ! ~ ? : = . @ #""".split(),
    key=len,
    reverse=True,
)
_IDENTIFIER = re.compile(r"[A-Za-z_$ -￿][\w$ -￿]*")
_NUMBER = re.compile(
    r"(?:0[xX][0-9a-fA-F_]+|0[bB][01_]+|0[oO][0-7_]+|(?:\d[\d_]*\.?[\d_]*|\.\d[\d_]*)(?:[eE][+-]?\d+)?)n?"
)
_REGEX_FLAGS = re.compile(r"[a-z]*")
# After these keywords a `/` starts a regular expression, not a division.
_KEYWORDS_BEFORE_REGEX = set("return typeof instanceof in of new delete void throw case do else yield await".split())
_DEFINITIONS = [
    re.compile(r"^\s*(?:export\s+(?:default\s+)?)?(?:async\s+)?function\s*\*?\s*(?P<name>[\w$]+)\s*\("),
    re.compile(
        r"^\s*(?:export\s+)?(?:const|let|var)\s+(?P<name>[\w$]+)\s*=\s*(?:async\s+)?"
        r"(?:function\b|(?:\([^()]*(?:\([^()]*\)[^()]*)*\)|[\w$]+)\s*=>)"
    ),
    re.compile(r"^\s*(?:export\s+(?:default\s+)?)?class\s+(?P<name>[\w$]+)"),
]
_METHOD = re.compile(
    r"^\s+(?:static\s+)?(?:async\s+)?(?:get\s+|set\s+)?"
    r"(?P<name>(?!(?:if|for|while|switch|catch|function|return|else)\b)[\w$#]+)\s*\([^;]*\)\s*\{\s*(?:$|[^}]*\}?\s*$)"
)
_DIVIDER = re.compile(r"^//\s*[-=*#~_]{3,}")


@dataclass
class Token:
    """One lexical token: its kind, exact source text and the whitespace before it."""

    kind: str  # ident, num, str, tmpl (a template piece), regex, punct, comment or eof
    text: str
    ws: str


def _regex_allowed(tokens: list[Token]) -> bool:
    """Whether a `/` at this point starts a regular expression (not a division)."""
    prev = next((t for t in reversed(tokens) if t.kind != "comment"), None)
    if prev is None:
        return True
    if prev.kind in ("num", "str", "regex"):
        return False
    if prev.kind == "tmpl":
        return prev.text.endswith("${")
    if prev.kind == "ident":
        return prev.text in _KEYWORDS_BEFORE_REGEX
    return prev.text not in (")", "]", "}")


def lex(src: str) -> list[Token]:
    """Tokenize JavaScript source exactly: joining each token's `ws + text` gives back `src`.

    Raises:
        ValueError: on text the lexer cannot tokenize (for example an unterminated regex).
    """
    tokens: list[Token] = []
    braces: list[int] = []  # open `{` count inside each active template substitution
    i, n = 0, len(src)
    while i < n:
        j = i
        while j < n and src[j] in " \t\r\n﻿":
            j += 1
        ws, i = src[i:j], j
        if i >= n:
            tokens.append(Token("eof", "", ws))
            break
        c = src[i]
        if src.startswith("//", i):
            j = src.find("\n", i)
            j = n if j < 0 else j
            tokens.append(Token("comment", src[i:j], ws))
        elif src.startswith("/*", i):
            j = src.index("*/", i + 2) + 2
            tokens.append(Token("comment", src[i:j], ws))
        elif c in "'\"":
            j = i + 1
            while src[j] != c:
                j += 2 if src[j] == "\\" else 1
            j += 1
            tokens.append(Token("str", src[i:j], ws))
        elif c == "`" or (c == "}" and braces and braces[-1] == 0):
            if c == "}":
                braces.pop()
            j = i + 1
            while True:
                if src[j] == "\\":
                    j += 2
                elif src[j] == "`":
                    j += 1
                    break
                elif src.startswith("${", j):
                    j += 2
                    braces.append(0)
                    break
                else:
                    j += 1
            tokens.append(Token("tmpl", src[i:j], ws))
        elif c == "/" and _regex_allowed(tokens):
            j, in_class = i + 1, False
            while src[j] != "/" or in_class:
                if src[j] == "\n":
                    raise ValueError(f"unterminated regular expression at offset {i}: {src[i : i + 40]!r}")
                if src[j] == "\\":
                    j += 1
                elif src[j] == "[":
                    in_class = True
                elif src[j] == "]":
                    in_class = False
                j += 1
            j = _REGEX_FLAGS.match(src, j + 1).end()
            tokens.append(Token("regex", src[i:j], ws))
        elif (m := _NUMBER.match(src, i)) and (c.isdigit() or c == "."):
            j = m.end()
            tokens.append(Token("num", m.group(), ws))
        elif m := _IDENTIFIER.match(src, i):
            j = m.end()
            tokens.append(Token("ident", m.group(), ws))
        else:
            p = next((p for p in _PUNCTUATORS if src.startswith(p, i) and not _is_ternary_dot(src, i, p)), None)
            if p is None:
                raise ValueError(f"cannot tokenize at offset {i}: {src[i : i + 30]!r}")
            if braces and p in ("{", "}"):
                braces[-1] += 1 if p == "{" else -1
            j = i + len(p)
            tokens.append(Token("punct", p, ws))
        i = j
    return tokens


def _is_ternary_dot(src: str, i: int, punct: str) -> bool:
    """`a?.5:b` is a ternary followed by a number, not optional chaining."""
    return punct == "?." and i + 2 < len(src) and src[i + 2].isdigit()


def code_lengths(src: str) -> list[int]:
    """Columns per line that are code: string and template literal text (interpolations included) count zero."""
    lines = src.split("\n")
    starts = [0]
    for line in lines:
        starts.append(starts[-1] + len(line) + 1)
    literal = [0] * len(lines)
    pos, depth = 0, 0
    for t in lex(src):
        pos += len(t.ws)
        opens = t.kind == "tmpl" and t.text.startswith("`")
        closes = t.kind == "tmpl" and t.text.endswith("`") and len(t.text) > 1
        depth += opens
        if t.kind in ("str", "tmpl") or depth > 0:
            start, end = pos, pos + len(t.text)
            while start < end:
                row = bisect.bisect_right(starts, start) - 1
                stop = min(end, starts[row + 1] - 1)
                literal[row] += stop - start
                start = stop + 1
        depth -= closes
        pos += len(t.text)
    return [len(line) - literal[k] for k, line in enumerate(lines)]


def _template_lines(src: str) -> set[int]:
    """1-based numbers of lines that start inside a template literal."""
    inside, line, depth = set(), 1, 0
    for t in lex(src):
        line += t.ws.count("\n")
        if t.kind == "tmpl":
            depth += t.text.startswith("`")
            for k in range(t.text.count("\n")):
                if depth > 0:
                    inside.add(line + k + 1)
            depth -= t.text.endswith("`") and len(t.text) > 1
        line += t.text.count("\n")
    return inside


def _in_class_body(lines: list[str], i: int) -> bool:
    """Whether line `i` sits directly in a class body (the nearest less-indented line opens a class)."""
    indent = len(lines[i]) - len(lines[i].lstrip())
    for line in reversed(lines[:i]):
        if line.strip() and len(line) - len(line.lstrip()) < indent:
            return bool(re.match(r"^\s*(?:export\s+(?:default\s+)?)?class\b", line))
    return False


def undescribed(src: str) -> list[tuple[int, str]]:
    """(line, name) of each named function, class or method without a description comment above it."""
    lines = src.split("\n")
    skip = _template_lines(src)
    out = []
    for i, line in enumerate(lines):
        if i + 1 in skip:
            continue
        match = next((m for rx in _DEFINITIONS if (m := rx.match(line))), None)
        if match is None and _in_class_body(lines, i):
            match = _METHOD.match(line)
        if match is None:
            continue
        above = next((p.strip() for p in reversed(lines[:i]) if p.strip()), "")
        described = above.endswith("*/") or (above.startswith("//") and not _DIVIDER.match(above))
        if not described:
            out.append((i + 1, match.group("name")))
    return out


def javascript_files() -> list[Path]:
    """First-party dashboard and static portal modules, excluding vendor libraries."""
    listed = subprocess.run(
        ["git", "-C", str(ROOT), "ls-files", "web/js/*.js", "web/portal/*.js"], capture_output=True, text=True
    )
    return [ROOT / rel for rel in listed.stdout.split() if "/vendor/" not in rel]


def findings(paths: list[Path] | None = None) -> list[str]:
    """Human-readable violations of both rules across the given (default: all first-party) files."""
    out = []
    for path in paths or javascript_files():
        src = path.read_text(encoding="utf-8")
        rel = path.relative_to(ROOT).as_posix()
        out += [f"{rel}:{line} {name}: no description comment" for line, name in undescribed(src)]
        out += [
            f"{rel}:{k} code is {n} columns (limit {MAX_LINE})"
            for k, n in enumerate(code_lengths(src), 1)
            if n > MAX_LINE
        ]
    return out


def main(argv: list[str] | None = None) -> int:
    """Command-line entry point: print every finding; exit status 1 if there are any."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("paths", nargs="*", type=Path, help="files to check (default: every first-party module)")
    args = parser.parse_args(argv)
    files = [p.resolve() for p in args.paths] or javascript_files()
    problems = findings(files)
    for problem in problems:
        print(f"[FAIL] {problem}")
    if not problems:
        print(f"[OK] JavaScript: descriptions and {MAX_LINE}-column code lines in {len(files)} modules")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
