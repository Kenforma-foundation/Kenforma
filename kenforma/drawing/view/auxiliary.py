"""
kenforma.drawing.view.auxiliary
===============================
``AuxiliaryView`` — a primary auxiliary view of an inclined planar face.

The parent is a principal orthographic view in which that face is
edge-on: its normal is perpendicular to the parent's look direction.
A parent that is not one of those six cameras is refused. A second
auxiliary, hinged on an auxiliary view, is out of scope. The view
looks along the face normal, so the face is true size, and it is
oriented so the edge keeps the direction it had in the parent.
Nothing on the sheet says "rotated", because it is not.

Placement follows the sheet. Third-angle puts the view on the outward
side of the edge, where the viewing arrow's tail is. First-angle puts
it on the opposite side. The arrow itself always sits outside the
parent outline, on the outward side, pointing at the edge. It carries
the letter only.

Projection is the proxy for the drawing standard until ``Sheet``
grows a standard field: third-angle means ASME, first-angle means
ISO. A first-angle ASME sheet is misfiled by that proxy. On an ASME
sheet the caption under the auxiliary view is ``VIEW A``. On an ISO
sheet the caption is the letter alone, above the view.

The sheet call is::

    front = sheet.view(OrthographicView(
        part, projection='front', pos=(520, 360)))
    sheet.view(OrthographicView(
        part, projection='top', pos=(520, 700)))
    aux = sheet.auxiliary_view(
        front, face='Gusset.side_1', distance=36,
        label='A', partial=True, fold_line=True)

``distance=36`` is the gap between the outlines' centrelines, in
sheet mm, measured along the placement direction, perpendicular to
the face line, from the parent's extreme outline on the side where
the view is placed to VIEW A's outline. At 0.6 mm strokes, 35.4 mm
of clear paper remains. On a third-angle sheet that extreme is the
edge-on face line. On a first-angle sheet it is the parent's far
outline, so the gap does not run back through the body. Past the ends of the face
line, along the fold, the Euclidean gap can be a little larger than
``distance``. The caption box counts as view ink on either sheet:
``VIEW A`` under the view on ASME, the letter alone above the view
on ISO. If that box would sit closer than 3 mm to the parent
outline, the arrow, or the arrow letter, placement pushes the view
along the same direction only as far as those 3 mm need, and the
outline gap grows by that push. ``distance`` is not changed. The
ASME caption stays under the view. The ISO letter stays above it.
``partial=True`` draws the inclined face and the edges
that bound it, and there the gap along the placement direction is
exact, apart from that caption push.
``partial=False`` draws the whole part. Hidden lines are omitted:
a dashed stroke on top of a visible edge is a second line in DXF, and
an auxiliary view does not need the rest.

``edge=`` names an edge of that face (``'<face>.edge_<N>'`` or a
``NamedEdge``) instead of ``face=``. Exactly one of the two.

The method is installed on ``Drawing`` and ``DrawingSheet`` from this
module. ``document`` imports this module when it finishes loading,
which is what ``from kenforma.drawing import Drawing`` does.
``AuxiliaryView`` stays lazy, so importing orthographic does not.
The arrow and the labels are an annotation, so the four backends draw
them through the dispatch they already have.
"""

from __future__ import annotations

import inspect
import math
import string
import warnings
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from kenforma.drawing._abc import Annotation
from kenforma.drawing.backend._styles import (
    FOLD_LINE_WIDTH_MM,
    LINE_WIDTH_VISIBLE_OUTLINE,
    fold_dasharray,
)
from kenforma.drawing.view._hidden_line import screen_right
from kenforma.drawing.view.orthographic import (
    OrthographicView,
    PROJECTION_DIRECTIONS,
)
from kenforma.drawing.view.section import SECTION_LABEL_FONT_MM


#: Capital height of the view letter. The same constant as a section
#: title and a detail title.
AUXILIARY_LABEL_FONT_MM: float = SECTION_LABEL_FONT_MM

#: Clearance from the projected geometry to the caption baseline, in
#: sheet mm. ASME measures it below the bbox (Y14.3, under the view).
#: ISO measures it above the bbox top, to the lowest point of the
#: capitals.
AUXILIARY_LABEL_GAP_MM: float = 6.0

#: How far the arrowhead sits off the edge, on the outward side.
#: The head must stay within 6 mm of the edge and still clear it.
_ARROW_CLEARANCE_MM: float = 4.0

#: Shaft of the view arrow, outward from the head, in sheet mm.
_ARROW_LENGTH_MM: float = 14.0

#: How far the letter sits outward of the arrow tail.
_ARROW_LABEL_GAP_MM: float = 6.0

#: A face whose normal is this close to a principal look direction is
#: already a standard view. cos(θ) ≥ this means θ ≲ 0.008°.
_PRINCIPAL_PARALLEL: float = 1.0 - 1e-8

#: |normal · look| at or under this means the face is edge-on.
#: Lead ruling: a primary auxiliary is projected only from that parent.
_EDGE_ON_TOL: float = 1e-6

#: Below this, a direction is noise and the fold line is undefined.
_DEGENERATE: float = 1e-12

#: Stroke of the viewing arrow. The SVG group and the PDF shaft both
#: use this, so one of them cannot stay at the canvas default.
_ARROW_STROKE_MM: float = 0.35

#: Stroke of the optional fold reference. The thin phantom / 05.1 width.
_FOLD_STROKE_MM: float = FOLD_LINE_WIDTH_MM

#: DXF linetype name for the fold. Defined in the file's LTYPE table
#: from :func:`fold_dasharray` when a fold line is drawn, not on every
#: export. Off by default, so a sheet without a fold does not grow one.
_FOLD_LINETYPE: str = 'FOLD'

#: The six orthographic cameras. ``iso`` is not a principal view; a
#: face parallel to it is still an auxiliary, not a standard projection.
_PRINCIPAL_VIEWS = ('front', 'back', 'top', 'bottom', 'right', 'left')


def auxiliary_caption(letter: str, projection: str = 'third_angle') -> str:
    """View title for this sheet standard.

    Projection is the proxy for the drawing standard: third-angle
    means ASME, first-angle means ISO. A first-angle ASME sheet is
    misfiled until ``Sheet`` grows a standard field. This does not
    add that field.

    ASME writes ``VIEW A``. ISO writes the letter alone. The arrow
    carries the letter either way. Where the caption sits — under the
    view, or above it — is :meth:`AuxiliaryView.label_sheet_xy`.
    """
    if projection == 'first_angle':
        return letter
    return f'VIEW {letter}'


def next_auxiliary_letter(used) -> str:
    """Next unused auxiliary letter: A–Z, then AA, AB, … ZZ."""
    taken = {str(letter).strip().upper() for letter in used}
    for letter in string.ascii_uppercase:
        if letter not in taken:
            return letter
    for first in string.ascii_uppercase:
        for second in string.ascii_uppercase:
            pair = first + second
            if pair not in taken:
                return pair
    raise ValueError('exhausted auxiliary letters through ZZ')


def _dot(a, b) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a, b):
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _unit(vector):
    length = math.sqrt(_dot(vector, vector))
    if length < _DEGENERATE:
        return None
    return (vector[0] / length, vector[1] / length, vector[2] / length)


def _unit_2(vector):
    length = math.hypot(vector[0], vector[1])
    if length < _DEGENERATE:
        return None
    return (vector[0] / length, vector[1] / length)


def _sheet_axes(parent_view):
    """Sheet +X and +Y of a principal parent.

    X is ``screen_right(look)``. Y is ``(-look) × X``, which is the
    principal ``VIEW_UP``. The parent is one of the six cameras;
    anything else is refused before this runs.
    """
    look = _unit(tuple(float(c) for c in parent_view.effective_look_dir))
    if look is None:
        return None, None
    right = _unit(screen_right(look))
    if right is None:
        return None, None
    eye = (-look[0], -look[1], -look[2])
    up = _unit(_cross(eye, right))
    return right, up


def _to_sheet_direction(parent_view, vector):
    """Project a world direction into the principal parent's sheet frame."""
    right, up = _sheet_axes(parent_view)
    if right is None or up is None:
        return (0.0, 0.0)
    return (_dot(vector, right), _dot(vector, up))


