#!/usr/bin/env python3
"""
Headless MOOSE Exodus → VisIt smoke.

Opens an Exodus file, Pseudocolor-plots a named field, and
SaveWindow's a PNG. Exit 0 only when that PNG is a real image.
VisIt must be on PATH as ``visit`` or ``visit-cli``. On
aduggleby the Lead is installing conda env ``visit``; activate
that env (or pass ``--visit-bin``) before running.

Usage
-----
    python scripts/visit_exodus_smoke.py \\
        --exodus fem/pipe_expansion_loop/path_a_shell_linear_static.e \\
        --var vonmises_stress \\
        --out-png /tmp/path_a_vonmises.png

    python scripts/visit_exodus_smoke.py \\
        --exodus fem/lifting_eye/lifting_eye_linear_static.e \\
        --var vonmises_stress \\
        --out-png /tmp/lifting_eye_vonmises.png \\
        --visit-bin "${KENFORMA_VISIT:-visit}"

VisIt is invoked as ``visit -cli -nowin -s <session>`` or
``visit-cli -nowin -s <session>``. The session script calls
OpenDatabase, AddPlot("Pseudocolor", var), DrawPlots, then
SaveWindowAttributes → PNG. Open / plot / save failure exits
non-zero. DualBrep / CADFS stay parked.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


PNG_MAGIC = b'\x89PNG\r\n\x1a\n'

SESSION_TEMPLATE = r'''
import os
import sys

exodus = {exodus!r}
var = {var!r}
out_png = {out_png!r}


def fail(code, msg):
    sys.stderr.write(msg + "\n")
    sys.exit(code)


try:
    opened = OpenDatabase(exodus)
except Exception as exc:
    fail(2, "OpenDatabase raised: %s" % exc)
if not opened:
    fail(2, "OpenDatabase failed: %s" % exodus)

try:
    plotted = AddPlot("Pseudocolor", var)
except Exception as exc:
    fail(3, "AddPlot raised: %s" % exc)
if not plotted:
    fail(3, "AddPlot failed: %s" % var)

try:
    drawn = DrawPlots()
except Exception as exc:
    fail(4, "DrawPlots raised: %s" % exc)
if not drawn:
    fail(4, "DrawPlots failed")

out_dir = os.path.dirname(out_png) or "."
out_name = os.path.splitext(os.path.basename(out_png))[0]
if out_dir and not os.path.isdir(out_dir):
    os.makedirs(out_dir)

s = SaveWindowAttributes()
s.format = s.PNG
s.fileName = out_name
s.family = 0
s.outputToCurrentDirectory = 0
s.outputDirectory = os.path.abspath(out_dir)
s.screenCapture = 0
s.width = 800
s.height = 600
SetSaveWindowAttributes(s)

try:
    saved = SaveWindow()
except Exception as exc:
    fail(5, "SaveWindow raised: %s" % exc)
if not saved:
    fail(5, "SaveWindow failed")
sys.stdout.write("SAVED %s\n" % saved)
sys.exit(0)
'''


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        '--exodus',
        required=True,
        help='Exodus II result (.e / .exo) VisIt should open',
    )
    parser.add_argument(
        '--var',
        required=True,
        help='Field to Pseudocolor (e.g. vonmises_stress)',
    )
    parser.add_argument(
        '--out-png',
        required=True,
        dest='out_png',
        help='Destination PNG path',
    )
    parser.add_argument(
        '--visit-bin',
        default=None,
        dest='visit_bin',
        help=(
            'VisIt executable. Default: $KENFORMA_VISIT when that '
            'pin is executable, otherwise visit or visit-cli on PATH'
        ),
    )
    return parser.parse_args(argv)


def _pin_executable(candidate):
    """Resolve one pin to an executable file, or None.

    A missing, empty, or unusable pin returns None. This never raises.
    """
    if not isinstance(candidate, str):
        return None
    text = candidate.strip()
    if not text:
        return None
    try:
        path = Path(text).expanduser()
        if path.is_file() and os.access(path, os.X_OK):
            return path
    except Exception:
        return None
    try:
        found = shutil.which(text)
    except Exception:
        return None
    if not found:
        return None
    try:
        resolved = Path(found)
        if resolved.is_file() and os.access(resolved, os.X_OK):
            return resolved
    except Exception:
        return None
    return None


def resolve_visit_bin(explicit=None):
    """Return the VisIt CLI binary, or None if it is not available.

    ``--visit-bin`` wins when it names an executable. Otherwise
    ``KENFORMA_VISIT`` is tried (absolute path or a command name).
    An unset, empty, or unusable pin falls back to ``visit`` then
    ``visit-cli`` on PATH via ``shutil.which``. This function does
    not raise. Lead is installing conda env ``visit`` on aduggleby;
    activate that env, export ``KENFORMA_VISIT``, or pass
    ``--visit-bin``.
    """
    if explicit:
        try:
            return _pin_executable(explicit)
        except Exception:
            return None
    try:
        env_pin = os.environ.get('KENFORMA_VISIT') or ''
    except Exception:
        env_pin = ''
    if isinstance(env_pin, str) and env_pin.strip():
        try:
            pinned = _pin_executable(env_pin)
        except Exception:
            pinned = None
        if pinned is not None:
            return pinned
    for name in ('visit', 'visit-cli'):
        try:
            found = _pin_executable(name)
        except Exception:
            found = None
        if found is not None:
            return found
    return None


def visit_argv(visit_bin: Path, session_script: Path):
    """``visit -cli -nowin -s`` or ``visit-cli -nowin -s``."""
    name = visit_bin.name
    script = str(session_script)
    binary = str(visit_bin)
    if name in ('visit-cli', 'visitcli'):
        return [binary, '-nowin', '-s', script]
    return [binary, '-cli', '-nowin', '-s', script]


def render_session_script(exodus: Path, var: str, out_png: Path) -> str:
    return SESSION_TEMPLATE.format(
        exodus=str(exodus),
        var=var,
        out_png=str(out_png),
    )


def is_png(path: Path) -> bool:
    try:
        with path.open('rb') as handle:
            return handle.read(8) == PNG_MAGIC
    except OSError:
        return False


def _saved_path_from_stdout(stdout: str) -> Path | None:
    for line in stdout.splitlines():
        if line.startswith('SAVED '):
            raw = line[6:].strip()
            if raw:
                return Path(raw)
    return None


def _accept_png(candidate: Path, dest: Path) -> bool:
    if not candidate.is_file() or not is_png(candidate):
        return False
    if candidate.resolve() != dest.resolve():
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(candidate.read_bytes())
    return is_png(dest)


def run_visit(exodus: Path, var: str, out_png: Path, visit_bin: Path) -> int:
    out_png.parent.mkdir(parents=True, exist_ok=True)
    session_text = render_session_script(exodus, var, out_png)
    with tempfile.TemporaryDirectory(prefix='kenforma-visit-') as tmp:
        session = Path(tmp) / 'visit_session.py'
        session.write_text(session_text, encoding='utf-8')
        cmd = visit_argv(visit_bin, session)
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                check=False,
            )
        except OSError as exc:
            sys.stderr.write(f'failed to invoke VisIt ({cmd[0]}): {exc}\n')
            return 1
        sys.stdout.write(proc.stdout)
        sys.stderr.write(proc.stderr)
        if proc.returncode != 0:
            return proc.returncode if proc.returncode else 1
        if _accept_png(out_png, out_png):
            return 0
        saved = _saved_path_from_stdout(proc.stdout or '')
        if saved is not None and _accept_png(saved, out_png):
            return 0
        sibling = out_png.with_suffix('.png')
        if sibling != out_png and _accept_png(sibling, out_png):
            return 0
        sys.stderr.write(
            f'SaveWindow reported success but {out_png} is not a PNG\n'
        )
        return 5


def main(argv=None) -> int:
    args = parse_args(argv)
    exodus = Path(args.exodus).expanduser()
    if not exodus.is_file():
        sys.stderr.write(f'Exodus file not found: {exodus}\n')
        return 2
    out_png = Path(args.out_png).expanduser()
    visit_bin = resolve_visit_bin(args.visit_bin)
    if visit_bin is None:
        sys.stderr.write(
            'visit / visit-cli not on PATH. Activate conda env '
            "'visit' on aduggleby (Lead is installing it) or pass "
            '--visit-bin.\n'
        )
        return 1
    return run_visit(exodus.resolve(), args.var, out_png, visit_bin)


if __name__ == '__main__':
    sys.exit(main())
