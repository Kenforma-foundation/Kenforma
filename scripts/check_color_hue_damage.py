#!/usr/bin/env python3
"""Find .kenforma files the color_hue write-back damaged.

Running a document used to insert ``color_hue = NNN.N,`` into the source
and save it. The line was indented. On a single-line ``Part(...)``, or
on a comment that looked like one, it landed *before* the call and the
file no longer parsed. A part's auto-assigned colour follows its name,
so renaming a part changes its colour. The source does not need a copy
of that colour.

The script does not modify anything. For each damaged file it prints
the fix: delete that line.

    python3 scripts/check_color_hue_damage.py ~/kenforma-designs
    python3 scripts/check_color_hue_damage.py lug.kenforma ~/other

Each path is a ``.kenforma`` file or a directory. A directory is scanned
recursively for ``*.kenforma``. A line counts as damage only when
deleting it leaves no other ``color_hue`` in the file (the old writer
refused to run if that word was already present) and the base writer,
applied to what remains, rebuilds the file byte for byte. Newlines are
compared after ``\\r\\n`` becomes ``\\n``. A keyword inside a multi-line
``Part(...)`` is an old automatic colour line only when its value is
that part name's hue, rounded to one decimal. Deleting that line does
not change the colour. Any other in-call colour was chosen by the
author and is not reported. An in-call line written before Sep 6
carries a per-run hue and is treated as the author's. A file that does
not parse for some other
reason is reported as could not check, with the line that failed.
Exit status is 1 when anything is damaged, 0 when nothing is, 2 when
a path cannot be read.

Limit: a docstring that holds a multi-line ``Part(`` example with the
writer's line in the writer's position is indistinguishable from the
old writer's output, and is reported as damage.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path


# The old writer emitted ``f'{indent}color_hue = {hue:.1f},'``.
# One decimal place, a trailing comma, and leading whitespace.
_HUE_LINE = re.compile(r'^[ \t]+color_hue = (-?\d+\.\d),[ \t]*$')


def _inject_color_hue_b9035b4(source: str, hue: float) -> str:
    """The writer ``KenformaRunner.run`` used at b9035b4.

    Vendored here so the checker can undo that write after the runner
    no longer contains it. A line is damage only when this function,
    applied to the file with that line removed, rebuilds the original.
    """
    lines = source.splitlines(keepends=True)
    part_start = None
    for i, line in enumerate(lines):
        stripped = line.lstrip()
        if stripped.startswith('Part(') or 'Part(' in line and '=' in line:
            part_start = i
            break
    if part_start is None:
        return source

    depth = 0
    part_end = None
    for i in range(part_start, len(lines)):
        for ch in lines[i]:
            if ch == '(':
                depth += 1
            elif ch == ')':
                depth -= 1
                if depth == 0:
                    part_end = i
                    break
        if part_end is not None:
            break

    if part_end is None:
        return source

    indent = '    '
    for line in lines[part_start + 1:part_end]:
        stripped = line.lstrip()
        if stripped and not stripped.startswith('#'):
            indent = line[:len(line) - len(line.lstrip())]
            break

    hue_line = f'{indent}color_hue = {hue:.1f},\n'
    lines.insert(part_end, hue_line)
    return ''.join(lines)


def _normalize_newlines(source: str) -> str:
    """``\\r\\n`` and a lone ``\\r`` become ``\\n`` before the byte compare."""
    return source.replace('\r\n', '\n').replace('\r', '\n')


def _random_part_hue_b9035b4(seed: str) -> float:
    """The hue ``KenformaRunner`` stored for a part name at b9035b4.

    Mirrors ``kenforma.color.oklch.random_part_hue``, which the runner
    called and then formatted with ``.1f``. Copied here so this script
    stays on the standard library and does not follow another checkout.
    """
    digest = hashlib.blake2b(str(seed).encode('utf-8'), digest_size=8).digest()
    return int.from_bytes(digest, 'big') / 2.0 ** 64 * 360.0


def _name_hue_text(name: str) -> str:
    """The hue the old writer stored for this part name, one decimal."""
    return f'{_random_part_hue_b9035b4(name):.1f}'


def _in_call_name_hues(source: str) -> dict[int, str | None]:
    """``color_hue`` keyword line → the call's name hue, or None.

    None means the call has no string literal ``name=``, so the line
    cannot be the writer's value. Empty when the file does not parse.
    """
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return {}
    found: dict[int, str | None] = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name = None
        hue_lines: list[int] = []
        for keyword in node.keywords:
            if keyword.arg == 'name' and isinstance(keyword.value, ast.Constant):
                if isinstance(keyword.value.value, str):
                    name = keyword.value.value
            if (
                keyword.arg == 'color_hue'
                and isinstance(keyword.value, ast.Constant)
                and keyword.lineno
            ):
                hue_lines.append(keyword.lineno)
        if not hue_lines:
            continue
        hue = _name_hue_text(name) if name is not None else None
        for lineno in hue_lines:
            found[lineno] = hue
    return found


def classify_writer_lines(
    source: str,
) -> tuple[list[tuple[int, str]], list[tuple[int, str]]]:
    """``(damage, optional)`` lines from undoing the old writer.

    Line N is the writer's line when both of these hold:

    * deleting it leaves no other ``color_hue`` in the file
    * ``_inject_color_hue_b9035b4`` on what remains rebuilds the file

    The comparison is after ``\\r\\n`` → ``\\n``. A match that parses as
    a call keyword is optional only when the value is that call's name
    hue, rounded to one decimal. Any other in-call colour is the
    author's and is not reported. A match that is not a call keyword
    is damage.
    """
    text = _normalize_newlines(source)
    lines = text.splitlines(keepends=True)
    name_hues: dict[int, str | None] | None = None
    damage: list[tuple[int, str]] = []
    optional: list[tuple[int, str]] = []
    for index, line in enumerate(lines):
        bare = line[:-1] if line.endswith('\n') else line
        match = _HUE_LINE.match(bare)
        if match is None:
            continue
        rest = ''.join(lines[:index] + lines[index + 1:])
        if 'color_hue' in rest:
            continue
        rebuilt = _normalize_newlines(
            _inject_color_hue_b9035b4(rest, float(match.group(1))),
        )
        if rebuilt != text:
            continue
        item = (index + 1, bare)
        if name_hues is None:
            name_hues = _in_call_name_hues(text)
        if (index + 1) in name_hues:
            if name_hues[index + 1] == match.group(1):
                optional.append(item)
        else:
            damage.append(item)
    return damage, optional


def stray_color_hue_lines(source: str) -> list[tuple[int, str]]:
    """Lines the old writer inserted outside a call keyword."""
    damage, _optional = classify_writer_lines(source)
    return damage


@dataclass
class Finding:
    path: Path
    source: str = ''
    syntax: str = ''
    syntax_line: int | None = None
    stray: list[tuple[int, str]] = field(default_factory=list)
    optional: list[tuple[int, str]] = field(default_factory=list)

    @property
    def damaged(self) -> bool:
        """The old writer's line is in the file, and deleting it is the fix."""
        return bool(self.stray)

    @property
    def unchecked(self) -> bool:
        """The file could not be checked, and it is not the writer's line.

        A syntax error, a read error, or bytes that are not UTF-8. The
        report says ``could not check``. It is not damage.
        """
        return bool(self.syntax) and not self.stray


