"""Pinned sentences for the linear-static study and StudyMesh.

Tests compare these with ``==``. Wording changes are product changes.
"""

from __future__ import annotations


NOT_A_SOLID = 'A linear-static study needs a solid part.'

INVALID_BREP = (
    'StudyMesh refuses an invalid B-rep (BRepCheck_Analyzer).'
)

NO_FIXED_FACE = 'A linear-static study needs at least one fixed face.'

OCC8_REQUIRED = (
    'StudyMesh requires pythonocc-core 8.x (OCC 8). '
    'Install with: conda install -c conda-forge pythonocc-core=8.0.1.2'
)

GMSH_MISSING = (
    'gmsh is required for StudyMesh. Install the gmsh Python module '
    '(pip install gmsh). There is no fallback mesher.'
)

#: Alias used by older call sites that asked for a mesher pair.
MESHER_UNAVAILABLE = GMSH_MISSING

#: Minimum signed inverse condition number (SICN) a study mesh must
#: keep. The gate is gmsh's live ``minSICN`` only — not a corner
#: proxy and not scaled Jacobian. ``StudyMesh.write`` raises when
#: the live value is below this floor, or when the live API is
#: missing.
MIN_SICN = 0.10

GMSH_QUALITY_MISSING = (
    'StudyMesh needs gmsh.model.mesh.getElementQualities (minSICN). '
    'The live gmsh quality API is missing.'
)


def missing_face(name: object) -> str:
    return f'No face named {name!r} on this part.'


def load_on_fixed(name: object) -> str:
    return f'Face {name!r} is fixed and also carries a load.'


def moose_missing(where: object) -> str:
    return f'MOOSE is not installed. The input was written to {where}.'


def empty_sideset(name: object) -> str:
    return f'Sideset {name!r} has no elements.'


def not_one_solid(count: object) -> str:
    return f'StudyMesh needs exactly one solid; the part has {count}.'


def face_match_failed(reason: object) -> str:
    return (
        'StudyMesh could not match gmsh surfaces to OCC faces '
        f'one-to-one: {reason}.'
    )


def quality_below_floor(value: float, floor: float = MIN_SICN) -> str:
    return f'StudyMesh min SICN {value:.6f} is below the floor {floor}.'


def sideset_area_mismatch(name: object, got: float, expected: float) -> str:
    return (
        f'Sideset {name!r} gmsh area {got:.6e} m2 does not match '
        f'OCC area {expected:.6e} m2.'
    )


def occ_version_refused(version: object) -> str:
    return (
        f'StudyMesh requires pythonocc-core 8.x (OCC 8); '
        f'got OCC.VERSION={version!r}.'
    )
