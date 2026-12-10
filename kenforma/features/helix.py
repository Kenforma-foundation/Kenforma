"""
kenforma.features.helix
=======================
Self-registering plugin for ``kind='helix'`` (Monolith Burn-Down Wave 16).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from kenforma.features.registry import FeatureSpec, register_feature

if TYPE_CHECKING:
    from kenforma.part import FeatureNode


def helix(
    self,
    radius,
    pitch,
    turns,
    hand: str = 'right',
    end_radius=None,
    name: Optional[str] = None,
) -> 'FeatureNode':
    """A +Z helix path for :meth:`sweep`. Not a solid.

    Lengths are Quantities. ``turns`` is a dimensionless number.
    ``hand`` is ``'right'`` or ``'left'``. An end radius equal
    to the radius is refused — omit it for a cylinder.
    """
    from kenforma.geometry.sweep_path import helix_feature_params
    from kenforma.part import FeatureNode

    radius_si = self._to_si_length(
        radius, _method='Part.helix', _arg_name='radius')
    pitch_si = self._to_si_length(
        pitch, _method='Part.helix', _arg_name='pitch')
    end_si = None
    if end_radius is not None:
        end_si = self._to_si_length(
            end_radius, _method='Part.helix', _arg_name='end_radius')
    params = helix_feature_params(
        radius_si, pitch_si, turns, hand, end_radius=end_si)
    feature_name = name or self._auto_name('Helix')
    return self._register_feature(FeatureNode(
        name=feature_name, kind='helix', params=params,
    ))


def propagate_helix(reg, node, part):
    """A helix is a sweep path, not a solid. No-op."""
    return None


HELIX_SPEC = register_feature(FeatureSpec(
    kind='helix',
    part_method='helix',
    part_builder=helix,
    propagate=propagate_helix,
    occ_eval=None,
    format_spec_shipped=False,
    modifies_faces=False,
))
