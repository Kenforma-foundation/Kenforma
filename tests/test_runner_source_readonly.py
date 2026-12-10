"""Running a document must not write its source.

``KenformaRunner.run`` used to insert ``color_hue = NNN.N,`` into a
``.kenforma`` it had read from disk and save the file. The path guard
skipped ``kenforma/examples``, ``kenforma/tests``, ``/tmp/`` and
``\\Temp\\``, so a user file — ``~/kenforma-designs/*.kenforma``, or
the same file opened from the CLI — was rewritten on its first run.

``_inject_color_hue`` was line-based. It took the first line that
looked like ``Part(``, including a comment and a one-line call, then
inserted before the line where the parenthesis depth returned to 0.
On a one-line call or a comment, that is the matched line itself, so
the insert landed *before* it, indented, and the next parse was an
IndentationError. The ``except`` swallowed ``OSError``, ``SyntaxError``
and ``ValueError`` and nothing re-parsed the result before writing.

These tests run a copy in a directory whose path passes that guard.
``pytest``'s ``tmp_path`` lives under ``/tmp/`` and would have hidden
the bug.
"""

from __future__ import annotations

import builtins
import contextlib
import os
import shutil
import tempfile
from pathlib import Path

import pytest

from kenforma.runner import KenformaRunner


EXAMPLES = Path(__file__).resolve().parent.parent / 'examples'

SINGLE = "part = Part(name='widget')\n"

COMMENTED = (
    "# part = Part(name='decoy', material='aluminum')\n"
    "part = Part(\n"
    "    name='widget',\n"
    "    material=Material.aluminum(),\n"
    ")\n"
)

MULTILINE = (
    "part = Part(\n"
    "    name='widget',\n"
    "    material=Material.aluminum(),\n"
    ")\n"
)

ASSEMBLY = (
    "assembly = Assembly(name='stack')\n"
    "plate = assembly.insert('widget.kenforma', name='plate')\n"
)

#: Kernel's damaged user file. Three lines, then ``Part(...)`` on one
#: line, then ``@part.sketch`` decorators. No ``color_hue`` in the source.
LUG = """\
from kenforma.units import UnitSystem, inch, degree
from kenforma.part import Part, Material
units = UnitSystem(length=inch, angle=degree)
part = Part(name="lug", units=units, material=Material.aluminum())
@part.sketch(part.XY_plane, name='pad')
def pad(sk):
    sk.polyline([
        (0 * inch, 0 * inch),
        (2 * inch, 0 * inch),
        (2 * inch, 1 * inch),
        (0 * inch, 1 * inch),
    ], name='rim')
    return sk
@part.sketch(part.XY_plane, name='eye')
def eye(sk):
    sk.circle(sk.point(1 * inch, 0.5 * inch), radius=0.2 * inch, name='Eye')
    return sk
part.extrude(pad, depth=0.25 * inch, name='Pad')
"""

#: What ``_inject_color_hue`` at b9035b4 wrote into ``LUG``. The hue of
#: ``lug`` is 179.966…, formatted ``.1f`` as 180.0, and the one-line
#: call has no interior line to copy an indent from, so the insert is
#: four spaces, on its own line, before ``part = Part(...)``.
LUG_DAMAGED = """\
from kenforma.units import UnitSystem, inch, degree
from kenforma.part import Part, Material
units = UnitSystem(length=inch, angle=degree)
    color_hue = 180.0,
part = Part(name="lug", units=units, material=Material.aluminum())
@part.sketch(part.XY_plane, name='pad')
def pad(sk):
    sk.polyline([
        (0 * inch, 0 * inch),
        (2 * inch, 0 * inch),
        (2 * inch, 1 * inch),
        (0 * inch, 1 * inch),
    ], name='rim')
    return sk
@part.sketch(part.XY_plane, name='eye')
def eye(sk):
    sk.circle(sk.point(1 * inch, 0.5 * inch), radius=0.2 * inch, name='Eye')
    return sk
part.extrude(pad, depth=0.25 * inch, name='Pad')
"""


def _passes_old_write_guard(path: Path) -> bool:
    """The guard ``KenformaRunner.run`` used before the write was removed."""
    text = str(path)
    posix = path.as_posix()
    return (
        text.endswith('.kenforma')
        and 'kenforma/examples' not in posix
        and 'kenforma/tests' not in posix
        and '/tmp/' not in text
        and '\\Temp\\' not in text
    )


