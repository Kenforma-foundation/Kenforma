#!/usr/bin/env python3
"""
scripts/gen_invalid_step_fixtures.py
====================================
Build the two backlog-12b STEP fixtures.

``invalid_open_shell.stp``
    A 10 mm box written as a ``MANIFOLD_SOLID_BREP`` /
    ``CLOSED_SHELL``, with one face deleted from that shell. The
    reader turns it into a shell (not a solid). ``BRepCheck_Analyzer``
    reports that shell valid, and ``ShapeAnalysis_FreeBounds`` finds
    the free edges of the missing face. An ``OPEN_SHELL`` would be
    legal input and must not be this fixture.

``invalid_tolerance_blowup.stp``
    The same box with one vertex displaced by 3 mm. The reader
    heals the gap by raising the shape tolerance to about 3 mm,
    which is over ``1e-3`` times the bbox diagonal.
    ``BRepCheck_Analyzer`` still reports valid, and the solid has
    no free edges.

Both files are about 15 KB. The ``FILE_NAME`` timestamp is frozen
so a second run writes the same bytes.

Requires pythonocc-core (conda-forge), the same interpreter the
OCC tier uses::

    conda install -c conda-forge pythonocc-core
    python scripts/gen_invalid_step_fixtures.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path


_BOX_MM = 10.0
_VERTEX_SHIFT_MM = 3.0
_FROZEN_STAMP = '2026-09-24T00:00:00'
_MAX_BYTES = 1_000_000

_FILE_NAME_STAMP = re.compile(
    r"(FILE_NAME\('Open CASCADE Shape Model',')[^']*'"
)
_CLOSED_SHELL_LIST = re.compile(
    r"(#\d+ = CLOSED_SHELL\('',\()([^)]+)(\)\);)"
)


def _repo_root() -> Path:
    script_dir = Path(__file__).resolve().parent
    candidate = script_dir.parent
    if (candidate / 'kenforma').is_dir() and (candidate / 'tests').is_dir():
        return candidate
    raise SystemExit(f'Could not locate the kenforma repo from {script_dir}')


def _freeze_header(text: str) -> str:
    frozen, count = _FILE_NAME_STAMP.subn(
        rf"\g<1>{_FROZEN_STAMP}'",
        text.replace('\r\n', '\n'),
        count=1,
    )
    if count != 1:
        raise SystemExit('STEP header timestamp was not where the writer puts it')
    if not frozen.endswith('\n'):
        frozen += '\n'
    return frozen


def _write_step(shape, path: Path) -> None:
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer

    writer = STEPControl_Writer()
    transferred = writer.Transfer(shape, STEPControl_AsIs)
    if int(transferred) != int(IFSelect_RetDone):
        raise SystemExit(f'Transfer failed for {path.name} (status={transferred})')
    status = writer.Write(str(path))
    if int(status) != int(IFSelect_RetDone):
        raise SystemExit(f'Write failed for {path.name} (status={status})')
    text = path.read_text(encoding='utf-8')
    path.write_bytes(_freeze_header(text).encode('utf-8'))


def _closed_shell_missing_face(path: Path) -> None:
    """Write a box, then drop one face from its ``CLOSED_SHELL`` list.

    The entity stays ``CLOSED_SHELL`` inside ``MANIFOLD_SOLID_BREP``.
    Deleting the face in the text, rather than in the shape before
    the writer runs, is what keeps the shell marked closed. The
    writer's entity order for ``BRepPrimAPI_MakeBox`` is stable, so
    dropping the last face id is byte-stable once the header stamp
    is frozen.
    """
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox

    box = BRepPrimAPI_MakeBox(_BOX_MM, _BOX_MM, _BOX_MM).Shape()
    _write_step(box, path)
    text = path.read_text(encoding='utf-8')
    match = _CLOSED_SHELL_LIST.search(text)
    if match is None:
        raise SystemExit('writer did not emit a CLOSED_SHELL face list')
    face_ids = [item.strip() for item in match.group(2).split(',') if item.strip()]
    if len(face_ids) < 2:
        raise SystemExit(f'CLOSED_SHELL has too few faces: {face_ids}')
    edited = (
        text[:match.start()]
        + match.group(1)
        + ','.join(face_ids[:-1])
        + match.group(3)
        + text[match.end():]
    )
    if 'OPEN_SHELL' in edited:
        raise SystemExit('closed-shell fixture also contains OPEN_SHELL')
    if 'MANIFOLD_SOLID_BREP' not in edited:
        raise SystemExit('closed-shell fixture lost MANIFOLD_SOLID_BREP')
    path.write_bytes(edited.encode('utf-8'))


def _tolerance_blowup():
    """10 mm box; the first vertex is moved 3 mm off its corner."""
    from OCC.Core.BRep import BRep_Builder, BRep_Tool
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.TopAbs import TopAbs_VERTEX
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods
    from OCC.Core.gp import gp_Pnt

    box = BRepPrimAPI_MakeBox(_BOX_MM, _BOX_MM, _BOX_MM).Shape()
    walk = TopExp_Explorer(box, TopAbs_VERTEX)
    if not walk.More():
        raise SystemExit('box produced no vertex to move')
    vertex = topods.Vertex(walk.Current())
    point = BRep_Tool.Pnt(vertex)
    moved = gp_Pnt(
        point.X() + _VERTEX_SHIFT_MM,
        point.Y(),
        point.Z(),
    )
    BRep_Builder().UpdateVertex(vertex, moved, 1e-7)
    return box


def _assert_size(path: Path) -> int:
    size = path.stat().st_size
    if size >= _MAX_BYTES:
        raise SystemExit(f'{path.name} is {size} bytes, over 1 MB')
    if size < 1000:
        raise SystemExit(f'{path.name} is {size} bytes, not a real STEP payload')
    return size


def _verify(corpus: Path) -> None:
    """Each fixture trips the check it was built for, and only that one."""
    from kenforma.geometry.step_import import StepImportError, read_step_compound

    cases = (
        (corpus / 'invalid_open_shell.stp', 'free edges'),
        (corpus / 'invalid_tolerance_blowup.stp', 'max shape tolerance'),
    )
    for path, needle in cases:
        try:
            read_step_compound(path)
        except StepImportError as exc:
            message = str(exc)
        else:
            raise SystemExit(f'{path.name} imported; it should have been refused')
        if needle not in message:
            raise SystemExit(
                f'{path.name} did not name {needle!r}. Message: {message}'
            )
        other = 'max shape tolerance' if needle == 'free edges' else 'free edges'
        if other in message:
            raise SystemExit(
                f'{path.name} also tripped {other!r}. Message: {message}'
            )
        print(f'  {path.name}: {message}')


def main() -> int:
    repo = _repo_root()
    sys.path.insert(0, str(repo))
    corpus = repo / 'tests' / 'data' / 'step_corpus'
    corpus.mkdir(parents=True, exist_ok=True)

    try:
        from OCC.Core.STEPControl import STEPControl_Writer  # noqa: F401
    except ImportError:
        print(
            'pythonocc-core is not installed. '
            'Install pythonocc-core with: '
            'conda install -c conda-forge pythonocc-core',
            file=sys.stderr,
        )
        return 2

    open_shell = corpus / 'invalid_open_shell.stp'
    blowup = corpus / 'invalid_tolerance_blowup.stp'
    _closed_shell_missing_face(open_shell)
    _write_step(_tolerance_blowup(), blowup)
    outputs = (open_shell, blowup)
    for path in outputs:
        size = _assert_size(path)
        print(f'wrote {path.relative_to(repo)} ({size} bytes)')

    _verify(corpus)

    from kenforma.geometry.step_import import hash_step_bytes
    for path in outputs:
        digest = hash_step_bytes(path.read_bytes())
        print(f'  {path.name} {digest}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
