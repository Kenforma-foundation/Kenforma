"""
tests/test_occ_gate_ezdxf_pin.py
================================
occ-gate prep.sh must install under the shared ezdxf pin.

#3442 pinned ``ezdxf==1.4.4`` only in ``ci/constraints-qt.txt``, which
hardware.yml (and ci.yml targeted) pass with ``-c``. ``ci/occ-gate/prep.sh``
still ran ``pip install -e '<tree>[dev]'`` with no constraints.
``setup.py`` allows ``ezdxf>=1.1,<2`` and the occ lock has no ezdxf, so
a fresh gate venv took ezdxf 1.4.5 (uploaded 2026-10-16) and the R12
byte pins failed on checkpoint occ (#3446, run 39016182396 @ 7e8ced12).

The pin lives in ``ci/constraints-ezdxf.txt``. prep.sh passes that file
with ``-c`` (not ``constraints-qt.txt``, whose Qt wheels must not enter
the occ venv). ``constraints-qt.txt`` includes it, so hardware.yml keeps
the same version without a second copy.

Owned by the QA seat. Pure Python; reads prep.sh and the two constraints
files.
"""

from __future__ import annotations

import re
import shlex
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent.parent
PREP_SH = REPO_ROOT / 'ci' / 'occ-gate' / 'prep.sh'
EZDXF_CONSTRAINTS = 'ci/constraints-ezdxf.txt'
QT_CONSTRAINTS = 'ci/constraints-qt.txt'
EZDXF_PIN = 'ezdxf==1.4.4'
BUMP_COMMENT = 'bump together with a deliberate pin review'
_REQ = re.compile(r'^([A-Za-z0-9][A-Za-z0-9._-]*)\s*(?:\[([^\]]*)\])?\s*(.*)$')
_HERE = re.compile(r'^\$\{?here\}?/')


def _read(path: str) -> str:
    return (REPO_ROOT / path).read_text(encoding='utf-8')


def _code(text: str) -> str:
    return '\n'.join(
        line for line in text.splitlines() if not line.lstrip().startswith('#'))


def _logical_lines(run: str) -> list[str]:
    lines: list[str] = []
    pending = ''
    for raw in run.splitlines():
        line = raw.rstrip()
        if line.endswith('\\'):
            pending += line[:-1] + ' '
            continue
        lines.append(pending + line)
        pending = ''
    if pending:
        lines.append(pending)
    return lines


def _name(text: str) -> str:
    return re.sub(r'[-_.]+', '-', text).lower()


def _requirement(text: str) -> tuple[str, str]:
    match = _REQ.match(text.strip())
    assert match, f'unparsed requirement {text!r}'
    return _name(match.group(1)), (match.group(3) or '').strip()


def _pip_install_args(prep: str) -> list[str]:
    lines = _logical_lines(_code(prep))
    calls = [line for line in lines if 'pip install' in line and '-e' in line]
    assert len(calls) == 1, f'want one pip install -e in prep.sh: {calls}'
    return shlex.split(calls[0], comments=True)


def _constraint_paths(args: list[str]) -> list[str]:
    paths: list[str] = []
    i = 0
    while i < len(args):
        arg = args[i]
        if arg in ('-c', '--constraint'):
            paths.append(args[i + 1])
            i += 2
        elif arg.startswith('--constraint='):
            paths.append(arg.split('=', 1)[1])
            i += 1
        else:
            i += 1
    return paths


def _resolve_here(path: str) -> str:
    if _HERE.match(path):
        return 'ci/' + _HERE.sub('', path)
    return path


def _includes(text: str) -> list[str]:
    found: list[str] = []
    for raw in text.splitlines():
        line = raw.split('#', 1)[0].strip()
        if line.startswith('-c ') or line.startswith('--constraint '):
            found.append(line.split(None, 1)[1].strip())
        elif line.startswith('--constraint='):
            found.append(line.split('=', 1)[1].strip())
    return found


def _ezdxf_specs(text: str) -> list[str]:
    specs: list[str] = []
    for raw in text.splitlines():
        code = raw.split('#', 1)[0].strip()
        if not code or code.startswith('-'):
            continue
        name, spec = _requirement(code)
        if name == 'ezdxf':
            specs.append(spec)
    return specs


