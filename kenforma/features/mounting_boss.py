"""
kenforma.features.mounting_boss
===============================
Self-registering plugin for ``kind='mounting_boss'`` (Monolith Burn-Down Wave 2).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from typing import Optional, TYPE_CHECKING

from kenforma.features.registry import FeatureSpec, register_feature

if TYPE_CHECKING:
    from kenforma.part import FeatureNode


def mounting_boss(
    self,
    face,
    at,
    od,
    id,
    height,
    fins: int = 4,
    *,
    name: Optional[str] = None,
) -> 'FeatureNode':
    """Fuse a hollow mounting boss onto a planar face.

    The boss is a cylinder of outer diameter ``od`` and height
    ``height``, sitting on ``face`` at authoring-UV point ``at``,
    with a through-hole of diameter ``id``. ``at`` is measured
    in the face's own frame: the creating sketch's axes, origin
    at that sketch's (0, 0) projected onto the face — not the
    face centroid. On ``Pad.top`` of a 40 mm square from the
    origin, ``(20 * mm, 20 * mm)`` is the centre.

    ``fins`` equally spaced radial ribs (default 4) overlap the
    outer wall and extend half an OD past it. They start at
    ``max(id/2, 0.85 * od/2)`` so a thin wall does not put a
    fin in the bore. ``fins=0`` is the annulus alone. A
    degenerate fin count raises rather than skipping.

    A boss whose centre is off ``face``, or whose OD disk
    overhangs it, is refused at call time.

    The auto-name is taken only after every refusal has run, so a
    refused unnamed call does not spend ``MountingBoss1``.
    """
    from kenforma.geometry.face_frame import named_face_frame
    from kenforma.geometry.mounting_boss import (
        NO_FACE,
        NOT_PLANAR,
        check_boss_on_face,
        check_diameters,
        check_fin_geometry,
        check_fins,
    )
    from kenforma.geometry.rounding_select import identifier_of
    from kenforma.part import FeatureNode

    if face is None:
        raise TypeError(NO_FACE)
    check_fins(fins)
    od_si = self._to_si_length(
        od, _method='Part.mounting_boss', _arg_name='od')
    id_si = self._to_si_length(
        id, _method='Part.mounting_boss', _arg_name='id')
    height_si = self._to_si_length(
        height, _method='Part.mounting_boss', _arg_name='height')
    if not isinstance(at, (tuple, list)) or len(at) != 2:
        raise TypeError(
            "Part.mounting_boss(at=...) requires a 2-tuple of length "
            "Quantities (e.g. (20 * mm, 20 * mm))."
        )
    at_si = (
        self._to_si_length(
            at[0], _method='Part.mounting_boss', _arg_name='at[0]'),
        self._to_si_length(
            at[1], _method='Part.mounting_boss', _arg_name='at[1]'),
    )
    preview_name = name or self._next_auto_name('MountingBoss')
    check_diameters(preview_name, od_si, id_si, height_si)
    check_fin_geometry(od_si, id_si, fins)
    ident = identifier_of(face)
    named = self.named_face(ident)
    face_id = named.identifier
    frame = named_face_frame(self, face_id)
    if frame is None or not frame.is_plane:
        raise ValueError(NOT_PLANAR.format(name=preview_name, face=face_id))
    check_boss_on_face(preview_name, self, face_id, at_si, od_si)
    feature_name = name or self._auto_name('MountingBoss')
    node = FeatureNode(
        name=feature_name,
        kind='mounting_boss',
        params={
            'face': face_id,
            'at_si': [float(at_si[0]), float(at_si[1])],
            'od_si': float(od_si),
            'id_si': float(id_si),
            'height_si': float(height_si),
            'fins': int(fins),
        },
    )
    return self._register_feature(node)


def propagate_mounting_boss(reg, node, part):
    """Mounting boss names the annulus and the bore.

    ``.top`` is the free cap, ``.lateral`` the outer cylinder,
    ``.bore`` the inner hole. There is no ``.bottom``: that
    cap is welded to the host face and would be a phantom
    name. Fins do not mint extra identifiers this slice.
    """
    from kenforma.geometry._propagation import _add, _stem

    _add(reg, f'{_stem(node)}.top', node.name)
    _add(reg, f'{_stem(node)}.lateral', node.name)
    _add(reg, f'{_stem(node)}.bore', node.name)


def eval_mounting_boss(evaluator, node, params, current_solid):
    """Lazy OCC evaluator hook for ``kind='mounting_boss'``."""
    from kenforma.export._step.errors import FeatureBuildError
    from kenforma.geometry.mounting_boss import (
        MountingBossBuildError,
        build_mounting_boss_solid,
    )

    try:
        return build_mounting_boss_solid(evaluator, node, params, current_solid)
    except MountingBossBuildError as exc:
        raise FeatureBuildError(str(exc)) from exc


MOUNTING_BOSS_SPEC = register_feature(FeatureSpec(
    kind='mounting_boss',
    part_method='mounting_boss',
    part_builder=mounting_boss,
    propagate=propagate_mounting_boss,
    occ_eval='kenforma.features.mounting_boss:eval_mounting_boss',
    format_spec_shipped=True,
    modifies_faces=False,
))