def _home_outside_tmp() -> Path | None:
    """A writable directory whose path is not the real home and not ``/tmp``.

    The old guard skipped ``/tmp``. These tests used to call
    ``mkdtemp`` under the real ``$HOME``. They now point ``HOME`` at a
    throwaway directory and delete it. The working directory is not a
    candidate: a checkout often lives under the real home.
    """
    for candidate in (Path('/workspace'), Path('/opt')):
        try:
            resolved = candidate.resolve()
        except OSError:
            continue
        text = str(resolved)
        if '/tmp/' in text or text == '/tmp' or '\\Temp\\' in text:
            continue
        if resolved.is_dir() and os.access(resolved, os.W_OK):
            return resolved
    return None


@contextlib.contextmanager
def user_design_dir():
    """A ``designs/`` directory the old write-back would have accepted.

    ``HOME`` is pointed at a directory this function creates, then put
    back in ``finally``, including when creating that directory fails.
    The real home is not used. ``Path.home`` is not used either: a GUI
    test patches it onto a pytest temp directory under ``/tmp``, which
    the old guard skipped. When ``/workspace`` and ``/opt`` are not
    writable, the directory is the system temp dir. If that path is one
    the old guard skipped, the test skips instead of using the real home.
    """
    previous = os.environ.get('HOME')
    home: Path | None = None
    try:
        base = _home_outside_tmp()
        if base is None:
            home = Path(tempfile.mkdtemp(prefix='kenforma-home-'))
        else:
            home = Path(
                tempfile.mkdtemp(prefix='kenforma-home-', dir=str(base)),
            )
        os.environ['HOME'] = str(home)
        root = home / 'designs'
        root.mkdir()
        probe = root / 'probe.kenforma'
        if not _passes_old_write_guard(probe):
            pytest.skip(
                'no writable directory outside /tmp (/workspace and /opt '
                'are not usable). Refusing to use the real home: '
                f'{probe}'
            )
        yield root
    finally:
        if previous is None:
            os.environ.pop('HOME', None)
        else:
            os.environ['HOME'] = previous
        if home is not None:
            shutil.rmtree(home, ignore_errors=True)


@pytest.fixture
def user_designs():
    with user_design_dir() as root:
        yield root


def test_home_base_does_not_fall_back_to_the_working_directory(monkeypatch):
    """When ``/workspace`` and ``/opt`` are not writable, do not use cwd.

    cwd is often the checkout under the real home. The caller then uses
    the system temp dir, or skips.
    """
    monkeypatch.setattr(os, 'access', lambda *_args, **_kwargs: False)
    assert _home_outside_tmp() is None


def test_user_design_dir_restores_home_when_the_temp_dir_fails(monkeypatch):
    """``HOME`` is put back when creating the throwaway directory fails."""
    previous = os.environ.get('HOME')

    def boom(*_args, **_kwargs):
        raise OSError('mkdtemp failed')

    monkeypatch.setattr(tempfile, 'mkdtemp', boom)
    with pytest.raises(OSError, match='mkdtemp failed'):
        with user_design_dir():
            pass
    assert os.environ.get('HOME') == previous


def test_user_design_dir_restores_home_when_mkdir_fails(monkeypatch):
    """``HOME`` is put back when ``designs/`` cannot be created."""
    previous = os.environ.get('HOME')
    real_mkdir = Path.mkdir

    def boom(self, *args, **kwargs):
        if self.name == 'designs':
            raise OSError('mkdir failed')
        return real_mkdir(self, *args, **kwargs)

    monkeypatch.setattr(Path, 'mkdir', boom)
    with pytest.raises(OSError, match='mkdir failed'):
        with user_design_dir():
            pass
    assert os.environ.get('HOME') == previous


def test_without_workspace_the_temp_dir_is_not_under_home(monkeypatch):
    """No ``/workspace`` and no ``/opt``: system temp, never the real home.

    The old guard skips ``/tmp``, so this path skips rather than writing
    under ``$HOME``.
    """
    previous = os.environ.get('HOME')
    monkeypatch.setattr(f'{__name__}._home_outside_tmp', lambda: None)
    recorded: dict[str, object] = {}
    real_mkdtemp = tempfile.mkdtemp

    def wrapped(*args, **kwargs):
        recorded['dir'] = kwargs.get('dir', None)
        return real_mkdtemp(*args, **kwargs)

    monkeypatch.setattr(tempfile, 'mkdtemp', wrapped)
    try:
        with user_design_dir() as root:
            assert Path(os.environ['HOME']) != Path(previous)
            assert not str(root).startswith(str(Path(previous)))
    except pytest.skip.Exception:
        pass
    assert recorded.get('dir', 'missing') is None
    assert os.environ.get('HOME') == previous