def assert_occ_gate_pins_ezdxf(prep: str, read=_read) -> None:
    args = _pip_install_args(prep)
    resolved = [_resolve_here(path) for path in _constraint_paths(args)]
    assert EZDXF_CONSTRAINTS in resolved, (
        f'prep.sh pip install does not pass -c {EZDXF_CONSTRAINTS}: {args}')
    assert not any(path.endswith('constraints-qt.txt') for path in resolved), (
        f'prep.sh must not pass constraints-qt.txt into the occ venv: {resolved}')

    ezdxf_text = read(EZDXF_CONSTRAINTS)
    assert BUMP_COMMENT in ezdxf_text, (
        f'{EZDXF_CONSTRAINTS} lost {BUMP_COMMENT!r}')
    specs = _ezdxf_specs(ezdxf_text)
    assert specs == ['==1.4.4'], (
        f'{EZDXF_CONSTRAINTS} ezdxf spec {specs!r}; want ==1.4.4')
    assert EZDXF_PIN in {
        line.split('#', 1)[0].strip() for line in ezdxf_text.splitlines()
    }

    qt_text = read(QT_CONSTRAINTS)
    includes = _includes(qt_text)
    assert 'constraints-ezdxf.txt' in includes, (
        f'{QT_CONSTRAINTS} must include constraints-ezdxf.txt; got {includes}')
    assert _ezdxf_specs(qt_text) == [], (
        f'{QT_CONSTRAINTS} must not pin ezdxf itself; one source of truth')


def test_prep_installs_under_the_shared_ezdxf_pin():
    assert_occ_gate_pins_ezdxf(PREP_SH.read_text(encoding='utf-8'))


def test_each_mutant_fails_the_pin():
    """One mutant per property. A survivor means the pin is decorative."""
    prep = PREP_SH.read_text(encoding='utf-8')
    files = {
        EZDXF_CONSTRAINTS: _read(EZDXF_CONSTRAINTS),
        QT_CONSTRAINTS: _read(QT_CONSTRAINTS),
    }

    def read_files(path: str) -> str:
        return files.get(path, _read(path))

    assert_occ_gate_pins_ezdxf(prep, read=read_files)  # positive control

    def dies(trial_prep: str | None = None, **changed) -> None:
        trial_files = dict(files)
        trial_files.update(changed)
        try:
            assert_occ_gate_pins_ezdxf(
                prep if trial_prep is None else trial_prep,
                read=lambda path: trial_files.get(path, _read(path)))
        except (AssertionError, KeyError, IndexError, ValueError):
            return
        raise AssertionError('mutant survived')

    # Main before this fix: no -c on the occ-gate pip line.
    dies(trial_prep=prep.replace(' -c "$here/constraints-ezdxf.txt"', ''))
    dies(trial_prep=prep.replace(
        '-c "$here/constraints-ezdxf.txt" ',
        '# -c "$here/constraints-ezdxf.txt" '))
    # Qt constraints would pin ezdxf but pull the Qt set into the occ venv.
    dies(trial_prep=prep.replace(
        'constraints-ezdxf.txt', 'constraints-qt.txt'))
    # Pin gone, commented, or a range / the 1.4.5 that moved R12 bytes.
    dies(**{EZDXF_CONSTRAINTS: ''})
    dies(**{EZDXF_CONSTRAINTS: f'# {EZDXF_PIN}\n'})
    dies(**{EZDXF_CONSTRAINTS: 'ezdxf>=1.4.4\n'})
    dies(**{EZDXF_CONSTRAINTS: 'ezdxf==1.4.5\n'})
    dies(**{EZDXF_CONSTRAINTS: 'ezdxf==1.4.4\n'})  # comment gone
    # Hardware lost the include; #3442's copy in constraints-qt.txt is not
    # a substitute for the shared file.
    dies(**{QT_CONSTRAINTS: files[QT_CONSTRAINTS].replace(
        '-c constraints-ezdxf.txt\n', '')})
    dies(**{QT_CONSTRAINTS: files[QT_CONSTRAINTS].replace(
        '-c constraints-ezdxf.txt\n', f'{EZDXF_PIN}\n')})
    dies(**{QT_CONSTRAINTS: files[QT_CONSTRAINTS].replace(
        '-c constraints-ezdxf.txt\n', '# -c constraints-ezdxf.txt\n')})