def _is_principal_parent(view) -> bool:
    """True for one of the six orthographic cameras, looking that way.

    An auxiliary view is not. A named view whose ``look_dir`` is some
    other direction is not. Secondary auxiliaries are out of scope.
    """
    if isinstance(view, AuxiliaryView):
        return False
    projection = getattr(view, 'projection', None)
    if projection not in _PRINCIPAL_VIEWS:
        return False
    look = _unit(tuple(float(c) for c in view.effective_look_dir))
    named = PROJECTION_DIRECTIONS.get(projection)
    if look is None or named is None:
        return False
    return _dot(look, named) >= 1.0 - 1e-8


def _non_principal_parent_sentence(parent) -> str:
    """One sentence. Names the view that cannot be a parent."""
    label = _view_label(parent)
    return (
        f'{label[0].upper()}{label[1:]} is not a principal '
        f'orthographic view.'
    )


def _is_edge_on(normal, look) -> bool:
    """True when the face is a line in a view that looks along ``look``."""
    outward = _unit(normal)
    direction = _unit(look)
    if outward is None or direction is None:
        return False
    return abs(_dot(outward, direction)) <= _EDGE_ON_TOL


def _principal_view_name(normal) -> Optional[str]:
    """The standard view that already shows this face true-size, or None.

    ``normal`` is the outward unit normal. The camera that looks at the
    face stands on that side and looks along ``-normal``.
    """
    look_at = (-normal[0], -normal[1], -normal[2])
    best_name = None
    best_dot = -2.0
    parallel = False
    for name in _PRINCIPAL_VIEWS:
        direction = PROJECTION_DIRECTIONS[name]
        if abs(_dot(normal, direction)) >= _PRINCIPAL_PARALLEL:
            parallel = True
        alignment = _dot(look_at, direction)
        if alignment > best_dot:
            best_dot = alignment
            best_name = name
    if not parallel:
        return None
    return best_name


def _view_label(view) -> str:
    """How a refusal names a view that is already on the sheet."""
    projection = getattr(view, 'projection', '') or ''
    look = _unit(tuple(float(c) for c in view.effective_look_dir))
    named = PROJECTION_DIRECTIONS.get(projection)
    if (named is not None and look is not None
            and _dot(look, named) >= 1.0 - 1e-8):
        return f'the {projection} view'
    pos = getattr(view, 'pos', None)
    if pos is not None and len(pos) >= 2:
        return f'the view at ({pos[0]:.0f}, {pos[1]:.0f})'
    return 'the view'


def _edge_on_sentence(sheet, parent, normal, face_name) -> str:
    """One sentence. Names an edge-on view, or says the sheet has none."""
    names = []
    for view in sheet.views:
        if view is parent or not hasattr(view, 'effective_look_dir'):
            continue
        if not _is_edge_on(normal, view.effective_look_dir):
            continue
        label = _view_label(view)
        if label not in names:
            names.append(label)
    if not names:
        return (
            f"Face {face_name!r} is not edge-on in this view; "
            f"no view on the sheet shows it edge-on."
        )
    if len(names) == 1:
        which = names[0]
    elif len(names) == 2:
        which = f'{names[0]} or {names[1]}'
    else:
        which = ', '.join(names[:-1]) + f', or {names[-1]}'
    return (
        f"Face {face_name!r} is not edge-on in this view; "
        f"use {which} as the parent."
    )


def auxiliary_frame(parent_view, normal, *, projection):
    """Camera and sheet directions for a primary auxiliary view.

    ``fold`` is the edge direction in the parent's sheet frame. The
    auxiliary camera is built so that same direction is the fold's
    direction in the auxiliary view: the edge is not turned. ``placement``
    is where the view sits. Third-angle follows the outward normal.
    First-angle follows the line of sight, the opposite way.
    ``screen_right`` is the auxiliary sheet's +X in world coordinates.
    """
    if projection not in ('third_angle', 'first_angle'):
        raise ValueError(
            f'Sheet projection must be third_angle or first_angle, '
            f'got {projection!r}.')
    look = tuple(float(c) for c in parent_view.effective_look_dir)
    look = _unit(look)
    outward = _unit(normal)
    if look is None or outward is None:
        raise ValueError('the face normal is zero.')
    fold_3d = _unit(_cross(look, outward))
    fold = _unit_2(_to_sheet_direction(parent_view, fold_3d))
    outward_2d = _unit_2(_to_sheet_direction(parent_view, outward))
    if fold is None or outward_2d is None or fold_3d is None:
        raise ValueError(
            'Face is parallel to this parent view; '
            'use the standard projected view.')
    if projection == 'first_angle':
        placement = (-outward_2d[0], -outward_2d[1])
    else:
        placement = outward_2d
    look_aux = (-outward[0], -outward[1], -outward[2])
    fx, fy = fold
    # In the auxiliary plane, perpendicular to the fold. For an
    # edge-on parent this is the parent's look, reversed: the
    # thickness, which was the depth, comes out across the fold.
    perp = _unit(_cross(look_aux, fold_3d))
    if perp is None:
        raise ValueError(
            'Face is parallel to this parent view; '
            'use the standard projected view.')
    screen_x = (
        fx * fold_3d[0] + fy * perp[0],
        fx * fold_3d[1] + fy * perp[1],
        fx * fold_3d[2] + fy * perp[2],
    )
    return {
        'look': look_aux,
        'screen_right': screen_x,
        'fold': fold,
        'fold_3d': fold_3d,
        'placement': placement,
        'outward': outward_2d,
        'outward_3d': outward,
    }


def _plane_from_prediction(part, named):
    """``(point_mm, outward_normal)`` from the feature tree, or a kind.

    A plane comes back as the pair. Any other predicted surface kind
    comes back as that kind string, so the caller can refuse it as
    non-planar. ``None`` means the tree had no answer.
    """
    from kenforma.drawing.binding.expected import expected_attrs

    attrs = expected_attrs(named, part) or {}
    kind = attrs.get('kind')
    if kind == 'plane' and attrs.get('normal') and attrs.get('point'):
        normal = _unit(tuple(float(c) for c in attrs['normal']))
        point = tuple(float(c) for c in attrs['point'])
        if normal is None:
            return None
        return point, normal
    if kind in (None, 'unknown', 'plane'):
        return None
    return kind


def _plane_from_occ(named):
    """``(point_mm, outward_normal)`` off the bound OCC face.

    ``'nonplanar'`` when the bound surface is not a plane. ``None``
    when OCC is absent or the face did not bind — the caller still
    has the feature-tree answer.
    """
    from kenforma.drawing.view._hidden_line import _occ_available

    if not _occ_available():
        return None
    occ_face = named.occ_face() if hasattr(named, 'occ_face') else None
    if occ_face is None:
        return None
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.GeomAbs import GeomAbs_Plane
    from OCC.Core.TopAbs import TopAbs_REVERSED

    surface = BRepAdaptor_Surface(occ_face, True)
    if surface.GetType() != GeomAbs_Plane:
        return 'nonplanar'
    axis = surface.Plane().Axis().Direction()
    normal = (axis.X(), axis.Y(), axis.Z())
    if occ_face.Orientation() == TopAbs_REVERSED:
        normal = (-normal[0], -normal[1], -normal[2])
    location = surface.Plane().Location()
    point = (location.X(), location.Y(), location.Z())
    normal = _unit(normal)
    if normal is None:
        return None
    return point, normal


def _require_plane(part, named, face_name):
    """The face's plane, or a pinned refusal.

    The feature tree answers first so a sheet laid out without OCC
    still places the view. OCC is the check when the tree has no
    plane: a cylinder the tree named stays non-planar, and a plane
    the tree could not predict is read off the solid.
    """
    predicted = _plane_from_prediction(part, named)
    if isinstance(predicted, tuple):
        point, normal = predicted
    else:
        measured = _plane_from_occ(named)
        if measured == 'nonplanar' or isinstance(predicted, str):
            raise ValueError(
                f'Auxiliary view needs a planar face; {face_name!r} '
                f'is not planar.')
        if not isinstance(measured, tuple):
            raise ValueError(
                f'Auxiliary view needs a planar face; {face_name!r} '
                f'is not planar.')
        point, normal = measured
    view_name = _principal_view_name(normal)
    if view_name is not None:
        raise ValueError(
            f'Face {face_name!r} is parallel to the {view_name} view; '
            f'use the standard projected view.')
    return point, normal


def _lookup_face(part, face_name):
    try:
        return part.named_face(face_name)
    except KeyError:
        raise ValueError(f'No face named {face_name!r}.') from None


