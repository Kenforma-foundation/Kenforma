"""
kenforma.features.derived
=========================
Self-registering plugin for ``kind='derived'`` (Monolith Burn-Down Wave 8).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from typing import Optional, TYPE_CHECKING

from kenforma.features.registry import FeatureSpec, register_feature

if TYPE_CHECKING:
    from kenforma.part import Part


def derived(cls, src, *, mirror, name: Optional[str] = None) -> 'Part':
    """A derived/mirror part linked to ``src``.

    The new part re-evaluates ``src`` and reflects the solid
    through a principal plane. When the source tree changes,
    the next evaluate of the derived part updates.

        left = Part.derived(src, mirror=src.YZ_plane, name='left')
    """
    from kenforma.part import FeatureNode, Part
    from kenforma.part.multibody import (
        DERIVED_NEEDS_PART,
        derived_plane_kind_and_offset,
    )

    if not isinstance(src, Part):
        raise TypeError(
            DERIVED_NEEDS_PART.format(got=type(src).__name__))
    kind, offset_si = derived_plane_kind_and_offset(mirror)
    part_name = name or (
        f'{src._name}_derived' if getattr(src, '_name', None)
        else 'derived')
    part = cls(
        name=part_name,
        units=src._units,
        material=src._material,
        registry=src._registry,
    )
    part._derived_source = src
    feature_name = name or part._auto_name('Derived')
    node = FeatureNode(
        name=feature_name,
        kind='derived',
        params={
            'source': getattr(src, '_name', None),
            'plane_kind': kind,
            'plane_offset_si': float(offset_si),
        },
    )
    node.method = 'derived'
    part._register_feature(node)
    return part


def propagate_derived(reg, node, part):
    """A derived part publishes one body stem."""
    from kenforma.geometry._propagation import _add, _stem

    _add(reg, f'{_stem(node)}.body', node.name)


DERIVED_SPEC = register_feature(FeatureSpec(
    kind='derived',
    part_method='derived',
    part_builder=classmethod(derived),
    propagate=propagate_derived,
    occ_eval='kenforma.geometry.multibody:build_derived',
    format_spec_shipped=True,
    modifies_faces=False,
))
