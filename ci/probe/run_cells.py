#!/usr/bin/env python3
"""Serial DPI/font probe cells for ``.github/workflows/probe.yml``.

One process, one cell after another: a parallel six-cell probe overloaded
a box on 2026-11-23. Default pytest has no xdist (``-p no:xdist``);
``-n`` / ``--numprocesses`` is refused above 4.

Inputs arrive through the environment (never unquoted shell expansion):

* ``PROBE_CELLS`` — comma-separated ``box96`` / ``dv144`` names
* ``PYTEST_ARGS`` — pytest file/node/flag string (``shlex.split``)
* ``PROBE_PYTHON`` — interpreter that has kenforma (job venv)
* ``DEJAVU_CONF`` — path to ``ci/probe/dejavu-only.conf``
* ``PROBE_REF`` / ``PROBE_LABEL`` — echoed in the step summary
"""
from __future__ import annotations

import os
import re
import shlex
import subprocess
import sys
from pathlib import Path


CELL_RE = re.compile(r'^(box|dv)(96|120|144)$')
MAX_N = 4
DEJAVU_DIRS = (
    Path('/usr/share/fonts/truetype/dejavu'),
    Path('/usr/share/fonts/truetype/ttf-dejavu'),
)
CACHE_DIR = Path('/tmp/kf-probe-fc-dejavu')


def die(message: str, code: int = 1) -> None:
    sys.stderr.write(f'::error::{message}\n')
    raise SystemExit(code)


def parse_cells(raw: str) -> list[tuple[str, str, str]]:
    """Return ``(cell, font, dpi)`` rows. Duplicate or unknown names fail."""
    parts = [item.strip() for item in raw.split(',')]
    parts = [item for item in parts if item]
    if not parts:
        die('probe cells is empty')
    seen: set[str] = set()
    rows: list[tuple[str, str, str]] = []
    for cell in parts:
        match = CELL_RE.fullmatch(cell)
        if match is None:
            die(
                f'unknown probe cell {cell!r}; want box96, box120, box144, '
                'dv96, dv120, dv144'
            )
        if cell in seen:
            die(f'duplicate probe cell {cell!r}')
        seen.add(cell)
        rows.append((cell, match.group(1), match.group(2)))
    return rows


def _n_value(args: list[str]) -> str | None:
    index = 0
    found: str | None = None
    while index < len(args):
        arg = args[index]
        if arg in ('-n', '--numprocesses'):
            if index + 1 >= len(args):
                die(f'probe: {arg} needs a value')
            found = args[index + 1]
            index += 2
            continue
        if arg.startswith('-n') and arg != '-n':
            found = arg[2:]
        elif arg.startswith('--numprocesses='):
            found = arg.split('=', 1)[1]
        index += 1
    return found


def pytest_argv(pytest_args: str) -> list[str]:
    """``-m pytest -q -p no:cacheprovider`` plus user args.

    Default ``-p no:xdist``. A ``-n`` / ``--numprocesses`` of 1..4 is
    allowed; ``auto`` and anything above 4 are refused.
    """
    if not pytest_args.strip():
        die('pytest_args is empty; refusing to collect the whole suite')
    user = shlex.split(pytest_args)
    workers = _n_value(user)
    extra: list[str] = []
    if workers is None:
        extra = ['-p', 'no:xdist']
    elif workers == 'auto':
        die(f'probe refuses pytest -n auto (max {MAX_N})')
    else:
        try:
            count = int(workers)
        except ValueError:
            die(f'probe refuses pytest -n {workers!r} (max {MAX_N})')
        if count < 1 or count > MAX_N:
            die(f'probe refuses pytest -n {workers} (max {MAX_N})')
    return ['-m', 'pytest', '-q', '-p', 'no:cacheprovider', *extra, *user]


def tail_line(text: str) -> str:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return lines[-1] if lines else ''


def md_cell(text: str) -> str:
    return text.replace('|', '\\|').replace('\n', ' ').replace('\r', '')


def _require_dejavu(conf: Path) -> None:
    if not any(path.is_dir() for path in DEJAVU_DIRS):
        die(
            'DejaVu fonts are missing on this runner (expected '
            'fonts-dejavu-core under /usr/share/fonts/truetype/dejavu); '
            'the job does not apt-install packages'
        )
    if not conf.is_file():
        die(f'DejaVu fontconfig {conf} is missing')


def run_cells() -> int:
    cells = parse_cells(os.environ.get('PROBE_CELLS', ''))
    argv_tail = pytest_argv(os.environ.get('PYTEST_ARGS', ''))
    python = os.environ.get('PROBE_PYTHON') or sys.executable
    workspace = Path(os.environ.get('GITHUB_WORKSPACE') or '.')
    conf = Path(
        os.environ.get('DEJAVU_CONF')
        or str(workspace / 'ci' / 'probe' / 'dejavu-only.conf')
    )
    temp = Path(os.environ.get('RUNNER_TEMP') or '/tmp')
    log_dir = temp / 'probe-logs'
    out_dir = temp / 'probe-out'
    log_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    if any(font == 'dv' for _cell, font, _dpi in cells):
        _require_dejavu(conf)
        CACHE_DIR.mkdir(parents=True, exist_ok=True)

    rows: list[tuple[str, str, str]] = []
    failed = 0
    for cell, font, dpi in cells:
        env = os.environ.copy()
        env['QT_QPA_PLATFORM'] = 'offscreen'
        env['QT_FONT_DPI'] = dpi
        if font == 'dv':
            env['FONTCONFIG_FILE'] = str(conf)
        else:
            env.pop('FONTCONFIG_FILE', None)
        basetemp = out_dir / cell
        basetemp.mkdir(parents=True, exist_ok=True)
        cmd = [python, *argv_tail, f'--basetemp={basetemp}']
        log_path = log_dir / f'{cell}.log'
        print(f'::group::{cell} QT_FONT_DPI={dpi} font={font}', flush=True)
        proc = subprocess.run(
            cmd,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            encoding='utf-8',
            errors='replace',
            check=False,
        )
        output = proc.stdout or ''
        log_path.write_text(output, encoding='utf-8')
        sys.stdout.write(output)
        if not output.endswith('\n'):
            sys.stdout.write('\n')
        sys.stdout.flush()
        print('::endgroup::', flush=True)
        result = 'pass' if proc.returncode == 0 else 'fail'
        if proc.returncode != 0:
            failed = 1
        rows.append((cell, result, tail_line(output)))
        print(f'{cell}: {result} (exit {proc.returncode})', flush=True)

    label = os.environ.get('PROBE_LABEL', '')
    ref = os.environ.get('PROBE_REF', '')
    summary_lines = [
        '### Probe',
        '',
        f'- ref: `{md_cell(ref)}`',
        f'- label: {md_cell(label) if label else "(none)"}',
        f'- cells: {", ".join(cell for cell, _font, _dpi in cells)}',
        '',
        '| cell | result | tail |',
        '| --- | --- | --- |',
    ]
    for cell, result, tail in rows:
        summary_lines.append(f'| {cell} | {result} | `{md_cell(tail)}` |')
    text = '\n'.join(summary_lines) + '\n'
    summary = os.environ.get('GITHUB_STEP_SUMMARY')
    if summary:
        with open(summary, 'a', encoding='utf-8') as handle:
            handle.write(text)
    else:
        sys.stdout.write(text)
        sys.stdout.flush()
    return failed


def main() -> None:
    raise SystemExit(run_cells())


if __name__ == '__main__':
    main()