def _face_from_edge(part, edge):
    """The planar face an auxiliary edge belongs to, and that face's name."""
    from kenforma.geometry.edge import NamedEdge

    if isinstance(edge, NamedEdge):
        parent = edge.parent_face
        if parent is None:
            raise ValueError(f'No edge named {edge.identifier!r}.')
        return parent, parent.identifier
    if isinstance(edge, str):
        face_name, separator, index = edge.rpartition('.edge_')
        if (not separator or not face_name or not index.isdigit()):
            raise ValueError(f'No edge named {edge!r}.')
        try:
            named = part.named_face(face_name)
        except KeyError:
            raise ValueError(f'No edge named {edge!r}.') from None
        from kenforma.drawing.view._hidden_line import _occ_available
        if _occ_available():
            edges = list(getattr(named, 'edges', ()) or ())
            if int(index) >= len(edges):
                raise ValueError(f'No edge named {edge!r}.')
        return named, face_name
    raise TypeError(
        f'edge must be a NamedEdge or a \'<face>.edge_<N>\' name, '
        f'got {type(edge).__name__}.')


def _resolve_target(part, face, edge):
    """``(named_face, face_name)`` from exactly one of ``face`` / ``edge``."""
    if face is not None and edge is not None:
        raise ValueError('Pass a face or an edge, not both.')
    if face is None and edge is None:
        raise ValueError('Pass a face or an edge.')
    if edge is not None:
        return _face_from_edge(part, edge)
    if isinstance(face, str):
        return _lookup_face(part, face), face
    identifier = getattr(face, 'identifier', None)
    if not identifier:
        raise TypeError(
            f'face must be a face name or a NamedFace, '
            f'got {type(face).__name__}.')
    return face, identifier


def _normalise_letter(label) -> str:
    letter = str(label).strip().upper()
    if not letter or not letter.isalpha():
        raise ValueError(
            f'AuxiliaryView.label must be letters (A, B, AA, …), '
            f'got {label!r}')
    return letter


def _taken_auxiliary_letters(sheet) -> set:
    """Letters already carried by auxiliary views on this sheet."""
    taken = set()
    for view in sheet.views:
        if isinstance(view, AuxiliaryView):
            letter = view.resolved_letter()
            if letter:
                taken.add(letter)
    return taken


def _assign_letter(sheet, label):
    """The next unused letter, or ``label`` when it is free.

    ``None`` asks for the next letter. An explicit letter that is
    already on the sheet is refused; it is not silently reused.
    """
    taken = _taken_auxiliary_letters(sheet)
    if label is None:
        return next_auxiliary_letter(taken)
    letter = _normalise_letter(label)
    if letter in taken:
        raise ValueError(
            f'Auxiliary view letter {letter!r} is already used on this sheet.')
    return letter


def _require_bool(value, name):
    if not isinstance(value, bool):
        raise TypeError(f'{name} must be True or False, got {value!r}.')


def _omit_hidden(data):
    """Drop hidden strokes.

    Twelve of the thirteen hidden polylines on the first auxiliary
    sheet lay on visible edges. A second stroke there is a duplicate
    in DXF and on a plot. Hidden lines are omitted from an auxiliary
    view; the exposed dashed line went with them.
    """
    visible_ids = {
        id(pl) for pl in (
            data.visible_sharp + data.visible_smooth + data.visible_outline)
    }
    hidden_ids = {
        id(pl) for pl in data.hidden_sharp + data.hidden_smooth
    } - visible_ids
    data.hidden_sharp = []
    data.hidden_smooth = []
    if not hidden_ids:
        return data
    for face, lines in list(data.face_to_polylines.items()):
        kept = [pl for pl in lines if id(pl) not in hidden_ids]
        if kept:
            data.face_to_polylines[face] = kept
        else:
            del data.face_to_polylines[face]
    return data


# ── AuxiliaryView ─────────────────────────────────────────────────────────────

@dataclass
class AuxiliaryView(OrthographicView):
    """A projection along an inclined face's normal, hinged on its edge.

    Built by :func:`auxiliary_view`. ``look_dir`` is ``-outward``.
    Once the view is projected, ``pos`` is set so ``distance`` is the
    gap between the outlines' centrelines along the placement
    direction, perpendicular to the face line, from the parent's
    extreme outline on the side where this view is placed to this
    view's outline, and so each face vertex and its image lie on one
    projector. At 0.6 mm strokes the clear paper is 0.6 mm less than
    ``distance``, which is 35.4 mm when ``distance`` is 36. On
    third-angle that extreme is the edge-on face line. On first-angle
    it is the parent's far outline. The slide along the fold is not part of
    ``distance``. Past the ends of the face line, the Euclidean gap
    can be a little larger than ``distance``. The caption box counts
    as view ink on either sheet. A push along the placement
    direction, only as far as the caption needs to keep 3 mm of ink
    from the parent outline, the arrow, or the arrow letter, can
    make the outline gap larger than ``distance``. The ASME caption
    stays under the view. The ISO letter stays above it.
    ``fold_direction`` is that hinge, in the parent's sheet frame and
    in this view's frame: the two are the same vector, so the face is
    not rotated relative to the fold.

    ``partial`` draws the face boundary and nothing else. Hidden lines
    are omitted either way.
    """

    parent_view: Optional[OrthographicView] = None
    face_name: str = ''
    face_point: tuple = (0.0, 0.0, 0.0)
    label: Optional[str] = None
    fold_direction: tuple = (1.0, 0.0)
    placement_direction: tuple = (0.0, 1.0)
    outward_direction: tuple = (0.0, 1.0)
    screen_right: tuple = (1.0, 0.0, 0.0)
    distance: float = 0.0
    partial: bool = False
    fold_line: bool = False
    sheet_projection: str = 'third_angle'
    target_face: object = None

    def __post_init__(self):
        super().__post_init__()
        if self.label is not None:
            self.label = _normalise_letter(self.label)

    def projection_x_direction(self):
        """Sheet +X of this auxiliary camera, in world coordinates."""
        return self.screen_right

    def resolved_letter(self) -> str:
        """The letter on the arrow. Unset still letters as A."""
        return self.label if self.label else 'A'

    def caption(self) -> str:
        """ASME ``VIEW A``, or the ISO letter alone. No rotation note."""
        return auxiliary_caption(self.resolved_letter(), self.sheet_projection)

    def hidden_line_data(self):
        """The face boundary, or the whole part with hidden lines removed.

        The first call also slides ``pos`` along the fold so projectors
        from the parent meet the same vertices here.
        """
        if self._hidden_line_data is None:
            if self.partial:
                self._store_projected(self._boundary_data())
            else:
                from kenforma.drawing.view._hidden_line import project_part
                self._store_projected(_omit_hidden(project_part(
                    self.part,
                    self.effective_look_dir,
                    x_direction=self.screen_right,
                )))
            self._align_to_parent()
        elif not getattr(self, '_aligning', False):
            parent = self.parent_view
            if parent is not None and (
                getattr(parent, '_breaks', None)
                or getattr(parent, '_crop', None)
            ):
                self._align_to_parent()
        return self._hidden_line_data

    def _reapply_break_crop(self) -> None:
        super()._reapply_break_crop()
        if self._hidden_line_data is not None:
            self._align_to_parent()

    def _boundary_data(self):
        """Visible edges of the inclined face, and nothing else."""
        from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
        from OCC.Core.GeomAbs import GeomAbs_Line

        from kenforma.drawing.view._hidden_line import (
            EDGE_SAMPLES,
            HiddenLineData,
            ProjectedPolyline,
            _project_point,
        )

        projector = self.projector()
        face = self.target_face
        polylines = []
        for named in list(getattr(face, 'edges', ()) or ()):
            occ = named.occ_edge() if hasattr(named, 'occ_edge') else None
            if occ is None:
                continue
            curve = BRepAdaptor_Curve(occ)
            u0 = curve.FirstParameter()
            u1 = curve.LastParameter()
            if u1 <= u0:
                continue
            count = 2 if curve.GetType() == GeomAbs_Line else EDGE_SAMPLES
            pts = []
            for index in range(count):
                u = u0 + (u1 - u0) * (index / (count - 1))
                pts.append(_project_point(projector, curve.Value(u)))
            if len(pts) >= 2:
                polylines.append(ProjectedPolyline(pts))
        data = HiddenLineData(visible_sharp=polylines)
        if face is not None and polylines:
            data.face_to_polylines[face] = list(polylines)
        data.recompute_bbox()
        return data

    def _align_to_parent(self) -> None:
        """Shift along the fold so parent and auxiliary vertices share it.

        Both cameras measure the fold from the world origin, so a
        vertex has one fold coordinate. Centering each view on its own
        bbox moves those coordinates apart. The shift along the fold
        puts them back. A second shift, along ``placement_direction``,
        sets the gap between the outlines' centrelines along the
        placement direction, perpendicular to the face line, to
        ``distance``. At 0.6 mm strokes the clear paper is 0.6 mm
        less, 35.4 mm when ``distance`` is 36. The reference is the
        parent's extreme outline on the side where this view is placed.
        The caption box is then view ink on either sheet. If it
        would sit closer than 3 mm to that parent outline, the arrow,
        or the arrow letter, the view slides further along the
        placement direction, and only that far. ``distance`` is
        unchanged. The ASME caption stays under the view. The ISO
        letter stays above it.
        """
        if getattr(self, '_aligning', False):
            return
        self._aligning = True
        try:
            self._align_to_parent_body()
        finally:
            self._aligning = False

    def _align_to_parent_body(self) -> None:
        """The body of :meth:`_align_to_parent`, without the re-entry guard."""
        parent = self.parent_view
        data = self._hidden_line_data
        if parent is None or data is None or data.bbox is None:
            return
        parent_box = parent.hidden_line_data().bbox
        if parent_box is None:
            return
        fold = self.fold_direction

        def center_along(box):
            cx = (box[0] + box[2]) / 2.0
            cy = (box[1] + box[3]) / 2.0
            return cx * fold[0] + cy * fold[1]

        align = self.effective_scale * (
            center_along(data.bbox) - center_along(parent_box))
        px, py = parent.pos
        ux, uy = self.placement_direction
        self.pos = (
            px + self.distance * ux + align * fold[0],
            py + self.distance * uy + align * fold[1],
        )
        face_line = _face_line_segments(self)
        parent_segs = _sheet_segments(parent)
        aux_segs = _sheet_segments(self)
        if not aux_segs or (not face_line and not parent_segs):
            return
        base = self.pos
        place = self.placement_direction
        # Along the projection, inside the corridor the view occupies.
        # Third-angle: that extreme is the edge-on face line.
        # First-angle: it is the parent's far outline. A corner at
        # another station along the fold is outside the corridor.
        span = _projection_corridor(face_line, aux_segs, fold)
        parent_hi = None if span is None else _extreme_in_span(
            parent_segs, fold, place, span, True)
        aux_lo = None if span is None else _extreme_in_span(
            aux_segs, fold, place, span, False)
        if parent_hi is None and face_line:
            parent_hi = max(
                _dot2(point, place)
                for segment in face_line for point in segment)
        if aux_lo is None:
            aux_lo = min(
                _dot2(point, place)
                for segment in aux_segs for point in segment)
        if parent_hi is None or aux_lo is None:
            return
        shift = self.distance - (aux_lo - parent_hi)
        self.pos = (
            base[0] + shift * place[0],
            base[1] + shift * place[1],
        )
        extra = _caption_push(self, parent_segs)
        if extra > 0.0:
            px, py = self.pos
            self.pos = (px + extra * place[0], py + extra * place[1])

    def label_sheet_xy(self) -> Optional[tuple]:
        """Sheet-mm centre of the caption baseline.

        ASME (third-angle) sits :data:`AUXILIARY_LABEL_GAP_MM` under
        the view: ``to_sheet((cx, ymin))`` minus that gap (Y14.3).
        ISO (first-angle) sits that same gap above the bbox top, so
        the lowest point of the capitals clears the geometry by the
        gap. ``None`` when the view has no geometry. A caption that
        lands in the hinge gap stays there; the fold line moves.
        """
        data = self.hidden_line_data()
        if data.bbox is None:
            return None
        xmin, ymin, xmax, ymax = data.bbox
        cx = (xmin + xmax) / 2.0
        if self.sheet_projection == 'first_angle':
            sx, sy = self.to_sheet((cx, ymax))
            return (sx, sy + AUXILIARY_LABEL_GAP_MM)
        sx, sy = self.to_sheet((cx, ymin))
        return (sx, sy - AUXILIARY_LABEL_GAP_MM)

    def label_draw_args(self) -> Optional[tuple]:
        """``(sheet_x, sheet_y, caption, font_mm)`` for this view.

        The four backends take the position from here, so an ISO
        caption above the view and an ASME caption under it cannot
        drift between SVG, PDF, DXF and TikZ.
        """
        xy = self.label_sheet_xy()
        if xy is None:
            return None
        return (xy[0], xy[1], self.caption(), AUXILIARY_LABEL_FONT_MM)