def _stamp(path: Path) -> tuple[bytes, int]:
    """Bytes and mtime, with mtime pinned in the past.

    A write that lands in the same timestamp tick as the fixture's own
    ``write_text`` keeps ``st_mtime_ns`` and would hide from an mtime
    check. Pinning it first makes a later write move the clock.
    """
    pinned = 1_500_000_000_000_000_000
    os.utime(path, ns=(pinned, pinned))
    stat = path.stat()
    return path.read_bytes(), stat.st_mtime_ns


def _assert_unchanged(path: Path, before: tuple[bytes, int]) -> None:
    data, mtime = before
    after = path.read_bytes()
    after_mtime = path.stat().st_mtime_ns
    if after == data and after_mtime == mtime:
        return
    before_text = data.decode('utf-8', errors='replace')
    after_text = after.decode('utf-8', errors='replace')
    raise AssertionError(
        f'{path} was modified by KenformaRunner.run\n'
        f'mtime_ns {mtime} -> {after_mtime}\n'
        f'--- before ---\n{before_text}'
        f'--- after ---\n{after_text}'
    )


def _write(directory: Path, name: str, text: str) -> Path:
    path = directory / name
    path.write_text(text, encoding='utf-8')
    return path


def _run(path: Path):
    return KenformaRunner().run(str(path))


def _inject_color_hue_at_b9035b4(source: str, hue: float) -> str:
    """The writer ``KenformaRunner.run`` used at b9035b4.

    The checker vendors that function. This calls it, so the lug test
    and the damage check cannot drift apart. The runner does not call
    it anymore.
    """
    import sys

    scripts = Path(__file__).resolve().parent.parent / 'scripts'
    if str(scripts) not in sys.path:
        sys.path.insert(0, str(scripts))
    import check_color_hue_damage as damage

    return damage._inject_color_hue_b9035b4(source, hue)


def test_kernel_lug_file_is_what_the_old_path_damaged(user_designs):
    """Part(...) on one line, three lines above it, sketches after.

    The old writer inserted ``    color_hue = 180.0,`` as its own line
    before the call. ``run`` now leaves the file byte-identical, mtime
    included. The damage checker flags that exact insert.
    """
    import ast
    import sys

    lines = LUG.splitlines()
    assert lines[:4] == [
        'from kenforma.units import UnitSystem, inch, degree',
        'from kenforma.part import Part, Material',
        'units = UnitSystem(length=inch, angle=degree)',
        'part = Part(name="lug", units=units, material=Material.aluminum())',
    ]
    assert lines[4].startswith('@part.sketch')
    decorators = [line for line in lines if line.startswith('@part.sketch')]
    assert len(decorators) == 2
    assert 'color_hue' not in LUG

    path = _write(user_designs, 'lug.kenforma', LUG)
    before = _stamp(path)
    result = _run(path)
    assert result.success, result.errors
    hue = result.part.material.color_hue
    assert f'{hue:.1f}' == '180.0'

    damaged = _inject_color_hue_at_b9035b4(LUG, hue)
    assert damaged == LUG_DAMAGED
    damaged_lines = damaged.splitlines()
    assert damaged_lines[3] == '    color_hue = 180.0,'
    assert damaged_lines[4] == lines[3]
    assert 'color_hue' not in damaged_lines[4]
    with pytest.raises(IndentationError):
        ast.parse(damaged)

    scripts = Path(__file__).resolve().parent.parent / 'scripts'
    sys.path.insert(0, str(scripts))
    import check_color_hue_damage as damage

    finding = damage.inspect_source(path, damaged)
    assert finding.syntax.startswith('IndentationError')
    assert finding.stray == [(4, '    color_hue = 180.0,')]
    report = damage.format_finding(finding)
    assert 'color_hue outside Part(...) at line 4: color_hue = 180.0,' in report
    assert 'Delete line 4.' in report

    _assert_unchanged(path, before)
    assert path.read_bytes() == LUG.encode('utf-8')
    assert path.stat().st_mtime_ns == before[1]


def test_single_line_part_is_not_rewritten(user_designs):
    """``part = Part(...)`` on one line. The insert landed before the
    call, outside it, with a four-space indent."""
    path = _write(user_designs, 'single.kenforma', SINGLE)
    before = _stamp(path)
    result = _run(path)
    assert result.success, result.errors
    assert result.part.material.color_hue is not None
    _assert_unchanged(path, before)


def test_commented_part_line_is_not_rewritten(user_designs):
    """A ``# part = Part(...)`` line above the real Part was the first
    match, so the insert landed above the comment."""
    path = _write(user_designs, 'commented.kenforma', COMMENTED)
    before = _stamp(path)
    result = _run(path)
    assert result.success, result.errors
    assert result.part.material.color_hue is not None
    _assert_unchanged(path, before)


