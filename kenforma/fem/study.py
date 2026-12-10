"""A linear-static study of any solid part.

::

    LinearStaticStudy(
        part,
        material='Aluminum 6061-T6',   # or (E_Pa, nu)
        fixed=['<named face>', ...],
        loads=[
            Force('<named face>', (fx, fy, fz)),
            Pressure('<named face>', magnitude_mpa),
        ],
        mesh_size=None,     # length Quantity; None = shortest bbox edge / 8
        element_order=2,
    )

``.write(directory)`` writes ``linear_static.msh`` via :class:`StudyMesh`
and ``linear_static.i``. Each named face that binds to the solid becomes
a sideset whose name is the face name the caller typed (an alias stays
an alias). ``.run(directory)`` writes, then calls MOOSE.

``find_moose_executable`` reads ``KENFORMA_MOOSE_EXE`` first, then
falls back to ``solid_mechanics-opt`` on ``PATH``, then the
``MOOSE_DIR`` layout. Do not hard-code a runner-specific binary path.

In-app fringe plots are out of scope. The Exodus file is for VisIt.
"""

from __future__ import annotations

import math
import os
import shutil
import subprocess
from pathlib import Path

from kenforma.fem.contract import (
    GMSH_MISSING,
    NO_FIXED_FACE,
    NOT_A_SOLID,
    load_on_fixed,
    missing_face,
    moose_missing,
)
from kenforma.fem import mesh as mesh_mod
from kenforma.fem.mesh import StudyMesh, _resolve_face, _require_solid_feature
from kenforma.fem.moose_input import (
    INPUT_FILENAME,
    MESH_FILENAME,
    read_postprocessor_csv,
    render_input,
    resolve_material,
)
from kenforma.units import mm


class Force:
    """A force in newtons on one named face.

    ``vector`` is ``(fx, fy, fz)`` in the part frame. The study smears
    it into a uniform traction, newtons over the face area, the same
    kind of smear the lifting-eye deck uses for the hoist load.
    """

    def __init__(self, face: str, vector):
        self.face = face
        if not isinstance(vector, (tuple, list)) or len(vector) != 3:
            raise ValueError(
                'Force takes (fx, fy, fz) in newtons, '
                f'got {vector!r}.'
            )
        self.vector = (float(vector[0]), float(vector[1]), float(vector[2]))
        for component in self.vector:
            if not math.isfinite(component):
                raise ValueError(
                    'Force components must be finite numbers of newtons.'
                )

    def __repr__(self) -> str:
        return f'Force({self.face!r}, {self.vector!r})'


class Pressure:
    """A pressure in megapascals on one named face.

    Positive pressure pushes on the face (compression along the
    inward normal). The deck writes pascals.
    """

    def __init__(self, face: str, magnitude_mpa: float):
        self.face = face
        self.magnitude_mpa = float(magnitude_mpa)
        if not math.isfinite(self.magnitude_mpa):
            raise ValueError(
                'Pressure takes a finite magnitude in megapascals.'
            )

    def __repr__(self) -> str:
        return f'Pressure({self.face!r}, {self.magnitude_mpa!r})'