# ── Sheet API ─────────────────────────────────────────────────────────────────

def auxiliary_view(self, parent_view, *, distance, face=None, edge=None,
                   label=None, partial=False, fold_line=False):
    """Project ``parent_view`` normal to an inclined face or edge.

    The parent is a principal orthographic view, and it has to show
    the face edge-on. A primary auxiliary is hinged on that edge.
    A parent that is not one of the six cameras is refused in one
    sentence that names it. Secondary auxiliaries are out of scope.
    If the face is not edge-on in a principal parent, the call
    refuses with one sentence: it names a view already on the sheet
    that shows it edge-on, or it says no view on the sheet does.

    Parameters
    ----------
    parent_view
        A principal orthographic view already on this sheet: front,
        back, top, bottom, right, or left, looking that way. The face
        is a line in it. An auxiliary view, or a view with an oblique
        ``look_dir``, is not a parent.
    distance
        The gap between the outlines' centrelines, in sheet mm,
        measured along the placement direction, perpendicular to the
        face line, from the parent's extreme outline on the side where
        this view is placed, to this view's outline. At 0.6 mm strokes,
        35.4 mm of clear paper remains when this length is 36.
        Third-angle places the view on the outward
        side of the edge-on face. On that side the extreme outline is
        the face line. First-angle places the view on the opposite
        side, and the extreme outline there is the parent's far
        outline, so the gap does not run back through the body. The
        length is measured on the outlines' centrelines, not from the
        centre of one view to the centre of the other, and not between
        axis-aligned boxes. Geometry at another
        station along the fold is not that extreme, and past the ends
        of the face line the Euclidean gap can be a little larger than
        ``distance``. With ``partial=True`` the auxiliary outline stays
        on the face, so the gap along the placement direction is exact
        there, apart from the caption push below. Projecting the view
        may also slide it along the fold so the vertices line up; that
        slide is not part of ``distance``. The caption box counts as
        view ink on either sheet. The ASME caption sits under the
        view. The ISO letter sits above it. If that box would come
        closer than 3 mm to the parent outline, the arrow, or the
        arrow letter, the view is pushed further along the placement
        direction, only as far as those 3 mm need. That push does not
        change ``distance``.
        Zero or a negative length is refused.
    face
        A named face (``'Gusset.side_1'`` or a ``NamedFace``). The
        camera looks along that face's outward normal.
    edge
        An edge of that face: ``'<face>.edge_<N>'`` or a ``NamedEdge``.
        The face the edge bounds is the one that is projected. Pass
        ``face`` or ``edge``, not both.
    label
        The view letter. Omitted, the next unused auxiliary letter
        on this sheet (A, then B, …). The arrow carries that letter.
        On an ASME sheet the caption reads ``VIEW A`` and sits under
        the view. On an ISO sheet it is the letter alone and sits
        above the view. Projection is the proxy for that standard
        until ``Sheet`` grows a standard field; a first-angle ASME
        sheet is misfiled. A letter already used on this sheet is
        refused.
    partial
        ``True`` draws the inclined face and its boundary edges.
        ``False`` draws the whole part. Hidden lines are omitted
        in both.
    fold_line
        ``False`` (the default) leaves the hinge undrawn. ``True``
        draws a thin reference line in the clear gap between the
        parent's extreme outline and this view's outline, parallel
        to the edge-on face. Its ink stays at least 1 mm from every
        outline, from the arrow, and from the caption and the arrow
        letter. It is at least two dash periods long. ASME sheets use a
        thin phantom whose elements are the raw ``acad.lin`` PHANTOM
        lengths times an LTSCALE of 25.4 mm per inch. ISO sheets use
        line type 05.1, with the ISO 128-20 dot of 0.5d. The same
        dash string is what SVG, PDF, DXF and TikZ draw. The view is
        aligned to that direction either way.

    Refusals, as ``ValueError``
    ---------------------------
    A face name that is not on the part:

        ``No face named 'missing'.``

    A face that is not planar:

        ``Auxiliary view needs a planar face; 'Boss.lateral' is not planar.``

    A face already shown true-size by a standard view:

        ``Face 'Pad.top' is parallel to the top view; use the standard projected view.``

    A parent that is not a principal orthographic view:

        ``The view at (400, 400) is not a principal orthographic view.``

    A parent in which the face is not edge-on:

        ``Face 'Gusset.side_1' is not edge-on in this view; use the front view as the parent.``

        ``Face 'Gusset.side_1' is not edge-on in this view; no view on the sheet shows it edge-on.``

    A view letter already used on this sheet:

        ``Auxiliary view letter 'A' is already used on this sheet.``

    A distance that is not a positive length:

        ``distance must be a positive length in sheet mm, got 0.``
    """
    if not isinstance(parent_view, OrthographicView):
        raise TypeError(
            f'auxiliary_view() expected an OrthographicView parent, '
            f'got {type(parent_view).__name__}.')
    if not any(view is parent_view for view in self.views):
        raise ValueError('The parent view is not on this sheet.')
    if not _is_principal_parent(parent_view):
        raise ValueError(_non_principal_parent_sentence(parent_view))
    if isinstance(distance, bool) or not isinstance(distance, (int, float)):
        raise TypeError(
            f'distance must be a positive length in sheet mm, '
            f'got {distance!r}.')
    if not math.isfinite(distance) or distance <= 0:
        raise ValueError(
            f'distance must be a positive length in sheet mm, '
            f'got {distance}.')
    _require_bool(partial, 'partial')
    _require_bool(fold_line, 'fold_line')

    part = parent_view.part
    named, face_name = _resolve_target(part, face, edge)
    point, normal = _require_plane(part, named, face_name)
    if not _is_edge_on(normal, parent_view.effective_look_dir):
        raise ValueError(
            _edge_on_sentence(self, parent_view, normal, face_name))
    frame = auxiliary_frame(
        parent_view, normal, projection=self.sheet.projection)
    letter = _assign_letter(self, label)
    px, py = parent_view.pos
    placement = frame['placement']
    pos = (px + distance * placement[0], py + distance * placement[1])
    view = AuxiliaryView(
        part=part,
        projection='auxiliary',
        pos=pos,
        scale=parent_view.scale,
        look_dir=frame['look'],
        parent_view=parent_view,
        face_name=face_name,
        face_point=point,
        label=letter,
        fold_direction=frame['fold'],
        placement_direction=placement,
        outward_direction=frame['outward'],
        screen_right=frame['screen_right'],
        distance=float(distance),
        partial=partial,
        fold_line=fold_line,
        sheet_projection=self.sheet.projection,
        target_face=named,
    )
    self.view(view)
    self.annotate(AuxiliaryCallout(view=view))
    return view


