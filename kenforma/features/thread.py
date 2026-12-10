"""
kenforma.features.thread
========================
Self-registering plugin for ``kind='thread'`` (Monolith Burn-Down Wave 21).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from kenforma.features.registry import FeatureSpec, register_feature

if TYPE_CHECKING:
    from kenforma.part import FeatureNode


def thread(
    self,
    edge,
    spec: str = 'M6x1',
    length=None,
    method: str = 'cut',
    offset=0,
    name: Optional[str] = None,
) -> 'FeatureNode':
    """Modelled helical thread on a circular edge.

    An ISO 68-1 V-profile from the same spec tables as ``thread_hole``
    is swept along a helix and then cut or fused. ``length`` and
    ``offset`` run from ``edge`` into the adjacent cylinder. v1 is
    right-hand only and has no runout.
    """
    from kenforma.constants import INCH_TO_METER
    from kenforma.part import FeatureNode
    from kenforma.part.thread import (
        edge_face_name,
        edge_selector,
        length_si,
        normalize_method,
        offset_si,
        require_positive_pitch,
        validate_host,
    )
    from kenforma.thread import thread_spec as _thread_spec

    method_key = normalize_method(method)
    selector = edge_selector(edge)
    self.named_face(edge_face_name(selector))
    resolved = _thread_spec(spec)
    pitch_m = require_positive_pitch(float(resolved.pitch * INCH_TO_METER))
    length_m = length_si(self, length)
    offset_m = offset_si(self, offset)
    major_m = float(resolved.major_dia * INCH_TO_METER)
    tap_m = float(resolved.tap_drill * INCH_TO_METER)
    host = validate_host(
        self,
        selector,
        spec_name=resolved.name,
        major_si=major_m,
        pitch_si=pitch_m,
        tap_si=tap_m,
        method=method_key,
        length_m=length_m,
        offset_m=offset_m,
        profile=resolved.profile,
        feature_name=name or 'thread',
    )
    feature_name = name or self._auto_name('Thread')
    node = FeatureNode(
        name=feature_name,
        kind='thread',
        params={
            'edge': selector,
            'spec': resolved.name,
            'spec_authored': spec,
            'length_si': float(length_m),
            'method': method_key,
            'offset_si': float(offset_m),
            'host_diameter_si': host['host_diameter_si'],
            'host_length_si': host['host_length_si'],
            'host_internal': host['host_internal'],
            'thread_spec': resolved.name,
            'thread_spec_authored': spec,
            'thread_standard': resolved.standard,
            'thread_profile': resolved.profile,
            'thread_hand': 'right',
            'thread_major_si': major_m,
            'thread_minor_si': float(resolved.minor_dia * INCH_TO_METER),
            'thread_tap_si': tap_m,
            'thread_pitch_si': pitch_m,
        },
    )
    return self._register_feature(node)


def propagate_thread_plugin(reg, node, part):
    """Propagate named faces for ``kind='thread'``."""
    from kenforma.geometry._propagation import propagate_thread

    return propagate_thread(reg, node, part)


def eval_thread(evaluator, node, params, current_solid):
    """Lazy OCC evaluator hook for ``kind='thread'``."""
    from kenforma.export._step.thread import apply_thread

    return apply_thread(evaluator, node, params, current_solid)


THREAD_SPEC = register_feature(FeatureSpec(
    kind='thread',
    part_method='thread',
    part_builder=thread,
    propagate=propagate_thread_plugin,
    occ_eval='kenforma.features.thread:eval_thread',
    format_spec_shipped=True,
    modifies_faces=False,
))
