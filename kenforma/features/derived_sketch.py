"""
kenforma.features.derived_sketch
================================
Self-registering plugin for ``kind='derived_sketch'`` (Monolith Burn-Down Wave 23).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from typing import Optional

from kenforma.features.registry import FeatureSpec, register_feature


def derived_sketch(self, src_sketch, on, *, name: Optional[str] = None):
    """Copy ``src_sketch`` onto ``on`` as a live-linked sketch.

    ``src_sketch`` is a :class:`~kenforma.sketch.Sketch` registered on
    this part, a ``@part.sketch`` wrapper, a sketch feature, or that
    sketch's name. ``on`` is a :class:`ReferencePlane` or a planar face.
    Every rebuild re-resolves ``derived_from`` and re-copies the source
    UV entities onto this plane.
    """
    from kenforma.part._derived_sketch import derived_sketch as _impl

    return _impl(self, src_sketch, on, name=name)


def propagate_derived_sketch_plugin(reg, node, part):
    """Propagate named faces for ``kind='derived_sketch'`` (no-op)."""
    from kenforma.geometry._propagation import propagate_derived_sketch

    return propagate_derived_sketch(reg, node, part)


DERIVED_SKETCH_SPEC = register_feature(FeatureSpec(
    kind='derived_sketch',
    part_method='derived_sketch',
    part_builder=derived_sketch,
    propagate=propagate_derived_sketch_plugin,
    occ_eval=None,
    format_spec_shipped=False,
    modifies_faces=False,
))