def _install_sheet_api() -> None:
    """Hang ``auxiliary_view`` on the two sheet faces.

    ``Drawing`` is sheet 1. ``DrawingSheet`` is every continuation.
    Both already own ``view`` and ``annotate``, which is all the
    method needs. ``document`` imports this module when it finishes
    loading. ``AuxiliaryView`` stays lazy, so importing orthographic
    does not load this module.

    #2606 can load this module while ``document`` is still
    initializing (revision-block rulings import the view package).
    Skip until ``Drawing`` exists; ``document`` finishes the install.
    """
    import sys

    doc = sys.modules.get('kenforma.drawing.document')
    Drawing = getattr(doc, 'Drawing', None) if doc is not None else None
    DrawingSheet = getattr(doc, 'DrawingSheet', None) if doc is not None else None
    if Drawing is None or DrawingSheet is None:
        return
    Drawing.auxiliary_view = auxiliary_view
    DrawingSheet.auxiliary_view = auxiliary_view


_install_sheet_api()


# ── Arrow + labels ────────────────────────────────────────────────────────────

def _face_points_on_parent(view):
    """The inclined face's vertices, in the parent's sheet millimetres."""
    parent = view.parent_view
    face = view.target_face
    if parent is None or face is None:
        return []
    from OCC.Core.gp import gp_Pnt

    from kenforma.drawing.view._hidden_line import _project_point
    projector = parent.projector()
    points = []
    for named in list(getattr(face, 'edges', ()) or ()):
        for attr in ('start', 'end'):
            point = getattr(named, attr, None)
            if point is None:
                continue
            local = _project_point(projector, gp_Pnt(*point))
            points.append(parent.to_sheet(local))
    return points


def _fold_dash(view) -> str:
    """The fold dash for this view's sheet standard."""
    return fold_dasharray(view.sheet_projection)


def _dot2(a, b) -> float:
    return a[0] * b[0] + a[1] * b[1]


def _face_line_segments(view):
    """The parent's edge-on face line, one segment, in sheet millimetres.

    The inclined face is a line in the parent. The segment runs from
    the extreme face vertex to the other along the fold. ``distance``
    is measured along the placement direction, perpendicular to this
    face line, from the parent's extreme outline on the side where the
    view is placed. On a third-angle sheet this line is that extreme.
    On a first-angle sheet the extreme is the parent's far outline.
    Past the ends of this segment, along the fold, the Euclidean gap
    to an outline can be a little larger than ``distance``. With
    ``partial=True`` the auxiliary outline stays on the face, so that
    gap is exact there.
    """
    points = _face_points_on_parent(view)
    if len(points) < 2:
        return []
    start, end, _mid = _edge_segment(points, view.fold_direction)
    if math.hypot(end[0] - start[0], end[1] - start[1]) < _DEGENERATE:
        return []
    return [(start, end)]


def _sheet_segments(view):
    """Visible outline of ``view``, in sheet millimetres."""
    data = view.hidden_line_data()
    segments = []
    for polyline in data.all_visible():
        points = [view.to_sheet((point[0], point[1])) for point in polyline]
        segments.extend(zip(points, points[1:]))
    return segments


def _dash_period(projection: str) -> float:
    """One repeat of the fold dash, in sheet millimetres."""
    return sum(float(part) for part in fold_dasharray(projection).split())


def _fold_span(segments, fold):
    """``(lo, hi)`` fold coordinates of ``segments``, or None."""
    lo = hi = None
    for start, end in segments:
        for point in (start, end):
            value = _dot2(point, fold)
            if lo is None or value < lo:
                lo = value
            if hi is None or value > hi:
                hi = value
    if lo is None:
        return None
    return (lo, hi)


def _projection_corridor(face_line, aux_segs, fold):
    """Fold span of the edge and of the auxiliary outline.

    The extreme outline is the parent ink inside this corridor, on
    the side ``placement_direction`` names. Third-angle that ink is
    the edge-on face line. First-angle it is the far outline. A
    corner at another station along the fold is outside the corridor
    and is not the extreme.
    """
    spans = []
    for segments in (face_line, aux_segs):
        span = _fold_span(segments, fold)
        if span is not None:
            spans.append(span)
    if not spans:
        return None
    return (min(item[0] for item in spans), max(item[1] for item in spans))


def _extreme_in_span(segments, fold, placement, span, want_max):
    """Placement coordinate of outline ink inside a fold-coordinate span."""
    lo, hi = span
    best = None
    for start, end in segments:
        fa = _dot2(start, fold)
        fb = _dot2(end, fold)
        candidates = []
        if lo - 1e-6 <= fa <= hi + 1e-6:
            candidates.append(start)
        if lo - 1e-6 <= fb <= hi + 1e-6:
            candidates.append(end)
        delta = fb - fa
        if abs(delta) > 1e-12:
            for bound in (lo, hi):
                t = (bound - fa) / delta
                if -1e-9 <= t <= 1.0 + 1e-9:
                    t = min(1.0, max(0.0, t))
                    candidates.append((
                        start[0] + t * (end[0] - start[0]),
                        start[1] + t * (end[1] - start[1]),
                    ))
        for point in candidates:
            value = _dot2(point, placement)
            if best is None or (value > best if want_max else value < best):
                best = value
    return best


#: The fold line keeps this much bare sheet, in mm, from other ink.
#: Measured as centreline distance minus half of each stroke width.
_FOLD_INK_CLEARANCE_MM: float = 1.0

#: Half the visible-outline stroke. Ink clearance subtracts this.
_OUTLINE_HALF_MM: float = LINE_WIDTH_VISIBLE_OUTLINE / 2.0

#: Parent outline keeps this much bare sheet from VIEW A ink, in mm.
#: VIEW A ink is the outline plus the caption box, on either sheet.
#: Centreline distance minus half of each stroke. Glyphs add no
#: half-width. Placement pushes along the placement direction only
#: as far as this requires, past ``distance``.
_VIEW_INK_CLEARANCE_MM: float = 3.0

