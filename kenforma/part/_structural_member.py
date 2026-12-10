"""
kenforma.part._structural_member
=================================
``Part.structural_member``: weldments slice 1. A standard profile
from :func:`kenforma.part.weldments.structural_profile` swept along a
3D sketch, a polyline path, or typed points, with mitred or butt
corners.

Built from features that already exist, as ``Part.pipe_run`` is: a
``polyline_path`` per sweep (it also stores the ``structural_member``
tag the cut list reads), a datum plane normal to the leg at its
start, a section sketch holding the profile outline, and a sweep
(``thin=wall, thin_dir='inside'`` for a tube).
"""

from __future__ import annotations

from typing import Optional

from kenforma.units import Q_


class StructuralMemberMixin:
    """Adds ``structural_member`` to Part."""

    def structural_member(
        self,
        path,
        profile,
        *,
        corner: str = 'miter',
        name: Optional[str] = None,
    ) -> tuple:
        """Sweep ``profile`` along ``path``; returns the sweep features.

        ``path`` is a ``sketch_3d`` or ``polyline_path`` feature (or
        its name, or the ``Sketch3D``), or two or more ``(x, y, z)``
        length Quantities. ``profile`` is a
        :class:`kenforma.part.weldments.StructuralProfile`. A tube is
        centred on the path; an angle has its heel on the path.

        ``corner='miter'`` (default) is one sweep named ``name`` with
        every corner cut on its bisector plane. ``corner='butt'`` is
        one sweep per leg, ``<name>_1`` ... ``<name>_n``; at each
        corner the earlier member runs through and the next one stops
        at its face; corners must be 90 degrees. Closed paths are
        refused. :func:`kenforma.part.weldments.cut_list` reads the
        member lengths back.
        """
        from kenforma.geometry.sweep_path import (
            round_hash_float, validate_polyline,
        )
        from kenforma.part import FeatureNode
        from kenforma.part.weldments import (
            CORNERS, MEMBER_KEY, StructuralProfile, butt_members,
            leg_frames,
        )

        if not isinstance(profile, StructuralProfile):
            raise TypeError(
                "Part.structural_member(profile=...) needs a "
                "StructuralProfile from kenforma.part.weldments."
                f"structural_profile(), got {type(profile).__name__}.")
        if corner not in CORNERS:
            raise ValueError(
                "Part.structural_member(corner=...) must be 'miter' or "
                f"'butt', got {corner!r}.")
        member_name = name or self._auto_name('Member')
        points = [tuple(round_hash_float(c) for c in p)
                  for p in self._structural_path_si(path)]
        validate_polyline(points, name=member_name)
        tag = f'{profile.kind} {profile.size} {corner}'
        if corner == 'butt':
            members, frames = butt_members(points, profile)
            pieces = [(f'{member_name}_{k + 1}',
                       [tuple(round_hash_float(c) for c in s),
                        tuple(round_hash_float(c) for c in e)], frame)
                      for k, ((s, e), frame) in enumerate(
                          zip(members, frames))]
        else:
            pieces = [(member_name, points, leg_frames(points)[0])]
        m = Q_(1.0, 'meter')
        outline = profile.outline()
        # undo_group's snapshot does not carry _datum_planes, so drop the
        # start planes this call made if it refuses part-way.
        planes_before = set(getattr(self, '_datum_planes', {}))
        try:
            return self._build_structural_pieces(
                member_name, pieces, outline, profile, tag, m, MEMBER_KEY,
                FeatureNode)
        except BaseException:
            for key in set(getattr(self, '_datum_planes', {})) - planes_before:
                self._datum_planes.pop(key, None)
            raise

    def _build_structural_pieces(self, member_name, pieces, outline,
                                 profile, tag, m, MEMBER_KEY, FeatureNode):
        with self.undo_group(member_name):
            sweeps = []
            for piece, pts, (_, u, v) in pieces:
                path_node = self._register_feature(FeatureNode(
                    name=f'{piece}_path',
                    kind='polyline_path',
                    params={'points_si': tuple(pts), MEMBER_KEY: tag},
                ))
                p0 = pts[0]
                plane = self.plane_through_points(
                    tuple(c * m for c in p0),
                    tuple((c + uc) * m for c, uc in zip(p0, u)),
                    tuple((c + vc) * m for c, vc in zip(p0, v)),
                    name=f'{piece}_start')

                def _section(sk, _outline=outline):
                    sk.polyline([(x * m, y * m) for x, y in _outline],
                                name='outline')
                    return sk

                section = self.sketch(plane, name=f'{piece}_section')(_section)
                sweeps.append(self.sweep(
                    section, path_feature=path_node,
                    thin=(profile.thickness * m if profile.hollow else None),
                    thin_dir='inside', name=piece))
            return tuple(sweeps)

    def _structural_path_si(self, path):
        """World-SI points of ``path`` (feature, name, Sketch3D, points)."""
        if isinstance(path, (list, tuple)):
            return [tuple(self._to_si_length(
                coord, _method='Part.structural_member',
                _arg_name=f'path[{i}][{axis}]')
                for axis, coord in enumerate(point))
                for i, point in enumerate(path)]
        node = self._resolve_path_feature(path)
        if node.kind == 'polyline_path':
            return [tuple(p) for p in node.params['points_si']]
        if node.kind == 'sketch_3d':
            return list(node.params['sketch'].path_points_si())
        raise ValueError(
            f"Part.structural_member(path={node.name!r}) needs a 3D "
            f"sketch or a polyline path, not a {node.kind}.")
