"""
kenforma.part.weldments
=======================
Weldments slice 1: a small table of standard structural profiles, the
member layout behind :meth:`kenforma.part.Part.structural_member`, and
a cut list (one row per member) read back from a part.

Profiles are sharp-cornered (no tube corner radius). A tube is
centred on the path, so a mitred tube's volume is section area x
centreline length; an angle's heel (the outer corner) is on the path,
because its centroid lies off the material and the sweep needs the
path start on the profile face. Pure Python; nothing here imports
OCC.

Corners:

- ``'miter'``: one sweep along the whole path. The multi-edge sweep
  joins legs with a right-corner (mitre) transition, so every corner
  is cut on its bisector plane.
- ``'butt'``: one straight sweep per leg. At each corner the earlier
  member runs through to the far face of the next one, and the next
  member starts at the earlier member's face. Corners must be 90
  degrees.
"""

from __future__ import annotations

import math
from typing import NamedTuple

#: Path-node params key written by ``Part.structural_member``: the
#: string ``'<kind> <size> <corner>'`` (e.g. ``'square_tube 40x40x3
#: miter'``). A plain ``polyline_path`` never has it.
MEMBER_KEY = 'structural_member'
CORNERS = ('miter', 'butt')
BUTT_TOL_DEG = 0.5

# kind -> size -> (width mm, height mm, wall/leg thickness mm).
# square/rect tube: EN 10219 sizes, sharp corners. angle: EN 10056-1.
_TABLE_MM = {
    'square_tube': {
        '40x40x3': (40.0, 40.0, 3.0),
        '50x50x4': (50.0, 50.0, 4.0),
        '60x60x4': (60.0, 60.0, 4.0),
    },
    'rect_tube': {
        '60x40x3': (60.0, 40.0, 3.0),
        '80x40x4': (80.0, 40.0, 4.0),
        '100x50x4': (100.0, 50.0, 4.0),
    },
    'angle': {
        '40x40x4': (40.0, 40.0, 4.0),
        '50x50x5': (50.0, 50.0, 5.0),
        '60x60x6': (60.0, 60.0, 6.0),
    },
}


class StructuralProfile(NamedTuple):
    """One standard profile. Lengths in SI metres."""

    kind: str
    size: str
    width: float
    height: float
    thickness: float

    @property
    def hollow(self) -> bool:
        return self.kind != 'angle'

    @property
    def designation(self) -> str:
        return f'{self.kind} {self.size}'

    def outline(self):
        """Closed outline on the path at (0, 0), x along width.

        A tube is the outer rectangle centred on the path (the sweep
        hollows it with ``thin=thickness``); an angle is the
        six-corner L with its heel on the path.
        """
        w, h, t = self.width, self.height, self.thickness
        if self.hollow:
            return [(-w / 2.0, -h / 2.0), (w / 2.0, -h / 2.0),
                    (w / 2.0, h / 2.0), (-w / 2.0, h / 2.0)]
        return [(0.0, 0.0), (w, 0.0), (w, t), (t, t), (t, h), (0.0, h)]

    @property
    def area(self) -> float:
        """Section area, m^2 (the hollow tube's wall only)."""
        w, h, t = self.width, self.height, self.thickness
        if self.hollow:
            return w * h - (w - 2.0 * t) * (h - 2.0 * t)
        return abs(_signed_area(self.outline()))


def structural_profiles():
    """``{kind: [size, ...]}`` for every profile in the table."""
    return {kind: list(sizes) for kind, sizes in _TABLE_MM.items()}


def structural_profile(kind: str, size: str) -> StructuralProfile:
    """Look up ``kind`` ('square_tube', 'rect_tube', 'angle') and ``size``."""
    sizes = _TABLE_MM.get(kind)
    if sizes is None:
        raise ValueError(
            f"structural_profile: unknown kind {kind!r}; known: "
            f"{', '.join(_TABLE_MM)}.")
    dims = sizes.get(size)
    if dims is None:
        raise ValueError(
            f"structural_profile: no {kind} {size!r}; known: "
            f"{', '.join(sizes)}.")
    w, h, t = dims
    return StructuralProfile(kind, size, w / 1000.0, h / 1000.0, t / 1000.0)


def _signed_area(pts):
    return 0.5 * sum(x0 * y1 - x1 * y0
                     for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1]))


def _sub(a, b):
    return tuple(x - y for x, y in zip(a, b))


def _dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0])


def _unit(a):
    n = math.sqrt(_dot(a, a))
    return tuple(c / n for c in a)


def _rotate(vec, axis, angle):
    """Rodrigues rotation of ``vec`` about unit ``axis``."""
    c, s = math.cos(angle), math.sin(angle)
    k_x_v = _cross(axis, vec)
    k_d_v = _dot(axis, vec)
    return tuple(v * c + kv * s + k * k_d_v * (1.0 - c)
                 for v, kv, k in zip(vec, k_x_v, axis))


