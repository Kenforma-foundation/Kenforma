"""
kenforma.features.vent
======================
Self-registering plugin for ``kind='vent'`` (Monolith Burn-Down Wave 2).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from typing import Optional, TYPE_CHECKING

from kenforma.features.registry import FeatureSpec, register_feature

if TYPE_CHECKING:
    from kenforma.part import FeatureNode


def vent(
    self,
    sketch,
    boundary,
    ribs,
    spars,
    depth,
    *,
    name: Optional[str] = None,
) -> 'FeatureNode':
    """Cut a framed grille through a closed sketch.

    ``boundary`` is the frame width left inside the sketch
    profile (not its AABB). ``ribs`` slats divide sketch-X;
    ``spars`` slats divide sketch-Y. Both are bare integer
    counts. Slat thickness equals the frame width. Holes are
    clipped to the inset profile so a non-rectangular outline
    is not cut outside. ``depth`` is the cut travel along the
    sketch's negative normal. A depth at least the wall
    thickness is a through cut; a shallower depth is a blind
    pocket (no ``.bottom`` name is minted either way — a
    through grille has no floor, and a blind floor would be
    a phantom selector).

    A vent whose profile is fully or partly off the host face
    is refused at call time. A refused call that had to run an
    as-yet-unregistered sketch drops that sketch so the part
    (feature list, counters, name map, hash) is unchanged.

    The auto-name is taken only after every refusal has run, so a
    refused unnamed call does not spend ``Vent1``.
    """
    from kenforma.geometry.vent import (
        BOUNDARY_TOO_WIDE,
        COLLINEAR_VERTEX,
        OPEN_PROFILE,
        CollinearVertex,
        _sketch_plane,
        check_count,
        check_grille,
        check_lengths,
        check_vent_on_face,
        inset_aabb,
        inset_profile,
        sketch_aabb_si,
        sketch_profile_si,
    )
    from kenforma.part import FeatureNode
    from kenforma.part._fastening import _same_items

    ribs_n = check_count(ribs, arg='ribs')
    spars_n = check_count(spars, arg='spars')
    boundary_si = self._to_si_length(
        boundary, _method='Part.vent', _arg_name='boundary')
    depth_si = self._to_si_length(
        depth, _method='Part.vent', _arg_name='depth')
    preview_name = name or self._next_auto_name('Vent', sketch)
    check_lengths(boundary_si, depth_si)
    n_before = len(self._features)
    counters_before = dict(self._counters)
    undo_stack_before = list(self._undo_stack)
    undo_labels_before = list(self._undo_labels)
    redo_stack_before = list(self._redo_stack)
    redo_labels_before = list(self._redo_labels)
    config_factory_before = dict(
        getattr(self, '_config_factory', None) or {})
    next_config_id_before = getattr(self, '_next_config_id', 1)

    def _drop_unrun_sketch():
        if len(self._features) > n_before:
            from kenforma.part.feature_names import OccurrenceFeatureIndex

            del self._features[n_before:]
            self._feature_index = OccurrenceFeatureIndex(self._features)
            self._counters.clear()
            self._counters.update(counters_before)
            factory = getattr(self, '_config_factory', None)
            if factory is not None:
                factory.clear()
                factory.update(config_factory_before)
            self._next_config_id = next_config_id_before
            self._mark_face_registry_dirty()
            self._ensure_face_registry()
        if not (_same_items(self._undo_stack, undo_stack_before)
                and _same_items(self._undo_labels, undo_labels_before)
                and _same_items(self._redo_stack, redo_stack_before)
                and _same_items(self._redo_labels, redo_labels_before)):
            self._undo_stack[:] = undo_stack_before
            self._undo_labels[:] = undo_labels_before
            self._redo_stack[:] = redo_stack_before
            self._redo_labels[:] = redo_labels_before
            self._notify_history_changed()

    try:
        sk = self._require_profile(
            self._resolve_sketch(sketch),
            _method='Part.vent', _arg_name='sketch')
        if sk is None:
            raise TypeError(OPEN_PROFILE.format(name=preview_name))
        profile = sketch_profile_si(sk)
        if profile is None:
            raise ValueError(OPEN_PROFILE.format(name=preview_name))
        box = sketch_aabb_si(sk)
        if box is None:
            raise ValueError(OPEN_PROFILE.format(name=preview_name))
        inner = inset_aabb(box, boundary_si)
        if inner is None:
            raise ValueError(BOUNDARY_TOO_WIDE.format(name=preview_name))
        try:
            inset = inset_profile(profile, boundary_si)
        except CollinearVertex:
            raise ValueError(COLLINEAR_VERTEX.format(name=preview_name)) from None
        if inset is None:
            raise ValueError(BOUNDARY_TOO_WIDE.format(name=preview_name))
        check_grille(
            preview_name, inner, ribs_n, spars_n, float(boundary_si),
            profile=inset)
        plane = _sketch_plane(self, sk)
        check_vent_on_face(preview_name, self, sk, plane)
    except Exception:
        _drop_unrun_sketch()
        raise
    feature_name = name or self._auto_name('Vent', sketch)
    node = FeatureNode(
        name=feature_name,
        kind='vent',
        params={
            'sketch': sk.name if sk else 'unknown',
            'boundary_si': float(boundary_si),
            'ribs': int(ribs_n),
            'spars': int(spars_n),
            'depth_si': float(depth_si),
        },
    )
    return self._register_feature(node)


def propagate_vent(reg, node, part):
    """Vent names the grille walls; a through cut has no floor.

    One ``.wall`` stands for the opening walls. There is no
    ``.bottom``: a through grille has no floor to name, and
    a blind cut would only invent a phantom.
    """
    from kenforma.geometry._propagation import _add, _stem

    _add(reg, f'{_stem(node)}.wall', node.name)


def eval_vent(evaluator, node, params, current_solid):
    """Lazy OCC evaluator hook for ``kind='vent'``."""
    from kenforma.export._step.errors import FeatureBuildError
    from kenforma.geometry.vent import VentBuildError, build_vent_solid

    try:
        return build_vent_solid(evaluator, node, params, current_solid)
    except VentBuildError as exc:
        raise FeatureBuildError(str(exc)) from exc


VENT_SPEC = register_feature(FeatureSpec(
    kind='vent',
    part_method='vent',
    part_builder=vent,
    propagate=propagate_vent,
    occ_eval='kenforma.features.vent:eval_vent',
    format_spec_shipped=True,
    modifies_faces=False,
))