def test_multiline_part_is_not_rewritten(user_designs):
    """A normal multi-line Part kept its syntax and still changed: the
    hue line was inserted before the closing parenthesis."""
    path = _write(user_designs, 'multi.kenforma', MULTILINE)
    before = _stamp(path)
    result = _run(path)
    assert result.success, result.errors
    assert result.part is not None
    again = _run(path)
    assert again.part.material.color_hue == result.part.material.color_hue
    _assert_unchanged(path, before)


def test_assembly_and_inserted_part_are_not_rewritten(user_designs):
    """``Assembly.insert`` runs the part through ``KenformaRunner.run``.

    The assembly file has no ``part``, so the write-back left it alone
    and rewrote the inserted file instead. A one-line inserted Part
    received the same stray line outside the call.
    """
    part = _write(user_designs, 'widget.kenforma', SINGLE)
    assembly = _write(user_designs, 'stack.kenforma', ASSEMBLY)
    before_part = _stamp(part)
    before_assembly = _stamp(assembly)
    result = _run(assembly)
    assert result.success, result.errors
    assert result.assembly is not None
    _assert_unchanged(assembly, before_assembly)
    _assert_unchanged(part, before_part)


def _without_color_hue_keyword(text: str) -> str:
    """Drop ``color_hue = ...`` lines so the old writer would put one back.

    Shipped examples already contain the keyword, and the old writer
    skipped a file that mentioned ``color_hue``. A copy that still has
    it passes on base and is not a guard. Stripping the keyword makes
    base rewrite the file and this test fail there.
    """
    kept = []
    for line in text.splitlines(keepends=True):
        if line.lstrip().startswith('color_hue'):
            continue
        kept.append(line)
    return ''.join(kept)


def test_example_files_are_not_rewritten(user_designs):
    """Shipped examples, copied out of ``examples/`` so the old path
    guard does not hide a write.

    Each copy has its ``color_hue`` keyword removed first. On the old
    writer that line comes back, so this test fails on base. Here the
    bytes stay as copied.
    """
    dest = user_designs / 'shipped'
    shutil.copytree(EXAMPLES, dest)
    files = sorted(dest.glob('*.kenforma'))
    assert files, f'no examples copied to {dest}'
    stripped = 0
    for path in files:
        original = path.read_text(encoding='utf-8')
        cleaned = _without_color_hue_keyword(original)
        if cleaned != original:
            stripped += 1
            path.write_text(cleaned, encoding='utf-8')
    assert stripped, 'no example contained a color_hue line to strip'
    before = {path: _stamp(path) for path in files}
    runner = KenformaRunner()
    for path in files:
        runner.run(str(path))
    for path, stamp in before.items():
        _assert_unchanged(path, stamp)


def test_run_does_not_open_the_source_for_writing(user_designs, monkeypatch):
    """A write-mode open of the source, or ``Path.write_text`` /
    ``write_bytes`` on it, fails the run.

    ``OSError`` would not do: the old write-back caught it and
    continued. ``AssertionError`` is not in that handler.
    """
    path = _write(user_designs, 'single.kenforma', SINGLE)
    source = path.resolve()
    real_open = builtins.open

    def _writing(mode) -> bool:
        if not isinstance(mode, str):
            return False
        return any(flag in mode.lower() for flag in ('w', 'a', 'x', '+'))

    def guarded_open(file, mode='r', *args, **kwargs):
        target = file if isinstance(file, (str, Path)) else getattr(file, 'name', '')
        try:
            same = Path(target).resolve() == source
        except (OSError, ValueError):
            same = False
        if same and _writing(mode):
            raise AssertionError(f'run opened {target} with mode {mode!r}')
        return real_open(file, mode, *args, **kwargs)

    def guarded_write_text(self, *args, **kwargs):
        if Path(self).resolve() == source:
            raise AssertionError(f'run called write_text on {self}')
        return real_write_text(self, *args, **kwargs)

    def guarded_write_bytes(self, *args, **kwargs):
        if Path(self).resolve() == source:
            raise AssertionError(f'run called write_bytes on {self}')
        return real_write_bytes(self, *args, **kwargs)

    real_write_text = Path.write_text
    real_write_bytes = Path.write_bytes
    monkeypatch.setattr(builtins, 'open', guarded_open)
    monkeypatch.setattr(Path, 'write_text', guarded_write_text)
    monkeypatch.setattr(Path, 'write_bytes', guarded_write_bytes)

    result = KenformaRunner().run(str(path))
    assert result.success, result.errors
    assert path.read_text(encoding='utf-8') == SINGLE