def leg_frames(points):
    """Per-leg ``(d, u, v)``: leg direction and section x / y axes.

    The first leg's section axes are those of ``Part.pipe_run``; each
    later leg turns them by the smallest rotation taking the previous
    leg direction onto its own (the frame a mitred sweep carries).
    """
    from kenforma.part._pipe_run import _section_axes

    dirs = [_unit(_sub(b, a)) for a, b in zip(points, points[1:])]
    u, v = _section_axes(dirs[0])
    frames = [(dirs[0], u, v)]
    for before, after in zip(dirs, dirs[1:]):
        axis = _cross(before, after)
        sin_a = math.sqrt(_dot(axis, axis))
        if sin_a > 1e-12:
            axis = tuple(c / sin_a for c in axis)
            angle = math.atan2(sin_a, _dot(before, after))
            u, v = _rotate(u, axis, angle), _rotate(v, axis, angle)
        frames.append((after, u, v))
    return frames


def _reach(profile, u, v, direction):
    """How far the section reaches along ``direction`` from the path."""
    return max(x * _dot(u, direction) + y * _dot(v, direction)
               for x, y in profile.outline())


def _miter_extra(profile, u, v, d, other_d, *, at_end):
    """Long-point overshoot of a mitred end past its corner vertex."""
    m = _unit(tuple(a + b for a, b in zip(d, other_d)))
    sign = 1.0 if at_end else -1.0
    return max(-sign * (x * _dot(u, m) + y * _dot(v, m)) / _dot(d, m)
               for x, y in profile.outline())


def butt_members(points, profile):
    """Straight ``(start, end)`` member segments for ``corner='butt'``.

    Raises ``ValueError`` unless every corner is 90 degrees (within
    ``BUTT_TOL_DEG``) and every member keeps a positive length.
    """
    frames = leg_frames(points)
    starts = [tuple(p) for p in points[:-1]]
    ends = [tuple(p) for p in points[1:]]
    for k, ((d0, u0, v0), (d1, u1, v1)) in enumerate(
            zip(frames, frames[1:])):
        angle = math.degrees(math.acos(max(-1.0, min(1.0, _dot(d0, d1)))))
        if abs(angle - 90.0) > BUTT_TOL_DEG:
            raise ValueError(
                f"structural_member(corner='butt'): corner {k + 1} turns "
                f"{angle:.3f} deg; butt joints need 90 deg corners. Use "
                f"corner='miter'.")
        run_on = _reach(profile, u1, v1, d0)
        cut_back = _reach(profile, u0, v0, d1)
        ends[k] = tuple(c + run_on * dc for c, dc in zip(ends[k], d0))
        starts[k + 1] = tuple(
            c + cut_back * dc for c, dc in zip(starts[k + 1], d1))
    members = list(zip(starts, ends))
    for k, ((s, e), (d, _, _)) in enumerate(zip(members, frames)):
        if _dot(_sub(e, s), d) <= 1e-7:
            raise ValueError(
                f"structural_member(corner='butt'): member {k + 1} is "
                f"shorter than the profiles it butts against.")
    return members, frames


class CutListRow(NamedTuple):
    """One member: ``length`` is tip to tip (long point for a mitre)."""

    feature: str
    item: int
    designation: str
    corner: str
    length: float


def member_lengths(points, profile, corner):
    """Tip-to-tip length (m) of each member laid along ``points``."""
    if corner == 'butt':
        members, _ = butt_members(points, profile)
        return [math.dist(s, e) for s, e in members]
    frames = leg_frames(points)
    out = []
    for k, (d, u, v) in enumerate(frames):
        length = math.dist(points[k], points[k + 1])
        if k > 0:
            length += _miter_extra(profile, u, v, d, frames[k - 1][0],
                                   at_end=False)
        if k + 1 < len(frames):
            length += _miter_extra(profile, u, v, d, frames[k + 1][0],
                                   at_end=True)
        out.append(length)
    return out


def cut_list(part):
    """Cut-list rows for every structural member in ``part``, in order.

    A butt member's path holds its own two points; a mitred member's
    path holds the whole chain and lists one row per leg.
    """
    rows = []
    for feature in part.features:
        params = feature.params or {}
        tag = params.get(MEMBER_KEY)
        if feature.kind != 'polyline_path' or not tag:
            continue
        kind, size, corner = tag.split(' ')
        profile = structural_profile(kind, size)
        points = [tuple(p) for p in params['points_si']]
        # Stored butt paths are already one trimmed/extended leg, so
        # member_lengths with corner='butt' is that run-through length.
        lengths = member_lengths(points, profile, corner)
        owner = feature.name[:-len('_path')] if feature.name.endswith(
            '_path') else feature.name
        for length in lengths:
            rows.append(CutListRow(owner, len(rows) + 1,
                                   profile.designation, corner, length))
    return rows