#: Half the arrow shaft. The filled arrowhead and the glyphs add none.
_ARROW_HALF_MM: float = _ARROW_STROKE_MM / 2.0


def _point_segment_distance(point, start, end) -> float:
    vx = end[0] - start[0]
    vy = end[1] - start[1]
    length_sq = vx * vx + vy * vy
    if length_sq < 1e-18:
        return math.hypot(point[0] - start[0], point[1] - start[1])
    t = ((point[0] - start[0]) * vx + (point[1] - start[1]) * vy) / length_sq
    t = min(1.0, max(0.0, t))
    return math.hypot(
        point[0] - (start[0] + t * vx),
        point[1] - (start[1] + t * vy),
    )


def _segments_cross(a, b, c, d) -> bool:
    """True when closed segments AB and CD cross or touch, including midpoints."""
    def side(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    def on_box(p, q, r):
        return (min(p[0], q[0]) - 1e-6 <= r[0] <= max(p[0], q[0]) + 1e-6
                and min(p[1], q[1]) - 1e-6 <= r[1] <= max(p[1], q[1]) + 1e-6)

    s1 = side(a, b, c)
    s2 = side(a, b, d)
    s3 = side(c, d, a)
    s4 = side(c, d, b)
    if s1 * s2 < 0.0 and s3 * s4 < 0.0:
        return True
    if abs(s1) <= 1e-6 and on_box(a, b, c):
        return True
    if abs(s2) <= 1e-6 and on_box(a, b, d):
        return True
    if abs(s3) <= 1e-6 and on_box(c, d, a):
        return True
    if abs(s4) <= 1e-6 and on_box(c, d, b):
        return True
    return False


def _segment_distance(a, b, c, d) -> float:
    """Distance between two segments. Zero when they cross or touch.

    Non-crossing segments are closest at an endpoint. A crossing in
    the middle is zero even when every endpoint is far from the other
    segment.
    """
    if _segments_cross(a, b, c, d):
        return 0.0
    return min(
        _point_segment_distance(a, c, d),
        _point_segment_distance(b, c, d),
        _point_segment_distance(c, a, b),
        _point_segment_distance(d, a, b),
    )


def _text_width(text: str) -> float:
    """Width of a bold caption at the auxiliary letter height, sheet mm."""
    from reportlab.pdfbase.pdfmetrics import stringWidth

    from kenforma.drawing.backend._styles import lettering_em_size

    return stringWidth(
        text, 'Helvetica-Bold', lettering_em_size(AUXILIARY_LABEL_FONT_MM))


def _text_box(anchor, text):
    """Capital box: baseline, capital height, string width, centred on ``anchor``."""
    x, y = anchor
    width = _text_width(text)
    return (
        x - width / 2.0, y,
        x + width / 2.0, y + AUXILIARY_LABEL_FONT_MM,
    )


def _box_edges(box):
    x0, y0, x1, y1 = box
    return (
        ((x0, y0), (x1, y0)),
        ((x1, y0), (x1, y1)),
        ((x1, y1), (x0, y1)),
        ((x0, y1), (x0, y0)),
    )


def _min_ink(left, right) -> float:
    """Smallest ink gap between two stroked segment lists.

    Each entry is ``(start, end, half_width)``. A crossing is the
    negative of the two half-widths. Empty input is already clear.
    """
    best = None
    for a, b, left_half in left:
        for c, d, right_half in right:
            ink = _segment_distance(a, b, c, d) - left_half - right_half
            if best is None or ink < best:
                best = ink
    if best is None:
        return _VIEW_INK_CLEARANCE_MM
    return best


def _warning_stacklevel() -> int:
    """``warnings.warn`` stacklevel that names the first caller
    outside this module.

    Counted from ``warnings.warn``. This helper's own frame is
    skipped so the count starts at the function that called both.
    """
    here = Path(__file__).resolve()
    frame = inspect.currentframe()
    if frame is not None:
        frame = frame.f_back
    level = 1
    while frame is not None:
        try:
            filename = Path(frame.f_code.co_filename).resolve()
        except (OSError, TypeError, ValueError):
            return max(level, 2)
        if filename != here:
            return max(level, 2)
        frame = frame.f_back
        level += 1
    return 2


def _slide_until_clear(parent_ink, view_ink, place, required, letter) -> float:
    """Smallest slide of ``view_ink`` along ``place`` that keeps ``required``.

    ``parent_ink`` stays put. Zero when the ink is already clear.
    The caption box is axis-aligned and the fold is not, so the
    shortfall is not a placement-coordinate subtraction. Halving
    finds the first slide that clears and does not go past it.
    When a slide of about 48 mm still falls short, the view stays
    put and a :class:`UserWarning` names ``letter`` and the
    clearance that slide reached.
    """
    def ink_at(shift):
        dx = shift * place[0]
        dy = shift * place[1]
        moved = [
            ((a[0] + dx, a[1] + dy), (b[0] + dx, b[1] + dy), half)
            for a, b, half in view_ink
        ]
        return _min_ink(parent_ink, moved)

    if ink_at(0.0) >= required - 1e-9:
        return 0.0
    lo = 0.0
    hi = required - ink_at(0.0)
    if hi < 1e-6:
        hi = 1e-6
    reached = False
    for _ in range(16):
        if ink_at(hi) >= required:
            reached = True
            break
        if hi >= 40.0:
            break
        hi *= 2.0
    if not reached:
        clearance = ink_at(hi)
        warnings.warn(
            f"auxiliary view {letter!r} slid {hi:.3f} mm and reached "
            f"{clearance:.3f} mm of clearance, short of {required:.3f} mm",
            UserWarning,
            stacklevel=_warning_stacklevel(),
        )
        return 0.0
    for _ in range(48):
        mid = 0.5 * (lo + hi)
        if ink_at(mid) >= required:
            hi = mid
        else:
            lo = mid
    return hi


def _caption_push(view, parent_segs) -> float:
    """Extra slide so the caption box, as view ink, keeps 3 mm.

    ``distance`` has already set the outline gap. The ASME caption
    stays under the view. The ISO letter stays above it. Either box
    is view ink, with the outline. The slide is only as far as
    :data:`_VIEW_INK_CLEARANCE_MM` from the parent outline, the
    arrow, and the arrow letter needs.
    """
    if not parent_segs:
        return 0.0
    anchor = view.label_sheet_xy()
    if anchor is None:
        return 0.0
    view_ink = [
        (start, end, _OUTLINE_HALF_MM)
        for start, end in _sheet_segments(view)
    ]
    for edge in _box_edges(_text_box(anchor, view.caption())):
        view_ink.append((edge[0], edge[1], 0.0))
    parent_ink = [
        (start, end, _OUTLINE_HALF_MM) for start, end in parent_segs
    ]
    parent_ink.extend(_arrow_ink(view))
    return _slide_until_clear(
        parent_ink, view_ink, view.placement_direction,
        _VIEW_INK_CLEARANCE_MM, view.resolved_letter())


def _arrow_ink(view):
    """The arrow shaft, the arrowhead, and the arrow letter.

    These sit on the parent. The caption is VIEW A ink, so the same
    slide that clears the parent outline also clears them. The fold
    line is not part of this: it is placed afterwards and keeps its
    own 1 mm.
    """
    points = _face_points_on_parent(view)
    if len(points) < 2:
        return []
    fold = view.fold_direction
    outward = view.outward_direction
    _start, _end, mid = _edge_segment(points, fold)
    ox, oy = outward
    tip = (mid[0] + _ARROW_CLEARANCE_MM * ox,
           mid[1] + _ARROW_CLEARANCE_MM * oy)
    tail = (tip[0] + _ARROW_LENGTH_MM * ox,
            tip[1] + _ARROW_LENGTH_MM * oy)
    ink = [(tail, tip, _ARROW_HALF_MM)]
    for edge in _arrowhead_edges(tip, outward, (-oy, ox)):
        ink.append((edge[0], edge[1], 0.0))
    letter = (
        tail[0] + _ARROW_LABEL_GAP_MM * ox,
        tail[1] + _ARROW_LABEL_GAP_MM * oy,
    )
    for edge in _box_edges(_text_box(letter, view.resolved_letter())):
        ink.append((edge[0], edge[1], 0.0))
    return ink


def _arrowhead_edges(tip, inward, perp):
    """The three sides of the filled arrowhead. Same triangle as the backends."""
    from kenforma.drawing.backend._styles import (
        DIM_ARROWHEAD_HALF_WIDTH,
        DIM_ARROWHEAD_LENGTH,
    )

    base = (
        tip[0] + DIM_ARROWHEAD_LENGTH * inward[0],
        tip[1] + DIM_ARROWHEAD_LENGTH * inward[1],
    )
    left = (
        base[0] + DIM_ARROWHEAD_HALF_WIDTH * perp[0],
        base[1] + DIM_ARROWHEAD_HALF_WIDTH * perp[1],
    )
    right = (
        base[0] - DIM_ARROWHEAD_HALF_WIDTH * perp[0],
        base[1] - DIM_ARROWHEAD_HALF_WIDTH * perp[1],
    )
    return ((tip, left), (left, right), (right, tip))


def _ink_clearance(segment, obstacles) -> float:
    """Smallest ink gap from ``segment`` to ``obstacles``.

    Each obstacle is ``(start, end, half_width)``. The fold segment's
    own half-width is subtracted with the obstacle's. A crossing
    returns a negative number: the centreline distance is 0, and the
    strokes still have width.
    """
    a, b = segment
    best = None
    for start, end, half in obstacles:
        dist = _segment_distance(a, b, start, end) - _FOLD_STROKE_MM / 2.0 - half
        if best is None or dist < best:
            best = dist
    return 0.0 if best is None else best


def _fold_obstacles(view, tail, tip, inward, perp, letter):
    """Outlines, the arrow, and the glyphs the fold has to clear."""
    obstacles = []
    peers = getattr(view, '_peer_views', None)
    views = list(peers) if peers else [view.parent_view, view]
    seen = set()
    for peer in views:
        if peer is None or id(peer) in seen:
            continue
        seen.add(id(peer))
        for start, end in _sheet_segments(peer):
            obstacles.append((start, end, _OUTLINE_HALF_MM))
    obstacles.append((tail, tip, _ARROW_HALF_MM))
    for edge in _arrowhead_edges(tip, inward, perp):
        obstacles.append((edge[0], edge[1], 0.0))
    lx, ly, text = letter
    for edge in _box_edges(_text_box((lx, ly), text)):
        obstacles.append((edge[0], edge[1], 0.0))
    anchor = view.label_sheet_xy()
    if anchor is not None:
        for edge in _box_edges(_text_box(anchor, view.caption())):
            obstacles.append((edge[0], edge[1], 0.0))
    return obstacles


def _fold_line_in_the_gap(view, start, end, tail, tip, inward, perp, letter):
    """A phantom parallel to the edge, in the open gap beside it.

    The gap runs from the parent's extreme outline to VIEW A's
    outline. Samples step across that gap and along the fold. A
    sample is kept only when its ink clearance to every outline on
    the sheet, to the arrow, and to the caption and the arrow letter
    is at least :data:`_FOLD_INK_CLEARANCE_MM`. Clearance is the true
    segment distance minus half of each stroke width, so a crossing
    does not pass. The length is the edge, or two dash periods,
    whichever is longer and still fits. The grid is a few thousand
    stations against the outlines on the sheet; a much larger part
    is where to thin it.
    """
    parent = view.parent_view
    face_line = _face_line_segments(view)
    if parent is None or not face_line:
        return None
    fold = view.fold_direction
    place = view.placement_direction
    f0 = _dot2(start, fold)
    f1 = _dot2(end, fold)
    aux_ink = _sheet_segments(view)
    parent_ink = _sheet_segments(parent)
    span = _projection_corridor(face_line, aux_ink, fold)
    if span is None:
        span = (min(f0, f1), max(f0, f1))
    parent_hi = _extreme_in_span(parent_ink, fold, place, span, True)
    aux_edge = _extreme_in_span(aux_ink, fold, place, span, False)
    if parent_hi is None or aux_edge is None or aux_edge <= parent_hi:
        return None
    mid_place = 0.5 * (parent_hi + aux_edge)
    mid_fold = 0.5 * (f0 + f1)
    period = _dash_period(view.sheet_projection)
    edge_length = math.hypot(end[0] - start[0], end[1] - start[1])
    minimum = 2.0 * period
    preferred = max(edge_length, minimum)
    obstacles = _fold_obstacles(view, tail, tip, inward, perp, letter)

    def segment_at(center_f, place_c, length):
        half = length / 2.0
        center = (
            center_f * fold[0] + place_c * place[0],
            center_f * fold[1] + place_c * place[1],
        )
        return (
            (center[0] - half * fold[0], center[1] - half * fold[1]),
            (center[0] + half * fold[0], center[1] + half * fold[1]),
        )

    def placed(length):
        reach = max(length, edge_length)
        fold_steps = 80
        place_steps = 48
        best = None
        for place_index in range(place_steps + 1):
            place_c = parent_hi + (aux_edge - parent_hi) * place_index / place_steps
            for fold_index in range(fold_steps + 1):
                center_f = (
                    (mid_fold - reach)
                    + (2.0 * reach) * fold_index / fold_steps
                )
                segment = segment_at(center_f, place_c, length)
                gap = _ink_clearance(segment, obstacles)
                if gap < _FOLD_INK_CLEARANCE_MM:
                    continue
                score = (
                    abs(center_f - mid_fold),
                    abs(place_c - mid_place),
                )
                if best is None or score < best[0]:
                    best = (score, segment)
        return None if best is None else best[1]

    chosen = placed(preferred)
    if chosen is None and preferred > minimum + 1e-9:
        chosen = placed(minimum)
    return chosen


def _draw_dxf_fold(backend, segment, view) -> None:
    """A fold line on the DXF linetype table, the same dash as the others.

    The linetype is added when a fold is drawn. A sheet with no fold
    line does not grow an LTYPE entry, so an R12 export that does not
    draw a fold stays the bytes main writes.
    """
    from kenforma.drawing.annotation._dxf_helpers import dxf_draw_line
    from kenforma.drawing.backend.dxf import _dxf_pattern

    draw_phantom = getattr(backend, 'draw_phantom_stroke', None)
    if callable(draw_phantom):
        # R2013: fold lines are PHANTOM. R12 stays on KENFORMA so
        # the pinned R12 bytes do not move.
        draw_phantom(segment[0], segment[1])
        return
    dash = _fold_dash(view)
    if view.sheet_projection == 'first_angle':
        # ISO 128-2 type 05.1. The dot is 0.5d per ISO 128-20.
        description = 'ISO 128 type 05.1'
    else:
        description = 'ASME Y14.2 thin phantom'
    if _FOLD_LINETYPE not in backend.doc.linetypes:
        backend.doc.linetypes.add(
            _FOLD_LINETYPE,
            pattern=_dxf_pattern(dash),
            description=description,
        )
    dxf_draw_line(
        backend, segment[0], segment[1],
        width_mm=_FOLD_STROKE_MM, linetype=_FOLD_LINETYPE)


def _edge_segment(points, fold):
    """``(start, end, midpoint)`` of an edge-on face, along the fold."""
    def along(point):
        return point[0] * fold[0] + point[1] * fold[1]

    ordered = sorted(points, key=along)
    unique = [ordered[0]]
    for point in ordered[1:]:
        if math.hypot(point[0] - unique[-1][0],
                      point[1] - unique[-1][1]) > 0.05:
            unique.append(point)
    start, end = unique[0], unique[-1]
    mid = ((start[0] + end[0]) / 2.0, (start[1] + end[1]) / 2.0)
    return start, end, mid


@dataclass
class AuxiliaryCallout(Annotation):
    """The viewing arrow on the parent, and the caption for the view.

    The arrow sits on the outward side of the edge. Its head points at
    the face. The letter on the arrow is ``A``. The caption is
    ``VIEW A`` under the view on an ASME sheet and ``A`` above the
    view on an ISO sheet. Neither is drawn inside the part. The fold
    line is off unless the view asked for it.
    """

    view: AuxiliaryView

    def uses_default_tolerance(self) -> bool:
        """A view arrow has no tolerance."""
        return False

    def labels(self) -> tuple:
        """The arrow letter, then the caption."""
        view = self.view
        return (view.resolved_letter(), view.caption())

    def _geometry(self):
        """Arrow, letter, caption, and the optional fold line.

        Sheet millimetres. None when the parent projected nothing to
        hang the arrow on.
        """
        view = self.view
        parent = view.parent_view
        if parent is None:
            return None
        from kenforma.drawing.view._hidden_line import (
            HLRUnavailableError,
            _occ_available,
        )
        if not _occ_available():
            raise HLRUnavailableError(
                'pythonocc-core is required to draw an auxiliary view arrow.')
        if parent.hidden_line_data().bbox is None:
            return None
        points = _face_points_on_parent(view)
        if len(points) < 2:
            return None
        fold = view.fold_direction
        outward = view.outward_direction
        start, end, mid = _edge_segment(points, fold)
        ox, oy = outward
        tip = (mid[0] + _ARROW_CLEARANCE_MM * ox,
               mid[1] + _ARROW_CLEARANCE_MM * oy)
        tail = (tip[0] + _ARROW_LENGTH_MM * ox,
                tip[1] + _ARROW_LENGTH_MM * oy)
        letter = (
            tail[0] + _ARROW_LABEL_GAP_MM * ox,
            tail[1] + _ARROW_LABEL_GAP_MM * oy,
            view.resolved_letter(),
        )
        fold_line = None
        if view.fold_line:
            fold_line = _fold_line_in_the_gap(
                view, start, end, tail, tip, outward, (-oy, ox), letter)
        return {
            'tail': tail,
            'tip': tip,
            'u_inward': outward,
            'u_perp': (-oy, ox),
            'parent_label': letter,
            'view_label': view.label_draw_args(),
            'fold_line': fold_line,
        }

    def render(self, backend, drawing) -> None:
        """SVG: arrow, the letter, the caption, and the optional fold."""
        geom = self._geometry()
        if geom is None:
            return
        from kenforma.drawing.annotation._svg_helpers import svg_font_size
        from kenforma.drawing.annotation.dimension import (
            _arrowhead_svg, _line_svg,
        )
        from kenforma.drawing.backend._styles import (
            ARROWHEAD_FILL,
            DIM_ARROWHEAD_HALF_WIDTH,
            DIM_ARROWHEAD_LENGTH,
            fmt,
        )
        from kenforma.drawing.backend.svg import _xml_escape

        backend.emit_line(
            f'    <g class="auxiliary-view" fill="none" stroke="black" '
            f'stroke-width="{fmt(_ARROW_STROKE_MM)}">')
        if geom['fold_line'] is not None:
            p0, p1 = geom['fold_line']
            dash = _fold_dash(self.view)
            backend.emit_line(
                f'      <line x1="{fmt(p0[0])}" y1="{fmt(p0[1])}" '
                f'x2="{fmt(p1[0])}" y2="{fmt(p1[1])}" '
                f'class="auxiliary-fold" stroke-width="{fmt(_FOLD_STROKE_MM)}" '
                f'stroke-dasharray="{dash}"/>')
        backend.emit_line(_line_svg(geom['tail'], geom['tip'],
                                    css_class='auxiliary-arrow'))
        backend.emit_line(_arrowhead_svg(
            geom['tip'], geom['u_inward'], geom['u_perp'],
            DIM_ARROWHEAD_LENGTH, DIM_ARROWHEAD_HALF_WIDTH, ARROWHEAD_FILL,
        ))
        self._svg_text(backend, geom['parent_label'], svg_font_size, fmt,
                       _xml_escape)
        if geom['view_label'] is not None:
            self._svg_text(backend, geom['view_label'], svg_font_size, fmt,
                           _xml_escape)
        backend.emit_line('    </g>')

    @staticmethod
    def _svg_text(backend, args, svg_font_size, fmt, xml_escape) -> None:
        x, y, text, size = (
            args if len(args) == 4 else (*args, AUXILIARY_LABEL_FONT_MM))
        backend.emit_line(
            f'      <g transform="translate({fmt(x)},{fmt(y)}) scale(1,-1)">')
        backend.emit_line(
            f'        <text x="0" y="0" text-anchor="middle" fill="black" '
            f'stroke="none" font-family="sans-serif" '
            f'font-size="{svg_font_size(size)}" font-weight="bold">'
            f'{xml_escape(text)}</text>')
        backend.emit_line('      </g>')

    def render_pdf(self, backend, drawing) -> None:
        """PDF parallel of ``render``."""
        geom = self._geometry()
        if geom is None:
            return
        from kenforma.drawing.annotation._pdf_helpers import (
            pdf_draw_arrowhead, pdf_draw_line, pdf_draw_text,
        )
        from kenforma.drawing.backend._styles import (
            DIM_ARROWHEAD_HALF_WIDTH,
            DIM_ARROWHEAD_LENGTH,
        )

        canvas = backend._canvas
        canvas.saveState()
        canvas.setStrokeColorRGB(0, 0, 0)
        canvas.setFillColorRGB(0, 0, 0)
        if geom['fold_line'] is not None:
            canvas.saveState()
            canvas.setStrokeColorRGB(0, 0, 0)
            canvas.setLineWidth(_FOLD_STROKE_MM)
            canvas.setDash([float(v) for v in _fold_dash(self.view).split()])
            pdf_draw_line(canvas, geom['fold_line'][0], geom['fold_line'][1])
            canvas.restoreState()
        canvas.setLineWidth(_ARROW_STROKE_MM)
        canvas.setDash([])
        pdf_draw_line(canvas, geom['tail'], geom['tip'])
        pdf_draw_arrowhead(
            canvas, tip=geom['tip'], u_inward=geom['u_inward'],
            u_perp=geom['u_perp'], length=DIM_ARROWHEAD_LENGTH,
            half_width=DIM_ARROWHEAD_HALF_WIDTH)
        lx, ly, text = geom['parent_label']
        pdf_draw_text(canvas, lx, ly, text, size=AUXILIARY_LABEL_FONT_MM,
                      anchor='middle', bold=True)
        if geom['view_label'] is not None:
            x, y, caption, size = geom['view_label']
            pdf_draw_text(canvas, x, y, caption, size=size,
                          anchor='middle', bold=True)
        canvas.restoreState()

    def render_dxf(self, backend, drawing) -> None:
        """DXF parallel of ``render``. The label is a ``TEXT`` entity."""
        geom = self._geometry()
        if geom is None:
            return
        from kenforma.drawing.annotation._dxf_helpers import (
            dxf_draw_arrowhead, dxf_draw_line, dxf_draw_text,
        )
        from kenforma.drawing.backend._styles import (
            DIM_ARROWHEAD_HALF_WIDTH, DIM_ARROWHEAD_LENGTH,
        )

        if geom['fold_line'] is not None:
            _draw_dxf_fold(backend, geom['fold_line'], self.view)
        dxf_draw_line(backend, geom['tail'], geom['tip'])
        dxf_draw_arrowhead(
            backend, tip=geom['tip'], u_inward=geom['u_inward'],
            u_perp=geom['u_perp'], length=DIM_ARROWHEAD_LENGTH,
            half_width=DIM_ARROWHEAD_HALF_WIDTH)
        lx, ly, text = geom['parent_label']
        dxf_draw_text(backend, lx, ly, text, size=AUXILIARY_LABEL_FONT_MM,
                      anchor='middle')
        if geom['view_label'] is not None:
            x, y, caption, size = geom['view_label']
            dxf_draw_text(backend, x, y, caption, size=size, anchor='middle')

    def render_latex(self, backend, drawing) -> None:
        """TikZ parallel of ``render``."""
        geom = self._geometry()
        if geom is None:
            return
        from kenforma.drawing.annotation._latex_helpers import (
            dash_pattern, tex_draw_arrowhead, tex_draw_line, tex_draw_text,
        )
        from kenforma.drawing.backend._styles import (
            DIM_ARROWHEAD_HALF_WIDTH,
            DIM_ARROWHEAD_LENGTH,
        )

        if geom['fold_line'] is not None:
            tex_draw_line(
                backend, geom['fold_line'][0], geom['fold_line'][1],
                width_mm=_FOLD_STROKE_MM,
                dash=dash_pattern(_fold_dash(self.view)))
        tex_draw_line(backend, geom['tail'], geom['tip'])
        tex_draw_arrowhead(
            backend, tip=geom['tip'], u_inward=geom['u_inward'],
            u_perp=geom['u_perp'], length=DIM_ARROWHEAD_LENGTH,
            half_width=DIM_ARROWHEAD_HALF_WIDTH)
        lx, ly, text = geom['parent_label']
        tex_draw_text(backend, lx, ly, text, size=AUXILIARY_LABEL_FONT_MM,
                      anchor='middle', bold=True)
        if geom['view_label'] is not None:
            x, y, caption, size = geom['view_label']
            tex_draw_text(backend, x, y, caption, size=size,
                          anchor='middle', bold=True)
