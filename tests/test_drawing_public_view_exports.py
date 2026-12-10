"""
tests/test_drawing_public_view_exports.py
==========================================
The one import a ``.kendraw`` writes should reach every view type.

Every shipped sheet opens the same way::

    from kenforma.drawing import (
        Drawing, Sheet, DrawingMetadata,
        OrthographicView,
        ...
    )

``OrthographicView`` and ``AssemblyView`` were exported there;
``SectionView`` and ``DetailView`` were not, though all four live side
by side in ``kenforma.drawing.view``. So the obvious next line —
``from kenforma.drawing import SectionView`` — raised ImportError, and
an author had to know to reach into the subpackage for two of the four
and not the other two. That is how the section-view work in this seat
started: writing a probe sheet the obvious way and having it fail.

Annotations are a different case and deliberately left alone. They have
their own public entry point, ``kenforma.drawing.annotation``, which the
shipped sheets import from as a second line — a real subpackage
boundary, not an omission.

What this pins
--------------
Agreement between two entry points rather than a list of names: a view
type added to ``kenforma.drawing.view`` and forgotten in
``kenforma.drawing`` fails here without anyone remembering to add a
case, which is exactly how the two drifted.
"""

from __future__ import annotations

import kenforma.drawing as drawing
import kenforma.drawing.view as view_package


def _view_types(module):
    """Exported names ending in ``View`` — the classes an author names
    when placing geometry on a sheet."""
    return {name for name in getattr(module, '__all__', ())
            if name.endswith('View')}


def test_every_view_type_is_importable_from_the_package_root():
    missing = _view_types(view_package) - _view_types(drawing)
    assert not missing, (
        f'{sorted(missing)} can be imported from kenforma.drawing.view but '
        f'not from kenforma.drawing, where a .kendraw imports its other '
        f'view types')


def test_the_four_view_types_are_all_there():
    """Named explicitly as well, so the agreement test above cannot be
    satisfied by both entry points losing the same class."""
    for name in ('OrthographicView', 'SectionView', 'DetailView',
                 'AssemblyView'):
        assert hasattr(drawing, name), f'kenforma.drawing has no {name}'
        assert name in drawing.__all__, f'{name} missing from __all__'


def test_they_are_the_same_classes_the_subpackage_exports():
    """Re-exported, not redefined."""
    for name in _view_types(view_package) & _view_types(drawing):
        assert getattr(drawing, name) is getattr(view_package, name), name