def inspect_source(path: Path, source: str) -> Finding:
    damage, optional = classify_writer_lines(source)
    finding = Finding(
        path=path,
        source=source,
        stray=damage,
        optional=optional,
    )
    try:
        ast.parse(source)
    except SyntaxError as exc:
        where = f'line {exc.lineno}' if exc.lineno else 'unknown line'
        finding.syntax = f'{type(exc).__name__}: {exc.msg} ({where})'
        finding.syntax_line = exc.lineno
    return finding


def inspect_file(path: Path) -> Finding:
    try:
        source = path.read_text(encoding='utf-8')
    except OSError as exc:
        return Finding(path=path, syntax=f'could not read: {exc}')
    except UnicodeDecodeError as exc:
        return Finding(path=path, syntax=f'not UTF-8: {exc}')
    return inspect_source(path, source)


def iter_kenforma(directory: Path):
    return sorted(p for p in directory.rglob('*.kenforma') if p.is_file())


def collect_kenforma(paths: list[Path]) -> tuple[list[Path], list[str]]:
    """``.kenforma`` files from files and directories, plus path errors.

    A directory is walked. A ``.kenforma`` file is taken as itself. The
    same file reached twice is listed once. A missing path, or a file
    that is not ``.kenforma``, is an error string and is not scanned.
    """
    files: list[Path] = []
    errors: list[str] = []
    seen: set[Path] = set()

    def add(path: Path) -> None:
        key = path.resolve()
        if key in seen:
            return
        seen.add(key)
        files.append(path)

    for path in paths:
        if path.is_dir():
            for item in iter_kenforma(path):
                add(item)
        elif path.is_file() and path.suffix == '.kenforma':
            add(path)
        elif path.is_file():
            errors.append(f'not a .kenforma file: {path}')
        else:
            errors.append(f'not a file or directory: {path}')
    return files, errors


