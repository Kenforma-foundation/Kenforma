"""Pinned sentences for clearance and interference analysis.

Tests compare these with ``==``. Wording changes are product changes.
"""

from __future__ import annotations


NOT_A_SOLID = 'Clearance analysis needs a solid body.'

TOO_FEW_BODIES = 'Clearance analysis needs at least two solid bodies.'

OCC_UNAVAILABLE = (
    'pythonocc-core is required for clearance analysis.\n'
    'Install with: conda install -c conda-forge pythonocc-core=8.0.1.2'
)

NO_SOLUTION = 'No minimum distance between the two solids.'

BOOLEAN_FAILED = (
    'BRepAlgoAPI_Common failed; overlap is unknown.'
)


def not_a_solid(name: object) -> str:
    return f'Clearance analysis needs a solid body; {name!r} is not a solid.'


def build_failed(name: object, reason: object) -> str:
    return f'Body {name!r} did not build: {reason}'


def boolean_failed(name_a: object, name_b: object, reason: object = '') -> str:
    detail = f' ({reason})' if reason else ''
    return (
        f'BRepAlgoAPI_Common failed for {name_a!r} and {name_b!r}'
        f'{detail}; overlap is unknown.'
    )


def contact_faces_failed(name: object, reason: object) -> str:
    return f'Contact faces on {name!r} could not be resolved: {reason}'
