"""Canonical surface identity key helper (extracted from occ_attrs)."""

from __future__ import annotations

import math

from kenforma.drawing.binding.occ_attrs import (
    SURFACE_IDENTITY_TOL_MM,
    _DIRECTION_DIGITS,
)


def _surface_identity_key(attrs: dict):
    """A hashable identity for the *infinite* surface ``attrs`` lies on.

    Keyed kinds: cylinder, cone, extruded_ellipse, revolved_ellipse,
    extruded_hyperbola, revolved_hyperbola, extruded_parabola,
    revolved_parabola, paraboloid, ellipsoid, hyperbolic_paraboloid,
    elliptic_paraboloid, elliptic_cone, elliptic_cylinder,
    hyperbolic_cylinder, parabolic_cylinder, hyperbolic_cone,
    parabolic_cone, extruded_bezier, revolved_bezier, extruded_bspline,
    revolved_bspline.

    ``None`` for every other kind: planes, tori, spheres, general
    B-spline/Bezier surfaces (bspline_surface, bezier_surface), lofts,
    pipes, hyperboloids, canal surfaces and unknown. A key alone does
    not make a face seam-groupable: ``seam_split_groups`` also needs an
    axis. hyperbolic_paraboloid never carries one. Optional-axis kinds:
    elliptic_paraboloid, elliptic_cone, elliptic_cylinder,
    hyperbolic_cylinder, parabolic_cylinder, hyperbolic_cone,
    parabolic_cone. These are keyed with or without an axis, and one
    without an axis is never grouped. The axis, where present,
    is taken by magnitude because OCC is free to hand back either sense
    for the same surface.
    """
    digits = max(0, -int(math.floor(math.log10(SURFACE_IDENTITY_TOL_MM))))
    if attrs.get('kind') == 'cylinder':
        return ('cylinder',
                round(attrs['radius'], digits),
                tuple(round(abs(c), digits) for c in attrs['axis']),
                tuple(round(c, 4) for c in attrs['point']))
    if attrs.get('kind') == 'cone':
        return ('cone',
                tuple(round(c, 4) for c in attrs.get('apex', ())),
                tuple(round(abs(c), digits) for c in attrs['axis']),
                round(abs(attrs.get('half_angle', 0.0)), digits))
    if attrs.get('kind') == 'extruded_ellipse':
        # An ellipse swept along a line closes on itself exactly as a
        # circle does, so it has a seam and a boolean can expose it.
        # The major direction is taken by magnitude for the same reason
        # the axis is: OCC may hand back either sense of it.
        return ('extruded_ellipse',
                tuple(round(c, 4) for c in attrs['center']),
                round(attrs['major'], digits),
                round(attrs['minor'], digits),
                tuple(round(abs(c), _DIRECTION_DIGITS)
                      for c in attrs['major_dir']),
                tuple(round(abs(c), digits) for c in attrs['axis']),
                round(float(attrs.get('offset') or 0.0), digits))
    if attrs.get('kind') == 'revolved_ellipse':
        # Revolution of an ellipse is periodic about the
        # pull the same way an extrusion of an ellipse is
        # periodic about the seam. Offset leftover identity
        # is the basis oval + leftover offset (Wave 152).
        return ('revolved_ellipse',
                tuple(round(c, 4) for c in attrs['center']),
                round(attrs['major'], digits),
                round(attrs['minor'], digits),
                tuple(round(abs(c), _DIRECTION_DIGITS)
                      for c in attrs.get('major_dir', ())),
                tuple(round(abs(c), digits) for c in attrs['axis']),
                round(float(attrs.get('offset') or 0.0), digits))
    if attrs.get('kind') == 'extruded_hyperbola':
        # A hyperbola swept along a line is not closed, but
        # a boolean can still split the leftover wall.
        # Offset leftover identity is the basis hyperbola +
        # leftover offset (Wave 153). Do not invent grown
        # major / minor.
        return ('extruded_hyperbola',
                tuple(round(c, 4) for c in attrs['center']),
                round(attrs['major'], digits),
                round(attrs['minor'], digits),
                tuple(round(abs(c), _DIRECTION_DIGITS)
                      for c in attrs['major_dir']),
                tuple(round(abs(c), digits) for c in attrs['axis']),
                round(float(attrs.get('offset') or 0.0), digits))
    if attrs.get('kind') == 'revolved_hyperbola':
        # Revolution of a hyperbola is periodic about the
        # pull the same way a revolved ellipse is periodic
        # about the seam. Offset leftover identity is the
        # basis hyperbola + leftover offset (Wave 154).
        # Do not invent grown major / minor.
        return ('revolved_hyperbola',
                tuple(round(c, 4) for c in attrs['center']),
                round(attrs['major'], digits),
                round(attrs['minor'], digits),
                tuple(round(abs(c), _DIRECTION_DIGITS)
                      for c in attrs.get('major_dir', ())),
                tuple(round(abs(c), digits) for c in attrs['axis']),
                round(float(attrs.get('offset') or 0.0), digits))
    if attrs.get('kind') == 'extruded_parabola':
        # A parabola swept along a line is not closed, but
        # a boolean can still split the leftover wall.
        # Offset leftover identity is the basis parabola +
        # leftover offset (Wave 155). Do not invent a
        # grown focal.
        return ('extruded_parabola',
                tuple(round(c, 4) for c in attrs['center']),
                round(attrs['focal'], digits),
                tuple(round(abs(c), _DIRECTION_DIGITS)
                      for c in attrs['major_dir']),
                tuple(round(abs(c), digits) for c in attrs['axis']),
                round(float(attrs.get('offset') or 0.0), digits))
    if attrs.get('kind') == 'revolved_parabola':
        # Revolution of a parabola is periodic about the
        # pull the same way a revolved hyperbola is
        # periodic about the seam. Offset leftover
        # identity is the basis parabola + leftover
        # offset (Wave 156). Do not invent a grown focal.
        return ('revolved_parabola',
                tuple(round(c, 4) for c in attrs['center']),
                round(attrs['focal'], digits),
                tuple(round(abs(c), _DIRECTION_DIGITS)
                      for c in attrs.get('major_dir', ())),
                tuple(round(abs(c), digits) for c in attrs['axis']),
                round(float(attrs.get('offset') or 0.0), digits))
    if attrs.get('kind') == 'paraboloid':
        # On-axis parabola revolution is periodic about
        # the pull. Offset leftover identity is the
        # basis paraboloid + leftover offset (Wave 168).
        # Do not invent a grown focal. An off-axis
        # parabola stays on the revolved_parabola key.
        return ('paraboloid',
                tuple(round(c, 4) for c in attrs['point']),
                round(attrs['focal'], digits),
                tuple(round(abs(c), digits) for c in attrs['axis']),
                round(float(attrs.get('offset') or 0.0), digits))
    if attrs.get('kind') == 'ellipsoid':
        # On-axis ellipse revolution is periodic about
        # the pull. Offset leftover identity is the
        # basis ellipsoid + leftover offset (Wave 169).
        # Do not invent grown major / minor. An off-axis
        # ellipse stays on the revolved_ellipse key.
        return ('ellipsoid',
                tuple(round(c, 4) for c in attrs['center']),
                round(attrs['major'], digits),
                round(attrs['minor'], digits),
                tuple(round(abs(c), _DIRECTION_DIGITS)
                      for c in attrs.get('major_dir', ())),
                tuple(round(abs(c), digits) for c in attrs['axis']),
                round(float(attrs.get('offset') or 0.0), digits))
    if attrs.get('kind') == 'hyperbolic_paraboloid':
        # Bilinear saddle leftover. Offset leftover
        # identity is the basis poles + leftover offset
        # (Wave 170). Do not invent grown poles. A
        # degree-2 dish stays on the bezier_surface key.
        poles = attrs.get('poles') or ()
        flat = tuple(
            tuple(round(c, 4) for c in pt)
            for row in poles for pt in row)
        return ('hyperbolic_paraboloid',
                flat,
                tuple(round(abs(c), _DIRECTION_DIGITS)
                      for c in attrs.get('major_dir', ())),
                round(float(attrs.get('offset') or 0.0), digits))
    if attrs.get('kind') == 'elliptic_paraboloid':
        # Degree-2 elliptic-paraboloid leftover. Offset
        # leftover identity is the basis poles + leftover
        # offset (Wave 171). Do not invent grown poles.
        # A bilinear saddle stays on the hyperbolic_
        # paraboloid key. A revolution paraboloid stays
        # on the paraboloid key. A generic dish stays
        # on the bezier_surface key.
        poles = attrs.get('poles') or ()
        flat = tuple(
            tuple(round(c, 4) for c in pt)
            for row in poles for pt in row)
        return ('elliptic_paraboloid',
                flat,
                tuple(round(abs(c), _DIRECTION_DIGITS)
                      for c in attrs.get('axis', ())),
                tuple(round(abs(c), _DIRECTION_DIGITS)
                      for c in attrs.get('major_dir', ())),
                round(float(attrs.get('offset') or 0.0), digits))
    if attrs.get('kind') == 'elliptic_cone':
        # Degree 2×1 elliptic-cone leftover. Offset
        # leftover identity is the basis poles + leftover
        # offset (Wave 172). Do not invent grown poles /
        # semi-axes. A circular cone stays on the cone
        # key. A generic dish stays on the bezier_surface
        # key.
        poles = attrs.get('poles') or ()
        flat = tuple(
            tuple(round(c, 4) for c in pt)
            for row in poles for pt in row)
        return ('elliptic_cone',
                flat,
                tuple(round(c, 4) for c in attrs.get('apex', ())),
                tuple(round(abs(c), _DIRECTION_DIGITS)
                      for c in attrs.get('axis', ())),
                round(float(attrs.get('offset') or 0.0), digits))
    if attrs.get('kind') == 'elliptic_cylinder':
        # Degree 2×1 elliptic-cylinder leftover. Offset
        # leftover identity is the basis poles + leftover
        # offset (Wave 173). Do not invent grown poles /
        # semi-axes. A circular cylinder stays on the
        # cylinder key. A concurrent-ruling elliptic
        # cone stays on the elliptic_cone key. A generic
        # dish stays on the bezier_surface key.
        poles = attrs.get('poles') or ()
        flat = tuple(
            tuple(round(c, 4) for c in pt)
            for row in poles for pt in row)
        return ('elliptic_cylinder',
                flat,
                tuple(round(abs(c), _DIRECTION_DIGITS)
                      for c in attrs.get('axis', ())),
                tuple(round(abs(c), _DIRECTION_DIGITS)
                      for c in attrs.get('major_dir', ())),
                round(float(attrs.get('offset') or 0.0), digits))
    if attrs.get('kind') == 'hyperbolic_cylinder':
        # Degree 2×1 hyperbolic-cylinder leftover. Offset
        # leftover identity is the basis poles + leftover
        # offset (Wave 174). Do not invent grown poles /
        # semi-axes. A circular cylinder stays on the
        # cylinder key. A flattened elliptic cylinder
        # stays on that leftover. A generic dish stays
        # on the bezier_surface key.
        poles = attrs.get('poles') or ()
        flat = tuple(
            tuple(round(c, 4) for c in pt)
            for row in poles for pt in row)
        return ('hyperbolic_cylinder',
                flat,
                tuple(round(abs(c), _DIRECTION_DIGITS)
                      for c in attrs.get('axis', ())),
                tuple(round(abs(c), _DIRECTION_DIGITS)
                      for c in attrs.get('major_dir', ())),
                round(float(attrs.get('offset') or 0.0), digits))
    if attrs.get('kind') == 'parabolic_cylinder':
        # Degree 2×1 parabolic-cylinder leftover. Offset
        # leftover identity is the basis poles + leftover
        # offset (Wave 175). Do not invent grown poles /
        # semi-axes. A circular cylinder stays on the
        # cylinder key. A flattened elliptic cylinder
        # stays on that leftover. An opened hyperbolic
        # cylinder stays on that leftover. A generic
        # dish stays on the bezier_surface key.
        poles = attrs.get('poles') or ()
        flat = tuple(
            tuple(round(c, 4) for c in pt)
            for row in poles for pt in row)
        return ('parabolic_cylinder',
                flat,
                tuple(round(abs(c), _DIRECTION_DIGITS)
                      for c in attrs.get('axis', ())),
                tuple(round(abs(c), _DIRECTION_DIGITS)
                      for c in attrs.get('major_dir', ())),
                round(float(attrs.get('offset') or 0.0), digits))
    if attrs.get('kind') == 'hyperbolic_cone':
        # Degree 2×1 hyperbolic-cone leftover. Offset
        # leftover identity is the basis poles + leftover
        # offset (Wave 176). Do not invent grown poles /
        # semi-axes. A circular cone stays on the cone
        # key. A flattened elliptic cone stays on the
        # elliptic_cone key. A generic dish stays on
        # the bezier_surface key.
        poles = attrs.get('poles') or ()
        flat = tuple(
            tuple(round(c, 4) for c in pt)
            for row in poles for pt in row)
        return ('hyperbolic_cone',
                flat,
                tuple(round(c, 4) for c in attrs.get('apex', ())),
                tuple(round(abs(c), _DIRECTION_DIGITS)
                      for c in attrs.get('axis', ())),
                round(float(attrs.get('offset') or 0.0), digits))
    if attrs.get('kind') == 'parabolic_cone':
        # Degree 2×1 parabolic-cone leftover. Offset
        # leftover identity is the basis poles + leftover
        # offset (Wave 177). Do not invent grown poles /
        # semi-axes. A circular cone stays on the cone
        # key. A flattened elliptic cone stays on the
        # elliptic_cone key. An opened hyperbolic cone
        # stays on the hyperbolic_cone key. A generic
        # dish stays on the bezier_surface key.
        poles = attrs.get('poles') or ()
        flat = tuple(
            tuple(round(c, 4) for c in pt)
            for row in poles for pt in row)
        return ('parabolic_cone',
                flat,
                tuple(round(c, 4) for c in attrs.get('apex', ())),
                tuple(round(abs(c), _DIRECTION_DIGITS)
                      for c in attrs.get('axis', ())),
                round(float(attrs.get('offset') or 0.0), digits))
    if attrs.get('kind') == 'extruded_bezier':
        # A bezier swept along a line is not closed, but
        # a boolean can still split the leftover wall.
        # Offset leftover identity is the basis bezier +
        # leftover offset (Wave 157). Do not invent
        # grown poles.
        poles = attrs.get('poles') or ()
        weights = attrs.get('weights') or ()
        return ('extruded_bezier',
                tuple(tuple(round(c, 4) for c in p) for p in poles),
                tuple(round(float(w), digits) for w in weights),
                int(attrs.get('degree', 0)),
                tuple(round(abs(c), _DIRECTION_DIGITS)
                      for c in attrs['major_dir']),
                tuple(round(abs(c), digits) for c in attrs['axis']),
                round(float(attrs.get('offset') or 0.0), digits))
    if attrs.get('kind') == 'revolved_bezier':
        # Revolution of a bezier is periodic about the
        # pull the same way a revolved parabola is
        # periodic about the seam. Offset leftover
        # identity is the basis bezier + leftover
        # offset (Wave 158). Do not invent grown poles.
        # A leftover bezier that STEP stored as a
        # single-span BSpline of the same poles is this
        # leftover (Wave 157 laptop ``4fe45923``).
        poles = attrs.get('poles') or ()
        weights = attrs.get('weights') or ()
        return ('revolved_bezier',
                tuple(tuple(round(c, 4) for c in p) for p in poles),
                tuple(round(float(w), digits) for w in weights),
                int(attrs.get('degree', 0)),
                tuple(round(abs(c), _DIRECTION_DIGITS)
                      for c in attrs.get('major_dir', ())),
                tuple(round(abs(c), digits) for c in attrs['axis']),
                round(float(attrs.get('offset') or 0.0), digits))
    if attrs.get('kind') == 'extruded_bspline':
        # A multi-span bspline swept along a line is not
        # closed, but a boolean can still split the
        # leftover wall. Offset leftover identity is the
        # basis bspline + leftover offset (Wave 159).
        # Do not invent grown poles / knots. A
        # single-span BSpline of the same poles is the
        # Wave 157 / 158 bezier leftover.
        poles = attrs.get('poles') or ()
        weights = attrs.get('weights') or ()
        knots = attrs.get('knots') or ()
        mults = attrs.get('multiplicities') or ()
        return ('extruded_bspline',
                tuple(tuple(round(c, 4) for c in p) for p in poles),
                tuple(round(float(w), digits) for w in weights),
                int(attrs.get('degree', 0)),
                tuple(round(float(k), digits) for k in knots),
                tuple(int(m) for m in mults),
                tuple(round(abs(c), _DIRECTION_DIGITS)
                      for c in attrs['major_dir']),
                tuple(round(abs(c), digits) for c in attrs['axis']),
                round(float(attrs.get('offset') or 0.0), digits))
    if attrs.get('kind') == 'revolved_bspline':
        # Revolution of a multi-span bspline is periodic
        # about the pull the same way a revolved bezier
        # is periodic about the seam. Offset leftover
        # identity is the basis bspline + leftover
        # offset (Wave 160). Do not invent grown poles /
        # knots. A single-span BSpline of the same poles
        # is the Wave 157 / 158 bezier leftover.
        poles = attrs.get('poles') or ()
        weights = attrs.get('weights') or ()
        knots = attrs.get('knots') or ()
        mults = attrs.get('multiplicities') or ()
        return ('revolved_bspline',
                tuple(tuple(round(c, 4) for c in p) for p in poles),
                tuple(round(float(w), digits) for w in weights),
                int(attrs.get('degree', 0)),
                tuple(round(float(k), digits) for k in knots),
                tuple(int(m) for m in mults),
                tuple(round(abs(c), _DIRECTION_DIGITS)
                      for c in attrs.get('major_dir', ())),
                tuple(round(abs(c), digits) for c in attrs['axis']),
                round(float(attrs.get('offset') or 0.0), digits))
    return None