def fix_lines(finding: Finding) -> list[str]:
    """The repair, as lines of text. Empty when the file is clean.

    Plain words. The file path is printed above these lines. The only
    number in them is the line to delete. An in-call insert is not
    damage, so it is not listed here.
    """
    if finding.stray:
        lines = [f'Delete line {number}.' for number, _text in finding.stray]
        lines.append(
            'The colour follows the part name, so the file does not need that line.'
        )
        if finding.syntax:
            lines.append('The file will not run until that line is gone.')
        return lines
    return []


def optional_lines(finding: Finding) -> list[str]:
    """An in-call line whose value is the part name's hue.

    Deleting it does not change the colour. An author's colour is not
    listed here, and neither is damage.
    """
    if not finding.optional or finding.stray:
        return []
    return [
        (
            f'Line {number} is an old automatic colour line. '
            'Deleting it does not change the colour.'
        )
        for number, _text in finding.optional
    ]


def format_finding(finding: Finding) -> str:
    rows = [str(finding.path)]
    if finding.unchecked:
        rows.append(f'  could not check: {finding.syntax}')
        if finding.syntax_line and finding.source:
            raw = finding.source.splitlines()
            if 1 <= finding.syntax_line <= len(raw):
                rows.append(
                    f'  line {finding.syntax_line}: {raw[finding.syntax_line - 1]}'
                )
        rows.append('  This check does not change the file.')
        return '\n'.join(rows)
    if finding.syntax:
        rows.append(f'  does not parse: {finding.syntax}')
    if finding.syntax_line and finding.source:
        raw = finding.source.splitlines()
        if 1 <= finding.syntax_line <= len(raw):
            rows.append(
                f'  line {finding.syntax_line}: {raw[finding.syntax_line - 1]}'
            )
    for number, text in finding.stray:
        rows.append(
            f'  color_hue outside Part(...) at line {number}: {text.strip()}'
        )
    for line in fix_lines(finding):
        rows.append(f'  {line}')
    for line in optional_lines(finding):
        rows.append(f'  {line}')
    return '\n'.join(rows)


def format_report(findings: list[Finding], checked: int) -> str:
    damaged = [item for item in findings if item.damaged]
    unchecked = [item for item in findings if item.unchecked]
    optional = [
        item for item in findings
        if item.optional and not item.damaged and not item.unchecked
    ]
    summary = f'checked {checked} .kenforma file(s), {len(damaged)} damaged'
    if unchecked:
        summary += f', {len(unchecked)} could not check'
    if optional:
        summary += f', {len(optional)} optional'
    blocks = [format_finding(item) for item in damaged]
    blocks.extend(format_finding(item) for item in unchecked)
    blocks.extend(format_finding(item) for item in optional)
    if not blocks:
        return summary
    return '\n\n'.join(blocks + [summary])


def check_paths(paths: list[Path]) -> tuple[int, str]:
    """Return ``(exit_status, report)`` for files and directories.

    0 clean, 1 damage, 2 a path cannot be read. When a path is unreadable
    and a file is also damaged, the status is 1 and the report names both.
    An optional in-call line does not change the status.
    """
    files, errors = collect_kenforma(paths)
    findings = [inspect_file(path) for path in files]
    damaged = any(item.damaged for item in findings)
    report = format_report(findings, len(files))
    if errors:
        report = '\n'.join([*errors, report])
    if damaged:
        return 1, report
    if errors:
        return 2, report
    return 0, report


def check_directory(directory: Path) -> tuple[int, str]:
    """Return ``(exit_status, report)`` for one directory.

    0 clean, 1 damage, 2 the directory cannot be read.
    """
    if not directory.is_dir():
        return 2, f'not a directory: {directory}'
    return check_paths([directory])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            'Flag .kenforma files that contain the colour line an old '
            'run used to insert. Prints the fix. Does not modify files.'
        ),
    )
    parser.add_argument(
        'paths',
        nargs='+',
        type=Path,
        help='.kenforma files, or directories scanned recursively',
    )
    args = parser.parse_args(argv)
    status, report = check_paths(args.paths)
    print(report)
    return status


if __name__ == '__main__':
    sys.exit(main())