class LinearStaticStudy:
    """Small-strain linear elasticity on one solid part.

    The mesh path is :class:`StudyMesh` (gmsh, OCC 8, no fallback).
    This supersedes the mesh path of PR #2664.

    Refuses, with a pinned sentence:

    * a face name that is not an active named face
    * no fixed face
    * a load on a face that is also fixed
    * a part that is not a solid
    * no gmsh (see :data:`kenforma.fem.contract.GMSH_MISSING`)

    ``mesh_size`` is a length Quantity. ``None`` uses one eighth of
    the shortest bounding-box edge. ``element_order`` is 1 or 2.
    """

    def __init__(
        self,
        part,
        material='Aluminum 6061-T6',
        fixed=(),
        loads=(),
        mesh_size=None,
        element_order=2,
    ):
        self.part = part
        self.material = material
        self.mesh_size = _as_size_qty(mesh_size)
        self.element_order = _element_order(element_order)
        self.youngs_modulus, self.poissons_ratio = resolve_material(material)
        self.mesh_report = None
        self.mesh_size_used = None

        _require_solid_feature(part)
        fixed_names = _as_names(fixed)
        load_list = _as_loads(loads)
        if not fixed_names:
            raise ValueError(NO_FIXED_FACE)

        self._fixed = [(name, _resolve_face(part, name)) for name in fixed_names]
        fixed_ids = {face.identifier for _name, face in self._fixed}
        resolved_loads = []
        for load in load_list:
            face = _resolve_face(part, load.face)
            if face.identifier in fixed_ids:
                raise ValueError(load_on_fixed(load.face))
            resolved_loads.append((load, face))
        self._loads = tuple(resolved_loads)
        seen = {}
        for name, face in self._fixed:
            _claim(seen, face.identifier, name)
        for load, face in self._loads:
            _claim(seen, face.identifier, load.face)
        self._typed = seen

    def write(self, directory) -> dict:
        """Write the mesh and the MOOSE input into ``directory``.

        Returns ``{'input': Path, 'mesh': Path}``. The input is written
        before the mesher runs, so a missing gmsh still leaves the
        ``.i`` on disk and then raises the pinned sentence.

        A force needs the face area, so that path raises before the
        input when OpenCASCADE 8 is not importable.
        """
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        prepared = None
        try:
            prepared = mesh_mod.prepare(self.part, self._sideset_names())
        except RuntimeError as exc:
            if 'pythonocc-core 8' not in str(exc) and str(exc) != GMSH_MISSING:
                raise
            if any(isinstance(load, Force) for load, _face in self._loads):
                raise
            prepared = None
        specs = self._load_specs(prepared)
        size_qty = self.mesh_size
        if size_qty is None:
            if prepared is None:
                size_qty = 5.0 * mm
            else:
                size_qty = prepared.default_mesh_size * 1000.0 * mm
        text = render_input(
            part_name=getattr(self.part, 'name', 'part'),
            youngs_modulus=self.youngs_modulus,
            poissons_ratio=self.poissons_ratio,
            fixed_names=self._fixed_boundary_names(),
            loads=specs,
            mesh_size_m=float(size_qty.to(mm).to('meter').magnitude),
            element_order=self.element_order,
        )
        input_path = directory / INPUT_FILENAME
        input_path.write_text(text, encoding='utf-8')
        mesh_path = directory / MESH_FILENAME
        study_mesh = StudyMesh(
            self.part,
            size=size_qty,
            order=self.element_order,
            boundaries=self._required_names(),
        )
        self.mesh_report = study_mesh.write(mesh_path)
        self.mesh_size_used = study_mesh.size_m
        return {'input': input_path, 'mesh': mesh_path}

    def run(self, directory) -> dict:
        """Write the study and run MOOSE in ``directory``.

        When the executable is not found, raises the pinned sentence
        naming the input that was written. Does not invent a solve.
        """
        written = self.write(directory)
        exe = find_moose_executable()
        if exe is None:
            raise RuntimeError(moose_missing(written['input']))
        proc = subprocess.run(
            [exe, '-i', written['input'].name],
            cwd=str(written['input'].parent),
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            tail = (proc.stdout + '\n' + proc.stderr)[-4000:]
            raise RuntimeError(f'MOOSE exited {proc.returncode}.\n{tail}')
        written['exodus'] = written['input'].parent / 'linear_static.e'
        written['csv'] = written['input'].parent / 'linear_static.csv'
        return written

    def _sideset_names(self) -> dict[str, str]:
        names = {}
        for face in self.part.named_faces():
            names[face.identifier] = face.display_name
        names.update(self._typed)
        return names

    def _fixed_boundary_names(self) -> list[str]:
        seen = []
        for name, _face in self._fixed:
            if name not in seen:
                seen.append(name)
        return seen

    def _required_names(self) -> list[str]:
        names = self._fixed_boundary_names()
        for load, _face in self._loads:
            if load.face not in names:
                names.append(load.face)
        return names

    def _load_specs(self, prepared) -> list[tuple]:
        specs = []
        for load, face in self._loads:
            if isinstance(load, Pressure):
                specs.append((
                    'pressure', load.face, load.magnitude_mpa * 1.0e6,
                ))
                continue
            area = None if prepared is None else prepared.areas.get(face.identifier)
            if not area or area <= 0.0:
                raise RuntimeError(
                    f'Cannot measure {load.face!r} to turn the force '
                    f'into a traction.'
                )
            fx, fy, fz = load.vector
            specs.append((
                'traction',
                load.face,
                (fx / area, fy / area, fz / area),
            ))
        return specs


KENFORMA_MOOSE_EXE = 'KENFORMA_MOOSE_EXE'
_PATH_FALLBACK_NAMES = ('solid_mechanics-opt',)


def moose_dir() -> Path:
    """The MOOSE checkout. ``MOOSE_DIR`` defaults to ``$HOME/projects/moose``."""
    raw = os.environ.get('MOOSE_DIR')
    if raw:
        return Path(raw).expanduser()
    return Path.home() / 'projects' / 'moose'


def moose_hw_executable() -> Path:
    """The ``MOOSE_DIR`` layout binary, whether or not it exists."""
    return moose_dir() / 'modules' / 'solid_mechanics' / 'solid_mechanics-opt'


def _executable(path: Path) -> str | None:
    if path.is_file() and os.access(path, os.X_OK):
        return str(path)
    return None


def find_moose_executable() -> str | None:
    """Locate the MOOSE executable.

    Order: ``KENFORMA_MOOSE_EXE`` (a path or a ``PATH`` name), then
    ``solid_mechanics-opt`` on ``PATH``, then the ``MOOSE_DIR`` layout.
    A set-but-unusable env var does not fall through.
    """
    raw = os.environ.get(KENFORMA_MOOSE_EXE)
    if raw:
        found = _executable(Path(raw).expanduser())
        if found:
            return found
        which = shutil.which(raw)
        if which:
            return which
        return None
    for name in _PATH_FALLBACK_NAMES:
        which = shutil.which(name)
        if which:
            return which
    return _executable(moose_hw_executable())


def _as_size_qty(mesh_size):
    if mesh_size is None:
        return None
    if hasattr(mesh_size, 'to'):
        metres = mesh_size.to(mm).to('meter')
        value = float(metres.magnitude)
        if not math.isfinite(value) or value <= 0.0:
            raise ValueError('mesh_size must be a positive length.')
        return mesh_size
    raise TypeError(
        'mesh_size requires a length Quantity (e.g. 6.0 * mm), '
        f'got {type(mesh_size).__name__}.'
    )


def _as_names(fixed) -> list[str]:
    if fixed is None:
        return []
    if isinstance(fixed, str):
        return [fixed]
    return list(fixed)


def _as_loads(loads) -> list:
    if loads is None:
        return []
    if isinstance(loads, (Force, Pressure)):
        return [loads]
    for load in loads:
        if not isinstance(load, (Force, Pressure)):
            raise TypeError(
                'loads must be Force or Pressure, '
                f'got {type(load).__name__}.'
            )
    return list(loads)


def _element_order(element_order) -> int:
    if element_order not in (1, 2):
        raise ValueError('element_order must be 1 or 2.')
    return int(element_order)


def _claim(seen: dict, identifier: str, typed: str) -> None:
    previous = seen.get(identifier)
    if previous is None:
        seen[identifier] = typed
        return
    if previous != typed:
        raise ValueError(
            f'Face {identifier!r} was named both {previous!r} and {typed!r}.'
        )


# Re-export so tests that imported these from study keep working.
__all__ = [
    'Force',
    'KENFORMA_MOOSE_EXE',
    'LinearStaticStudy',
    'Pressure',
    'find_moose_executable',
    'moose_dir',
    'moose_hw_executable',
    'missing_face',
    'NOT_A_SOLID',
    'read_postprocessor_csv',
]
