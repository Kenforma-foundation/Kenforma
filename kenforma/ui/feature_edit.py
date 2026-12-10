"""
kenforma.ui.feature_edit
========================
Edit one existing feature by rewriting its call in the ``.kenforma``.

Hole first (#664), then extrude / cut_extrude depth (#673), then
fillet radius and revolve angle (#683), then chamfer distance
(#691), then loft / draft (#701), then shell thickness, then
sweep length, then mirror / linear pattern / circular pattern.
Not a FreeCAD timeline (#642 rollback bar) and not the
mate-drag triad (#658). The viewport is an editor for the
file: the dialog collects a change, ``editor.setText`` writes
it, the document re-runs. Nothing is held in memory for the
file to catch up with.

Which features this slice can open
----------------------------------
A hole the wizard stamped — ``feature.params['hole_kind']`` — whose
``part.hole(...)`` call sits at module scope, named by ``name=`` or by
the variable it was bound to. Same naming rule as
:mod:`kenforma.ui.feature_drag`. A Place-hole call with neither still
matches when its auto-name (``Hole_M8``) is the row the tree showed;
the rewrite then pins ``name=`` so the next edit can find it.

An ``extrude`` / ``cut_extrude`` without ``hole_kind`` — the boss or
cut the tree already lists — whose ``part.extrude`` /
``part.cut_extrude`` sits at module scope, named the same way.

A ``fillet`` whose ``part.fillet`` sits at module scope, named the
same way. An un-named call still matches when its auto-name
(``Fillet1``) is the row the tree showed; the rewrite then pins
``name=``. Face / edge selectors stay put — the dialog names them
as chrome so the author can see which edges the radius applies to.

A ``revolve`` (including ``cut_revolve``, which is the same kind with
``hollow``) whose ``part.revolve`` / ``part.cut_revolve`` sits at
module scope, named the same way. Sketch, axis, and an existing
``name=`` stay put — the dialog names the sketch and axis as chrome
so the author can see which profile the angle applies to. A missing
``name=`` is pinned. A computed first arg stays unnamed rather than
guessed.

A ``chamfer`` whose ``part.chamfer`` sits at module scope, named the
same way. An un-named call still matches when its auto-name
(``Chamfer1``) is the row the tree showed; the rewrite then pins
``name=``. Face / edge selectors stay put — the dialog names them
as chrome, same as fillet.

A ``loft`` (including ``cut_loft``, which is the same kind with
``hollow``) whose ``part.loft`` / ``part.cut_loft`` sits at
module scope, named the same way. An un-named call still matches
when its auto-name (``Loft1``) is the row the tree showed; the
rewrite then pins ``name=``. The dialog title is ``Edit Loft: <name>``
or ``Edit Cut Loft: <name>`` from ``call_kind`` plus the
feature name. Sections are editable (the same fields on both
forms); ``guides=`` stay put as chrome. A loft has no depth
literal. Fewer than two sections, or a name that is not a
sketch in the live part, is a Refusal — the file is not
rewritten.

A ``draft`` whose ``part.draft`` sits at module scope, named the
same way. An un-named call still matches when its auto-name
(``Draft1``) is the row the tree showed; the rewrite then pins
``name=``. Faces, ``direction=``, and ``neutral=`` stay put — the
dialog names them as chrome so the author can see which faces the
angle applies to.

A ``shell`` whose ``part.shell`` sits at module scope, named the
same way. An un-named call still matches when its auto-name
(``Skin1``) is the row the tree showed; the rewrite then pins
``name=``. A computed ``thickness=WALL`` is refused. Openings
rewrite only when they are a string or a list of strings; a
computed ``openings=FACES`` stays unnamed chrome rather than
guessed.

A ``sweep`` (including ``cut_sweep``, which is the same kind with
``hollow``) whose ``part.sweep`` / ``part.cut_sweep`` sits at
module scope, named the same way. Start, end, ``spine=``, and an
existing ``name=`` stay put — the dialog names the sections and
path as chrome so the author can see which profile the length
applies to. A missing ``name=`` is pinned. A computed first arg
stays unnamed rather than guessed.

A ``mirror`` whose ``part.mirror`` sits at module scope, named
the same way. An un-named call still matches when its auto-name
(``Mir1``) is the row the tree showed; the rewrite then pins
``name=``. Seed and ``plane=`` stay put — the dialog names them
as chrome. A mirror has no depth literal.

A ``pattern_linear`` whose ``part.pattern_linear`` sits at
module scope, named the same way. An un-named call still
matches when its auto-name (``Pat1``) is the row the tree
showed; the rewrite then pins ``name=``. Seed, ``direction=``,
and ``count=`` stay put — the dialog names them as chrome so
the author can see which feature the spacing applies to. A
computed ``spacing=PITCH`` is refused.

A ``pattern_circular`` whose ``part.pattern_circular`` sits at
module scope, named the same way. An un-named call still
matches when its auto-name (``CPat1``) is the row the tree
showed; the rewrite then pins ``name=``. Seed, ``axis=``, and
``angle=`` stay put — the dialog names them as chrome so the
author can see which feature the count applies to. A computed
``count=N`` is refused.

A ``pattern_curve`` whose ``part.pattern_curve`` sits at
module scope, named the same way. An un-named call still
matches when its auto-name (``CrvPat1``) is the row the tree
showed; the rewrite then pins ``name=``. Seed and curve stay
put — the dialog names them as chrome. Count and ``align=``
rewrite; spacing is equal along the curve (the kernel has no
spacing kwarg). A computed ``count=N`` is refused. ``count < 2``
is the kernel's ``COUNT_LT_2``.

A ``pattern_sketch`` whose ``part.pattern_sketch`` sits at
module scope, named the same way. An un-named call still
matches when its auto-name (``SkPat1``) is the row the tree
showed; the rewrite then pins ``name=``. Seed, sketch, and the
derived point count stay put — the kernel takes no count or
spacing kwargs.

A ``pattern_fill`` whose ``part.pattern_fill`` sits at
module scope, named the same way. An un-named call still
matches when its auto-name (``FillPat1``) is the row the tree
showed; the rewrite then pins ``name=``. Seed, sketch, and the
derived count stay put. Spacing rewrites as a length literal.
A computed ``spacing=PITCH`` is refused. Non-positive spacing
is the kernel's ``FILL_SPACING``.

What it rewrites
----------------
Hole: ``kind``, ``size``, ``through``, and ``depth`` when those
keywords are constants (or ``depth`` is a ``<number> * <unit>``
literal). ``plane``, ``center``, and an existing ``name=`` stay put.

Extrude: ``depth`` (or ``length`` when that is the keyword the call
already uses), as a length literal. Sketch, direction, and ``name=``
stay put. A computed keyword is refused rather than guessed.

Fillet: ``radius``, as a length literal. Face / edges stay put. A
computed ``radius=EDGE`` is refused rather than guessed.

Revolve: ``angle``, as an angle literal. Optional ``angle2=``
(Direction 2) and ``thin=`` (Thin feature) write the same way, or
drop when the dialog unchecks them. Sketch and axis stay put. A
computed ``angle=SWEEP`` / ``angle2=`` / ``thin=`` is refused rather
than guessed.

Chamfer: ``distance``, as a length literal. Face / edges stay put. A
computed ``distance=EDGE`` is refused rather than guessed.

Loft: no magnitude. Sections and guides stay put — the dialog
names them. A missing ``name=`` is pinned. There is no computed
depth to refuse.

Draft: ``angle``, as an angle literal. Faces / direction / neutral
stay put — the dialog names them. A computed ``angle=TAPER`` is
refused rather than guessed.

Shell: ``thickness``, as a length literal. Openings rewrite when
they are a string or a list of string literals; a computed
``openings=FACES`` is left alone unless the dialog asked to
change them (then refused). The dialog names literal openings
and says they stay put when computed. A computed
``thickness=WALL`` is refused rather than guessed.

Sweep: ``length``, as a length literal. Start, end, and spine
stay put. A computed ``length=TAPER`` is refused rather than
guessed.

Mirror: no magnitude. Seed and plane stay put — the dialog
names them. A missing ``name=`` is pinned. There is no
computed depth to refuse.

Linear pattern: ``spacing``, as a length literal. Seed /
direction / count stay put — the dialog names them. A
computed ``spacing=PITCH`` is refused rather than guessed.

Circular pattern: ``count``, as an integer literal. Seed /
axis / angle stay put — the dialog names them. A computed
``count=N`` is refused rather than guessed.

Curve pattern: ``count``, as an integer literal, and
``align=`` (``'none'`` / ``'tangent'``). Seed and curve stay
put. Equal spacing is chrome. A computed ``count=N`` is
refused rather than guessed.

Sketch pattern: no magnitude. Seed, sketch, and the derived
point count stay put. A missing ``name=`` is pinned.

Fill pattern: ``spacing``, as a length literal. Seed / sketch
/ derived count stay put. A computed ``spacing=PITCH`` is
refused rather than guessed.

The write is an editor-buffer mutation (same path as Place hole). It
must not push ``Part._undo_stack`` or :class:`~kenforma.ui.undo_scope.ChromeUndoStack`.
"""

from __future__ import annotations

import ast
import math
from dataclasses import dataclass
from typing import Optional

from kenforma.ui.dimension_drag import format_magnitude
from kenforma.ui.hole_place import normalize_thread_hand
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit, _imported_names, _parse
from kenforma.ui._source_rewrite import (
    convert_magnitude,
    display_angle_unit,
    display_length_unit,
    finish_candidate,
    parse_quantity_node,
    quantity_text,
    refuse_nonfinite_lengths,
    resolve_unit_kind,
    safe_rewrite,
)


@dataclass(frozen=True)
class HoleEdit:
    """What the hole dialog collected for an existing feature."""

    name:    str
    kind:    str = 'simple'
    size:    str = 'M8'
    through: bool = True
    depth:   Optional[float] = None
    thread:  Optional[str] = None
    hand:    str = 'right'
    face:    str = ''
    fit:     Optional[str] = None
    center:  Optional[tuple] = None


@dataclass(frozen=True)
class ExtrudeEdit:
    """What the extrude dialog collected for an existing feature."""

    name:            str
    depth:           Optional[float] = None
    call_kind:       str = 'extrude'
    length_keyword:  str = 'depth'


@dataclass(frozen=True)
class FilletEdit:
    """What the fillet dialog collected for an existing feature.

    ``selector`` is chrome — the face or edges the call already names.
    The form shows them and the rewrite leaves them put.
    """

    name:      str
    radius:    Optional[float] = None
    radius_end: Optional[float] = None
    selector:  tuple = ()
    sets:      tuple = ()
    tangent_chain: Optional[bool] = None
    chain_changed: bool = False
    radius_changed: bool = False
    radius_end_changed: bool = False


@dataclass(frozen=True)
class RevolveEdit:
    """What the revolve dialog collected for an existing feature.

    ``sketch`` and ``axis`` are chrome — the profile and axis the
    call already names. The form shows them and the rewrite leaves
    them put. ``angle2`` and ``thin`` are the Direction 2 / Thin
    feature kwargs; ``None`` means the box is off and the rewrite
    drops that keyword.
    """

    name:       str
    angle:      Optional[float] = None
    call_kind:  str = 'revolve'
    angle_unit: str = 'degree'
    sketch:     str = ''
    axis:       str = ''
    angle2:     Optional[float] = None
    thin:       Optional[float] = None
    thin_unit:  str = 'mm'


REVOLVE_SWEEP_TOO_LARGE = (
    'Direction 1 and Direction 2 together cannot exceed 360°.')
REVOLVE_THIN_NOT_POSITIVE = (
    'Thin feature needs a thickness greater than 0.')
REVOLVE_ANGLE2_NOT_POSITIVE = (
    'Direction 2 needs an angle greater than 0.')


@dataclass(frozen=True)
class ChamferEdit:
    """What the chamfer dialog collected for an existing feature.

    ``selector`` is chrome — the face or edges the call already names.
    The form shows them and the rewrite leaves them put.
    """

    name:      str
    distance:  Optional[float] = None
    selector:  tuple = ()
    mode:      str = ''
    distance2: Optional[float] = None
    angle:     Optional[float] = None
    flip:      bool = False
    distance_changed: bool = False
    second_changed: bool = False


@dataclass(frozen=True)
class LoftEdit:
    """What the loft dialog collected for an existing feature.

    ``sketches`` are the section names the form can rewrite.
    ``guides`` stay chrome — the rails the call already names.
    ``call_kind`` is ``loft`` or ``cut_loft`` (hollow loft).
    """

    name:      str
    sketches:  tuple = ()
    guides:    tuple = ()
    call_kind: str = 'loft'


@dataclass(frozen=True)
class DraftEdit:
    """What the draft dialog collected for an existing feature.

    ``faces``, ``direction``, and ``neutral`` are chrome — the
    faces and pull the call already names. The form shows them
    and the rewrite leaves them put.
    """

    name:              str
    angle:             Optional[float] = None
    angle_unit:        str = 'degree'
    faces:             tuple = ()
    direction:         str = ''
    neutral:           str = ''
    input_unit:        str = ''
    source_unit:       str = ''
    source_magnitude:  Optional[float] = None
    angle_unchanged:   bool = False


@dataclass(frozen=True)
class ThickenEdit:
    """What the thicken dialog collected for an existing feature."""

    name:                 str
    thickness:            Optional[float] = None
    thickness2:           Optional[float] = None
    unit:                 str = 'mm'
    faces:                tuple = ()
    sketch:               str = ''
    side:                 str = 'one'
    flip:                 bool = False
    input_unit:           str = ''
    source_unit:          str = ''
    source_unit2:         str = ''
    source_magnitude:     Optional[float] = None
    source_magnitude2:    Optional[float] = None
    thickness_unchanged:  bool = False
    thickness2_unchanged: bool = False


@dataclass(frozen=True)
class OffsetFaceEdit:
    """What the offset-face dialog collected for an existing feature."""

    name:       str
    distance:   Optional[float] = None
    unit:       str = 'mm'
    faces:      tuple = ()


@dataclass(frozen=True)
class DeleteFaceEdit:
    """What the delete-face dialog collected for an existing feature."""

    name:   str
    faces:  tuple = ()


@dataclass(frozen=True)
class ShellEdit:
    """What the shell dialog collected for an existing feature.

    ``openings`` is chrome when it is not a string / list of
    strings — the form names them (or says they stay put) and
    the rewrite leaves a computed ``openings=FACES`` alone.
    ``face_thickness`` is ``((ident, magnitude, unit), …)``.
    Empty omits. Each row keeps its own unit.
    """

    name:                       str
    thickness:                  Optional[float] = None
    openings:                   tuple = ()
    openings_writable:          bool = True
    face_thickness:             tuple = ()
    face_thickness_writable:    bool = True
    input_unit:                 str = ''
    source_unit:                str = ''
    source_magnitude:           Optional[float] = None
    thickness_unchanged:        bool = False


@dataclass(frozen=True)
class SweepEdit:
    """What the sweep dialog collected for an existing feature.

    ``sketch_start``, ``sketch_end``, and ``spine`` are chrome —
    the sections and path the call already names. The form shows
    them and the rewrite leaves them put. General-sweep fields
    (path, orientation, twist, scale) are filled when the stored
    params carry them.
    """

    name:              str
    length:            Optional[float] = None
    call_kind:         str = 'sweep'
    sketch_start:      str = ''
    sketch_end:        str = ''
    spine:             str = ''
    path_kind:         str = 'sketch'
    path_feature:      str = ''
    orientation:       str = 'auto'
    twist_deg:         float = 0.0
    scale:             float = 1.0
    binormal:          tuple = ()
    helix_radius:      Optional[float] = None
    helix_pitch:       Optional[float] = None
    helix_turns:       Optional[float] = None
    helix_hand:        str = 'right'
    helix_end_radius:  Optional[float] = None
    polyline_points:   tuple = ()
    has_twist_law:     bool = False
    creating:          bool = False


@dataclass(frozen=True)
class MirrorEdit:
    """What the mirror dialog collected for an existing feature.

    ``feature`` and ``plane`` are chrome — the seed and plane the
    call already names. The form shows them and the rewrite leaves
    them put.
    """

    name:     str
    feature:  str = ''
    plane:    str = ''


@dataclass(frozen=True)
class PatternLinearEdit:
    """What the linear-pattern dialog collected for an existing feature.

    ``feature``, ``direction``, and ``count`` are chrome — the
    seed and spacing axis the call already names. The form shows
    them and the rewrite leaves them put.
    """

    name:       str
    spacing:    Optional[float] = None
    feature:    str = ''
    direction:  str = ''
    count:      Optional[int] = None


@dataclass(frozen=True)
class PatternCircularEdit:
    """What the circular-pattern dialog collected for an existing feature.

    ``feature``, ``axis``, and ``angle`` are chrome — the seed
    and spin the call already names. The form shows them and the
    rewrite leaves them put.
    """

    name:        str
    count:       Optional[int] = None
    feature:     str = ''
    axis:        str = ''
    angle:       Optional[float] = None
    angle_unit:  str = 'degree'


@dataclass(frozen=True)
class PatternCurveEdit:
    """What the curve-pattern dialog collected for an existing feature.

    ``feature`` and ``curve`` are chrome — the seed and path the
    call already names. The form shows them and the rewrite leaves
    them put. Spacing is always equal along the curve.
    """

    name:     str
    count:    Optional[int] = None
    align:    str = 'none'
    feature:  str = ''
    curve:    str = ''


@dataclass(frozen=True)
class PatternSketchEdit:
    """What the sketch-pattern dialog collected for an existing feature.

    ``feature``, ``sketch``, and ``count`` are chrome — the seed,
    the point sketch, and the derived point count. The kernel
    takes no count or spacing kwargs; the rewrite leaves them put.
    """

    name:     str
    count:    Optional[int] = None
    feature:  str = ''
    sketch:   str = ''


@dataclass(frozen=True)
class PatternFillEdit:
    """What the fill-pattern dialog collected for an existing feature.

    ``feature``, ``sketch``, and ``count`` are chrome — the seed,
    the region, and the derived instance count. The form shows
    them and the rewrite leaves them put.
    """

    name:      str
    spacing:   Optional[float] = None
    feature:   str = ''
    sketch:    str = ''
    count:     Optional[int] = None


@dataclass(frozen=True)
class RibEdit:
    """What the rib dialog collected for an existing feature.

    ``sketch`` is chrome — the open profile the call already names.
    The form shows it and the rewrite leaves it put.

    ``thickness`` is the magnitude in ``input_unit`` (the dialog
    label). ``source_unit`` / ``source_magnitude`` are the authored
    literal so an untouched Apply can keep those bytes.
    """

    name:                 str
    thickness:            Optional[float] = None
    thickness_side:       str = 'midplane'
    direction:            str = 'parallel'
    flip:                 bool = False
    sketch:               str = ''
    input_unit:           str = ''
    source_unit:          str = ''
    source_magnitude:     Optional[float] = None
    thickness_unchanged:  bool = False


@dataclass(frozen=True)
class _Span:
    """One replacement, located in the original source.

    Same shape as ``view_drag._Edit``: later-first so two spans do not
    have to know what the other did to the line numbering.
    """

    line:     int
    col:      int
    end_line: int
    end_col:  int
    text:     str

    @classmethod
    def over(cls, node, text: str) -> '_Span':
        return cls(node.lineno, node.col_offset,
                   node.end_lineno, node.end_col_offset, text)

    @classmethod
    def at(cls, line: int, col: int, text: str) -> '_Span':
        return cls(line, col, line, col, text)


#: Feature ``kind`` values this slice rewrites as an extrude depth.
_EXTRUDE_KINDS = frozenset({'extrude', 'cut_extrude'})

#: Source attrs that make a revolve (cut_revolve is the same kind).
_REVOLVE_ATTRS = frozenset({'revolve', 'cut_revolve'})

#: Source attrs that make a sweep (cut_sweep is the same kind).
_SWEEP_ATTRS = frozenset({'sweep', 'cut_sweep'})

#: Source attrs that make a loft (cut_loft is the same kind).
_LOFT_ATTRS = frozenset({'loft', 'cut_loft'})

#: Source attrs that make a helix or 3D-polyline path.
_PATH_ATTRS = frozenset({'helix', 'polyline_path'})

#: Angle units a revolve literal may keep. A length unit handed in
#: from ``edit_from_source`` (the document's mm / inch) is ignored.
_ANGLE_UNITS = frozenset({'degree', 'deg', 'radian', 'rad'})


def editable_kind(feature) -> Optional[str]:
    """``'hole'``, ``'extrude'``, ``'fillet'``, ``'revolve'``,
    ``'chamfer'``, ``'loft'``, ``'draft'``, ``'shell'``,
    ``'thicken'``, ``'offset_face'``, ``'delete_face'``,
    ``'sweep'``, ``'mirror'``, ``'pattern_linear'``,
    ``'pattern_circular'``, ``'pattern_curve'``,
    ``'pattern_sketch'``, or ``'pattern_fill'``."""
    params = getattr(feature, 'params', None) or {}
    method = getattr(feature, 'method', '') or ''
    if params.get('hole_role') in ('counterbore', 'countersink'):
        return None
    if method in ('hole', 'thread_hole') or params.get('hole_kind'):
        return 'hole'
    kind = str(getattr(feature, 'kind', '') or '')
    if method == 'cut_sweep' or (kind == 'sweep' and params.get('hollow')):
        return 'sweep'
    if kind in _EXTRUDE_KINDS:
        # Two-sided depth_1=/depth_2= cannot go through the one-depth
        # dialog: write-back would insert depth= next to those kwargs
        # and the next run refuses the combo.
        if (params.get('depth_1_si') is not None
                or params.get('depth_2_si') is not None):
            return None
        return 'extrude'
    if kind == 'fillet':
        return 'fillet'
    if kind == 'revolve':
        return 'revolve'
    if kind == 'chamfer':
        return 'chamfer'
    if kind == 'loft':
        return 'loft'
    if kind == 'draft':
        return 'draft'
    if kind == 'shell':
        return 'shell'
    if kind == 'thicken':
        return 'thicken'
    if kind == 'offset_face':
        return 'offset_face'
    if kind == 'delete_face':
        return 'delete_face'
    if kind == 'sweep':
        return 'sweep'
    if kind == 'mirror':
        return 'mirror'
    if kind == 'pattern_linear':
        return 'pattern_linear'
    if kind == 'pattern_circular':
        return 'pattern_circular'
    if kind == 'pattern_curve':
        return 'pattern_curve'
    if kind == 'pattern_sketch':
        return 'pattern_sketch'
    if kind == 'pattern_fill':
        return 'pattern_fill'
    if kind == 'rib':
        return 'rib'
    return None


#: Decision 5 pin — fewer than two section names.
LOFT_NEED_TWO_SECTIONS = 'A loft needs at least two sections.'


def loft_unknown_section_message(name: str, existing) -> str:
    """Exact refusal when a section is not a live sketch."""
    listed = ', '.join(sorted(str(item) for item in existing if item))
    return f'{name!r} is not a sketch. Sketches that exist: {listed}.'


def parse_loft_sections(text, sketches=None) -> 'tuple | Refusal':
    """Split a sections field into identifier names, or refuse.

    Comma-separated tokens. Each token is a Python identifier, or a
    quoted identifier (``'name'`` / ``\"name\"``). ``start end``
    (no comma) is one invalid token, not two names — writing it
    verbatim would be broken Python. Fewer than two sections is a
    refusal. When ``sketches`` is the live part's sketch names, a
    token that is not among them is a refusal that lists those
    names.
    """
    raw = str(text or '').strip()
    if not raw:
        return Refusal(LOFT_NEED_TWO_SECTIONS)
    names = []
    for token in raw.split(','):
        parsed = _parse_loft_section_token(token.strip())
        if parsed is None:
            shown = token.strip() or raw
            return Refusal(
                f'Section {shown!r} is not a sketch name.',
                'Use comma-separated identifiers (or quoted names).')
        names.append(parsed)
    return _validate_loft_section_names(names, sketches)


def _parse_loft_section_token(token: str) -> str | None:
    if not token:
        return None
    if (len(token) >= 2 and token[0] == token[-1] and token[0] in '\'"'):
        inner = token[1:-1]
        return inner if inner.isidentifier() else None
    if token.isidentifier():
        return token
    return None


def _live_sketch_names(live) -> tuple:
    """Sketch feature names from ``apply_edit(..., live=)`` nodes."""
    names = []
    for item in live or ():
        if isinstance(item, str):
            if item:
                names.append(item)
            continue
        if getattr(item, 'kind', None) != 'sketch':
            continue
        name = getattr(item, 'name', None)
        if name:
            names.append(str(name))
    return tuple(names)


def _validate_loft_section_names(names, live_sketches=None
                                 ) -> 'tuple | Refusal':
    if len(names) < 2:
        return Refusal(LOFT_NEED_TWO_SECTIONS)
    known = _live_sketch_names(live_sketches) if live_sketches is not None else ()
    if live_sketches is not None and not known:
        known = tuple(
            str(item) for item in live_sketches
            if isinstance(item, str) and item)
    if known:
        missing = [name for name in names if name not in set(known)]
        if missing:
            return Refusal(loft_unknown_section_message(missing[0], known))
    return tuple(names)


def loft_section_names_or_refuse(sketches, feature_name: str,
                                 live_sketches=None
                                 ) -> 'tuple | Refusal':
    """Validate ``edit.sketches`` the same way as the dialog field."""
    del feature_name
    names = []
    for item in sketches or ():
        token = str(item).strip()
        parsed = _parse_loft_section_token(token)
        if parsed is None:
            return Refusal(
                f'Section {token!r} is not a sketch name.',
                'Use comma-separated identifiers (or quoted names).')
        names.append(parsed)
    return _validate_loft_section_names(names, live_sketches)


def loft_edit_title(edit) -> str:
    """Window title for the loft / cut_loft dialog.

    ``call_kind`` chooses the kind. The feature name follows it
    (``Edit Cut Loft: Bore``), not ``Edit Bore``.
    """
    kind = getattr(edit, 'call_kind', 'loft') or 'loft'
    name = getattr(edit, 'name', '') or ''
    if kind == 'cut_loft':
        base = 'Edit Cut Loft'
    else:
        base = 'Edit Loft'
    if name:
        return f'{base}: {name}'
    return base


def is_editable_feature(feature) -> bool:
    """True when the feature-tree Edit row should appear."""
    return editable_kind(feature) is not None


def edit_action_label(feature) -> Optional[str]:
    """Context-menu label, or None when this slice cannot edit it."""
    kind = editable_kind(feature)
    name = getattr(feature, 'name', '') or 'feature'
    if kind == 'hole':
        return f'Edit hole "{name}"…'
    if kind == 'extrude':
        if str(getattr(feature, 'kind', '') or '') == 'cut_extrude':
            return f'Edit cut "{name}"…'
        return f'Edit extrude "{name}"…'
    if kind == 'fillet':
        return f'Edit fillet "{name}"…'
    if kind == 'revolve':
        params = getattr(feature, 'params', None) or {}
        if params.get('hollow'):
            return f'Edit cut revolve "{name}"…'
        return f'Edit revolve "{name}"…'
    if kind == 'chamfer':
        return f'Edit chamfer "{name}"…'
    if kind == 'loft':
        params = getattr(feature, 'params', None) or {}
        if params.get('hollow'):
            return f'Edit cut loft "{name}"…'
        return f'Edit loft "{name}"…'
    if kind == 'draft':
        return f'Edit draft "{name}"…'
    if kind == 'shell':
        return f'Edit shell "{name}"…'
    if kind == 'thicken':
        return f'Edit thicken "{name}"…'
    if kind == 'offset_face':
        return f'Edit offset face "{name}"…'
    if kind == 'delete_face':
        return f'Edit delete face "{name}"…'
    if kind == 'sweep':
        params = getattr(feature, 'params', None) or {}
        if params.get('hollow'):
            return f'Edit cut sweep "{name}"…'
        return f'Edit sweep "{name}"…'
    if kind == 'mirror':
        return f'Edit mirror "{name}"…'
    if kind == 'pattern_linear':
        return f'Edit pattern "{name}"…'
    if kind == 'pattern_circular':
        return f'Edit circular pattern "{name}"…'
    if kind == 'pattern_curve':
        return f'Edit curve pattern "{name}"…'
    if kind == 'pattern_sketch':
        return f'Edit sketch pattern "{name}"…'
    if kind == 'pattern_fill':
        return f'Edit fill pattern "{name}"…'
    if kind == 'rib':
        return f'Edit rib "{name}"…'
    return None


def hole_edit_from_feature(feature, *, unit: str = 'mm') -> HoleEdit:
    """What the dialog should show, from the built feature's stamps."""
    params = getattr(feature, 'params', None) or {}
    kind = str(params.get('hole_kind') or 'simple')
    size = str(params.get('hole_size') or 'M8')
    through = bool(params.get('hole_through', True))
    depth = None
    if not through:
        si = params.get('hole_depth_si')
        if si is not None:
            depth = _si_to_unit(float(si), unit)
    thread = params.get('thread_spec')
    thread = str(thread) if thread else None
    return HoleEdit(
        name=str(getattr(feature, 'name', '') or ''),
        kind=kind,
        size=size,
        through=through,
        depth=depth,
        thread=thread,
        hand=_hand_from_params(params),
    )


def hole_edit_from_source(source: str, feature_name: str, feature=None,
                          *, unit: str = 'mm', live=()
                          ) -> 'HoleEdit | Refusal':
    """Read the named ``part.hole`` call, falling back to feature stamps."""
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    found = _find_hole_call(tree, feature_name, live)
    if isinstance(found, Refusal):
        if feature is not None and editable_kind(feature) == 'hole':
            return hole_edit_from_feature(feature, unit=unit)
        return found
    _name, call = found
    file_unit = unit or _file_unit(tree)
    edit = _hole_edit_from_call(call, feature_name)
    if feature is not None and editable_kind(feature) == 'hole':
        stamped = hole_edit_from_feature(feature, unit=file_unit)
        edit = HoleEdit(
            name=feature_name,
            kind=edit.kind or stamped.kind,
            size=edit.size or stamped.size,
            through=edit.through if _keyword(call, 'through') else stamped.through,
            depth=edit.depth if edit.depth is not None else stamped.depth,
            thread=edit.thread or stamped.thread,
            hand=edit.hand if _hand_keyword(call) else stamped.hand,
            face=edit.face,
            fit=edit.fit,
            center=edit.center if edit.center is not None else stamped.center,
        )
    return edit


def extrude_edit_from_feature(feature, *, unit: str = 'mm') -> ExtrudeEdit:
    """What the dialog should show, from the built feature's stamps."""
    params = getattr(feature, 'params', None) or {}
    depth = None
    si = params.get('depth_si')
    if si is not None:
        depth = _si_to_unit(float(si), unit)
    call_kind = str(getattr(feature, 'kind', '') or 'extrude')
    if call_kind not in _EXTRUDE_KINDS:
        call_kind = 'extrude'
    return ExtrudeEdit(
        name=str(getattr(feature, 'name', '') or ''),
        depth=depth,
        call_kind=call_kind,
    )


def extrude_edit_from_source(source: str, feature_name: str, feature=None,
                             *, unit: str = 'mm', live=()
                             ) -> 'ExtrudeEdit | Refusal':
    """Read the named ``part.extrude`` / ``cut_extrude`` call."""
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    found = _find_extrude_call(tree, feature_name, live)
    if isinstance(found, Refusal):
        if feature is not None and editable_kind(feature) == 'extrude':
            return extrude_edit_from_feature(feature, unit=unit)
        return found
    _name, call_kind, call = found
    two_sided = _refuse_two_sided_extrude_call(call, feature_name)
    if two_sided is not None:
        return two_sided
    file_unit = unit or _file_unit(tree)
    edit = _extrude_edit_from_call(call, feature_name, call_kind)
    if feature is not None and editable_kind(feature) == 'extrude':
        stamped = extrude_edit_from_feature(feature, unit=file_unit)
        edit = ExtrudeEdit(
            name=feature_name,
            depth=edit.depth if edit.depth is not None else stamped.depth,
            call_kind=edit.call_kind or stamped.call_kind,
            length_keyword=edit.length_keyword,
        )
    return edit


def fillet_edit_from_feature(feature, *, unit: str = 'mm') -> FilletEdit:
    """What the dialog should show, from the built feature's stamps."""
    params = getattr(feature, 'params', None) or {}
    radius = None
    si = params.get('radius_si')
    if si is not None:
        radius = _si_to_unit(float(si), unit)
    radius_end = None
    end_si = params.get('radius_end_si')
    if end_si is not None:
        radius_end = _si_to_unit(float(end_si), unit)
    sets = tuple(
        (_si_to_unit(float(group['radius_si']), unit),
         tuple(group.get('edges') or ()))
        for group in (params.get('sets') or ())
        if group.get('radius_si') is not None
    )
    chain = params.get('tangent_chain') if 'tangent_chain' in params else None
    return FilletEdit(
        name=str(getattr(feature, 'name', '') or ''),
        radius=radius,
        radius_end=radius_end,
        selector=_rounding_selector_from_params(params),
        sets=sets,
        tangent_chain=chain,
    )


def fillet_edit_from_source(source: str, feature_name: str, feature=None,
                            *, unit: str = 'mm', live=()
                            ) -> 'FilletEdit | Refusal':
    """Read the named ``part.fillet`` call."""
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    found = _find_fillet_call(tree, feature_name, live)
    if isinstance(found, Refusal):
        if feature is not None and editable_kind(feature) == 'fillet':
            return fillet_edit_from_feature(feature, unit=unit)
        return found
    _name, call = found
    file_unit = unit or _file_unit(tree)
    edit = _fillet_edit_from_call(call, feature_name)
    if feature is not None and editable_kind(feature) == 'fillet':
        stamped = fillet_edit_from_feature(feature, unit=file_unit)
        edit = FilletEdit(
            name=feature_name,
            radius=edit.radius if edit.radius is not None else stamped.radius,
            radius_end=edit.radius_end
            if edit.radius_end is not None else stamped.radius_end,
            selector=edit.selector or stamped.selector,
            # Sets come from the source call only. Stamped radii are
            # evaluated SI floats, and falling back to them rewrites a
            # variable ``sets=`` call on an unchanged OK.
            sets=edit.sets,
            tangent_chain=edit.tangent_chain
            if edit.tangent_chain is not None else stamped.tangent_chain,
        )
    return edit


def revolve_edit_from_feature(feature, *, unit: str = 'degree',
                              length_unit: str = 'mm') -> RevolveEdit:
    """What the dialog should show, from the built feature's stamps."""
    params = getattr(feature, 'params', None) or {}
    angle = None
    if params.get('angle_deg') is not None:
        angle = float(params['angle_deg'])
    elif params.get('angle_rad') is not None:
        import math
        angle = float(params['angle_rad']) * 180.0 / math.pi
    angle2 = None
    if params.get('angle2_deg') is not None:
        angle2 = float(params['angle2_deg'])
    elif params.get('angle2_rad') is not None:
        import math
        angle2 = float(params['angle2_rad']) * 180.0 / math.pi
    thin = None
    emit_length = length_unit or 'mm'
    if params.get('thin_si') is not None:
        thin = _si_to_unit(float(params['thin_si']), emit_length)
    call_kind = 'cut_revolve' if params.get('hollow') else 'revolve'
    return RevolveEdit(
        name=str(getattr(feature, 'name', '') or ''),
        angle=angle,
        call_kind=call_kind,
        angle_unit=_angle_unit(unit) or 'degree',
        sketch=_revolve_sketch_from_params(params),
        axis=_revolve_axis_from_params(params),
        angle2=angle2,
        thin=thin,
        thin_unit=emit_length,
    )


def revolve_edit_from_source(source: str, feature_name: str, feature=None,
                             *, unit: str = 'degree', live=()
                             ) -> 'RevolveEdit | Refusal':
    """Read the named ``part.revolve`` / ``part.cut_revolve`` call."""
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    found = _find_revolve_call(tree, feature_name, live)
    file_length = unit if unit and not _angle_unit(unit) else _file_unit(tree)
    if isinstance(found, Refusal):
        if feature is not None and editable_kind(feature) == 'revolve':
            return revolve_edit_from_feature(
                feature, unit=unit, length_unit=file_length)
        return found
    _name, call_kind, call = found
    file_angle = _angle_unit(unit) or _file_angle_unit(tree)
    edit = _revolve_edit_from_call(
        call, feature_name, call_kind, file_angle, file_length)
    if feature is not None and editable_kind(feature) == 'revolve':
        stamped = revolve_edit_from_feature(
            feature, unit=file_angle, length_unit=file_length)
        edit = RevolveEdit(
            name=feature_name,
            angle=edit.angle if edit.angle is not None else stamped.angle,
            call_kind=edit.call_kind or stamped.call_kind,
            angle_unit=edit.angle_unit or stamped.angle_unit,
            sketch=edit.sketch or stamped.sketch,
            axis=edit.axis or stamped.axis,
            angle2=edit.angle2 if edit.angle2 is not None else stamped.angle2,
            thin=edit.thin if edit.thin is not None else stamped.thin,
            thin_unit=edit.thin_unit or stamped.thin_unit,
        )
    return edit


def chamfer_edit_from_feature(feature, *, unit: str = 'mm') -> ChamferEdit:
    """What the dialog should show, from the built feature's stamps."""
    params = getattr(feature, 'params', None) or {}
    distance = None
    si = params.get('distance_si')
    if si is not None:
        distance = _si_to_unit(float(si), unit)
    distance2 = None
    if params.get('distance2_si') is not None:
        distance2 = _si_to_unit(float(params['distance2_si']), unit)
    angle = None
    if params.get('angle_rad') is not None:
        import math
        angle = float(params['angle_rad']) * 180.0 / math.pi
    if params.get('angle_rad') is not None:
        mode = 'distance-angle'
    elif params.get('distance2_si') is not None:
        mode = 'distance-distance'
    else:
        mode = 'equal'
    return ChamferEdit(
        name=str(getattr(feature, 'name', '') or ''),
        distance=distance,
        selector=_rounding_selector_from_params(params),
        mode=mode,
        distance2=distance2,
        angle=angle,
        flip=bool(params.get('flip')),
    )


def chamfer_edit_from_source(source: str, feature_name: str, feature=None,
                             *, unit: str = 'mm', live=()
                             ) -> 'ChamferEdit | Refusal':
    """Read the named ``part.chamfer`` call."""
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    found = _find_chamfer_call(tree, feature_name, live)
    if isinstance(found, Refusal):
        if feature is not None and editable_kind(feature) == 'chamfer':
            return chamfer_edit_from_feature(feature, unit=unit)
        return found
    _name, call = found
    file_unit = unit or _file_unit(tree)
    edit = _chamfer_edit_from_call(call, feature_name)
    if feature is not None and editable_kind(feature) == 'chamfer':
        stamped = chamfer_edit_from_feature(feature, unit=file_unit)
        edit = ChamferEdit(
            name=feature_name,
            distance=edit.distance if edit.distance is not None else stamped.distance,
            selector=edit.selector or stamped.selector,
            mode=edit.mode or stamped.mode,
            distance2=edit.distance2 if edit.distance2 is not None else stamped.distance2,
            angle=edit.angle if edit.angle is not None else stamped.angle,
            flip=edit.flip,
        )
    return edit


def loft_edit_from_feature(feature) -> LoftEdit:
    """What the dialog should show, from the built feature's stamps."""
    params = getattr(feature, 'params', None) or {}
    sketches = tuple(params.get('sketches') or ())
    method = getattr(feature, 'method', '') or ''
    call_kind = 'cut_loft' if (
        method == 'cut_loft' or params.get('hollow')
    ) else 'loft'
    return LoftEdit(
        name=str(getattr(feature, 'name', '') or ''),
        sketches=sketches,
        guides=_loft_guides_from_params(params),
        call_kind=call_kind,
    )


def loft_edit_from_source(source: str, feature_name: str, feature=None,
                            *, live=()
                            ) -> 'LoftEdit | Refusal':
    """Read the named ``part.loft`` / ``part.cut_loft`` call."""
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    found = _find_loft_call(tree, feature_name, live)
    if isinstance(found, Refusal):
        if feature is not None and editable_kind(feature) == 'loft':
            return loft_edit_from_feature(feature)
        return found
    _name, call = found
    edit = _loft_edit_from_call(call, feature_name)
    if feature is not None and editable_kind(feature) == 'loft':
        stamped = loft_edit_from_feature(feature)
        edit = LoftEdit(
            name=feature_name,
            sketches=edit.sketches or stamped.sketches,
            guides=edit.guides or stamped.guides,
            call_kind=edit.call_kind or stamped.call_kind,
        )
    return edit


def draft_edit_from_feature(feature, *, unit: str = 'degree') -> DraftEdit:
    """What the dialog should show, from the built feature's stamps."""
    params = getattr(feature, 'params', None) or {}
    angle = None
    file_unit = _angle_unit(unit) or 'degree'
    si = params.get('angle_si')
    if si is not None:
        angle = _si_angle_to_unit(float(si), file_unit)
    return DraftEdit(
        name=str(getattr(feature, 'name', '') or ''),
        angle=angle,
        angle_unit=file_unit,
        faces=_draft_faces_from_params(params),
        direction=_draft_direction_from_params(params),
        neutral=_draft_neutral_from_params(params),
    )


def draft_edit_from_source(source: str, feature_name: str, feature=None,
                           *, unit: str = 'degree', live=()
                           ) -> 'DraftEdit | Refusal':
    """Read the named ``part.draft`` call."""
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    found = _find_draft_call(tree, feature_name, live)
    if isinstance(found, Refusal):
        if feature is not None and editable_kind(feature) == 'draft':
            return draft_edit_from_feature(feature, unit=unit)
        return found
    _name, call = found
    file_unit = _angle_unit(unit) or _file_angle_unit(tree, source=source)
    edit = _draft_edit_from_call(
        call, feature_name, file_unit, source=source)
    if isinstance(edit, Refusal):
        return edit
    if feature is not None and editable_kind(feature) == 'draft':
        stamped = draft_edit_from_feature(feature, unit=file_unit)
        edit = DraftEdit(
            name=feature_name,
            angle=edit.angle if edit.angle is not None else stamped.angle,
            angle_unit=edit.angle_unit or stamped.angle_unit,
            faces=edit.faces or stamped.faces,
            direction=edit.direction or stamped.direction,
            neutral=edit.neutral or stamped.neutral,
            input_unit=edit.input_unit or stamped.angle_unit,
            source_unit=edit.source_unit,
            source_magnitude=edit.source_magnitude,
        )
    return edit


def shell_edit_from_feature(feature, *, unit: str = 'mm') -> ShellEdit:
    """What the dialog should show, from the built feature's stamps."""
    params = getattr(feature, 'params', None) or {}
    thickness = None
    si = params.get('thickness_si')
    if si is not None:
        thickness = _si_to_unit(float(si), unit)
    openings = tuple(params.get('openings') or ())
    overrides = tuple(
        (str(ident), _si_to_unit(float(value), unit), unit)
        for ident, value in (params.get('face_thickness') or {}).items()
    )
    return ShellEdit(
        name=str(getattr(feature, 'name', '') or ''),
        thickness=thickness,
        openings=openings,
        openings_writable=True,
        face_thickness=overrides,
        face_thickness_writable=True,
    )


def shell_edit_from_source(source: str, feature_name: str, feature=None,
                           *, unit: str = 'mm', live=()
                           ) -> 'ShellEdit | Refusal':
    """Read the named ``part.shell`` call."""
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    found = _find_shell_call(tree, feature_name, live)
    if isinstance(found, Refusal):
        if feature is not None and editable_kind(feature) == 'shell':
            return shell_edit_from_feature(feature, unit=unit)
        return found
    _name, call = found
    file_unit = unit or _file_unit(tree, source=source)
    edit = _shell_edit_from_call(
        call, feature_name, source=source, display_unit=file_unit)
    if isinstance(edit, Refusal):
        return edit
    emit_unit = getattr(edit, '_emit_unit', '')
    if feature is not None and editable_kind(feature) == 'shell':
        stamped = shell_edit_from_feature(feature, unit=file_unit)
        edit = ShellEdit(
            name=feature_name,
            thickness=edit.thickness if edit.thickness is not None
            else stamped.thickness,
            openings=edit.openings,
            openings_writable=edit.openings_writable,
            face_thickness=edit.face_thickness or stamped.face_thickness,
            face_thickness_writable=edit.face_thickness_writable,
            input_unit=edit.input_unit or file_unit,
            source_unit=edit.source_unit,
            source_magnitude=edit.source_magnitude,
        )
        edit = _stamp_shell_emit_unit(edit, emit_unit)
    return edit


def thicken_edit_from_feature(feature, *, unit: str = 'mm') -> ThickenEdit:
    """What the dialog should show, from the built feature's stamps."""
    params = getattr(feature, 'params', None) or {}
    thickness = None
    file_unit = unit or 'mm'
    si = params.get('thickness_si')
    if si is not None:
        thickness = _si_to_unit(float(si), file_unit)
    thickness2 = None
    si2 = params.get('thickness2_si')
    if si2 is not None:
        thickness2 = _si_to_unit(float(si2), file_unit)
    faces = tuple(params.get('faces') or ())
    return ThickenEdit(
        name=str(getattr(feature, 'name', '') or ''),
        thickness=thickness,
        thickness2=thickness2,
        unit=file_unit,
        faces=faces,
        sketch=str(params.get('sketch') or ''),
        side=str(params.get('side') or 'one'),
        flip=bool(params.get('flip')),
    )


def thicken_edit_from_source(source: str, feature_name: str, feature=None,
                            *, unit: str = 'mm', live=()
                            ) -> 'ThickenEdit | Refusal':
    """Read the named ``part.thicken`` call."""
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    found = _find_thicken_call(tree, feature_name, live)
    if isinstance(found, Refusal):
        if feature is not None and editable_kind(feature) == 'thicken':
            return thicken_edit_from_feature(feature, unit=unit)
        return found
    _name, call = found
    file_unit = unit or _file_unit(tree, source=source)
    edit = _thicken_edit_from_call(
        call, feature_name, file_unit, source=source)
    if isinstance(edit, Refusal):
        return edit
    if feature is not None and editable_kind(feature) == 'thicken':
        stamped = thicken_edit_from_feature(feature, unit=file_unit)
        edit = ThickenEdit(
            name=feature_name,
            thickness=edit.thickness if edit.thickness is not None
            else stamped.thickness,
            thickness2=edit.thickness2 if edit.thickness2 is not None
            else stamped.thickness2,
            unit=edit.unit or stamped.unit,
            faces=edit.faces or stamped.faces,
            sketch=edit.sketch or stamped.sketch,
            side=edit.side or stamped.side,
            flip=edit.flip if edit.flip else stamped.flip,
            input_unit=edit.input_unit or edit.unit,
            source_unit=edit.source_unit,
            source_unit2=edit.source_unit2,
            source_magnitude=edit.source_magnitude,
            source_magnitude2=edit.source_magnitude2,
        )
    return edit


def offset_face_edit_from_feature(feature, *, unit: str = 'mm'
                                 ) -> OffsetFaceEdit:
    """What the dialog should show, from the built feature's stamps."""
    params = getattr(feature, 'params', None) or {}
    distance = None
    file_unit = unit or 'mm'
    si = params.get('distance_si')
    if si is not None:
        distance = _si_to_unit(float(si), file_unit)
    return OffsetFaceEdit(
        name=str(getattr(feature, 'name', '') or ''),
        distance=distance,
        unit=file_unit,
        faces=tuple(params.get('faces') or ()),
    )


def offset_face_edit_from_source(source: str, feature_name: str,
                                feature=None, *, unit: str = 'mm',
                                live=()
                                ) -> 'OffsetFaceEdit | Refusal':
    """Read the named ``part.offset_face`` call."""
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    found = _find_offset_face_call(tree, feature_name, live)
    if isinstance(found, Refusal):
        if feature is not None and editable_kind(feature) == 'offset_face':
            return offset_face_edit_from_feature(feature, unit=unit)
        return found
    _name, call = found
    file_unit = unit or _file_unit(tree)
    edit = _offset_face_edit_from_call(call, feature_name, file_unit)
    if feature is not None and editable_kind(feature) == 'offset_face':
        stamped = offset_face_edit_from_feature(feature, unit=file_unit)
        edit = OffsetFaceEdit(
            name=feature_name,
            distance=edit.distance if edit.distance is not None
            else stamped.distance,
            unit=edit.unit or stamped.unit,
            faces=edit.faces or stamped.faces,
        )
    return edit


def delete_face_edit_from_feature(feature) -> DeleteFaceEdit:
    """What the dialog should show, from the built feature's stamps."""
    params = getattr(feature, 'params', None) or {}
    return DeleteFaceEdit(
        name=str(getattr(feature, 'name', '') or ''),
        faces=tuple(params.get('faces') or ()),
    )


def delete_face_edit_from_source(source: str, feature_name: str,
                                feature=None, *, live=()
                                ) -> 'DeleteFaceEdit | Refusal':
    """Read the named ``part.delete_face`` call."""
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    found = _find_delete_face_call(tree, feature_name, live)
    if isinstance(found, Refusal):
        if feature is not None and editable_kind(feature) == 'delete_face':
            return delete_face_edit_from_feature(feature)
        return found
    _name, call = found
    edit = _delete_face_edit_from_call(call, feature_name)
    if feature is not None and editable_kind(feature) == 'delete_face':
        stamped = delete_face_edit_from_feature(feature)
        edit = DeleteFaceEdit(
            name=feature_name,
            faces=edit.faces or stamped.faces,
        )
    return edit


def sweep_edit_from_feature(feature, *, unit: str = 'mm', features=()
                           ) -> SweepEdit:
    """What the dialog should show, from the built feature's stamps."""
    params = getattr(feature, 'params', None) or {}
    length = None
    si = params.get('length_si')
    if si is not None:
        length = _si_to_unit(float(si), unit)
    call_kind = 'cut_sweep' if params.get('hollow') else 'sweep'
    orientation = params.get('orientation') or 'auto'
    twist_rad = params.get('twist_rad')
    twist_deg = 0.0 if twist_rad is None else float(twist_rad) * 180.0 / 3.141592653589793
    scale = params.get('scale')
    scale_end = 1.0
    if isinstance(scale, (tuple, list)) and scale:
        scale_end = float(scale[-1])
    path_feature = str(params.get('path_feature') or '')
    path_kind = 'straight'
    helix_radius = helix_pitch = helix_turns = helix_end_radius = None
    helix_hand = 'right'
    polyline_points = ()
    if path_feature:
        path_kind = 'helix'
        siblings = getattr(feature, '_part_features', None) or features or ()
        for other in siblings:
            if _live_name(other) != path_feature:
                continue
            kind = _live_kind(other)
            other_params = _live_params(other)
            if kind == 'polyline_path':
                path_kind = 'polyline'
                raw = other_params.get('points_si') or ()
                polyline_points = tuple(
                    tuple(_si_to_unit(float(coord), unit) for coord in point)
                    for point in raw
                )
            elif kind == 'helix':
                path_kind = 'helix'
                if other_params.get('radius_si') is not None:
                    helix_radius = _si_to_unit(
                        float(other_params['radius_si']), unit)
                if other_params.get('pitch_si') is not None:
                    helix_pitch = _si_to_unit(
                        float(other_params['pitch_si']), unit)
                if other_params.get('turns') is not None:
                    helix_turns = float(other_params['turns'])
                helix_hand = str(other_params.get('hand') or 'right')
                if other_params.get('end_radius_si') is not None:
                    helix_end_radius = _si_to_unit(
                        float(other_params['end_radius_si']), unit)
            elif kind:
                path_kind = 'polyline' if kind == 'polyline_path' else 'helix'
            break
    elif params.get('spine'):
        path_kind = 'sketch'
    return SweepEdit(
        name=str(getattr(feature, 'name', '') or ''),
        length=length,
        call_kind=call_kind,
        sketch_start=_sweep_section_from_params(params, 'sketch_start'),
        sketch_end=_sweep_section_from_params(params, 'sketch_end'),
        spine=_sweep_section_from_params(params, 'spine'),
        path_kind=path_kind,
        path_feature=path_feature,
        orientation=orientation,
        twist_deg=twist_deg,
        scale=scale_end,
        binormal=tuple(params.get('binormal') or ()),
        helix_radius=helix_radius,
        helix_pitch=helix_pitch,
        helix_turns=helix_turns,
        helix_hand=helix_hand,
        helix_end_radius=helix_end_radius,
        polyline_points=polyline_points,
        has_twist_law=params.get('twist_law') is not None,
    )


def sweep_edit_from_source(source: str, feature_name: str, feature=None,
                           *, unit: str = 'mm', live=()
                           ) -> 'SweepEdit | Refusal':
    """Read the named ``part.sweep`` / ``part.cut_sweep`` call."""
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    found = _find_sweep_call(tree, feature_name, live)
    if isinstance(found, Refusal):
        if feature is not None and editable_kind(feature) == 'sweep':
            return sweep_edit_from_feature(
                feature, unit=unit, features=live)
        return found
    _name, call_kind, call = found
    file_unit = unit or _file_unit(tree)
    edit = _sweep_edit_from_call(call, feature_name, call_kind, tree=tree)
    if feature is not None and editable_kind(feature) == 'sweep':
        stamped = sweep_edit_from_feature(
            feature, unit=file_unit, features=live)
        edit = SweepEdit(
            name=feature_name,
            length=edit.length if edit.length is not None else stamped.length,
            call_kind=edit.call_kind or stamped.call_kind,
            sketch_start=edit.sketch_start or stamped.sketch_start,
            sketch_end=edit.sketch_end or stamped.sketch_end,
            spine=edit.spine or stamped.spine,
            path_kind=getattr(edit, 'path_kind', None) or stamped.path_kind,
            path_feature=getattr(edit, 'path_feature', None)
            or stamped.path_feature,
            orientation=getattr(edit, 'orientation', None)
            or stamped.orientation,
            twist_deg=getattr(edit, 'twist_deg', None)
            if getattr(edit, 'twist_deg', None) is not None
            else stamped.twist_deg,
            scale=getattr(edit, 'scale', None)
            if getattr(edit, 'scale', None) is not None
            else stamped.scale,
            binormal=getattr(edit, 'binormal', None) or stamped.binormal,
            helix_radius=getattr(edit, 'helix_radius', None)
            or stamped.helix_radius,
            helix_pitch=getattr(edit, 'helix_pitch', None)
            or stamped.helix_pitch,
            helix_turns=getattr(edit, 'helix_turns', None)
            or stamped.helix_turns,
            helix_hand=getattr(edit, 'helix_hand', None) or stamped.helix_hand,
            helix_end_radius=getattr(edit, 'helix_end_radius', None)
            or stamped.helix_end_radius,
            polyline_points=getattr(edit, 'polyline_points', None)
            or stamped.polyline_points,
            has_twist_law=stamped.has_twist_law,
        )
    return edit


def mirror_edit_from_feature(feature) -> MirrorEdit:
    """What the dialog should show, from the built feature's stamps."""
    params = getattr(feature, 'params', None) or {}
    return MirrorEdit(
        name=str(getattr(feature, 'name', '') or ''),
        feature=_pattern_seed_from_params(params),
        plane=_mirror_plane_from_params(params),
    )


def mirror_edit_from_source(source: str, feature_name: str, feature=None,
                              *, live=()
                              ) -> 'MirrorEdit | Refusal':
    """Read the named ``part.mirror`` call."""
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    found = _find_mirror_call(tree, feature_name, live)
    if isinstance(found, Refusal):
        if feature is not None and editable_kind(feature) == 'mirror':
            return mirror_edit_from_feature(feature)
        return found
    _name, call = found
    edit = _mirror_edit_from_call(call, feature_name)
    if feature is not None and editable_kind(feature) == 'mirror':
        stamped = mirror_edit_from_feature(feature)
        edit = MirrorEdit(
            name=feature_name,
            feature=edit.feature or stamped.feature,
            plane=edit.plane or stamped.plane,
        )
    return edit


def pattern_linear_edit_from_feature(feature, *, unit: str = 'mm'
                                    ) -> PatternLinearEdit:
    """What the dialog should show, from the built feature's stamps."""
    params = getattr(feature, 'params', None) or {}
    spacing = None
    si = params.get('spacing_si')
    if si is not None:
        spacing = _si_to_unit(float(si), unit)
    count = params.get('count')
    try:
        count = int(count) if count is not None else None
    except (TypeError, ValueError):
        count = None
    return PatternLinearEdit(
        name=str(getattr(feature, 'name', '') or ''),
        spacing=spacing,
        feature=_pattern_seed_from_params(params),
        direction=_pattern_direction_from_params(params),
        count=count,
    )


def pattern_linear_edit_from_source(
        source: str, feature_name: str, feature=None, *, unit: str = 'mm',
        live=()
        ) -> 'PatternLinearEdit | Refusal':
    """Read the named ``part.pattern_linear`` call."""
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    found = _find_pattern_linear_call(tree, feature_name, live)
    if isinstance(found, Refusal):
        if feature is not None and editable_kind(feature) == 'pattern_linear':
            return pattern_linear_edit_from_feature(feature, unit=unit)
        return found
    _name, call = found
    file_unit = unit or _file_unit(tree)
    edit = _pattern_linear_edit_from_call(call, feature_name)
    if feature is not None and editable_kind(feature) == 'pattern_linear':
        stamped = pattern_linear_edit_from_feature(feature, unit=file_unit)
        edit = PatternLinearEdit(
            name=feature_name,
            spacing=edit.spacing if edit.spacing is not None
            else stamped.spacing,
            feature=edit.feature or stamped.feature,
            direction=edit.direction or stamped.direction,
            count=edit.count if edit.count is not None else stamped.count,
        )
    return edit


def pattern_circular_edit_from_feature(
        feature, *, unit: str = 'degree') -> PatternCircularEdit:
    """What the dialog should show, from the built feature's stamps."""
    params = getattr(feature, 'params', None) or {}
    count = params.get('count')
    try:
        count = int(count) if count is not None else None
    except (TypeError, ValueError):
        count = None
    angle = None
    file_unit = _angle_unit(unit) or 'degree'
    if params.get('angle_rad') is not None:
        angle = _si_angle_to_unit(float(params['angle_rad']), file_unit)
    return PatternCircularEdit(
        name=str(getattr(feature, 'name', '') or ''),
        count=count,
        feature=_pattern_seed_from_params(params),
        axis=_pattern_axis_from_params(params),
        angle=angle,
        angle_unit=file_unit,
    )


def pattern_circular_edit_from_source(
        source: str, feature_name: str, feature=None, *, unit: str = 'degree',
        live=()
        ) -> 'PatternCircularEdit | Refusal':
    """Read the named ``part.pattern_circular`` call."""
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    found = _find_pattern_circular_call(tree, feature_name, live)
    if isinstance(found, Refusal):
        if feature is not None and editable_kind(feature) == 'pattern_circular':
            return pattern_circular_edit_from_feature(feature, unit=unit)
        return found
    _name, call = found
    file_unit = _angle_unit(unit) or _file_angle_unit(tree)
    edit = _pattern_circular_edit_from_call(call, feature_name, file_unit)
    if feature is not None and editable_kind(feature) == 'pattern_circular':
        stamped = pattern_circular_edit_from_feature(feature, unit=file_unit)
        edit = PatternCircularEdit(
            name=feature_name,
            count=edit.count if edit.count is not None else stamped.count,
            feature=edit.feature or stamped.feature,
            axis=edit.axis or stamped.axis,
            angle=edit.angle if edit.angle is not None else stamped.angle,
            angle_unit=edit.angle_unit or stamped.angle_unit,
        )
    return edit


def pattern_curve_edit_from_feature(feature) -> PatternCurveEdit:
    """What the dialog should show, from the built feature's stamps."""
    params = getattr(feature, 'params', None) or {}
    count = params.get('count')
    try:
        count = int(count) if count is not None else None
    except (TypeError, ValueError):
        count = None
    align = str(params.get('align') or 'none')
    return PatternCurveEdit(
        name=str(getattr(feature, 'name', '') or ''),
        count=count,
        align=align,
        feature=_pattern_seed_from_params(params),
        curve=_pattern_curve_from_params(params),
    )


def pattern_curve_edit_from_source(
        source: str, feature_name: str, feature=None, *, live=()
        ) -> 'PatternCurveEdit | Refusal':
    """Read the named ``part.pattern_curve`` call."""
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    found = _find_pattern_curve_call(tree, feature_name, live)
    if isinstance(found, Refusal):
        if feature is not None and editable_kind(feature) == 'pattern_curve':
            return pattern_curve_edit_from_feature(feature)
        return found
    _name, call = found
    edit = _pattern_curve_edit_from_call(call, feature_name)
    if feature is not None and editable_kind(feature) == 'pattern_curve':
        stamped = pattern_curve_edit_from_feature(feature)
        edit = PatternCurveEdit(
            name=feature_name,
            count=edit.count if edit.count is not None else stamped.count,
            align=edit.align or stamped.align,
            feature=edit.feature or stamped.feature,
            curve=edit.curve or stamped.curve,
        )
    return edit


def pattern_sketch_edit_from_feature(feature) -> PatternSketchEdit:
    """What the dialog should show, from the built feature's stamps."""
    params = getattr(feature, 'params', None) or {}
    count = params.get('count')
    try:
        count = int(count) if count is not None else None
    except (TypeError, ValueError):
        count = None
    return PatternSketchEdit(
        name=str(getattr(feature, 'name', '') or ''),
        count=count,
        feature=_pattern_seed_from_params(params),
        sketch=_pattern_sketch_from_params(params),
    )


def pattern_sketch_edit_from_source(
        source: str, feature_name: str, feature=None, *, live=()
        ) -> 'PatternSketchEdit | Refusal':
    """Read the named ``part.pattern_sketch`` call."""
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    found = _find_pattern_sketch_call(tree, feature_name, live)
    if isinstance(found, Refusal):
        if feature is not None and editable_kind(feature) == 'pattern_sketch':
            return pattern_sketch_edit_from_feature(feature)
        return found
    _name, call = found
    edit = _pattern_sketch_edit_from_call(call, feature_name)
    if feature is not None and editable_kind(feature) == 'pattern_sketch':
        stamped = pattern_sketch_edit_from_feature(feature)
        edit = PatternSketchEdit(
            name=feature_name,
            count=edit.count if edit.count is not None else stamped.count,
            feature=edit.feature or stamped.feature,
            sketch=edit.sketch or stamped.sketch,
        )
    return edit


def pattern_fill_edit_from_feature(feature, *, unit: str = 'mm'
                                   ) -> PatternFillEdit:
    """What the dialog should show, from the built feature's stamps."""
    params = getattr(feature, 'params', None) or {}
    spacing = None
    si = params.get('spacing_si')
    if si is not None:
        spacing = _si_to_unit(float(si), unit)
    count = params.get('count')
    try:
        count = int(count) if count is not None else None
    except (TypeError, ValueError):
        count = None
    return PatternFillEdit(
        name=str(getattr(feature, 'name', '') or ''),
        spacing=spacing,
        feature=_pattern_seed_from_params(params),
        sketch=_pattern_sketch_from_params(params),
        count=count,
    )


def pattern_fill_edit_from_source(
        source: str, feature_name: str, feature=None, *, unit: str = 'mm',
        live=()
        ) -> 'PatternFillEdit | Refusal':
    """Read the named ``part.pattern_fill`` call."""
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    found = _find_pattern_fill_call(tree, feature_name, live)
    if isinstance(found, Refusal):
        if feature is not None and editable_kind(feature) == 'pattern_fill':
            return pattern_fill_edit_from_feature(feature, unit=unit)
        return found
    _name, call = found
    file_unit = unit or _file_unit(tree)
    edit = _pattern_fill_edit_from_call(call, feature_name)
    if feature is not None and editable_kind(feature) == 'pattern_fill':
        stamped = pattern_fill_edit_from_feature(feature, unit=file_unit)
        edit = PatternFillEdit(
            name=feature_name,
            spacing=edit.spacing if edit.spacing is not None
            else stamped.spacing,
            feature=edit.feature or stamped.feature,
            sketch=edit.sketch or stamped.sketch,
            count=edit.count if edit.count is not None else stamped.count,
        )
    return edit


def edit_from_source(source: str, feature_name: str, feature=None,
                     *, unit: str = 'mm', live=()
                     ) -> 'HoleEdit | ExtrudeEdit | FilletEdit | RevolveEdit | ChamferEdit | LoftEdit | DraftEdit | ShellEdit | SweepEdit | MirrorEdit | PatternLinearEdit | PatternCircularEdit | PatternCurveEdit | PatternSketchEdit | PatternFillEdit | Refusal':
    """The record the dialog should open on, or why it cannot."""
    kind = editable_kind(feature) if feature is not None else None
    if kind == 'hole':
        return hole_edit_from_source(
            source, feature_name, feature, unit=unit, live=live)
    if kind == 'extrude':
        return extrude_edit_from_source(
            source, feature_name, feature, unit=unit, live=live)
    if kind == 'fillet':
        return fillet_edit_from_source(
            source, feature_name, feature, unit=unit, live=live)
    if kind == 'revolve':
        return revolve_edit_from_source(
            source, feature_name, feature, unit=unit, live=live)
    if kind == 'chamfer':
        return chamfer_edit_from_source(
            source, feature_name, feature, unit=unit, live=live)
    if kind == 'loft':
        return loft_edit_from_source(source, feature_name, feature, live=live)
    if kind == 'draft':
        return draft_edit_from_source(source, feature_name, feature, live=live)
    if kind == 'shell':
        return shell_edit_from_source(
            source, feature_name, feature, unit=unit, live=live)
    if kind == 'thicken':
        return thicken_edit_from_source(
            source, feature_name, feature, unit=unit, live=live)
    if kind == 'offset_face':
        return offset_face_edit_from_source(
            source, feature_name, feature, unit=unit, live=live)
    if kind == 'delete_face':
        return delete_face_edit_from_source(
            source, feature_name, feature, live=live)
    if kind == 'sweep':
        return sweep_edit_from_source(
            source, feature_name, feature, unit=unit, live=live)
    if kind == 'mirror':
        return mirror_edit_from_source(source, feature_name, feature, live=live)
    if kind == 'pattern_linear':
        return pattern_linear_edit_from_source(
            source, feature_name, feature, unit=unit, live=live)
    if kind == 'pattern_circular':
        return pattern_circular_edit_from_source(
            source, feature_name, feature, live=live)
    if kind == 'pattern_curve':
        return pattern_curve_edit_from_source(
            source, feature_name, feature, live=live)
    if kind == 'pattern_sketch':
        return pattern_sketch_edit_from_source(
            source, feature_name, feature, live=live)
    if kind == 'pattern_fill':
        return pattern_fill_edit_from_source(
            source, feature_name, feature, unit=unit, live=live)
    if kind == 'rib':
        return rib_edit_from_source(
            source, feature_name, feature, unit=unit, live=live)
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    hole = _find_hole_call(tree, feature_name, live)
    if not isinstance(hole, Refusal):
        return hole_edit_from_source(
            source, feature_name, feature, unit=unit, live=live)
    extrude = _find_extrude_call(tree, feature_name, live)
    if not isinstance(extrude, Refusal):
        return extrude_edit_from_source(
            source, feature_name, feature, unit=unit, live=live)
    fillet = _find_fillet_call(tree, feature_name, live)
    if not isinstance(fillet, Refusal):
        return fillet_edit_from_source(
            source, feature_name, feature, unit=unit, live=live)
    chamfer = _find_chamfer_call(tree, feature_name, live)
    if not isinstance(chamfer, Refusal):
        return chamfer_edit_from_source(
            source, feature_name, feature, unit=unit, live=live)
    loft = _find_loft_call(tree, feature_name, live)
    if not isinstance(loft, Refusal):
        return loft_edit_from_source(source, feature_name, feature, live=live)
    draft = _find_draft_call(tree, feature_name, live)
    if not isinstance(draft, Refusal):
        return draft_edit_from_source(source, feature_name, feature, live=live)
    shell = _find_shell_call(tree, feature_name, live)
    if not isinstance(shell, Refusal):
        return shell_edit_from_source(
            source, feature_name, feature, unit=unit, live=live)
    sweep = _find_sweep_call(tree, feature_name, live)
    if not isinstance(sweep, Refusal):
        return sweep_edit_from_source(
            source, feature_name, feature, unit=unit, live=live)
    mirror = _find_mirror_call(tree, feature_name, live)
    if not isinstance(mirror, Refusal):
        return mirror_edit_from_source(source, feature_name, feature, live=live)
    linear = _find_pattern_linear_call(tree, feature_name, live)
    if not isinstance(linear, Refusal):
        return pattern_linear_edit_from_source(
            source, feature_name, feature, unit=unit, live=live)
    circular = _find_pattern_circular_call(tree, feature_name, live)
    if not isinstance(circular, Refusal):
        return pattern_circular_edit_from_source(
            source, feature_name, feature, live=live)
    curve = _find_pattern_curve_call(tree, feature_name, live)
    if not isinstance(curve, Refusal):
        return pattern_curve_edit_from_source(
            source, feature_name, feature, live=live)
    sketch_pat = _find_pattern_sketch_call(tree, feature_name, live)
    if not isinstance(sketch_pat, Refusal):
        return pattern_sketch_edit_from_source(
            source, feature_name, feature, live=live)
    fill = _find_pattern_fill_call(tree, feature_name, live)
    if not isinstance(fill, Refusal):
        return pattern_fill_edit_from_source(
            source, feature_name, feature, unit=unit, live=live)
    rib = _find_rib_call(tree, feature_name, live)
    if not isinstance(rib, Refusal):
        return rib_edit_from_source(
            source, feature_name, feature, unit=unit, live=live)
    return revolve_edit_from_source(
        source, feature_name, feature, unit=unit, live=live)


def apply_edit(source: str, edit, *, unit: str = '', live=()
               ) -> 'SourceEdit | Refusal':
    """Rewrite ``edit.name``'s call, or say why not."""
    if isinstance(edit, ExtrudeEdit):
        return _apply_extrude_edit(source, edit, unit=unit, live=live)
    if isinstance(edit, FilletEdit):
        return _apply_fillet_edit(source, edit, unit=unit, live=live)
    if isinstance(edit, RevolveEdit):
        return _apply_revolve_edit(source, edit, unit=unit, live=live)
    if isinstance(edit, ChamferEdit):
        return _apply_chamfer_edit(source, edit, unit=unit, live=live)
    if isinstance(edit, LoftEdit):
        return _apply_loft_edit(source, edit, live=live)
    if isinstance(edit, DraftEdit):
        return _apply_draft_edit(source, edit, unit=unit, live=live)
    if isinstance(edit, ShellEdit):
        return _apply_shell_edit(source, edit, unit=unit, live=live)
    if isinstance(edit, ThickenEdit):
        return _apply_thicken_edit(source, edit, unit=unit, live=live)
    if isinstance(edit, OffsetFaceEdit):
        return _apply_offset_face_edit(source, edit, unit=unit, live=live)
    if isinstance(edit, DeleteFaceEdit):
        return _apply_delete_face_edit(source, edit, live=live)
    if isinstance(edit, SweepEdit):
        return _apply_sweep_edit(source, edit, unit=unit, live=live)
    if isinstance(edit, MirrorEdit):
        return _apply_mirror_edit(source, edit, live=live)
    if isinstance(edit, PatternLinearEdit):
        return _apply_pattern_linear_edit(source, edit, unit=unit, live=live)
    if isinstance(edit, PatternCircularEdit):
        return _apply_pattern_circular_edit(source, edit, live=live)
    if isinstance(edit, PatternCurveEdit):
        return _apply_pattern_curve_edit(source, edit, live=live)
    if isinstance(edit, PatternSketchEdit):
        return _apply_pattern_sketch_edit(source, edit, live=live)
    if isinstance(edit, PatternFillEdit):
        return _apply_pattern_fill_edit(source, edit, unit=unit, live=live)
    if isinstance(edit, RibEdit):
        return _apply_rib_edit(source, edit, unit=unit, live=live)
    if edit is None or not getattr(edit, 'name', ''):
        return Refusal(
            'No feature to edit.',
            'Select a hole, extrude, fillet, revolve, chamfer, loft, '
            'draft, shell, thicken, offset face, delete face, sweep, '
            'mirror, pattern, or rib in the feature tree, then Edit Feature.')

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    found = _find_hole_call(tree, edit.name, live)
    if isinstance(found, Refusal):
        return found
    _name, call = found
    file_unit = unit or _file_unit(tree)

    if not edit.through and edit.depth is None:
        return Refusal(
            f'{edit.name} is blind and has no depth.',
            f'Give it a depth in {file_unit}.')

    try:
        hand = normalize_thread_hand(edit.hand)
    except ValueError as exc:
        return Refusal(str(exc), 'Use hand=\'right\' or hand=\'left\'.')

    spans: list[_Span] = []
    for arg, value, expect in (
            ('kind', repr(edit.kind), str),
            ('size', repr(edit.size), str),
            ('through', repr(edit.through), bool),
            ('hand', repr(hand), str),
    ):
        kw = _keyword(call, arg)
        if kw is None:
            continue
        if not _is_const(kw.value, expect):
            return Refusal(
                f"{edit.name}'s {arg}= is computed, not a literal: "
                f'{ast.get_source_segment(source, kw.value)}.',
                f'Replace it with a {expect.__name__} and edit again.')
        spans.append(_Span.over(kw.value, value))

    lh_kw = _keyword(call, 'left_handed')
    if lh_kw is not None and _keyword(call, 'hand') is None:
        if not _is_const(lh_kw.value, bool):
            return Refusal(
                f"{edit.name}'s left_handed= is computed, not a literal: "
                f'{ast.get_source_segment(source, lh_kw.value)}.',
                'Replace it with True or False and edit again.')
        spans.append(_Span.over(lh_kw.value, repr(hand == 'left')))

    insert: list[str] = []
    for arg, value in (
            ('kind', repr(edit.kind)),
            ('size', repr(edit.size)),
            ('through', repr(edit.through)),
    ):
        if _keyword(call, arg) is None:
            insert.append(f'{arg}={value}')
    if _keyword(call, 'hand') is None and _keyword(call, 'left_handed') is None:
        if edit.kind == 'tapped' or hand == 'left':
            insert.append(f'hand={hand!r}')

    depth_kw = _keyword(call, 'depth')
    if not edit.through and edit.depth is not None:
        depth_unit = file_unit
        if depth_kw is not None:
            depth_unit = _unit_of(depth_kw.value) or file_unit
            if _length_magnitude(depth_kw.value) is None:
                return Refusal(
                    f"{edit.name}'s depth= is computed, not a length: "
                    f'{ast.get_source_segment(source, depth_kw.value)}.',
                    'Replace it with a number and a unit and edit again.')
            spans.append(_Span.over(
                depth_kw.value,
                f'{format_magnitude(edit.depth)} * {depth_unit}'))
        else:
            insert.append(
                f'depth={format_magnitude(edit.depth)} * {file_unit}')

    fit_kw = _keyword(call, 'fit')
    if fit_kw is not None and not _is_const(fit_kw.value, str):
        return Refusal(
            f"{edit.name}'s fit= is computed, not a literal: "
            f'{ast.get_source_segment(source, fit_kw.value)}.',
            'Replace it with a string and edit again.')
    written_fit = _fit_to_write(edit, explicit=fit_kw is not None)
    if isinstance(written_fit, Refusal):
        return written_fit
    if fit_kw is not None:
        if written_fit is None:
            spans.append(_drop_keyword(source, fit_kw))
        else:
            spans.append(_Span.over(fit_kw.value, repr(written_fit)))
    elif written_fit is not None:
        insert.append(f'fit={written_fit!r}')

    center_kw = _keyword(call, 'center')
    if getattr(edit, 'center', None) is not None and center_kw is not None:
        current = _center_from_call(call)
        if current is None:
            return Refusal(
                f"{edit.name}'s center= is computed, not a length pair: "
                f'{ast.get_source_segment(source, center_kw.value)}.',
                'Replace it with two lengths and edit again.')
        u, v = edit.center
        if abs(current[0] - u) > 1e-9 or abs(current[1] - v) > 1e-9:
            unit_name = _unit_of(center_kw.value.elts[0]) or file_unit
            spans.append(_Span.over(
                center_kw.value,
                f'({format_magnitude(u)} * {unit_name}, '
                f'{format_magnitude(v)} * {unit_name})'))

    if _keyword(call, 'name') is None:
        insert.append(f'name={edit.name!r}')

    if insert:
        spans.append(_insert_keywords(source, call, insert))

    text = _apply(source, spans)
    if source.endswith('\n') and not text.endswith('\n'):
        text += '\n'
    ast.parse(text)
    return SourceEdit(
        text=text,
        call_line=call.lineno,
        summary=f"Edited {edit.name}: {edit.kind} {edit.size}"
                + ('' if edit.through else f' × {format_magnitude(edit.depth)} {file_unit}'),
    )


def _apply_extrude_edit(source: str, edit: ExtrudeEdit, *, unit: str = '',
                           live=()
                           ) -> 'SourceEdit | Refusal':
    """Rewrite ``edit.name``'s ``part.extrude`` / ``cut_extrude`` depth."""
    if not edit.name:
        return Refusal(
            'No feature to edit.',
            'Select an extrude in the feature tree, then Edit Feature.')

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    found = _find_extrude_call(tree, edit.name, live)
    if isinstance(found, Refusal):
        return found
    _name, call_kind, call = found
    two_sided = _refuse_two_sided_extrude_call(call, edit.name)
    if two_sided is not None:
        return two_sided
    file_unit = unit or _file_unit(tree)

    if edit.depth is None or float(edit.depth) <= 0.0:
        return Refusal(
            f'{edit.name} has no depth.',
            f'Give it a depth in {file_unit}.')

    kw_name = edit.length_keyword if edit.length_keyword in (
        'depth', 'length') else 'depth'
    depth_kw = _keyword(call, kw_name)
    if depth_kw is None and kw_name != 'depth':
        depth_kw = _keyword(call, 'depth')
        if depth_kw is not None:
            kw_name = 'depth'
    if depth_kw is None:
        depth_kw = _keyword(call, 'length')
        if depth_kw is not None:
            kw_name = 'length'

    spans: list[_Span] = []
    insert: list[str] = []
    depth_text = f'{format_magnitude(edit.depth)} * {file_unit}'

    if depth_kw is not None:
        depth_unit = _unit_of(depth_kw.value) or file_unit
        if _length_magnitude(depth_kw.value) is None:
            return Refusal(
                f"{edit.name}'s {kw_name}= is computed, not a length: "
                f'{ast.get_source_segment(source, depth_kw.value)}.',
                'Replace it with a number and a unit and edit again.')
        depth_text = f'{format_magnitude(edit.depth)} * {depth_unit}'
        spans.append(_Span.over(depth_kw.value, depth_text))
    elif len(call.args) >= 2:
        arg = call.args[1]
        if _length_magnitude(arg) is None:
            return Refusal(
                f"{edit.name}'s depth is computed, not a length: "
                f'{ast.get_source_segment(source, arg)}.',
                'Replace it with a number and a unit and edit again.')
        depth_unit = _unit_of(arg) or file_unit
        depth_text = f'{format_magnitude(edit.depth)} * {depth_unit}'
        spans.append(_Span.over(arg, depth_text))
    else:
        insert.append(f'depth={depth_text}')

    if insert:
        spans.append(_insert_keywords(source, call, insert))

    text = _apply(source, spans)
    if source.endswith('\n') and not text.endswith('\n'):
        text += '\n'
    ast.parse(text)
    return SourceEdit(
        text=text,
        call_line=call.lineno,
        summary=f"Edited {edit.name}: {call_kind} "
                f'{format_magnitude(edit.depth)} {file_unit}',
    )


def _numbers_close(left, right) -> bool:
    if left is None or right is None:
        return False
    return abs(float(left) - float(right)) <= 1e-9 * max(1.0, abs(float(right)))


def _plain_magnitude_node(node):
    """The numeric constant inside ``N * unit``, or a bare number."""
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) \
            and not isinstance(node.value, bool):
        return node
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mult):
        for side in (node.left, node.right):
            found = _plain_magnitude_node(side)
            if found is not None:
                return found
    return None


def _size_was_edited(node, new_value, changed_flag: bool) -> bool:
    """True when a plain number moved, or the dialog field was edited."""
    if changed_flag:
        return True
    if node is None:
        return False
    parsed = _length_magnitude(node)
    if parsed is None:
        return False
    return not _numbers_close(parsed, new_value)


def _fillet_radius_literal(r0, r1, unit: str) -> str:
    """``N * unit`` or ``(N * unit, M * unit)`` for a two-radius pair."""
    start = f'{format_magnitude(r0)} * {unit}'
    if r1 is None or _numbers_close(r0, r1):
        return start
    return f'({start}, {format_magnitude(r1)} * {unit})'


def _two_radius_pair(node):
    """``(r0, r1)`` from ``(1.0 * mm, 3.0 * mm)``, else ``None``."""
    if not isinstance(node, ast.Tuple) or len(node.elts) != 2:
        return None
    start = _length_magnitude(node.elts[0])
    end = _length_magnitude(node.elts[1])
    if start is None or end is None:
        return None
    return (start, end)


def _rewrite_fillet_radius(source, node, r0, r1, *, label, start_changed,
                           end_changed, file_unit: str):
    """Rewrite a constant radius or a two-radius 2-tuple.

    A pair whose ends stay equal collapses to today's constant form.
    A computed expression stays verbatim when the user did not edit
    either field, and is refused when they did.
    """
    if node is None or r0 is None:
        return []
    want_pair = r1 is not None and not _numbers_close(r0, r1)
    pair = _two_radius_pair(node)
    changed = bool(start_changed or end_changed)
    if pair is not None:
        old0, old1 = pair
        plain = (
            _plain_magnitude_node(node.elts[0]) is not None
            and _plain_magnitude_node(node.elts[1]) is not None
        )
        same = (
            _numbers_close(old0, r0)
            and (
                (want_pair and _numbers_close(old1, r1))
                or (not want_pair and _numbers_close(old0, old1))
            )
        )
        if same and not changed:
            return []
        if not plain:
            if changed:
                segment = ast.get_source_segment(source, node) or ''
                return Refusal(
                    f'{label} is computed, not a length: {segment}.',
                    'Replace it with a number and a unit and edit again.')
            return []
        unit = (
            _unit_of(node.elts[0])
            or _unit_of(node.elts[1])
            or file_unit
        )
        return [_Span.over(
            node, _fillet_radius_literal(r0, r1 if want_pair else None, unit))]
    if not want_pair:
        return _rewrite_plain_size(
            source, node, r0, label=label,
            changed=_size_was_edited(node, r0, start_changed),
        )
    plain = _plain_magnitude_node(node)
    if plain is None:
        if changed:
            segment = ast.get_source_segment(source, node) or ''
            return Refusal(
                f'{label} is computed, not a length: {segment}.',
                'Replace it with a number and a unit and edit again.')
        return []
    unit = _unit_of(node) or file_unit
    return [_Span.over(node, _fillet_radius_literal(r0, r1, unit))]


def _rewrite_plain_size(source, node, new_value, *, label, changed):
    """Replace a plain magnitude, keep an untouched expression, or refuse.

    An expression such as ``w/4`` stays verbatim when the user did not
    edit that field. Editing it, when it is not ``N * unit``, refuses
    rather than flattening the expression to a float.
    """
    if node is None or new_value is None:
        return []
    plain = _plain_magnitude_node(node)
    parsed = _length_magnitude(node)
    if plain is not None and _numbers_close(parsed, new_value):
        return []
    if plain is None:
        if changed:
            segment = ast.get_source_segment(source, node) or ''
            return Refusal(
                f"{label} is computed, not a length: {segment}.",
                'Replace it with a number and a unit and edit again.')
        return []
    return [_Span.over(plain, format_magnitude(new_value))]


def _drop_keyword_span(source: str, kw) -> Optional[_Span]:
    """Remove ``kw`` and the comma that introduces it."""
    if kw is None:
        return None
    lines = source.splitlines()
    line_no = kw.lineno
    col = kw.col_offset
    line = lines[line_no - 1] if line_no <= len(lines) else ''
    i = col - 1
    while i >= 0 and line[i] in ' \t':
        i -= 1
    if i >= 0 and line[i] == ',':
        return _Span(line_no, i, kw.end_lineno, kw.end_col_offset, '')
    if line_no > 1:
        prev = lines[line_no - 2]
        j = len(prev.rstrip('\r\n')) - 1
        while j >= 0 and prev[j] in ' \t':
            j -= 1
        if j >= 0 and prev[j] == ',':
            return _Span(line_no - 1, j, kw.end_lineno, kw.end_col_offset, '')
    return _Span.over(kw, '')


def _chamfer_mode_spans(source: str, call, edit: ChamferEdit, file_unit: str):
    """Rewrite distance, distance2, angle, and flip. Leave every other token.

    A size that is not ``N * unit`` stays as source text when the user
    did not change it, and is refused when they did.
    """
    spans: list[_Span] = []
    insert: list[str] = []
    distance_node = _keyword_value(call, 'distance')
    if distance_node is None and len(call.args) >= 2:
        distance_node = call.args[1]
    rewritten = _rewrite_plain_size(
        source, distance_node, edit.distance,
        label=f"{edit.name}'s distance=",
        changed=_size_was_edited(
            distance_node, edit.distance, bool(edit.distance_changed)),
    )
    if isinstance(rewritten, Refusal):
        return rewritten
    spans.extend(rewritten)

    want_distance2 = edit.mode == 'distance-distance'
    want_angle = edit.mode == 'distance-angle'
    want_flip = bool(edit.flip) and edit.mode != 'equal'

    def _keep_or_drop(name, wanted, new_value, unit_name, changed):
        kw = _keyword(call, name)
        if not wanted:
            dropped = _drop_keyword_span(source, kw)
            if dropped is not None:
                spans.append(dropped)
            return None
        if kw is None:
            if new_value is None:
                return None
            text = f'{name}={format_magnitude(new_value)} * {unit_name}'
            insert.append(text)
            return None
        return _rewrite_plain_size(
            source, kw.value, new_value, label=f"{edit.name}'s {name}=",
            changed=_size_was_edited(kw.value, new_value, changed),
        )

    second_changed = bool(edit.second_changed)
    for result in (
        _keep_or_drop(
            'distance2', want_distance2, edit.distance2, file_unit,
            second_changed),
        _keep_or_drop(
            'angle', want_angle, edit.angle, 'degree', second_changed),
    ):
        if isinstance(result, Refusal):
            return result
        if result:
            spans.extend(result)

    flip_kw = _keyword(call, 'flip')
    if want_flip:
        if flip_kw is None:
            insert.append('flip=True')
        elif not (isinstance(flip_kw.value, ast.Constant)
                  and flip_kw.value.value is True):
            spans.append(_Span.over(flip_kw.value, 'True'))
    else:
        dropped = _drop_keyword_span(source, flip_kw)
        if dropped is not None:
            spans.append(dropped)
    if insert:
        spans.append(_insert_keywords(source, call, insert))
    return spans


def _apply_fillet_edit(source: str, edit: FilletEdit, *, unit: str = '',
                       live=()
                       ) -> 'SourceEdit | Refusal':
    """Rewrite ``edit.name``'s ``part.fillet`` radius. A bare call stays bare."""
    if not edit.name:
        return Refusal(
            'No feature to edit.',
            'Select a fillet in the feature tree, then Edit Feature.')

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    found = _find_fillet_call(tree, edit.name, live)
    if isinstance(found, Refusal):
        return found
    _name, call = found
    file_unit = unit or _file_unit(tree)

    if (
        edit.radius is None
        or not math.isfinite(float(edit.radius))
        or float(edit.radius) <= 0.0
    ):
        return Refusal(
            f'{edit.name} has no radius.',
            f'Give it a radius in {file_unit}.')

    radius_end = getattr(edit, 'radius_end', None)
    if radius_end is not None and (
        not math.isfinite(float(radius_end)) or float(radius_end) <= 0.0
    ):
        return Refusal(
            f'{edit.name} has no end radius.',
            f'Give it an end radius in {file_unit}.')
    want_end = (
        radius_end is not None
        and not _numbers_close(edit.radius, radius_end)
    )

    # Edge and set membership wait for the post-#2629 rebase. This
    # path rewrites a radius, or refuses one, and leaves every other
    # token in the call where it is.
    radius_kw = _keyword(call, 'radius')
    spans: list[_Span] = []
    insert: list[str] = []
    radius_text = _fillet_radius_literal(
        edit.radius, radius_end if want_end else None, file_unit)
    sets_kw = _keyword(call, 'sets')
    groups = _fillet_group_nodes(call)
    radius_changed = bool(getattr(edit, 'radius_changed', False))
    end_changed = bool(getattr(edit, 'radius_end_changed', False))

    if len(groups) >= 2 and (radius_changed or end_changed):
        return Refusal(
            f'{edit.name} has more than one radius.',
            'Change each one in its sets= entry in the file.')

    if len(groups) == 1:
        # One set takes the dialog radius, including a raw tuple
        # ``(2.0 * mm, edges)`` whose call has no ``radius=`` keyword
        # and whose parsed set radius may be None. A two-radius pair
        # does not go inside sets=.
        if want_end or end_changed:
            return Refusal(
                f'{edit.name} has a radius set, not a two-radius law.',
                'A two-radius pair applies to one named edge, not to a set.')
        rewritten = _rewrite_plain_size(
            source, groups[0].elts[0], edit.radius,
            label=f"{edit.name}'s set radius",
            changed=_size_was_edited(
                groups[0].elts[0], edit.radius, radius_changed),
        )
        if isinstance(rewritten, Refusal):
            return rewritten
        spans.extend(rewritten)
    elif radius_kw is not None:
        rewritten = _rewrite_fillet_radius(
            source, radius_kw.value, edit.radius,
            radius_end if want_end else None,
            label=f"{edit.name}'s radius=",
            start_changed=radius_changed,
            end_changed=end_changed,
            file_unit=file_unit,
        )
        if isinstance(rewritten, Refusal):
            return rewritten
        spans.extend(rewritten)
    elif len(call.args) >= 2 and sets_kw is None:
        rewritten = _rewrite_fillet_radius(
            source, call.args[1], edit.radius,
            radius_end if want_end else None,
            label=f"{edit.name}'s radius",
            start_changed=radius_changed,
            end_changed=end_changed,
            file_unit=file_unit,
        )
        if isinstance(rewritten, Refusal):
            return rewritten
        spans.extend(rewritten)
    elif sets_kw is None:
        insert.append(f'radius={radius_text}')

    dropped_chain = False
    if want_end:
        # A two-radius pair cannot travel with tangent_chain=. Drop
        # a stored key rather than write a call the kernel refuses.
        # Kernel #3001 N1: say so in the SourceEdit summary.
        dropped = _drop_keyword_span(source, _keyword(call, 'tangent_chain'))
        if dropped is not None:
            spans.append(dropped)
            dropped_chain = True
        if getattr(edit, 'chain_changed', False) and edit.tangent_chain:
            return Refusal(
                f'{edit.name} cannot combine a two-radius pair '
                'with tangent_chain=.',
                'Clear the end radius, or leave the tangent-chain '
                'checkbox unchecked.')
    elif getattr(edit, 'chain_changed', False) and edit.tangent_chain is not None:
        chain_kw = _keyword(call, 'tangent_chain')
        chain_text = 'True' if edit.tangent_chain else 'False'
        if chain_kw is not None:
            spans.append(_Span.over(chain_kw.value, chain_text))
        else:
            insert.append(f'tangent_chain={chain_text}')

    if insert:
        spans.append(_insert_keywords(source, call, insert))

    text = _apply(source, spans)
    if source.endswith('\n') and not text.endswith('\n'):
        text += '\n'
    ast.parse(text)
    if want_end:
        summary = (
            f"Edited {edit.name}: fillet "
            f'{format_magnitude(edit.radius)} {file_unit} to '
            f'{format_magnitude(radius_end)} {file_unit}'
        )
        if dropped_chain:
            summary += ' (tangent chain is off)'
    else:
        summary = (
            f"Edited {edit.name}: fillet "
            f'{format_magnitude(edit.radius)} {file_unit}'
        )
    return SourceEdit(
        text=text,
        call_line=call.lineno,
        summary=summary,
    )


def revolve_edit_refusal(edit: RevolveEdit) -> Optional[str]:
    """Pinned dialog / rewrite refusal, or None when the values are legal."""
    if edit.angle2 is not None:
        try:
            angle2 = float(edit.angle2)
        except (TypeError, ValueError):
            return REVOLVE_ANGLE2_NOT_POSITIVE
        if not math.isfinite(angle2) or angle2 <= 0.0:
            return REVOLVE_ANGLE2_NOT_POSITIVE
        angle = edit.angle
        angle_deg = _revolve_to_degrees(angle, edit.angle_unit)
        if angle_deg is None:
            angle_deg = 360.0
        extra_deg = _revolve_to_degrees(angle2, edit.angle_unit)
        if extra_deg is None:
            return REVOLVE_ANGLE2_NOT_POSITIVE
        if angle_deg + extra_deg > 360.0 + 1e-12:
            return REVOLVE_SWEEP_TOO_LARGE
    if edit.thin is not None:
        try:
            thin = float(edit.thin)
        except (TypeError, ValueError):
            return REVOLVE_THIN_NOT_POSITIVE
        if not math.isfinite(thin) or thin <= 0.0:
            return REVOLVE_THIN_NOT_POSITIVE
    return None


def _revolve_to_degrees(value, unit: str) -> Optional[float]:
    """``angle`` / ``angle2`` magnitude in degrees, or None."""
    if value is None:
        return None
    try:
        magnitude = float(value)
    except (TypeError, ValueError):
        return None
    if (unit or 'degree') in ('radian', 'rad'):
        return magnitude * 180.0 / math.pi
    return magnitude


def _apply_revolve_edit(source: str, edit: RevolveEdit, *, unit: str = '',
                           live=()
                           ) -> 'SourceEdit | Refusal':
    """Rewrite ``edit.name``'s revolve angle / angle2 / thin and pin ``name=``."""
    if not edit.name:
        return Refusal(
            'No feature to edit.',
            'Select a revolve in the feature tree, then Edit Feature.')

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    found = _find_revolve_call(tree, edit.name, live)
    if isinstance(found, Refusal):
        return found
    _name, call_kind, call = found
    file_unit = (
        _angle_unit(unit)
        or _angle_unit(edit.angle_unit)
        or _file_angle_unit(tree)
    )
    length_unit = getattr(edit, 'thin_unit', '') or _file_unit(tree)

    if edit.angle is None or float(edit.angle) <= 0.0:
        return Refusal(
            f'{edit.name} has no angle.',
            f'Give it an angle in {file_unit}.')

    refused = revolve_edit_refusal(edit)
    if refused:
        return Refusal(refused)

    angle_kw = _keyword(call, 'angle')
    spans: list[_Span] = []
    insert: list[str] = []
    angle_text = f'{format_magnitude(edit.angle)} * {file_unit}'

    if angle_kw is not None:
        if _length_magnitude(angle_kw.value) is None:
            return Refusal(
                f"{edit.name}'s angle= is computed, not an angle: "
                f'{ast.get_source_segment(source, angle_kw.value)}.',
                'Replace it with a number and a unit and edit again.')
        rewritten = _rewrite_plain_size(
            source, angle_kw.value, edit.angle,
            label=f"{edit.name}'s angle=",
            changed=not _numbers_close(
                _length_magnitude(angle_kw.value), edit.angle),
        )
        if isinstance(rewritten, Refusal):
            return rewritten
        spans.extend(rewritten)
    else:
        insert.append(f'angle={angle_text}')

    extra = _revolve_optional_quantity(
        source, call, 'angle2', edit.angle2, file_unit,
        label=f"{edit.name}'s angle2=",
        kind_word='angle',
        spans=spans, insert=insert)
    if isinstance(extra, Refusal):
        return extra
    extra = _revolve_optional_quantity(
        source, call, 'thin', edit.thin, length_unit,
        label=f"{edit.name}'s thin=",
        kind_word='length',
        spans=spans, insert=insert)
    if isinstance(extra, Refusal):
        return extra

    if _keyword(call, 'name') is None:
        insert.append(f'name={edit.name!r}')

    if insert:
        spans.append(_insert_keywords(source, call, insert))

    text = _apply(source, spans)
    if source.endswith('\n') and not text.endswith('\n'):
        text += '\n'
    ast.parse(text)
    summary = (
        f"Edited {edit.name}: {call_kind} "
        f'{format_magnitude(edit.angle)} {file_unit}'
    )
    if edit.angle2 is not None:
        summary += f', angle2 {format_magnitude(edit.angle2)} {file_unit}'
    if edit.thin is not None:
        summary += f', thin {format_magnitude(edit.thin)} {length_unit}'
    return SourceEdit(
        text=text,
        call_line=call.lineno,
        summary=summary,
    )


def _revolve_optional_quantity(source, call, name, value, file_unit, *,
                               label, kind_word, spans, insert):
    """Write or drop ``angle2=`` / ``thin=``. None means the box is off."""
    kw = _keyword(call, name)
    if value is None:
        dropped = _drop_keyword_span(source, kw)
        if dropped is not None:
            spans.append(dropped)
        return None
    text = f'{format_magnitude(value)} * {file_unit}'
    if kw is None:
        insert.append(f'{name}={text}')
        return None
    if _length_magnitude(kw.value) is None:
        return Refusal(
            f'{label} is computed, not {kind_word}: '
            f'{ast.get_source_segment(source, kw.value)}.',
            'Replace it with a number and a unit and edit again.')
    rewritten = _rewrite_plain_size(
        source, kw.value, value,
        label=label,
        changed=not _numbers_close(_length_magnitude(kw.value), value),
    )
    if isinstance(rewritten, Refusal):
        return rewritten
    spans.extend(rewritten)
    return None


def _apply_chamfer_edit(source: str, edit: ChamferEdit, *, unit: str = '',
                           live=()
                           ) -> 'SourceEdit | Refusal':
    """Rewrite ``edit.name``'s ``part.chamfer`` distance. A bare call stays bare."""
    if not edit.name:
        return Refusal(
            'No feature to edit.',
            'Select a chamfer in the feature tree, then Edit Feature.')

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    found = _find_chamfer_call(tree, edit.name, live)
    if isinstance(found, Refusal):
        return found
    _name, call = found
    file_unit = unit or _file_unit(tree)

    if edit.distance is None or float(edit.distance) <= 0.0:
        return Refusal(
            f'{edit.name} has no distance.',
            f'Give it a distance in {file_unit}.')

    if edit.mode:
        spans = _chamfer_mode_spans(source, call, edit, file_unit)
        if isinstance(spans, Refusal):
            return spans
        text = _apply(source, spans)
        if source.endswith('\n') and not text.endswith('\n'):
            text += '\n'
        ast.parse(text)
        return SourceEdit(
            text=text,
            call_line=call.lineno,
            summary=f"Edited {edit.name}: chamfer "
                    f'{format_magnitude(edit.distance)} {file_unit}',
        )

    distance_kw = _keyword(call, 'distance')
    spans: list[_Span] = []
    insert: list[str] = []
    distance_text = f'{format_magnitude(edit.distance)} * {file_unit}'

    if distance_kw is not None:
        rewritten = _rewrite_plain_size(
            source, distance_kw.value, edit.distance,
            label=f"{edit.name}'s distance=",
            changed=_size_was_edited(
            distance_kw.value, edit.distance, bool(edit.distance_changed)),
        )
        if isinstance(rewritten, Refusal):
            return rewritten
        spans.extend(rewritten)
    elif len(call.args) >= 2:
        arg = call.args[1]
        if _length_magnitude(arg) is None:
            return Refusal(
                f"{edit.name}'s distance is computed, not a length: "
                f'{ast.get_source_segment(source, arg)}.',
                'Replace it with a number and a unit and edit again.')
        distance_unit = _unit_of(arg) or file_unit
        distance_text = f'{format_magnitude(edit.distance)} * {distance_unit}'
        spans.append(_Span.over(arg, distance_text))
    else:
        insert.append(f'distance={distance_text}')

    if insert:
        spans.append(_insert_keywords(source, call, insert))

    text = _apply(source, spans)
    if source.endswith('\n') and not text.endswith('\n'):
        text += '\n'
    ast.parse(text)
    return SourceEdit(
        text=text,
        call_line=call.lineno,
        summary=f"Edited {edit.name}: chamfer "
                f'{format_magnitude(edit.distance)} {file_unit}',
    )


def _apply_loft_edit(source: str, edit: LoftEdit, *, live=()
                       ) -> 'SourceEdit | Refusal':
    """Rewrite sections and pin ``name=`` on ``part.loft`` / ``part.cut_loft``."""
    if not edit.name:
        return Refusal(
            'No feature to edit.',
            'Select a loft in the feature tree, then Edit Feature.')

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    found = _find_loft_call(tree, edit.name, live)
    if isinstance(found, Refusal):
        return found
    _name, call = found

    spans: list[_Span] = []
    insert: list[str] = []
    if edit.sketches:
        sketches = loft_section_names_or_refuse(
            edit.sketches, edit.name, _live_sketch_names(live) or None)
        if isinstance(sketches, Refusal):
            return sketches
    else:
        sketches = ()
    if sketches and sketches != _loft_sketch_names(call):
        rewritten = _loft_section_span(source, call, sketches)
        if rewritten is None:
            return Refusal(
                f'{edit.name} has no section arguments to rewrite.',
                'Name the start and end sketches in the call and edit again.')
        spans.append(rewritten)
    if _keyword(call, 'name') is None:
        insert.append(f'name={edit.name!r}')
    if insert:
        spans.append(_insert_keywords(source, call, insert))

    text = _apply(source, spans)
    if source.endswith('\n') and not text.endswith('\n'):
        text += '\n'
    ast.parse(text)
    kind = getattr(edit, 'call_kind', 'loft') or 'loft'
    label = 'cut loft' if kind == 'cut_loft' else 'loft'
    return SourceEdit(
        text=text,
        call_line=call.lineno,
        summary=f'Edited {edit.name}: {label}',
    )


def _loft_section_span(source: str, call, sketches: tuple) -> '_Span | None':
    """Replace the positional section args (or the ``[a, b]`` list).

    A string-constant section stays quoted. A bare name stays a name.
    Extra new sections follow the last original style.
    """
    args = list(call.args)
    if not args:
        return None
    if len(args) == 1 and isinstance(args[0], (ast.List, ast.Tuple)):
        nodes = list(args[0].elts)
        text = ', '.join(
            _loft_section_literal(source, nodes, index, name)
            for index, name in enumerate(sketches))
        return _Span.over(args[0], f'[{text}]')
    nodes = []
    for item in args:
        if isinstance(item, ast.Name) or (
                isinstance(item, ast.Constant)
                and isinstance(item.value, str)):
            nodes.append(item)
        else:
            break
    if not nodes:
        return None
    text = ', '.join(
        _loft_section_literal(source, nodes, index, name)
        for index, name in enumerate(sketches))
    first, last = nodes[0], nodes[-1]
    return _Span(
        first.lineno, first.col_offset,
        last.end_lineno, last.end_col_offset, text)


def _loft_section_literal(source: str, nodes: list, index: int, name: str
                          ) -> str:
    """Write ``name`` with the quote style of the matching original arg."""
    node = nodes[index] if index < len(nodes) else (nodes[-1] if nodes else None)
    if node is not None and isinstance(node, ast.Constant):
        raw = ast.get_source_segment(source, node) or ''
        quote = '"' if raw.startswith('"') else "'"
        return f'{quote}{name}{quote}'
    return name


def _apply_draft_edit(source: str, edit: DraftEdit, *, unit: str = '',
                         live=()
                         ) -> 'SourceEdit | Refusal':
    """Rewrite ``edit.name``'s ``part.draft`` angle and pin ``name=``."""
    if not edit.name:
        return Refusal(
            'No feature to edit.',
            'Select a draft in the feature tree, then Edit Feature.')

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    found = _find_draft_call(tree, edit.name, live)
    if isinstance(found, Refusal):
        return found
    _name, call = found
    file_unit = (
        _angle_unit(unit)
        or _angle_unit(edit.angle_unit)
        or _file_angle_unit(tree, source=source)
    )
    input_unit = edit.input_unit or file_unit

    if edit.angle is None or float(edit.angle) == 0.0:
        return Refusal(
            f'{edit.name} has no angle.',
            f'Give it a non-zero angle in {input_unit}.')
    if not math.isfinite(float(edit.angle)):
        return Refusal(
            f'{edit.name} has no angle.',
            f'Give it a non-zero angle in {input_unit}.')
    skip_angle = (
        bool(getattr(edit, 'angle_unchanged', False))
        or _same_converted(
            edit.source_magnitude, edit.source_unit,
            edit.angle, input_unit, source=source, as_unit='degree')
    )
    if not skip_angle and _angle_out_of_range(
            edit.angle, input_unit, source=source):
        return Refusal(
            f'{edit.name} angle is out of range.',
            'Draft angle must be inside ±90 degrees.')

    angle_kw = _keyword(call, 'angle')
    spans: list[_Span] = []
    insert: list[str] = []
    angle_text = None
    if not skip_angle:
        angle_text = _quantity_literal(edit.angle, input_unit, source=source)
        if isinstance(angle_text, Refusal):
            return angle_text
        emitted = _emitted_angle_magnitude(angle_text, input_unit)
        if (emitted is None or emitted == 0.0
                or _angle_out_of_range(emitted, input_unit, source=source)):
            return Refusal(
                f'{edit.name} angle is out of range.',
                'Draft angle must be inside ±90 degrees.')

    if skip_angle:
        pass
    elif angle_kw is not None:
        if _length_magnitude(angle_kw.value) is None:
            return Refusal(
                f"{edit.name}'s angle= is computed, not an angle: "
                f'{ast.get_source_segment(source, angle_kw.value)}.',
                'Replace it with a number and a unit and edit again.')
        spans.append(_Span.over(angle_kw.value, angle_text))
    elif len(call.args) >= 2:
        arg = call.args[1]
        if _length_magnitude(arg) is None:
            return Refusal(
                f"{edit.name}'s angle is computed, not an angle: "
                f'{ast.get_source_segment(source, arg)}.',
                'Replace it with a number and a unit and edit again.')
        spans.append(_Span.over(arg, angle_text))
    elif angle_text is not None:
        insert.append(f'angle={angle_text}')

    if _keyword(call, 'name') is None:
        insert.append(f'name={edit.name!r}')

    if insert:
        spans.append(_insert_keywords(source, call, insert))

    text = _apply(source, spans)
    if source.endswith('\n') and not text.endswith('\n'):
        text += '\n'
    finished = finish_candidate(
        source, text, call_line=call.lineno,
        summary=f"Edited {edit.name}: draft "
                f'{edit.angle} {input_unit}',
    )
    if isinstance(finished, Refusal):
        return finished
    return SourceEdit(
        text=finished.text,
        call_line=call.lineno,
        summary=finished.summary,
        base=source,
    )


def _apply_shell_edit(source: str, edit: ShellEdit, *, unit: str = '',
                         live=()
                         ) -> 'SourceEdit | Refusal':
    """Rewrite ``edit.name``'s ``part.shell`` thickness and pin ``name=``."""
    if not edit.name:
        return Refusal(
            'No feature to edit.',
            'Select a shell in the feature tree, then Edit Feature.')

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    found = _find_shell_call(tree, edit.name, live)
    if isinstance(found, Refusal):
        return found
    _name, call = found
    file_unit = unit or _file_unit(tree, source=source)
    input_unit = getattr(edit, 'input_unit', '') or file_unit

    if edit.thickness is None or float(edit.thickness) <= 0.0:
        return Refusal(
            f'{edit.name} has no thickness.',
            f'Give it a thickness in {input_unit}.')
    thickness_kw = _keyword(call, 'thickness')
    thickness_arg = None if thickness_kw is not None else (
        call.args[0] if call.args else None)
    thickness_node = (
        thickness_kw.value if thickness_kw is not None else thickness_arg)
    skip_thickness = _skip_quantity(
        edit, edit.thickness, input_unit, thickness_node, source,
        unchanged_attr='thickness_unchanged')
    thickness_text = None
    if not skip_thickness:
        overflow = refuse_nonfinite_lengths(
            (edit.thickness, input_unit), source=source)
        if overflow is not None:
            return overflow
        thickness_text = _quantity_literal(
            edit.thickness, input_unit, source=source)
        if isinstance(thickness_text, Refusal):
            return thickness_text

    spans: list[_Span] = []
    insert: list[str] = []

    if skip_thickness:
        pass
    elif thickness_kw is not None:
        if _length_magnitude(thickness_kw.value) is None:
            return Refusal(
                f"{edit.name}'s thickness= is computed, not a length: "
                f'{ast.get_source_segment(source, thickness_kw.value)}.',
                'Replace it with a number and a unit and edit again.')
        spans.append(_Span.over(thickness_kw.value, thickness_text))
    elif thickness_arg is not None:
        if _length_magnitude(thickness_arg) is None:
            return Refusal(
                f"{edit.name}'s thickness is computed, not a length: "
                f'{ast.get_source_segment(source, thickness_arg)}.',
                'Replace it with a number and a unit and edit again.')
        spans.append(_Span.over(thickness_arg, thickness_text))
    else:
        insert.append(f'thickness={thickness_text}')

    openings_kw = _keyword(call, 'openings')
    openings_arg = None
    if openings_kw is None and len(call.args) >= 2:
        openings_arg = call.args[1]
    openings_node = (
        openings_kw.value if openings_kw is not None else openings_arg)
    writable = _openings_from_node(openings_node)[1]

    if edit.openings_writable:
        if openings_node is not None and not writable:
            if edit.openings:
                return Refusal(
                    f"{edit.name}'s openings= is computed, not a "
                    f'literal: '
                    f'{ast.get_source_segment(source, openings_node)}.',
                    'Replace it with a named face or a list of names '
                    'and edit again.')
        elif openings_node is not None and writable:
            current_openings = _openings_from_node(openings_node)[0]
            if current_openings != tuple(edit.openings or ()):
                spans.append(_Span.over(
                    openings_node, _format_openings(edit.openings)))
        elif edit.openings:
            insert.append(f'openings={_format_openings(edit.openings)}')

    override_unit = file_unit
    if thickness_arg is not None:
        override_unit = _unit_of(thickness_arg) or file_unit
    if thickness_kw is not None:
        override_unit = _unit_of(thickness_kw.value) or file_unit
    override_kw = _keyword(call, 'face_thickness')
    override_rows = tuple(edit.face_thickness or ())
    rows_to_emit = ()
    if getattr(edit, 'face_thickness_writable', True):
        if override_kw is not None:
            current_rows, writable_map = _face_thickness_from_node(
                override_kw.value)
            if writable_map:
                rows_to_emit = _override_rows_being_emitted(
                    override_kw.value, current_rows,
                    override_rows, override_unit)
        elif override_rows:
            rows_to_emit = override_rows
    emitted_reason = _refuse_emitted_shell_quantities(
        edit.thickness, rows_to_emit,
        write_unit=override_unit, fallback_unit=file_unit)
    if emitted_reason:
        return Refusal(
            emitted_reason,
            'Choose a finite, saveable thickness.')
    if getattr(edit, 'face_thickness_writable', True):
        if override_kw is not None:
            writable_map = _face_thickness_from_node(override_kw.value)[1]
            if not writable_map:
                if override_rows:
                    return Refusal(
                        f"{edit.name}'s face_thickness= is computed, not a "
                        f'literal: '
                        f'{ast.get_source_segment(source, override_kw.value)}.',
                        'Replace it with a mapping of named faces to '
                        'lengths and edit again.')
            elif override_rows:
                current_rows, _ok = _face_thickness_from_node(override_kw.value)
                if not _override_rows_equal(
                        current_rows, override_rows, override_unit):
                    try:
                        formatted = _format_face_thickness_preserving(
                            source, override_kw.value, override_rows,
                            override_unit, fallback_unit=file_unit)
                    except ValueError as exc:
                        return Refusal(
                            str(exc),
                            'Use mm, inch, or meter for a face override.')
                    spans.append(_Span.over(override_kw.value, formatted))
            else:
                dropped = _drop_keyword_span(source, override_kw)
                if dropped is not None:
                    spans.append(dropped)
        elif override_rows:
            try:
                formatted = _format_face_thickness(
                    override_rows, override_unit, fallback_unit=file_unit)
            except ValueError as exc:
                return Refusal(
                    str(exc),
                    'Use mm, inch, or meter for a face override.')
            insert.append(f'face_thickness={formatted}')

    if _keyword(call, 'name') is None:
        insert.append(f'name={edit.name!r}')

    if insert:
        spans.append(_insert_keywords(source, call, insert))

    text = _apply(source, spans)
    if source.endswith('\n') and not text.endswith('\n'):
        text += '\n'
    finished = finish_candidate(
        source, text, call_line=call.lineno,
        summary=f"Edited {edit.name}: shell "
                f'{format_magnitude(edit.thickness)} {input_unit}',
    )
    if isinstance(finished, Refusal):
        return finished
    return SourceEdit(
        text=finished.text,
        call_line=call.lineno,
        summary=finished.summary,
        base=source,
    )


def _apply_rib_edit(source: str, edit: RibEdit, *, unit: str = '',
                    live=()
                    ) -> 'SourceEdit | Refusal':
    """Rewrite ``edit.name``'s ``part.rib`` thickness / side / direction."""
    return safe_rewrite(
        _apply_rib_edit_body, source, edit, unit=unit, live=live)


def _apply_rib_edit_body(source: str, edit: RibEdit, *, unit: str = '',
                         live=()
                         ) -> 'SourceEdit | Refusal':
    if not edit.name:
        return Refusal(
            'No feature to edit.',
            'Select a rib in the feature tree, then Edit Feature.')

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    found = _find_rib_call(tree, edit.name, live)
    if isinstance(found, Refusal):
        return found
    _name, call = found
    file_unit = unit or _file_unit(tree, source=source)
    input_unit = edit.input_unit or unit or file_unit

    if edit.thickness is None:
        return Refusal(
            f'{edit.name} has no thickness.',
            f'Give it a thickness in {input_unit}.')
    try:
        thickness = float(edit.thickness)
    except (TypeError, ValueError, OverflowError):
        return Refusal(
            f'{edit.name} has no thickness.',
            f'Give it a thickness in {input_unit}.')
    if not math.isfinite(thickness) or thickness <= 0.0:
        return Refusal(
            f'{edit.name} has no thickness.',
            f'Give it a thickness in {input_unit}.')
    from kenforma.part.rib import normalize_direction, normalize_thickness_side
    try:
        side = normalize_thickness_side(edit.thickness_side)
        direction = normalize_direction(edit.direction)
    except ValueError as exc:
        return Refusal(str(exc), 'Use one / both / midplane and parallel / normal.')

    spans: list[_Span] = []
    insert: list[str] = []
    thickness_kw = _keyword(call, 'thickness')
    thickness_arg = None if thickness_kw is not None else (
        call.args[1] if len(call.args) >= 2 else None)
    thickness_node = (
        thickness_kw.value if thickness_kw is not None else thickness_arg)
    rewrite_thickness = not _skip_quantity(
        edit, thickness, input_unit, thickness_node, source,
        unchanged_attr='thickness_unchanged')
    thickness_text = None
    if rewrite_thickness:
        overflow = refuse_nonfinite_lengths(
            (thickness, input_unit), source=source)
        if overflow is not None:
            return overflow
        thickness_text = _quantity_literal(thickness, input_unit, source=source)
        if isinstance(thickness_text, Refusal):
            return thickness_text

    if thickness_node is not None:
        parsed = parse_quantity_node(thickness_node, source)
        if parsed is None:
            return Refusal(
                f"{edit.name}'s thickness is computed, not a length: "
                f'{ast.get_source_segment(source, thickness_node)}.',
                'Replace it with a number and a unit and edit again.')
        if isinstance(parsed, Refusal):
            return parsed
        if rewrite_thickness:
            spans.append(_Span.over(thickness_node, thickness_text))
    elif thickness_text is not None:
        insert.append(f'thickness={thickness_text}')

    side_kw = _keyword(call, 'thickness_side')
    if side_kw is not None:
        if _const_str(side_kw.value) != side:
            spans.append(_Span.over(side_kw.value, repr(side)))
    elif side != 'midplane':
        insert.append(f'thickness_side={side!r}')

    dir_kw = _keyword(call, 'direction')
    if dir_kw is not None:
        if _const_str(dir_kw.value) != direction:
            spans.append(_Span.over(dir_kw.value, repr(direction)))
    elif direction != 'parallel':
        insert.append(f'direction={direction!r}')

    flip_kw = _keyword(call, 'flip')
    if edit.flip:
        if flip_kw is None:
            insert.append('flip=True')
        elif not (isinstance(flip_kw.value, ast.Constant)
                  and flip_kw.value.value is True):
            spans.append(_Span.over(flip_kw.value, 'True'))
    else:
        dropped = _drop_keyword_span(source, flip_kw)
        if dropped is not None:
            spans.append(dropped)

    if _keyword(call, 'name') is None:
        insert.append(f'name={edit.name!r}')

    if insert:
        spans.append(_insert_keywords(source, call, insert))

    text = _apply(source, spans)
    if source.endswith('\n') and not text.endswith('\n'):
        text += '\n'
    finished = finish_candidate(
        source, text, call_line=call.lineno,
        summary=f"Edited {edit.name}: rib "
                f'{thickness} {input_unit}',
    )
    if isinstance(finished, Refusal):
        return finished
    return SourceEdit(
        text=finished.text,
        call_line=call.lineno,
        summary=finished.summary,
        base=source,
    )

def _apply_thicken_edit(source: str, edit: ThickenEdit, *, unit: str = '',
                        live=()
                        ) -> 'SourceEdit | Refusal':
    """Rewrite ``edit.name``'s ``part.thicken`` thickness and pin ``name=``."""
    return safe_rewrite(
        _apply_thicken_edit_body, source, edit, unit=unit, live=live)


def _apply_thicken_edit_body(source: str, edit: ThickenEdit, *, unit: str = '',
                             live=()
                             ) -> 'SourceEdit | Refusal':
    if not edit.name:
        return Refusal(
            'No feature to edit.',
            'Select a thicken in the feature tree, then Edit Feature.')

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    found = _find_thicken_call(tree, edit.name, live)
    if isinstance(found, Refusal):
        return found
    _name, call = found
    file_unit = (
        getattr(edit, 'input_unit', '')
        or getattr(edit, 'unit', '')
        or unit
        or _file_unit(tree, source=source)
    )

    if edit.thickness is None:
        return Refusal(
            f'{edit.name} has no thickness.',
            f'Give it a thickness in {file_unit}.')
    try:
        thickness = float(edit.thickness)
    except (TypeError, ValueError, OverflowError):
        return Refusal(
            f'{edit.name} has no thickness.',
            f'Give it a thickness in {file_unit}.')
    if not math.isfinite(thickness) or thickness <= 0.0:
        return Refusal(
            f'{edit.name} has no thickness.',
            f'Give it a thickness in {file_unit}.')
    t2 = edit.thickness2
    thickness_kw = _keyword(call, 'thickness')
    thickness_arg = None if thickness_kw is not None else (
        call.args[1] if len(call.args) >= 2 else None)
    thickness_node = (
        thickness_kw.value if thickness_kw is not None else thickness_arg)
    skip_thickness = _skip_quantity(
        edit, thickness, file_unit, thickness_node, source,
        unchanged_attr='thickness_unchanged')
    t2_kw = _keyword(call, 'thickness2')
    write_t2 = (
        edit.side == 'both'
        and t2 is not None
        and float(t2) > 0.0
        and (edit.thickness is None
             or float(t2) != float(edit.thickness))
    )
    t2_node = t2_kw.value if t2_kw is not None else None
    skip_t2 = False
    if write_t2:
        t2_mag, t2_unit = _authored_from_node(
            edit, t2_node, source,
            mag_attr='source_magnitude2', unit_attr='source_unit2')
        skip_t2 = (
            bool(getattr(edit, 'thickness2_unchanged', False))
            or _same_converted(
                t2_mag, t2_unit, t2, file_unit, source=source)
        )
    t2_changing = write_t2 and not skip_t2
    if (not skip_thickness) or t2_changing:
        t2_guard = t2
        if t2_guard is None and edit.side == 'both':
            t2_guard = thickness
        overflow = refuse_nonfinite_lengths(
            (thickness, file_unit),
            (t2_guard, file_unit) if t2_guard is not None else (None, file_unit),
            include_sum=True,
            source=source,
        )
        if overflow is not None:
            return overflow

    spans: list[_Span] = []
    insert: list[str] = []
    thickness_text = None
    if not skip_thickness:
        thickness_text = _quantity_literal(thickness, file_unit, source=source)
        if isinstance(thickness_text, Refusal):
            return thickness_text

    if skip_thickness:
        pass
    elif thickness_kw is not None:
        if _length_magnitude(thickness_kw.value) is None:
            return Refusal(
                f"{edit.name}'s thickness= is computed, not a length: "
                f'{ast.get_source_segment(source, thickness_kw.value)}.',
                'Replace it with a number and a unit and edit again.')
        spans.append(_Span.over(thickness_kw.value, thickness_text))
    elif len(call.args) >= 2:
        arg = call.args[1]
        if _length_magnitude(arg) is None:
            return Refusal(
                f"{edit.name}'s thickness is computed, not a length: "
                f'{ast.get_source_segment(source, arg)}.',
                'Replace it with a number and a unit and edit again.')
        spans.append(_Span.over(arg, thickness_text))
    else:
        insert.append(f'thickness={thickness_text}')

    side_kw = _keyword(call, 'side')
    if edit.side and edit.side != 'one':
        if side_kw is not None:
            spans.append(_Span.over(side_kw.value, repr(edit.side)))
        else:
            insert.append(f'side={edit.side!r}')
    elif side_kw is not None and edit.side == 'one':
        dropped = _drop_keyword_span(source, side_kw)
        if dropped is not None:
            spans.append(dropped)

    flip_kw = _keyword(call, 'flip')
    if edit.flip:
        if flip_kw is not None:
            spans.append(_Span.over(flip_kw.value, 'True'))
        else:
            insert.append('flip=True')
    elif flip_kw is not None:
        dropped = _drop_keyword_span(source, flip_kw)
        if dropped is not None:
            spans.append(dropped)

    if write_t2:
        t2_text = None
        if not skip_t2:
            t2_text = _quantity_literal(
                edit.thickness2, file_unit, source=source)
            if isinstance(t2_text, Refusal):
                return t2_text
        if skip_t2:
            pass
        elif t2_kw is not None:
            if _length_magnitude(t2_kw.value) is None:
                return Refusal(
                    f"{edit.name}'s thickness2= is computed, not a "
                    f'length: '
                    f'{ast.get_source_segment(source, t2_kw.value)}.',
                    'Replace it with a number and a unit and edit again.')
            spans.append(_Span.over(t2_kw.value, t2_text))
        else:
            insert.append(f'thickness2={t2_text}')
    elif t2_kw is not None:
        dropped = _drop_keyword_span(source, t2_kw)
        if dropped is not None:
            spans.append(dropped)

    if _keyword(call, 'name') is None:
        insert.append(f'name={edit.name!r}')

    if insert:
        spans.append(_insert_keywords(source, call, insert))

    text = _apply(source, spans)
    if source.endswith('\n') and not text.endswith('\n'):
        text += '\n'
    finished = finish_candidate(
        source, text, call_line=call.lineno,
        summary=f"Edited {edit.name}: thicken "
                f'{thickness} {file_unit}',
    )
    if isinstance(finished, Refusal):
        return finished
    return SourceEdit(
        text=finished.text,
        call_line=call.lineno,
        summary=finished.summary,
        base=source,
    )


def _apply_offset_face_edit(source: str, edit: OffsetFaceEdit, *,
                           unit: str = '', live=()
                           ) -> 'SourceEdit | Refusal':
    """Rewrite ``edit.name``'s ``part.offset_face`` distance."""
    if not edit.name:
        return Refusal(
            'No feature to edit.',
            'Select an offset face in the feature tree, then Edit Feature.')

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    found = _find_offset_face_call(tree, edit.name, live)
    if isinstance(found, Refusal):
        return found
    _name, call = found
    file_unit = unit or _file_unit(tree)

    if edit.distance is None or float(edit.distance) == 0.0:
        return Refusal(
            f'{edit.name} has no distance.',
            f'Give it a non-zero distance in {file_unit}.')

    distance_kw = _keyword(call, 'distance')
    spans: list[_Span] = []
    insert: list[str] = []
    distance_text = f'{format_magnitude(edit.distance)} * {file_unit}'

    if distance_kw is not None:
        dist_unit = _unit_of(distance_kw.value) or file_unit
        if _length_magnitude(distance_kw.value) is None:
            return Refusal(
                f"{edit.name}'s distance= is computed, not a length: "
                f'{ast.get_source_segment(source, distance_kw.value)}.',
                'Replace it with a number and a unit and edit again.')
        distance_text = f'{format_magnitude(edit.distance)} * {dist_unit}'
        spans.append(_Span.over(distance_kw.value, distance_text))
    elif len(call.args) >= 2:
        arg = call.args[1]
        if _length_magnitude(arg) is None:
            return Refusal(
                f"{edit.name}'s distance is computed, not a length: "
                f'{ast.get_source_segment(source, arg)}.',
                'Replace it with a number and a unit and edit again.')
        dist_unit = _unit_of(arg) or file_unit
        distance_text = f'{format_magnitude(edit.distance)} * {dist_unit}'
        spans.append(_Span.over(arg, distance_text))
    else:
        insert.append(f'distance={distance_text}')

    if _keyword(call, 'name') is None:
        insert.append(f'name={edit.name!r}')

    if insert:
        spans.append(_insert_keywords(source, call, insert))

    text = _apply(source, spans)
    if source.endswith('\n') and not text.endswith('\n'):
        text += '\n'
    ast.parse(text)
    return SourceEdit(
        text=text,
        call_line=call.lineno,
        summary=f"Edited {edit.name}: offset face "
                f'{format_magnitude(edit.distance)} {file_unit}',
    )


def _apply_delete_face_edit(source: str, edit: DeleteFaceEdit, *, live=()
                           ) -> 'SourceEdit | Refusal':
    """Pin ``name=`` on ``edit.name``'s ``part.delete_face``."""
    if not edit.name:
        return Refusal(
            'No feature to edit.',
            'Select a delete face in the feature tree, then Edit Feature.')

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    found = _find_delete_face_call(tree, edit.name, live)
    if isinstance(found, Refusal):
        return found
    _name, call = found
    spans: list[_Span] = []
    if _keyword(call, 'name') is None:
        spans.append(_insert_keywords(source, call, [f'name={edit.name!r}']))
    if not spans:
        return SourceEdit(
            text=source,
            call_line=call.lineno,
            summary=f"Edited {edit.name}: delete face",
        )
    text = _apply(source, spans)
    if source.endswith('\n') and not text.endswith('\n'):
        text += '\n'
    ast.parse(text)
    return SourceEdit(
        text=text,
        call_line=call.lineno,
        summary=f"Edited {edit.name}: delete face",
    )

def _apply_sweep_edit(source: str, edit: SweepEdit, *, unit: str = '',
                         live=()
                         ) -> 'SourceEdit | Refusal':
    """Rewrite ``edit.name``'s sweep length and pin ``name=``."""
    from kenforma.geometry.sweep_path import STATUS_TWIST_LAW

    if getattr(edit, 'has_twist_law', False):
        return Refusal(STATUS_TWIST_LAW)
    if getattr(edit, 'creating', False):
        from kenforma.ui.sweep_dialog import append_sweep_source
        return append_sweep_source(source, edit, unit=unit)
    if not edit.name:
        return Refusal(
            'No feature to edit.',
            'Select a sweep in the feature tree, then Edit Feature.')

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    found = _find_sweep_call(tree, edit.name, live)
    if isinstance(found, Refusal):
        return found
    _name, call_kind, call = found
    file_unit = unit or _file_unit(tree)

    general = bool(
        getattr(edit, 'path_feature', '')
        or (getattr(edit, 'path_kind', 'sketch') in ('helix', 'polyline'))
        or getattr(edit, 'orientation', 'auto') not in ('auto', '', None)
        or abs(float(getattr(edit, 'twist_deg', 0.0) or 0.0)) > 1e-12
        or abs(float(getattr(edit, 'scale', 1.0) or 1.0) - 1.0) > 1e-12
        or getattr(edit, 'binormal', ())
        or getattr(edit, 'helix_radius', None) is not None
        or getattr(edit, 'polyline_points', ())
    )
    spans: list[_Span] = []
    insert: list[str] = []

    if not general and (edit.length is None or float(edit.length) <= 0.0):
        return Refusal(
            f'{edit.name} has no length.',
            f'Give it a length in {file_unit}.')

    if edit.length is not None and float(edit.length) > 0.0:
        length_kw = _keyword(call, 'length')
        length_text = f'{format_magnitude(edit.length)} * {file_unit}'
        if length_kw is not None:
            length_unit = _unit_of(length_kw.value) or file_unit
            if _length_magnitude(length_kw.value) is None:
                return Refusal(
                    f"{edit.name}'s length= is computed, not a length: "
                    f'{ast.get_source_segment(source, length_kw.value)}.',
                    'Replace it with a number and a unit and edit again.')
            length_text = f'{format_magnitude(edit.length)} * {length_unit}'
            spans.append(_Span.over(length_kw.value, length_text))
        elif len(call.args) >= 3:
            arg = call.args[2]
            if _length_magnitude(arg) is None:
                return Refusal(
                    f"{edit.name}'s length is computed, not a length: "
                    f'{ast.get_source_segment(source, arg)}.',
                    'Replace it with a number and a unit and edit again.')
            length_unit = _unit_of(arg) or file_unit
            length_text = f'{format_magnitude(edit.length)} * {length_unit}'
            spans.append(_Span.over(arg, length_text))
        else:
            insert.append(f'length={length_text}')

    if general:
        _apply_sweep_general_fields(
            source, call, edit, file_unit, spans, insert)
        path_row = _find_path_call(tree, getattr(edit, 'path_feature', '') or '')
        if path_row is not None:
            _apply_sweep_path_edit(
                source, path_row, edit, file_unit, spans)

    if _keyword(call, 'name') is None:
        insert.append(f'name={edit.name!r}')

    if insert:
        spans.append(_insert_keywords(source, call, insert))

    text = _apply(source, spans)
    if source.endswith('\n') and not text.endswith('\n'):
        text += '\n'
    ast.parse(text)
    summary = f"Edited {edit.name}: {call_kind}"
    if edit.length is not None:
        summary += f' {format_magnitude(edit.length)} {file_unit}'
    return SourceEdit(
        text=text,
        call_line=call.lineno,
        summary=summary,
    )


def _apply_mirror_edit(source: str, edit: MirrorEdit, *, live=()
                         ) -> 'SourceEdit | Refusal':
    """Pin ``name=`` on ``edit.name``'s ``part.mirror``. Seed stays."""
    if not edit.name:
        return Refusal(
            'No feature to edit.',
            'Select a mirror in the feature tree, then Edit Feature.')

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    found = _find_mirror_call(tree, edit.name, live)
    if isinstance(found, Refusal):
        return found
    _name, call = found

    spans: list[_Span] = []
    insert: list[str] = []
    if _keyword(call, 'name') is None:
        insert.append(f'name={edit.name!r}')
    if insert:
        spans.append(_insert_keywords(source, call, insert))

    text = _apply(source, spans)
    if source.endswith('\n') and not text.endswith('\n'):
        text += '\n'
    ast.parse(text)
    return SourceEdit(
        text=text,
        call_line=call.lineno,
        summary=f'Edited {edit.name}: mirror',
    )


def _apply_pattern_linear_edit(source: str, edit: PatternLinearEdit,
                               *, unit: str = '', live=()
                               ) -> 'SourceEdit | Refusal':
    """Rewrite ``edit.name``'s linear-pattern spacing and pin ``name=``."""
    if not edit.name:
        return Refusal(
            'No feature to edit.',
            'Select a linear pattern in the feature tree, then Edit Feature.')

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    found = _find_pattern_linear_call(tree, edit.name, live)
    if isinstance(found, Refusal):
        return found
    _name, call = found
    file_unit = unit or _file_unit(tree)

    if edit.spacing is None or float(edit.spacing) <= 0.0:
        return Refusal(
            f'{edit.name} has no spacing.',
            f'Give it a spacing in {file_unit}.')

    spacing_kw = _keyword(call, 'spacing')
    spans: list[_Span] = []
    insert: list[str] = []
    spacing_text = f'{format_magnitude(edit.spacing)} * {file_unit}'

    if spacing_kw is not None:
        spacing_unit = _unit_of(spacing_kw.value) or file_unit
        if _length_magnitude(spacing_kw.value) is None:
            return Refusal(
                f"{edit.name}'s spacing= is computed, not a length: "
                f'{ast.get_source_segment(source, spacing_kw.value)}.',
                'Replace it with a number and a unit and edit again.')
        spacing_text = f'{format_magnitude(edit.spacing)} * {spacing_unit}'
        spans.append(_Span.over(spacing_kw.value, spacing_text))
    elif len(call.args) >= 3:
        arg = call.args[2]
        if _length_magnitude(arg) is None:
            return Refusal(
                f"{edit.name}'s spacing is computed, not a length: "
                f'{ast.get_source_segment(source, arg)}.',
                'Replace it with a number and a unit and edit again.')
        spacing_unit = _unit_of(arg) or file_unit
        spacing_text = f'{format_magnitude(edit.spacing)} * {spacing_unit}'
        spans.append(_Span.over(arg, spacing_text))
    else:
        insert.append(f'spacing={spacing_text}')

    if _keyword(call, 'name') is None:
        insert.append(f'name={edit.name!r}')

    if insert:
        spans.append(_insert_keywords(source, call, insert))

    text = _apply(source, spans)
    if source.endswith('\n') and not text.endswith('\n'):
        text += '\n'
    ast.parse(text)
    return SourceEdit(
        text=text,
        call_line=call.lineno,
        summary=f"Edited {edit.name}: pattern "
                f'{format_magnitude(edit.spacing)} {file_unit}',
    )


def _apply_pattern_circular_edit(source: str, edit: PatternCircularEdit,
                                    *, live=()
                                    ) -> 'SourceEdit | Refusal':
    """Rewrite ``edit.name``'s circular-pattern count and pin ``name=``."""
    if not edit.name:
        return Refusal(
            'No feature to edit.',
            'Select a circular pattern in the feature tree, then '
            'Edit Feature.')

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    found = _find_pattern_circular_call(tree, edit.name, live)
    if isinstance(found, Refusal):
        return found
    _name, call = found

    if edit.count is None or int(edit.count) < 2:
        return Refusal(
            f'{edit.name} has no count.',
            'Give it a count of at least 2.')

    count_kw = _keyword(call, 'count')
    spans: list[_Span] = []
    insert: list[str] = []
    count_text = str(int(edit.count))

    if count_kw is not None:
        if _const_int(count_kw.value) is None:
            return Refusal(
                f"{edit.name}'s count= is computed, not an integer: "
                f'{ast.get_source_segment(source, count_kw.value)}.',
                'Replace it with a number and edit again.')
        spans.append(_Span.over(count_kw.value, count_text))
    else:
        insert.append(f'count={count_text}')

    if _keyword(call, 'name') is None:
        insert.append(f'name={edit.name!r}')

    if insert:
        spans.append(_insert_keywords(source, call, insert))

    text = _apply(source, spans)
    if source.endswith('\n') and not text.endswith('\n'):
        text += '\n'
    ast.parse(text)
    return SourceEdit(
        text=text,
        call_line=call.lineno,
        summary=f'Edited {edit.name}: circular pattern ×{int(edit.count)}',
    )


def _apply_pattern_curve_edit(source: str, edit: PatternCurveEdit,
                              *, live=()
                              ) -> 'SourceEdit | Refusal':
    """Rewrite ``edit.name``'s curve-pattern count / align and pin ``name=``."""
    if not edit.name:
        return Refusal(
            'No feature to edit.',
            'Select a curve pattern in the feature tree, then Edit Feature.')

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    found = _find_pattern_curve_call(tree, edit.name, live)
    if isinstance(found, Refusal):
        return found
    _name, call = found

    from kenforma.geometry.pattern_driven import require_align, require_count
    try:
        n = require_count(edit.count)
    except ValueError as exc:
        return Refusal(str(exc), 'Give it a count of at least 2.')
    try:
        align_s = require_align(edit.align)
    except ValueError as exc:
        return Refusal(str(exc), "Use 'none' or 'tangent'.")

    count_kw = _keyword(call, 'count')
    count_arg = None if count_kw is not None else (
        call.args[2] if len(call.args) >= 3 else None)
    spans: list[_Span] = []
    insert: list[str] = []
    count_text = str(int(n))

    if count_kw is not None:
        if _const_int(count_kw.value) is None:
            return Refusal(
                f"{edit.name}'s count= is computed, not an integer: "
                f'{ast.get_source_segment(source, count_kw.value)}.',
                'Replace it with a number and edit again.')
        if _const_int(count_kw.value) != n:
            spans.append(_Span.over(count_kw.value, count_text))
    elif count_arg is not None:
        if _const_int(count_arg) is None:
            return Refusal(
                f"{edit.name}'s count is computed, not an integer: "
                f'{ast.get_source_segment(source, count_arg)}.',
                'Replace it with a number and edit again.')
        if _const_int(count_arg) != n:
            spans.append(_Span.over(count_arg, count_text))
    else:
        insert.append(f'count={count_text}')

    align_kw = _keyword(call, 'align')
    if align_kw is not None:
        if _const_str(align_kw.value) is None:
            return Refusal(
                f"{edit.name}'s align= is computed, not a string: "
                f'{ast.get_source_segment(source, align_kw.value)}.',
                "Replace it with 'none' or 'tangent' and edit again.")
        if _const_str(align_kw.value) != align_s:
            spans.append(_Span.over(align_kw.value, repr(align_s)))
    elif align_s != 'none':
        insert.append(f'align={align_s!r}')

    if _keyword(call, 'name') is None:
        insert.append(f'name={edit.name!r}')

    if insert:
        spans.append(_insert_keywords(source, call, insert))

    text = _apply(source, spans)
    if source.endswith('\n') and not text.endswith('\n'):
        text += '\n'
    ast.parse(text)
    return SourceEdit(
        text=text,
        call_line=call.lineno,
        summary=f'Edited {edit.name}: curve pattern ×{int(n)}',
    )


def _apply_pattern_sketch_edit(source: str, edit: PatternSketchEdit,
                               *, live=()
                               ) -> 'SourceEdit | Refusal':
    """Pin ``name=`` on ``edit.name``'s sketch pattern. Chrome stays put."""
    if not edit.name:
        return Refusal(
            'No feature to edit.',
            'Select a sketch pattern in the feature tree, then Edit Feature.')

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    found = _find_pattern_sketch_call(tree, edit.name, live)
    if isinstance(found, Refusal):
        return found
    _name, call = found

    spans: list[_Span] = []
    insert: list[str] = []
    if _keyword(call, 'name') is None:
        insert.append(f'name={edit.name!r}')
    if insert:
        spans.append(_insert_keywords(source, call, insert))

    text = _apply(source, spans)
    if source.endswith('\n') and not text.endswith('\n'):
        text += '\n'
    ast.parse(text)
    return SourceEdit(
        text=text,
        call_line=call.lineno,
        summary=f'Edited {edit.name}: sketch pattern',
    )


def _apply_pattern_fill_edit(source: str, edit: PatternFillEdit,
                             *, unit: str = '', live=()
                             ) -> 'SourceEdit | Refusal':
    """Rewrite ``edit.name``'s fill-pattern spacing and pin ``name=``."""
    from kenforma.geometry.pattern_driven import FILL_SPACING

    if not edit.name:
        return Refusal(
            'No feature to edit.',
            'Select a fill pattern in the feature tree, then Edit Feature.')

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    found = _find_pattern_fill_call(tree, edit.name, live)
    if isinstance(found, Refusal):
        return found
    _name, call = found
    file_unit = unit or _file_unit(tree)

    if edit.spacing is None or float(edit.spacing) <= 0.0:
        return Refusal(
            FILL_SPACING,
            f'Give it a spacing in {file_unit}.')

    spacing_kw = _keyword(call, 'spacing')
    spans: list[_Span] = []
    insert: list[str] = []
    spacing_text = f'{format_magnitude(edit.spacing)} * {file_unit}'

    if spacing_kw is not None:
        spacing_unit = _unit_of(spacing_kw.value) or file_unit
        if _length_magnitude(spacing_kw.value) is None:
            return Refusal(
                f"{edit.name}'s spacing= is computed, not a length: "
                f'{ast.get_source_segment(source, spacing_kw.value)}.',
                'Replace it with a number and a unit and edit again.')
        spacing_text = f'{format_magnitude(edit.spacing)} * {spacing_unit}'
        spans.append(_Span.over(spacing_kw.value, spacing_text))
    elif len(call.args) >= 3:
        arg = call.args[2]
        if _length_magnitude(arg) is None:
            return Refusal(
                f"{edit.name}'s spacing is computed, not a length: "
                f'{ast.get_source_segment(source, arg)}.',
                'Replace it with a number and a unit and edit again.')
        spacing_unit = _unit_of(arg) or file_unit
        spacing_text = f'{format_magnitude(edit.spacing)} * {spacing_unit}'
        spans.append(_Span.over(arg, spacing_text))
    else:
        insert.append(f'spacing={spacing_text}')

    if _keyword(call, 'name') is None:
        insert.append(f'name={edit.name!r}')

    if insert:
        spans.append(_insert_keywords(source, call, insert))

    text = _apply(source, spans)
    if source.endswith('\n') and not text.endswith('\n'):
        text += '\n'
    ast.parse(text)
    return SourceEdit(
        text=text,
        call_line=call.lineno,
        summary=f"Edited {edit.name}: fill pattern "
                f'{format_magnitude(edit.spacing)} {file_unit}',
    )


def _find_hole_call(tree, feature_name: str, live=()):
    """``(name, call)`` for the one module-scope hole, or a Refusal."""
    rows = _hole_calls(tree, live)
    if isinstance(rows, Refusal):
        return _rows_or(rows, feature_name)
    matches = [(n, c) for (n, c) in rows if n == feature_name]
    if not matches:
        return _miss(
            tree, feature_name, live,
            f'No call in this file makes {feature_name}.',
            'An edit rewrites the part.hole that made the feature, and '
            'this file has none named that at module scope. Give it a '
            'name= (or its own assignment) and edit again.')
    if len(matches) > 1:
        return Refusal(
            f'This file makes {feature_name} more than once.',
            'Two calls with the same name is a file the run itself will '
            'disagree with. Rename one and edit again.')
    return matches[0]


def _hole_calls(tree, live=()) -> list:
    """``(name, call)`` for every module-scope hole or thread hole.

    ``live`` is the part's features. When it carries kinds, the
    kernel's name for that call wins, and a counter that does not
    line up is left out. Otherwise the name is the simulation,
    ``Hole_M81`` rather than ``Hole_M8``.
    """
    from kenforma.ui.feature_rename import (
        _align, _call_counter, _call_spec, _live_is_typed, _name_map,
        _unique_literal,
    )
    mapped = _name_map(tree, live)
    if isinstance(mapped, Refusal):
        return mapped
    aligned = _align(tree, live) if _live_is_typed(live) else None
    found = []
    for node in tree.body:
        variable = None
        value = None
        if isinstance(node, ast.Assign) and len(node.targets) == 1 \
                and isinstance(node.targets[0], ast.Name):
            variable, value = node.targets[0].id, node.value
        elif isinstance(node, ast.Expr):
            value = node.value
        if not isinstance(value, ast.Call):
            continue
        func = value.func
        if not (isinstance(func, ast.Attribute)
                and func.attr in ('hole', 'thread_hole')):
            continue
        counter = _call_counter(value, func.attr)
        if aligned is not None and (
                not counter or counter in aligned.unaligned
                or id(value) in aligned.loose):
            spec = _call_spec(value)
            if (isinstance(spec, str) and counter
                    and counter in aligned.unaligned
                    and _unique_literal(
                        aligned.groups.get(counter, []), spec) is value):
                found.append((spec, value))
            continue
        named = _const_str(_keyword_value(value, 'name'))
        label = mapped.get(id(value))
        if not _live_is_typed(live):
            label = label or named or variable
        if label:
            found.append((label, value))
    return found


def _hole_edit_from_call(call, feature_name: str) -> HoleEdit:
    kind = _const_str(_keyword_value(call, 'kind')) or 'simple'
    size = _const_str(_keyword_value(call, 'size')) or 'M8'
    through_node = _keyword_value(call, 'through')
    through = True
    if through_node is not None and _is_const(through_node, bool):
        through = bool(through_node.value)
    depth = None
    depth_node = _keyword_value(call, 'depth')
    if depth_node is not None:
        depth = _length_magnitude(depth_node)
    thread = _const_str(_keyword_value(call, 'thread'))
    face = _face_from_plane(_keyword_value(call, 'plane'))
    return HoleEdit(
        name=feature_name,
        kind=kind,
        size=size,
        through=through,
        depth=depth,
        thread=thread,
        hand=_hand_from_call(call),
        face=face,
        fit=_const_str(_keyword_value(call, 'fit')),
        center=_center_from_call(call),
    )


def _fit_to_write(edit, *, explicit: bool = False):
    """The ``fit=`` literal to keep, or None when the call should omit it.

    An explicit ``medium`` or ``normal`` stays. A fit from the other
    standard is a refusal, not a silent drop. A tapped hole still
    omits ``fit=``. An omitted default is not inserted.
    """
    from kenforma.ui.picking import Refusal

    if getattr(edit, 'kind', '') == 'tapped':
        return None
    fit = getattr(edit, 'fit', None)
    if fit is None or str(fit).strip() == '':
        return None
    token = str(fit).strip().lower()
    try:
        from kenforma.hole import hole_spec
        hole_spec(str(edit.size), kind=edit.kind or 'simple', fit=token)
    except ValueError as exc:
        return Refusal(
            str(exc),
            f"Pick a fit that {edit.size} accepts, or remove fit=.")
    if token in ('medium', 'normal') and not explicit:
        return None
    return token


def _drop_keyword(source: str, kw) -> _Span:
    """Remove ``kw`` and the comma that follows it."""
    lines = source.splitlines(keepends=True)
    end_line = kw.value.end_lineno
    end_col = kw.value.end_col_offset
    line = lines[end_line - 1] if end_line <= len(lines) else ''
    extra = 0
    rest = line[end_col:]
    while extra < len(rest) and rest[extra] in ' \t':
        extra += 1
    if extra < len(rest) and rest[extra] == ',':
        extra += 1
    return _Span(kw.lineno, kw.col_offset, end_line, end_col + extra, '')


def _center_from_call(call):
    node = _keyword_value(call, 'center')
    if not isinstance(node, ast.Tuple) or len(node.elts) < 2:
        return None
    u = _length_magnitude(node.elts[0])
    v = _length_magnitude(node.elts[1])
    if u is None or v is None:
        return None
    return (u, v)


def _hand_keyword(call):
    """The ``hand=`` or ``left_handed=`` keyword, if either is present."""
    return _keyword(call, 'hand') or _keyword(call, 'left_handed')


def _hand_from_call(call) -> str:
    """Thread hand on ``part.hole(...)``, default right."""
    hand_node = _keyword_value(call, 'hand')
    raw = None
    if hand_node is not None:
        if _is_const(hand_node, str):
            raw = hand_node.value
        elif _is_const(hand_node, bool):
            raw = hand_node.value
    left_handed = None
    lh_node = _keyword_value(call, 'left_handed')
    if lh_node is not None and _is_const(lh_node, bool):
        left_handed = bool(lh_node.value)
    try:
        return normalize_thread_hand(raw, left_handed=left_handed)
    except ValueError:
        return 'right'


def _hand_from_params(params) -> str:
    """Kernel ``thread_hand`` stamp, or the ``hand`` / ``left_handed`` alias."""
    params = params or {}
    raw = params.get('thread_hand')
    if raw is None:
        raw = params.get('hand')
    try:
        return normalize_thread_hand(raw, left_handed=params.get('left_handed'))
    except ValueError:
        return 'right'


def _find_extrude_call(tree, feature_name: str, live=()):
    """``(name, kind, call)`` for the one module-scope extrude, or a Refusal."""
    rows = _extrude_calls(tree, live)
    if isinstance(rows, Refusal):
        return _rows_or(rows, feature_name)
    matches = [(n, k, c) for (n, k, c) in rows
               if n == feature_name]
    if not matches:
        return _miss(
            tree, feature_name, live,
            f'No call in this file makes {feature_name}.',
            'An edit rewrites the part.extrude / part.cut_extrude that '
            'made the feature, and this file has none named that at '
            'module scope. Give it a name= (or its own assignment) '
            'and edit again.')
    if len(matches) > 1:
        return Refusal(
            f'This file makes {feature_name} more than once.',
            'Two calls with the same name is a file the run itself will '
            'disagree with. Rename one and edit again.')
    return matches[0]


def _extrude_calls(tree, live=()) -> list:
    """``(name, kind, call)`` for every module-scope extrude.

    A bare ``part.extrude(...)`` is ``Boss1`` (and a bare cut is
    ``Cut1``), from the same name map the fillet finder uses. A
    part that does not line up with the file is a Refusal.
    """
    rows = list(_module_scope_calls(tree, _EXTRUDE_KINDS))
    bosses = [value for _v, attr, value in rows if attr != 'cut_extrude']
    cuts = [value for _v, attr, value in rows if attr == 'cut_extrude']
    boss_autos = _autos_for('Boss', bosses, tree, live)
    cut_autos = _autos_for('Cut', cuts, tree, live)
    if _is_run_first(boss_autos):
        return boss_autos
    if _is_run_first(cut_autos):
        return cut_autos
    found = []
    for variable, attr, value in rows:
        autos = cut_autos if attr == 'cut_extrude' else boss_autos
        if isinstance(autos, Refusal):
            continue
        named = _const_str(_keyword_value(value, 'name'))
        found.append((
            _call_label(named, variable, value, autos, live), attr, value))
    return found


def _refuse_two_sided_extrude_call(call, feature_name: str):
    """Refusal when the call already has ``depth_1=`` / ``depth_2=``.

    The dialog only rewrites a single ``depth=``. Inserting that next
    to the two throws is the combo ``Part.extrude`` refuses.
    """
    if _keyword(call, 'depth_1') is None and _keyword(call, 'depth_2') is None:
        return None
    return Refusal(
        f'{feature_name} is a two-sided extrude (depth_1=/depth_2=).',
        'The dialog writes a single depth=; rewrite the two throws in the file.',
    )


def _extrude_edit_from_call(call, feature_name: str, call_kind: str
                            ) -> ExtrudeEdit:
    keyword = 'depth'
    depth_node = _keyword_value(call, 'depth')
    if depth_node is None:
        length_node = _keyword_value(call, 'length')
        if length_node is not None:
            keyword = 'length'
            depth_node = length_node
    if depth_node is None and len(call.args) >= 2:
        depth_node = call.args[1]
    depth = None
    if depth_node is not None:
        depth = _length_magnitude(depth_node)
    return ExtrudeEdit(
        name=feature_name,
        depth=depth,
        call_kind=call_kind if call_kind in _EXTRUDE_KINDS else 'extrude',
        length_keyword=keyword,
    )


def _find_fillet_call(tree, feature_name: str, live=()):
    """``(name, call)`` for the one module-scope fillet, or a Refusal."""
    rows = _fillet_calls(tree, live)
    if isinstance(rows, Refusal):
        return _rows_or(rows, feature_name)
    matches = [(n, c) for (n, c) in rows if n == feature_name]
    if not matches:
        return Refusal(
            f'No call in this file makes {feature_name}.',
            'An edit rewrites the part.fillet that made the feature, and '
            'this file has none named that at module scope. Give it a '
            'name= (or its own assignment) and edit again.')
    if len(matches) > 1:
        return Refusal(
            f'This file makes {feature_name} more than once.',
            'Two calls with the same name is a file the run itself will '
            'disagree with. Rename one and edit again.')
    return matches[0]


def _is_run_first(value) -> bool:
    return isinstance(value, Refusal) and value.message == 'Run the file first.'


def _call_label(named, variable, call, autos, live):
    """The row name Edit Feature matches against.

    A part's feature list wins: the kernel named this call, and a
    variable binding is not that name. Without a part, a literal
    or a variable still wins, and a bare call takes the simulated
    auto-name.
    """
    from kenforma.ui.feature_rename import _live_is_typed
    if _live_is_typed(live) and id(call) in autos:
        return autos[id(call)]
    return named or variable or autos.get(id(call))


def _rows_or(rows, feature_name: str):
    """A finder Refusal, with the feature's own name on a mismatch."""
    if not isinstance(rows, Refusal):
        return None
    if rows.message == 'Run the file first.':
        return rows
    from kenforma.ui.feature_rename import _cannot_tell
    return _cannot_tell(feature_name)


def _miss(tree, feature_name: str, live, message: str, hint: str):
    """No module-scope call had this name.

    A part that has the feature, on a counter that did not line up,
    says so. A name the file does not make is the plain miss.
    """
    from kenforma.ui.feature_rename import (
        _cannot_tell, _live_is_typed, _unmapped_name,
    )
    if _live_is_typed(live) and _unmapped_name(tree, live, feature_name):
        return _cannot_tell(feature_name)
    return Refusal(message, hint)


def _autos_for(prefix: str, calls, tree, live=()):
    """``id(call) -> name`` for these calls, or a Refusal.

    ``prefix`` selects the counter. The names come from
    :func:`kenforma.ui.feature_rename._name_map`, which reads the
    part when ``live`` carries kinds and simulates otherwise. A
    counter that does not line up refuses only that counter. No
    part, and a file the simulation will not claim, is ``Run the
    file first.``
    """
    from kenforma.ui.feature_rename import (
        _cannot_tell, _counter_unaligned, _name_map,
    )
    mapped = _name_map(tree, live)
    if isinstance(mapped, Refusal):
        return mapped
    if _counter_unaligned(tree, live, prefix):
        # Bare calls on this counter are not paired. A module-scope
        # ``name='F'`` still is: Edit opens that call.
        from kenforma.ui.feature_rename import _call_spec, _live_rows
        live_names = {row[0] for row in _live_rows(live)}
        out = {}
        for call in calls:
            spec = _call_spec(call)
            if isinstance(spec, str) and spec in live_names:
                out[id(call)] = spec
        if not out:
            return _cannot_tell(prefix)
        return out
    return {
        id(call): mapped[id(call)]
        for call in calls if id(call) in mapped
    }


def _fillet_calls(tree, live=()) -> list:
    """``(name, call)`` for every module-scope ``*.fillet(...)``."""
    rows = list(_module_scope_calls(tree, {'fillet'}))
    calls = [value for _v, _a, value in rows]
    autos = _autos_for('Fillet', calls, tree, live)
    if isinstance(autos, Refusal):
        return autos
    found = []
    for variable, _attr, value in rows:
        named = _const_str(_keyword_value(value, 'name'))
        found.append((_call_label(named, variable, value, autos, live), value))
    return found


def _fillet_edit_from_call(call, feature_name: str) -> FilletEdit:
    radius_node = _keyword_value(call, 'radius')
    if radius_node is None and len(call.args) >= 2:
        radius_node = call.args[1]
    radius = None
    radius_end = None
    pair = _two_radius_pair(radius_node)
    if pair is not None:
        radius, radius_end = pair
    elif radius_node is not None:
        radius = _length_magnitude(radius_node)
    chain_node = _keyword_value(call, 'tangent_chain')
    chain = None
    if isinstance(chain_node, ast.Constant) and isinstance(chain_node.value, bool):
        chain = chain_node.value
    sets = _fillet_sets_from_call(call)
    if radius is None and len(sets) == 1 and sets[0][0] is not None:
        radius = sets[0][0]
    return FilletEdit(
        name=feature_name,
        radius=radius,
        radius_end=radius_end,
        selector=_rounding_selector_from_call(call),
        sets=sets,
        tangent_chain=chain,
    )


def _find_revolve_call(tree, feature_name: str, live=()):
    """``(name, kind, call)`` for the one module-scope revolve, or a Refusal."""
    rows = _revolve_calls(tree, live)
    if isinstance(rows, Refusal):
        return _rows_or(rows, feature_name)
    matches = [(n, k, c) for (n, k, c) in rows
               if n == feature_name]
    if not matches:
        return Refusal(
            f'No call in this file makes {feature_name}.',
            'An edit rewrites the part.revolve / part.cut_revolve that '
            'made the feature, and this file has none named that at '
            'module scope. Give it a name= (or its own assignment) '
            'and edit again.')
    if len(matches) > 1:
        return Refusal(
            f'This file makes {feature_name} more than once.',
            'Two calls with the same name is a file the run itself will '
            'disagree with. Rename one and edit again.')
    return matches[0]


def _revolve_calls(tree, live=()) -> list:
    """``(name, kind, call)`` for every module-scope revolve."""
    rows = list(_module_scope_calls(tree, _REVOLVE_ATTRS))
    calls = [value for _v, _a, value in rows]
    autos = _autos_for('Revolve', calls, tree, live)
    if isinstance(autos, Refusal):
        return autos
    found = []
    for variable, attr, value in rows:
        named = _const_str(_keyword_value(value, 'name'))
        found.append((
            _call_label(named, variable, value, autos, live), attr, value))
    return found


def _revolve_edit_from_call(call, feature_name: str, call_kind: str,
                           angle_unit: str, length_unit: str = 'mm'
                           ) -> RevolveEdit:
    angle_node = _keyword_value(call, 'angle')
    angle = None
    unit = angle_unit or 'degree'
    if angle_node is not None:
        angle = _length_magnitude(angle_node)
        unit = _unit_of(angle_node) or unit
    elif angle is None:
        angle = 360.0
    angle2_node = _keyword_value(call, 'angle2')
    angle2 = None
    if angle2_node is not None:
        angle2 = _length_magnitude(angle2_node)
    thin_node = _keyword_value(call, 'thin')
    thin = None
    thin_unit = length_unit or 'mm'
    if thin_node is not None:
        thin = _length_magnitude(thin_node)
        thin_unit = _unit_of(thin_node) or thin_unit
    return RevolveEdit(
        name=feature_name,
        angle=angle,
        call_kind=call_kind if call_kind in _REVOLVE_ATTRS else 'revolve',
        angle_unit=unit,
        sketch=_revolve_sketch_from_call(call),
        axis=_revolve_axis_from_call(call),
        angle2=angle2,
        thin=thin,
        thin_unit=thin_unit,
    )


def _find_chamfer_call(tree, feature_name: str, live=()):
    """``(name, call)`` for the one module-scope chamfer, or a Refusal."""
    rows = _chamfer_calls(tree, live)
    if isinstance(rows, Refusal):
        return _rows_or(rows, feature_name)
    matches = [(n, c) for (n, c) in rows if n == feature_name]
    if not matches:
        return Refusal(
            f'No call in this file makes {feature_name}.',
            'An edit rewrites the part.chamfer that made the feature, and '
            'this file has none named that at module scope. Give it a '
            'name= (or its own assignment) and edit again.')
    if len(matches) > 1:
        return Refusal(
            f'This file makes {feature_name} more than once.',
            'Two calls with the same name is a file the run itself will '
            'disagree with. Rename one and edit again.')
    return matches[0]


def _chamfer_calls(tree, live=()) -> list:
    """``(name, call)`` for every module-scope ``*.chamfer(...)``."""
    rows = list(_module_scope_calls(tree, {'chamfer'}))
    calls = [value for _v, _a, value in rows]
    autos = _autos_for('Chamfer', calls, tree, live)
    if isinstance(autos, Refusal):
        return autos
    found = []
    for variable, _attr, value in rows:
        named = _const_str(_keyword_value(value, 'name'))
        found.append((_call_label(named, variable, value, autos, live), value))
    return found


def _chamfer_edit_from_call(call, feature_name: str) -> ChamferEdit:
    distance_node = _keyword_value(call, 'distance')
    if distance_node is None and len(call.args) >= 2:
        distance_node = call.args[1]
    distance = None
    if distance_node is not None:
        distance = _length_magnitude(distance_node)
    distance2 = None
    angle = None
    d2 = _keyword_value(call, 'distance2')
    if d2 is not None:
        distance2 = _length_magnitude(d2)
    ang = _keyword_value(call, 'angle')
    if ang is not None:
        angle = _length_magnitude(ang)
    flip_node = _keyword_value(call, 'flip')
    flip = isinstance(flip_node, ast.Constant) and flip_node.value is True
    if angle is not None:
        mode = 'distance-angle'
    elif distance2 is not None:
        mode = 'distance-distance'
    else:
        mode = 'equal'
    return ChamferEdit(
        name=feature_name,
        distance=distance,
        selector=_rounding_selector_from_call(call),
        mode=mode,
        distance2=distance2,
        angle=angle,
        flip=flip,
    )


def _find_loft_call(tree, feature_name: str, live=()):
    """``(name, call)`` for the one module-scope loft, or a Refusal."""
    rows = _loft_calls(tree, live)
    if isinstance(rows, Refusal):
        return _rows_or(rows, feature_name)
    matches = [(n, c) for (n, c) in rows if n == feature_name]
    if not matches:
        return Refusal(
            f'No call in this file makes {feature_name}.',
            'An edit rewrites the part.loft / part.cut_loft that made '
            'the feature, and this file has none named that at module '
            'scope. Give it a name= (or its own assignment) and edit '
            'again.')
    if len(matches) > 1:
        return Refusal(
            f'This file makes {feature_name} more than once.',
            'Two calls with the same name is a file the run itself will '
            'disagree with. Rename one and edit again.')
    return matches[0]


def _loft_calls(tree, live=()) -> list:
    """``(name, call)`` for every module-scope loft / cut_loft."""
    rows = list(_module_scope_calls(tree, _LOFT_ATTRS))
    calls = [value for _v, _a, value in rows]
    autos = _autos_for('Loft', calls, tree, live)
    if isinstance(autos, Refusal):
        return autos
    found = []
    for variable, _attr, value in rows:
        named = _const_str(_keyword_value(value, 'name'))
        found.append((_call_label(named, variable, value, autos, live), value))
    return found


def _loft_call_kind(call) -> str:
    func = getattr(call, 'func', None)
    attr = getattr(func, 'attr', None)
    return attr if attr in _LOFT_ATTRS else 'loft'


def _loft_edit_from_call(call, feature_name: str) -> LoftEdit:
    return LoftEdit(
        name=feature_name,
        sketches=_loft_sketch_names(call),
        guides=_loft_guides_from_call(call),
        call_kind=_loft_call_kind(call),
    )


def _loft_sketch_names(call) -> tuple:
    """Sketch names from positional args, including ``loft([a, b])``."""
    args = list(call.args)
    if len(args) == 1 and isinstance(args[0], (ast.List, ast.Tuple)):
        items = args[0].elts
    else:
        items = args
    names = []
    for item in items:
        if isinstance(item, ast.Name):
            names.append(item.id)
        elif isinstance(item, ast.Constant) and isinstance(item.value, str):
            names.append(item.value)
    return tuple(names)


def _find_draft_call(tree, feature_name: str, live=()):
    """``(name, call)`` for the one module-scope draft, or a Refusal."""
    rows = _draft_calls(tree, live)
    if isinstance(rows, Refusal):
        return _rows_or(rows, feature_name)
    matches = [(n, c) for (n, c) in rows if n == feature_name]
    if not matches:
        return Refusal(
            f'No call in this file makes {feature_name}.',
            'An edit rewrites the part.draft that made the feature, and '
            'this file has none named that at module scope. Give it a '
            'name= (or its own assignment) and edit again.')
    if len(matches) > 1:
        return Refusal(
            f'This file makes {feature_name} more than once.',
            'Two calls with the same name is a file the run itself will '
            'disagree with. Rename one and edit again.')
    return matches[0]


def _draft_calls(tree, live=()) -> list:
    """``(name, call)`` for every module-scope ``*.draft(...)``."""
    rows = list(_module_scope_calls(tree, {'draft'}))
    calls = [value for _v, _a, value in rows]
    autos = _autos_for('Draft', calls, tree, live)
    if isinstance(autos, Refusal):
        return autos
    found = []
    for variable, _attr, value in rows:
        named = _const_str(_keyword_value(value, 'name'))
        found.append((_call_label(named, variable, value, autos, live), value))
    return found


def _draft_edit_from_call(call, feature_name: str, angle_unit: str,
                          *, source: str = '') -> 'DraftEdit | Refusal':
    angle_node = _keyword_value(call, 'angle')
    if angle_node is None and len(call.args) >= 2:
        angle_node = call.args[1]
    angle = None
    unit = angle_unit or 'degree'
    source_unit = ''
    source_magnitude = None
    input_unit = unit
    if angle_node is not None:
        read = _read_quantity_for_display(angle_node, source, angle_unit)
        if isinstance(read, Refusal):
            return read
        angle, input_unit, source_unit, source_magnitude = read
        unit = input_unit or unit
    return DraftEdit(
        name=feature_name,
        angle=angle,
        angle_unit=unit,
        faces=_draft_faces_from_call(call),
        direction=_draft_direction_from_call(call),
        neutral=_draft_neutral_from_call(call),
        input_unit=input_unit,
        source_unit=source_unit,
        source_magnitude=source_magnitude,
    )


def _find_shell_call(tree, feature_name: str, live=()):
    """``(name, call)`` for the one module-scope shell, or a Refusal."""
    rows = _shell_calls(tree, live)
    if isinstance(rows, Refusal):
        return _rows_or(rows, feature_name)
    matches = [(n, c) for (n, c) in rows if n == feature_name]
    if not matches:
        return Refusal(
            f'No call in this file makes {feature_name}.',
            'An edit rewrites the part.shell that made the feature, and '
            'this file has none named that at module scope. Give it a '
            'name= (or its own assignment) and edit again.')
    if len(matches) > 1:
        return Refusal(
            f'This file makes {feature_name} more than once.',
            'Two calls with the same name is a file the run itself will '
            'disagree with. Rename one and edit again.')
    return matches[0]


def _shell_calls(tree, live=()) -> list:
    """``(name, call)`` for every module-scope ``*.shell(...)``."""
    rows = list(_module_scope_calls(tree, {'shell'}))
    calls = [value for _v, _a, value in rows]
    autos = _autos_for('Skin', calls, tree, live)
    if isinstance(autos, Refusal):
        return autos
    found = []
    for variable, _attr, value in rows:
        named = _const_str(_keyword_value(value, 'name'))
        found.append((_call_label(named, variable, value, autos, live), value))
    return found


def _shell_edit_from_call(call, feature_name: str, *, source: str = '',
                          display_unit: str = '') -> 'ShellEdit | Refusal':
    thickness_node = _keyword_value(call, 'thickness')
    if thickness_node is None and call.args:
        thickness_node = call.args[0]
    thickness = None
    input_unit = display_unit
    source_unit = ''
    source_magnitude = None
    if thickness_node is not None:
        read = _read_quantity_for_display(
            thickness_node, source, display_unit)
        if isinstance(read, Refusal):
            return read
        thickness, input_unit, source_unit, source_magnitude = read
    openings_node = _keyword_value(call, 'openings')
    if openings_node is None and len(call.args) >= 2:
        openings_node = call.args[1]
    openings, writable = _openings_from_node(openings_node)
    if not writable:
        openings = _chrome_names_from_node(openings_node)
    override_node = _keyword_value(call, 'face_thickness')
    overrides, override_writable = _face_thickness_from_node(override_node)
    emit_unit = ''
    if thickness_node is not None:
        emit_unit = _unit_of(thickness_node) or ''
    return _stamp_shell_emit_unit(ShellEdit(
        name=feature_name,
        thickness=thickness,
        openings=openings,
        openings_writable=writable,
        face_thickness=overrides,
        face_thickness_writable=override_writable,
        input_unit=input_unit,
        source_unit=source_unit,
        source_magnitude=source_magnitude,
    ), emit_unit)


def rib_edit_from_feature(feature, *, unit: str = 'mm') -> RibEdit:
    """What the dialog should show, from the built feature's stamps."""
    params = getattr(feature, 'params', None) or {}
    thickness = None
    si = params.get('thickness_si')
    if si is not None:
        thickness = _si_to_unit(float(si), unit)
    return RibEdit(
        name=str(getattr(feature, 'name', '') or ''),
        thickness=thickness,
        thickness_side=str(params.get('thickness_side') or 'midplane'),
        direction=str(params.get('direction') or 'parallel'),
        flip=bool(params.get('flip')),
        sketch=str(params.get('sketch') or ''),
        input_unit=unit,
    )


def rib_edit_from_source(source: str, feature_name: str, feature=None,
                         *, unit: str = 'mm', live=()
                         ) -> 'RibEdit | Refusal':
    """Read the named ``part.rib`` call, falling back to feature stamps."""
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    found = _find_rib_call(tree, feature_name, live)
    if isinstance(found, Refusal):
        if feature is not None and editable_kind(feature) == 'rib':
            return rib_edit_from_feature(feature, unit=unit)
        return found
    _name, call = found
    file_unit = unit or _file_unit(tree, source=source)
    edit = _rib_edit_from_call(
        call, feature_name, source=source, display_unit=file_unit)
    if isinstance(edit, Refusal):
        return edit
    if feature is not None and editable_kind(feature) == 'rib':
        stamped = rib_edit_from_feature(feature, unit=file_unit)
        edit = RibEdit(
            name=feature_name,
            thickness=(edit.thickness if edit.thickness is not None
                       else stamped.thickness),
            thickness_side=edit.thickness_side or stamped.thickness_side,
            direction=edit.direction or stamped.direction,
            flip=edit.flip if _keyword(call, 'flip') else stamped.flip,
            sketch=edit.sketch or stamped.sketch,
            input_unit=edit.input_unit or stamped.input_unit,
            source_unit=edit.source_unit,
            source_magnitude=edit.source_magnitude,
        )
    return edit


def _find_rib_call(tree, feature_name: str, live=()):
    """``(name, call)`` for the one module-scope rib, or a Refusal."""
    rows = _rib_calls(tree, live)
    if isinstance(rows, Refusal):
        return _rows_or(rows, feature_name)
    matches = [(n, c) for (n, c) in rows if n == feature_name]
    if not matches:
        return Refusal(
            f'No call in this file makes {feature_name}.',
            'An edit rewrites the part.rib that made the feature, and '
            'this file has none named that at module scope. Give it a '
            'name= (or its own assignment) and edit again.')
    if len(matches) > 1:
        return Refusal(
            f'This file makes {feature_name} more than once.',
            'Two calls with the same name is a file the run itself will '
            'disagree with. Rename one and edit again.')
    return matches[0]


def _rib_calls(tree, live=()) -> list:
    """``(name, call)`` for every module-scope ``*.rib(...)``."""
    rows = list(_module_scope_calls(tree, {'rib'}))
    calls = [value for _v, _a, value in rows]
    autos = _autos_for('Rib', calls, tree, live)
    if isinstance(autos, Refusal):
        return autos
    found = []
    for variable, _attr, value in rows:
        named = _const_str(_keyword_value(value, 'name'))
        found.append((_call_label(named, variable, value, autos, live), value))
    return found


def _rib_edit_from_call(call, feature_name: str, *, source: str = '',
                        display_unit: str = '') -> 'RibEdit | Refusal':
    thickness_node = _keyword_value(call, 'thickness')
    if thickness_node is None and len(call.args) >= 2:
        thickness_node = call.args[1]
    thickness = None
    source_unit = ''
    source_magnitude = None
    input_unit = display_unit
    if thickness_node is not None:
        parsed = parse_quantity_node(thickness_node, source or None)
        if isinstance(parsed, Refusal):
            return parsed
        if parsed is not None:
            source_magnitude = float(parsed['magnitude'])
            source_unit = str(parsed['unit_name'] or '')
            thickness = source_magnitude
            if display_unit and source_unit:
                converted = convert_magnitude(
                    source_magnitude, source_unit, display_unit,
                    source=source)
                if isinstance(converted, Refusal):
                    return converted
                thickness = converted
                input_unit = display_unit
            elif source_unit:
                input_unit = source_unit
        else:
            thickness = _length_magnitude(thickness_node)
            source_unit = _unit_of(thickness_node) or display_unit
            source_magnitude = thickness
            if (thickness is not None and display_unit and source_unit
                    and source_unit != display_unit):
                converted = convert_magnitude(
                    thickness, source_unit, display_unit, source=source)
                if isinstance(converted, Refusal):
                    return converted
                thickness = converted
                input_unit = display_unit
    side_node = _keyword_value(call, 'thickness_side')
    direction_node = _keyword_value(call, 'direction')
    flip_node = _keyword_value(call, 'flip')
    flip = False
    if flip_node is not None and isinstance(flip_node, ast.Constant):
        flip = bool(flip_node.value)
    sketch = ''
    if call.args and isinstance(call.args[0], ast.Name):
        sketch = call.args[0].id
    return RibEdit(
        name=feature_name,
        thickness=thickness,
        thickness_side=_const_str(side_node) or 'midplane',
        direction=_const_str(direction_node) or 'parallel',
        flip=flip,
        sketch=sketch,
        input_unit=input_unit,
        source_unit=source_unit,
        source_magnitude=source_magnitude,
    )

def _find_named_attr_call(tree, feature_name: str, attr: str, prefix: str,
                          live=()):
    """``(name, call)`` for one module-scope ``part.<attr>``, or a Refusal."""
    rows = list(_module_scope_calls(tree, {attr}))
    calls = [value for _v, _a, value in rows]
    autos = _autos_for(prefix, calls, tree, live)
    if isinstance(autos, Refusal):
        return autos
    found = []
    for variable, _attr, value in rows:
        named = _const_str(_keyword_value(value, 'name'))
        found.append((_call_label(named, variable, value, autos, live), value))
    matches = [(n, c) for (n, c) in found if n == feature_name]
    if not matches:
        return Refusal(
            f'No call in this file makes {feature_name}.',
            f'An edit rewrites the part.{attr} that made the feature, '
            'and this file has none named that at module scope. Give '
            'it a name= (or its own assignment) and edit again.')
    if len(matches) > 1:
        return Refusal(
            f'This file makes {feature_name} more than once.',
            'Two calls with the same name is a file the run itself will '
            'disagree with. Rename one and edit again.')
    return matches[0]


def _find_thicken_call(tree, feature_name: str, live=()):
    return _find_named_attr_call(
        tree, feature_name, 'thicken', 'Thicken', live)


def _find_offset_face_call(tree, feature_name: str, live=()):
    return _find_named_attr_call(
        tree, feature_name, 'offset_face', 'Offset', live)


def _find_delete_face_call(tree, feature_name: str, live=()):
    return _find_named_attr_call(
        tree, feature_name, 'delete_face', 'DeleteFace', live)


def _thicken_edit_from_call(call, feature_name: str, unit: str,
                            *, source: str = '') -> 'ThickenEdit | Refusal':
    thickness_node = _keyword_value(call, 'thickness')
    if thickness_node is None and len(call.args) >= 2:
        thickness_node = call.args[1]
    thickness = None
    file_unit = unit or 'mm'
    input_unit = file_unit
    source_unit = ''
    source_magnitude = None
    source_magnitude2 = None
    if thickness_node is not None:
        read = _read_quantity_for_display(thickness_node, source, unit)
        if isinstance(read, Refusal):
            return read
        thickness, input_unit, source_unit, source_magnitude = read
        file_unit = input_unit or file_unit
    faces = _faces_from_first_arg(call)
    sketch = ''
    if not faces and call.args:
        if isinstance(call.args[0], ast.Name):
            sketch = call.args[0].id
    side_node = _keyword_value(call, 'side')
    side = 'one'
    if side_node is not None:
        side = _const_str(side_node) or 'one'
    flip_node = _keyword_value(call, 'flip')
    flip = False
    if flip_node is not None:
        flip = bool(getattr(flip_node, 'value', False))
    t2_node = _keyword_value(call, 'thickness2')
    thickness2 = None
    source_unit2 = ''
    if t2_node is not None:
        read_t2 = _read_quantity_for_display(t2_node, source, file_unit)
        if isinstance(read_t2, Refusal):
            return read_t2
        thickness2, _t2_unit, source_unit2, source_magnitude2 = read_t2
    return ThickenEdit(
        name=feature_name,
        thickness=thickness,
        thickness2=thickness2,
        unit=file_unit,
        faces=faces,
        sketch=sketch,
        side=side,
        flip=flip,
        input_unit=input_unit,
        source_unit=source_unit,
        source_unit2=source_unit2,
        source_magnitude=source_magnitude,
        source_magnitude2=source_magnitude2,
    )


def _offset_face_edit_from_call(call, feature_name: str, unit: str
                               ) -> OffsetFaceEdit:
    distance_node = _keyword_value(call, 'distance')
    if distance_node is None and len(call.args) >= 2:
        distance_node = call.args[1]
    distance = None
    file_unit = unit or 'mm'
    if distance_node is not None:
        distance = _length_magnitude(distance_node)
        file_unit = _unit_of(distance_node) or file_unit
    return OffsetFaceEdit(
        name=feature_name,
        distance=distance,
        unit=file_unit,
        faces=_faces_from_first_arg(call),
    )


def _delete_face_edit_from_call(call, feature_name: str) -> DeleteFaceEdit:
    return DeleteFaceEdit(
        name=feature_name,
        faces=_faces_from_first_arg(call),
    )


def _faces_from_first_arg(call) -> tuple:
    """Face identifiers from the first positional argument."""
    if not call.args:
        node = _keyword_value(call, 'faces') or _keyword_value(call, 'face')
    else:
        node = call.args[0]
    if node is None:
        return ()
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return (node.value,)
    if isinstance(node, (ast.List, ast.Tuple)):
        names = []
        for item in node.elts:
            if isinstance(item, ast.Constant) and isinstance(item.value, str):
                names.append(item.value)
        return tuple(names)
    return ()

def _find_sweep_call(tree, feature_name: str, live=()):
    """``(name, kind, call)`` for the one module-scope sweep, or a Refusal."""
    rows = _sweep_calls(tree, live)
    if isinstance(rows, Refusal):
        return _rows_or(rows, feature_name)
    matches = [(n, k, c) for (n, k, c) in rows
               if n == feature_name]
    if not matches:
        return _miss(
            tree, feature_name, live,
            f'No call in this file makes {feature_name}.',
            'An edit rewrites the part.sweep / part.cut_sweep that '
            'made the feature, and this file has none named that at '
            'module scope. Give it a name= (or its own assignment) '
            'and edit again.')
    if len(matches) > 1:
        return Refusal(
            f'This file makes {feature_name} more than once.',
            'Two calls with the same name is a file the run itself will '
            'disagree with. Rename one and edit again.')
    return matches[0]


def _sweep_calls(tree, live=()) -> list:
    """``(name, kind, call)`` for every module-scope sweep."""
    rows = list(_module_scope_calls(tree, _SWEEP_ATTRS))
    sweeps = [value for _v, attr, value in rows if attr != 'cut_sweep']
    cuts = [value for _v, attr, value in rows if attr == 'cut_sweep']
    sweep_autos = _autos_for('Sweep', sweeps, tree, live)
    cut_autos = _autos_for('CutSweep', cuts, tree, live)
    if _is_run_first(sweep_autos):
        return sweep_autos
    if _is_run_first(cut_autos):
        return cut_autos
    found = []
    for variable, attr, value in rows:
        autos = cut_autos if attr == 'cut_sweep' else sweep_autos
        if isinstance(autos, Refusal):
            continue
        named = _const_str(_keyword_value(value, 'name'))
        found.append((
            _call_label(named, variable, value, autos, live), attr, value))
    return found


def _sweep_edit_from_call(call, feature_name: str, call_kind: str,
                          tree=None) -> SweepEdit:
    length_node = _keyword_value(call, 'length')
    if length_node is None and len(call.args) >= 3:
        length_node = call.args[2]
    length = None
    if length_node is not None:
        length = _length_magnitude(length_node)
    path_feature = _ident_source(_keyword_value(call, 'path_feature'))
    orientation = _const_str(_keyword_value(call, 'orientation')) or 'auto'
    twist_node = _keyword_value(call, 'twist_rad')
    twist_deg = 0.0
    if twist_node is not None:
        mag = _length_magnitude(twist_node)
        if mag is not None:
            twist_deg = float(mag) * 180.0 / 3.141592653589793
    scale_node = _keyword_value(call, 'scale')
    scale = 1.0
    if isinstance(scale_node, (ast.Tuple, ast.List)) and scale_node.elts:
        mag = _length_magnitude(scale_node.elts[-1])
        if mag is not None:
            scale = float(mag)
    elif scale_node is not None:
        mag = _length_magnitude(scale_node)
        if mag is not None:
            scale = float(mag)
    binormal = ()
    binormal_node = _keyword_value(call, 'binormal')
    if isinstance(binormal_node, (ast.Tuple, ast.List)):
        coords = []
        for elt in binormal_node.elts:
            mag = _length_magnitude(elt)
            if mag is None:
                coords = []
                break
            coords.append(float(mag))
        if len(coords) == 3:
            binormal = tuple(coords)
    path_kind = 'sketch' if _sweep_spine_from_call(call) else 'straight'
    helix_radius = helix_pitch = helix_turns = helix_end_radius = None
    helix_hand = 'right'
    polyline_points = ()
    if path_feature:
        path_kind = _path_kind_from_tree(tree, path_feature)
        path_row = _find_path_call(tree, path_feature)
        if path_row is not None:
            _pname, path_attr, path_call = path_row
            if path_attr == 'polyline_path':
                path_kind = 'polyline'
                polyline_points = _polyline_points_from_call(path_call)
            else:
                path_kind = 'helix'
                helix_radius, helix_pitch, helix_turns, helix_hand, \
                    helix_end_radius = _helix_fields_from_call(path_call)
    return SweepEdit(
        name=feature_name,
        length=length,
        call_kind=call_kind if call_kind in _SWEEP_ATTRS else 'sweep',
        sketch_start=_sweep_start_from_call(call),
        sketch_end=_sweep_end_from_call(call),
        spine=_sweep_spine_from_call(call),
        path_kind=path_kind,
        path_feature=path_feature,
        orientation=orientation,
        twist_deg=twist_deg,
        scale=scale,
        binormal=binormal,
        helix_radius=helix_radius,
        helix_pitch=helix_pitch,
        helix_turns=helix_turns,
        helix_hand=helix_hand,
        helix_end_radius=helix_end_radius,
        polyline_points=polyline_points,
        has_twist_law=_keyword_value(call, 'twist_law') is not None,
    )


def _live_name(item):
    """Feature name from a Feature node or a ``(name, kind, counter)`` row."""
    if isinstance(item, (tuple, list)) and item:
        return item[0]
    return getattr(item, 'name', None)


def _live_kind(item):
    if isinstance(item, (tuple, list)) and len(item) > 1:
        return item[1]
    return getattr(item, 'kind', None)


def _live_params(item):
    return getattr(item, 'params', None) or {}


def _path_kind_from_tree(tree, path_feature: str) -> str:
    """``helix`` or ``polyline`` from the named path call."""
    row = _find_path_call(tree, path_feature)
    if row is None:
        return 'helix'
    return 'polyline' if row[1] == 'polyline_path' else 'helix'


def _find_path_call(tree, path_feature: str):
    """``(name, attr, call)`` for ``part.helix`` / ``part.polyline_path``."""
    if tree is None or not path_feature:
        return None
    for variable, attr, call in _module_scope_calls(tree, _PATH_ATTRS):
        named = _const_str(_keyword_value(call, 'name')) or variable
        if named == path_feature or variable == path_feature:
            return (named or path_feature, attr, call)
    return None


def _helix_fields_from_call(call):
    radius = _length_magnitude(_keyword_value(call, 'radius'))
    pitch = _length_magnitude(_keyword_value(call, 'pitch'))
    turns = _length_magnitude(_keyword_value(call, 'turns'))
    hand = _const_str(_keyword_value(call, 'hand')) or 'right'
    end_radius = _length_magnitude(_keyword_value(call, 'end_radius'))
    return radius, pitch, turns, hand, end_radius


def _polyline_points_from_call(call) -> tuple:
    node = call.args[0] if call.args else _keyword_value(call, 'points')
    if not isinstance(node, (ast.List, ast.Tuple)):
        return ()
    points = []
    for elt in node.elts:
        if not isinstance(elt, (ast.Tuple, ast.List)) or len(elt.elts) < 3:
            return ()
        coords = [_length_magnitude(value) for value in elt.elts[:3]]
        if any(coord is None for coord in coords):
            return ()
        points.append(tuple(float(coord) for coord in coords))
    return tuple(points)


def _scale_is_law(node) -> bool:
    """True when ``scale=`` is a named law or a sample tuple, not (1, s)."""
    if node is None:
        return False
    if isinstance(node, ast.Name):
        return True
    if isinstance(node, ast.Call):
        return True
    if isinstance(node, (ast.Tuple, ast.List)) and len(node.elts) > 2:
        return True
    return False


def _apply_sweep_general_fields(source, call, edit, file_unit, spans, insert):
    """Write or drop orientation / twist / scale / binormal on the sweep."""
    binormal = tuple(getattr(edit, 'binormal', ()) or ())
    orientation = getattr(edit, 'orientation', 'auto') or 'auto'
    if orientation == 'binormal' and len(binormal) != 3:
        orientation = 'auto'
    ori_kw = _keyword(call, 'orientation')
    if orientation != 'auto':
        text = repr(orientation)
        if ori_kw is not None:
            spans.append(_Span.over(ori_kw.value, text))
        else:
            insert.append(f'orientation={text}')
    elif ori_kw is not None:
        spans.append(_drop_keyword(source, ori_kw))

    twist_deg = float(getattr(edit, 'twist_deg', 0.0) or 0.0)
    twist_kw = _keyword(call, 'twist_rad')
    if abs(twist_deg) > 1e-12:
        twist_text = f'{twist_deg * 3.141592653589793 / 180.0:.12g}'
        if twist_kw is not None:
            spans.append(_Span.over(twist_kw.value, twist_text))
        else:
            insert.append(f'twist_rad={twist_text}')
    elif twist_kw is not None:
        spans.append(_drop_keyword(source, twist_kw))

    scale = float(getattr(edit, 'scale', 1.0) or 1.0)
    scale_kw = _keyword(call, 'scale')
    if scale_kw is not None and _scale_is_law(scale_kw.value):
        pass
    elif abs(scale - 1.0) > 1e-12:
        scale_text = f'(1, {scale:g})'
        if scale_kw is not None:
            spans.append(_Span.over(scale_kw.value, scale_text))
        else:
            insert.append(f'scale={scale_text}')
    elif scale_kw is not None:
        spans.append(_drop_keyword(source, scale_kw))

    bin_kw = _keyword(call, 'binormal')
    if orientation == 'binormal' and len(binormal) == 3:
        bin_text = repr(tuple(float(c) for c in binormal))
        if bin_kw is not None:
            spans.append(_Span.over(bin_kw.value, bin_text))
        else:
            insert.append(f'binormal={bin_text}')
    elif bin_kw is not None:
        spans.append(_drop_keyword(source, bin_kw))


def _apply_sweep_path_edit(source, path_row, edit, file_unit, spans):
    """Rewrite helix / polyline parameters, or the path-call kind."""
    _name, path_attr, path_call = path_row
    path_kind = getattr(edit, 'path_kind', '') or ''
    path_insert: list[str] = []
    if path_kind == 'helix':
        if path_attr != 'helix':
            spans.append(_Span.over(
                path_call, _helix_call_text(edit, file_unit)))
            return
        _rewrite_helix_keywords(
            source, path_call, edit, file_unit, spans, path_insert)
    elif path_kind == 'polyline':
        if path_attr != 'polyline_path':
            spans.append(_Span.over(
                path_call, _polyline_call_text(edit, file_unit)))
            return
        points = getattr(edit, 'polyline_points', ()) or ()
        if points:
            node = (
                path_call.args[0] if path_call.args
                else _keyword_value(path_call, 'points')
            )
            if node is not None:
                spans.append(_Span.over(
                    node, _format_polyline_points(points, file_unit)))
    if path_insert:
        spans.append(_insert_keywords(source, path_call, path_insert))


def _rewrite_helix_keywords(source, call, edit, file_unit, spans, insert):
    for name, value in (
            ('radius', getattr(edit, 'helix_radius', None)),
            ('pitch', getattr(edit, 'helix_pitch', None)),
            ('end_radius', getattr(edit, 'helix_end_radius', None))):
        kw = _keyword(call, name)
        if value is None:
            if kw is not None and name == 'end_radius':
                spans.append(_drop_keyword(source, kw))
            continue
        unit = file_unit
        if kw is not None:
            unit = _unit_of(kw.value) or file_unit
            spans.append(_Span.over(
                kw.value, f'{format_magnitude(value)} * {unit}'))
        else:
            insert.append(f'{name}={format_magnitude(value)} * {file_unit}')
    turns = getattr(edit, 'helix_turns', None)
    turns_kw = _keyword(call, 'turns')
    if turns is not None:
        text = f'{float(turns):g}'
        if turns_kw is not None:
            spans.append(_Span.over(turns_kw.value, text))
        else:
            insert.append(f'turns={text}')
    hand = getattr(edit, 'helix_hand', None) or 'right'
    hand_kw = _keyword(call, 'hand')
    if hand_kw is not None:
        spans.append(_Span.over(hand_kw.value, repr(hand)))
    elif hand != 'right':
        insert.append(f'hand={hand!r}')


def _helix_call_text(edit, unit: str) -> str:
    radius = edit.helix_radius if edit.helix_radius is not None else 20.0
    pitch = edit.helix_pitch if edit.helix_pitch is not None else 15.0
    turns = edit.helix_turns if edit.helix_turns is not None else 2.0
    args = [
        f'radius={format_magnitude(radius)} * {unit}',
        f'pitch={format_magnitude(pitch)} * {unit}',
        f'turns={float(turns):g}',
        f'hand={edit.helix_hand!r}',
    ]
    if edit.helix_end_radius is not None:
        args.append(
            f'end_radius={format_magnitude(edit.helix_end_radius)} * {unit}')
    name = edit.path_feature or 'Helix'
    args.append(f'name={name!r}')
    return f'part.helix({", ".join(args)})'


def _polyline_call_text(edit, unit: str) -> str:
    points = edit.polyline_points or ((0.0, 0.0, 0.0), (40.0, 0.0, 15.0))
    name = edit.path_feature or 'Path'
    return (
        f'part.polyline_path({_format_polyline_points(points, unit)}, '
        f'name={name!r})'
    )


def _format_polyline_points(points, unit: str) -> str:
    rows = ', '.join(
        f'({format_magnitude(p[0])} * {unit}, '
        f'{format_magnitude(p[1])} * {unit}, '
        f'{format_magnitude(p[2])} * {unit})'
        for p in points
    )
    return f'[{rows}]'


def _find_mirror_call(tree, feature_name: str, live=()):
    """``(name, call)`` for the one module-scope mirror, or a Refusal."""
    rows = _mirror_calls(tree, live)
    if isinstance(rows, Refusal):
        return _rows_or(rows, feature_name)
    matches = [(n, c) for (n, c) in rows if n == feature_name]
    if not matches:
        return Refusal(
            f'No call in this file makes {feature_name}.',
            'An edit rewrites the part.mirror that made the feature, and '
            'this file has none named that at module scope. Give it a '
            'name= (or its own assignment) and edit again.')
    if len(matches) > 1:
        return Refusal(
            f'This file makes {feature_name} more than once.',
            'Two calls with the same name is a file the run itself will '
            'disagree with. Rename one and edit again.')
    return matches[0]


def _mirror_calls(tree, live=()) -> list:
    """``(name, call)`` for every module-scope ``*.mirror(...)``."""
    rows = list(_module_scope_calls(tree, {'mirror'}))
    calls = [value for _v, _a, value in rows]
    autos = _autos_for('Mir', calls, tree, live)
    if isinstance(autos, Refusal):
        return autos
    found = []
    for variable, _attr, value in rows:
        named = _const_str(_keyword_value(value, 'name'))
        found.append((_call_label(named, variable, value, autos, live), value))
    return found


def _mirror_edit_from_call(call, feature_name: str) -> MirrorEdit:
    return MirrorEdit(
        name=feature_name,
        feature=_pattern_seed_from_call(call),
        plane=_mirror_plane_from_call(call),
    )


def _find_pattern_linear_call(tree, feature_name: str, live=()):
    """``(name, call)`` for the one module-scope linear pattern, or a Refusal."""
    rows = _pattern_linear_calls(tree, live)
    if isinstance(rows, Refusal):
        return _rows_or(rows, feature_name)
    matches = [(n, c) for (n, c) in rows
               if n == feature_name]
    if not matches:
        return Refusal(
            f'No call in this file makes {feature_name}.',
            'An edit rewrites the part.pattern_linear that made the '
            'feature, and this file has none named that at module '
            'scope. Give it a name= (or its own assignment) and '
            'edit again.')
    if len(matches) > 1:
        return Refusal(
            f'This file makes {feature_name} more than once.',
            'Two calls with the same name is a file the run itself will '
            'disagree with. Rename one and edit again.')
    return matches[0]


def _pattern_linear_calls(tree, live=()) -> list:
    """``(name, call)`` for every module-scope ``*.pattern_linear(...)``."""
    rows = list(_module_scope_calls(tree, {'pattern_linear'}))
    calls = [value for _v, _a, value in rows]
    autos = _autos_for('Pat', calls, tree, live)
    if isinstance(autos, Refusal):
        return autos
    found = []
    for variable, _attr, value in rows:
        named = _const_str(_keyword_value(value, 'name'))
        found.append((_call_label(named, variable, value, autos, live), value))
    return found


def _pattern_linear_edit_from_call(call, feature_name: str
                                  ) -> PatternLinearEdit:
    spacing_node = _keyword_value(call, 'spacing')
    if spacing_node is None and len(call.args) >= 3:
        spacing_node = call.args[2]
    spacing = None
    if spacing_node is not None:
        spacing = _length_magnitude(spacing_node)
    count_node = _keyword_value(call, 'count')
    count = _const_int(count_node) if count_node is not None else None
    return PatternLinearEdit(
        name=feature_name,
        spacing=spacing,
        feature=_pattern_seed_from_call(call),
        direction=_pattern_direction_from_call(call),
        count=count,
    )


def _find_pattern_circular_call(tree, feature_name: str, live=()):
    """``(name, call)`` for the one module-scope circular pattern, or a Refusal."""
    rows = _pattern_circular_calls(tree, live)
    if isinstance(rows, Refusal):
        return _rows_or(rows, feature_name)
    matches = [(n, c) for (n, c) in rows
               if n == feature_name]
    if not matches:
        return Refusal(
            f'No call in this file makes {feature_name}.',
            'An edit rewrites the part.pattern_circular that made the '
            'feature, and this file has none named that at module '
            'scope. Give it a name= (or its own assignment) and '
            'edit again.')
    if len(matches) > 1:
        return Refusal(
            f'This file makes {feature_name} more than once.',
            'Two calls with the same name is a file the run itself will '
            'disagree with. Rename one and edit again.')
    return matches[0]


def _pattern_circular_calls(tree, live=()) -> list:
    """``(name, call)`` for every module-scope ``*.pattern_circular(...)``."""
    rows = list(_module_scope_calls(tree, {'pattern_circular'}))
    calls = [value for _v, _a, value in rows]
    autos = _autos_for('CPat', calls, tree, live)
    if isinstance(autos, Refusal):
        return autos
    found = []
    for variable, _attr, value in rows:
        named = _const_str(_keyword_value(value, 'name'))
        found.append((_call_label(named, variable, value, autos, live), value))
    return found


def _pattern_circular_edit_from_call(call, feature_name: str, angle_unit: str
                                    ) -> PatternCircularEdit:
    count_node = _keyword_value(call, 'count')
    count = _const_int(count_node) if count_node is not None else None
    angle_node = _keyword_value(call, 'angle')
    angle = None
    unit = angle_unit or 'degree'
    if angle_node is not None:
        angle = _length_magnitude(angle_node)
        unit = _unit_of(angle_node) or unit
    return PatternCircularEdit(
        name=feature_name,
        count=count,
        feature=_pattern_seed_from_call(call),
        axis=_pattern_axis_from_call(call),
        angle=angle,
        angle_unit=unit,
    )


def _find_pattern_curve_call(tree, feature_name: str, live=()):
    """``(name, call)`` for the one module-scope curve pattern, or a Refusal."""
    return _find_named_attr_call(
        tree, feature_name, 'pattern_curve', 'CrvPat', live)


def _pattern_curve_edit_from_call(call, feature_name: str) -> PatternCurveEdit:
    count_node = _keyword_value(call, 'count')
    if count_node is None and len(call.args) >= 3:
        count_node = call.args[2]
    count = _const_int(count_node) if count_node is not None else None
    align_node = _keyword_value(call, 'align')
    align = _const_str(align_node) or 'none'
    return PatternCurveEdit(
        name=feature_name,
        count=count,
        align=align,
        feature=_pattern_seed_from_call(call),
        curve=_pattern_curve_from_call(call),
    )


def _find_pattern_sketch_call(tree, feature_name: str, live=()):
    """``(name, call)`` for the one module-scope sketch pattern, or a Refusal."""
    return _find_named_attr_call(
        tree, feature_name, 'pattern_sketch', 'SkPat', live)


def _pattern_sketch_edit_from_call(call, feature_name: str
                                   ) -> PatternSketchEdit:
    count_node = _keyword_value(call, 'count')
    count = _const_int(count_node) if count_node is not None else None
    return PatternSketchEdit(
        name=feature_name,
        count=count,
        feature=_pattern_seed_from_call(call),
        sketch=_pattern_sketch_from_call(call),
    )


def _find_pattern_fill_call(tree, feature_name: str, live=()):
    """``(name, call)`` for the one module-scope fill pattern, or a Refusal."""
    return _find_named_attr_call(
        tree, feature_name, 'pattern_fill', 'FillPat', live)


def _pattern_fill_edit_from_call(call, feature_name: str) -> PatternFillEdit:
    spacing_node = _keyword_value(call, 'spacing')
    if spacing_node is None and len(call.args) >= 3:
        spacing_node = call.args[2]
    spacing = None
    if spacing_node is not None:
        spacing = _length_magnitude(spacing_node)
    count_node = _keyword_value(call, 'count')
    count = _const_int(count_node) if count_node is not None else None
    return PatternFillEdit(
        name=feature_name,
        spacing=spacing,
        feature=_pattern_seed_from_call(call),
        sketch=_pattern_sketch_from_call(call),
        count=count,
    )


def format_rounding_selector(names) -> str:
    """``Boss1.top`` or ``a, b`` — or the stay-put note when empty.

    Chrome only. The rewrite never touches the selector; this is what
    the dialog prints so a radius-only form still names the edges.
    """
    items = tuple(str(n) for n in (names or ()) if n)
    if items:
        return ', '.join(items)
    return '(faces / edges stay put)'


def format_revolve_sketch(name: str) -> str:
    """``hub_profile`` — or the stay-put note when empty.

    Chrome only. The rewrite never touches the sketch; this is what
    the dialog prints so an angle-only form still names the profile.
    """
    text = str(name or '').strip()
    return text or '(sketch stays put)'


def format_revolve_axis(name: str) -> str:
    """``part.axis.Z`` — or the stay-put note when empty.

    Chrome only. The rewrite never touches the axis.
    """
    text = str(name or '').strip()
    return text or '(axis stays put)'


def format_sweep_start(name: str) -> str:
    """``large_end`` — or the stay-put note when empty.

    Chrome only. The rewrite never touches the start section.
    """
    text = str(name or '').strip()
    return text or '(start stays put)'


def format_sweep_end(name: str) -> str:
    """``small_end`` — or the stay-put note when empty.

    Chrome only. The rewrite never touches the end section.
    """
    text = str(name or '').strip()
    return text or '(end stays put)'


def format_sweep_spine(name: str) -> str:
    """``elbow`` — or the stay-put note when empty.

    Chrome only. The rewrite never touches the spine.
    """
    text = str(name or '').strip()
    return text or '(spine stays put)'


def format_loft_sections(names) -> str:
    """``inlet, outlet`` — or the stay-put note when empty.

    The dialog shows this as the sections field; a rewrite can
    replace the positional args when the author edits them.
    """
    items = tuple(str(n) for n in (names or ()) if n)
    if items:
        return ', '.join(items)
    return '(sections stay put)'


def format_loft_guides(names) -> str:
    """``rail`` — or the stay-put note when empty.

    Chrome only. The rewrite never touches the guides.
    """
    items = tuple(str(n) for n in (names or ()) if n)
    if items:
        return ', '.join(items)
    return '(guides stay put)'


def format_draft_faces(names) -> str:
    """``Boss.side_0`` or ``a, b`` — or the stay-put note when empty.

    Chrome only. The rewrite never touches the faces.
    """
    items = tuple(str(n) for n in (names or ()) if n)
    if items:
        return ', '.join(items)
    return '(faces stay put)'


def format_draft_direction(name: str) -> str:
    """``+Z`` — or the stay-put note when empty.

    Chrome only. The rewrite never touches the pull direction.
    """
    text = str(name or '').strip()
    return text or '(direction stays put)'


def format_draft_neutral(name: str) -> str:
    """``Boss.bottom`` — or the stay-put note when empty.

    Chrome only. The rewrite never touches the neutral face.
    """
    text = str(name or '').strip()
    return text or '(neutral stays put)'


def format_shell_face_thickness(rows) -> str:
    """``Box.bottom = 3 mm``, or the stay-put note when empty."""
    items = []
    for row in rows or ():
        if not row:
            continue
        if isinstance(row, (tuple, list)) and len(row) >= 2:
            unit = row[2] if len(row) >= 3 and row[2] else ''
            label = f'{row[0]} = {row[1]:g}'
            if unit:
                label = f'{label} {unit}'
            items.append(label)
        else:
            items.append(str(row))
    if items:
        return ', '.join(items)
    return '(overrides stay put)'


def format_shell_openings(names) -> str:
    """``Box.top`` or ``a, b`` — or the stay-put note when empty.

    Chrome only when openings are computed. Literal openings stay
    an editable field; this is what the dialog prints when they
    cannot be rewritten.
    """
    items = tuple(str(n) for n in (names or ()) if n)
    if items:
        return ', '.join(items)
    return '(openings stay put)'


def format_pattern_seed(name: str) -> str:
    """``Cut1`` — or the stay-put note when empty.

    Chrome only. The rewrite never touches the seed feature.
    """
    text = str(name or '').strip()
    return text or '(feature stays put)'


def format_pattern_direction(name: str) -> str:
    """``+X`` — or the stay-put note when empty.

    Chrome only. The rewrite never touches the direction.
    """
    text = str(name or '').strip()
    return text or '(direction stays put)'


def format_pattern_count(count) -> str:
    """``4`` — or the stay-put note when empty.

    Chrome only on a linear pattern. The rewrite never touches
    ``count=`` there; this is what the dialog prints.
    """
    if count is None:
        return '(count stays put)'
    try:
        return str(int(count))
    except (TypeError, ValueError):
        return '(count stays put)'


def format_mirror_plane(name: str) -> str:
    """``part.YZ_plane`` — or the stay-put note when empty.

    Chrome only. The rewrite never touches the plane.
    """
    text = str(name or '').strip()
    return text or '(plane stays put)'


def format_pattern_axis(name: str) -> str:
    """``part.axis.Z`` — or the stay-put note when empty.

    Chrome only. The rewrite never touches the axis.
    """
    text = str(name or '').strip()
    return text or '(axis stays put)'


def format_pattern_angle(angle, unit: str = 'degree') -> str:
    """``360 degree`` — or the stay-put note when empty.

    Chrome only on a circular pattern. The rewrite never
    touches ``angle=``.
    """
    if angle is None:
        return '(angle stays put)'
    try:
        return f'{format_magnitude(float(angle))} {unit}'
    except (TypeError, ValueError):
        return '(angle stays put)'


def format_pattern_curve(name: str) -> str:
    """``guide`` — or the stay-put note when empty.

    Chrome only. The rewrite never touches the curve.
    """
    text = str(name or '').strip()
    return text or '(curve stays put)'


def format_pattern_sketch(name: str) -> str:
    """``spots`` — or the stay-put note when empty.

    Chrome only. The rewrite never touches the sketch.
    """
    text = str(name or '').strip()
    return text or '(sketch stays put)'


def format_pattern_equal_spacing() -> str:
    """The curve-pattern spacing chrome. Always equal along the curve."""
    return 'Equal spacing'


def format_pattern_align(align: str) -> str:
    """``none`` / ``tangent`` — or the stay-put note when empty."""
    text = str(align or '').strip()
    return text or '(align stays put)'


def _revolve_sketch_from_params(params) -> str:
    """Sketch name stamped on a revolve feature."""
    name = str((params or {}).get('sketch') or '').strip()
    if not name or name == 'unknown':
        return ''
    return name


def _revolve_axis_from_params(params) -> str:
    """Canonical ``part.axis.X`` / ``Y`` / ``Z`` from the stamp.

    ``CUSTOM`` is a computed direction — unnamed rather than guessed.
    """
    name = str((params or {}).get('axis') or '').strip().upper()
    if name in ('X', 'Y', 'Z'):
        return f'part.axis.{name}'
    return ''


def _revolve_sketch_from_call(call) -> str:
    """The first-arg / ``sketch=`` profile, when it is a name."""
    node = None
    if call.args:
        node = call.args[0]
    if node is None:
        node = _keyword_value(call, 'sketch')
    return _ident_source(node)


def _revolve_axis_from_call(call) -> str:
    """The ``axis=`` expression, when it is a name / attribute / string."""
    return _ident_source(_keyword_value(call, 'axis'))


def _sweep_section_from_params(params, key: str) -> str:
    """Sketch name stamped on a sweep feature."""
    name = str((params or {}).get(key) or '').strip()
    if not name or name == 'unknown':
        return ''
    return name


def _sweep_start_from_call(call) -> str:
    """The first-arg / ``sketch_start=`` profile, when it is a name."""
    node = None
    if call.args:
        node = call.args[0]
    if node is None:
        node = _keyword_value(call, 'sketch_start')
    return _ident_source(node)


def _sweep_end_from_call(call) -> str:
    """The second-arg / ``sketch_end=`` profile, when it is a name."""
    node = None
    if len(call.args) >= 2 and _length_magnitude(call.args[1]) is None:
        node = call.args[1]
    if node is None:
        node = _keyword_value(call, 'sketch_end')
    return _ident_source(node)


def _sweep_spine_from_call(call) -> str:
    """The ``spine=`` expression, when it is a name / attribute / string."""
    return _ident_source(_keyword_value(call, 'spine'))


def _loft_guides_from_params(params) -> tuple:
    """Guide names stamped on a loft feature."""
    raw = (params or {}).get('guides')
    if isinstance(raw, (list, tuple)) and raw:
        return tuple(str(item) for item in raw if item)
    if isinstance(raw, str) and raw:
        return (raw,)
    return ()


def _loft_guides_from_call(call) -> tuple:
    """The ``guides=`` expression, when it is a name / string / list."""
    return _chrome_names_from_node(_keyword_value(call, 'guides'))


def _draft_faces_from_params(params) -> tuple:
    """Face ids stamped on a draft feature."""
    raw = (params or {}).get('faces')
    if isinstance(raw, (list, tuple)) and raw:
        return tuple(str(item) for item in raw if item)
    if isinstance(raw, str) and raw:
        return (raw,)
    return ()


def _draft_faces_from_call(call) -> tuple:
    """The first-arg / ``faces=`` selector, when it is a name / string / list."""
    node = None
    if call.args:
        node = call.args[0]
    if node is None:
        node = _keyword_value(call, 'faces')
    return _chrome_names_from_node(node)


def _draft_direction_from_params(params) -> str:
    """Pull direction stamped on a draft feature."""
    return str((params or {}).get('direction') or '').strip()


def _draft_direction_from_call(call) -> str:
    """The ``direction=`` expression, when it is a name / attribute / string."""
    return _ident_source(_keyword_value(call, 'direction'))


def _draft_neutral_from_params(params) -> str:
    """Neutral face stamped on a draft feature."""
    return str((params or {}).get('neutral') or '').strip()


def _draft_neutral_from_call(call) -> str:
    """The ``neutral=`` expression, when it is a name / attribute / string."""
    return _ident_source(_keyword_value(call, 'neutral'))


def _pattern_seed_from_params(params) -> str:
    """Seed feature name stamped on a mirror / pattern."""
    return str((params or {}).get('feature') or '').strip()


def _pattern_seed_from_call(call) -> str:
    """The first-arg / ``feature=`` seed, when it is a name / string."""
    node = None
    if call.args:
        node = call.args[0]
    if node is None:
        node = _keyword_value(call, 'feature')
    return _ident_source(node)


def _pattern_direction_from_params(params) -> str:
    """Spacing axis stamped on a linear pattern."""
    return str((params or {}).get('direction') or '').strip()


def _pattern_direction_from_call(call) -> str:
    """The ``direction=`` expression, when it is a name / string."""
    node = _keyword_value(call, 'direction')
    if node is None and len(call.args) >= 2:
        node = call.args[1]
    return _ident_source(node)


def _mirror_plane_from_params(params) -> str:
    """Plane stamped on a mirror feature."""
    return str((params or {}).get('plane') or '').strip()


def _mirror_plane_from_call(call) -> str:
    """The second-arg / ``plane=`` expression, when it is a name."""
    node = _keyword_value(call, 'plane')
    if node is None and len(call.args) >= 2:
        node = call.args[1]
    return _ident_source(node)


def _pattern_axis_from_params(params) -> str:
    """Spin axis stamped on a circular pattern.

    ``CUSTOM`` is a computed direction — unnamed rather than guessed.
    A user axis is the feature name (or id), not ``ReferenceAxis('…')``,
    so the dialog can write it back.
    """
    params = params or {}
    name = str(params.get('axis') or '').strip()
    if name.startswith('ReferenceAxis(') and name.endswith(')'):
        name = name[len('ReferenceAxis('):-1].strip().strip("'\"")
    if name.startswith('user:'):
        name = name[5:]
    if not name or name.upper() == 'CUSTOM':
        return ''
    user = (
        params.get('axis_dir') is not None
        or params.get('axis_point') is not None
    )
    token = name.lstrip('+-').upper()
    if not user and token in ('X', 'Y', 'Z'):
        return f'part.axis.{token}'
    return name


def _pattern_axis_from_call(call) -> str:
    """The ``axis=`` expression, when it is a name / attribute / string."""
    return _ident_source(_keyword_value(call, 'axis'))


def _pattern_curve_from_params(params) -> str:
    """Curve feature / sketch name stamped on a curve pattern."""
    return str((params or {}).get('curve') or '').strip()


def _pattern_curve_from_call(call) -> str:
    """The second-arg / ``curve=`` path, when it is a name / string."""
    node = _keyword_value(call, 'curve')
    if node is None and len(call.args) >= 2:
        node = call.args[1]
    return _ident_source(node)


def _pattern_sketch_from_params(params) -> str:
    """Sketch name stamped on a sketch-driven or fill pattern."""
    return str((params or {}).get('sketch') or '').strip()


def _pattern_sketch_from_call(call) -> str:
    """The second-arg / ``sk_points=`` / ``sketch=`` name, when it is a name."""
    node = _keyword_value(call, 'sketch')
    if node is None:
        node = _keyword_value(call, 'sk_points')
    if node is None and len(call.args) >= 2:
        node = call.args[1]
    return _ident_source(node)


def _chrome_names_from_node(node) -> tuple:
    """A name / string / list of those the dialog can print.

    Computed expressions stay unnamed rather than guessed — same
    rule as a fillet's first arg, plus a Name (``guides=RAILS``)
    so the author still sees which identifier stays put.
    """
    if node is None:
        return ()
    ident = _ident_source(node)
    if ident:
        return (ident,)
    if isinstance(node, (ast.List, ast.Tuple)):
        names = []
        for elt in node.elts:
            item = _ident_source(elt)
            if not item:
                return ()
            names.append(item)
        return tuple(names)
    return ()


def _ident_source(node) -> str:
    """A simple name / attribute / string the dialog can print.

    Computed expressions stay unnamed rather than guessed — same
    rule as a fillet's first arg.
    """
    if node is None:
        return ''
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _ident_source(node.value)
        if not base:
            return ''
        return f'{base}.{node.attr}'
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return ''


def _rounding_selector_from_params(params) -> tuple:
    """Face or edge ids stamped on a fillet / chamfer feature."""
    params = params or {}
    raw = params.get('selectors')
    if isinstance(raw, (list, tuple)) and raw:
        return tuple(str(item) for item in raw if item)
    selector = params.get('selector')
    if isinstance(selector, str) and selector:
        return (selector,)
    return ()


def _fillet_group_nodes(call) -> tuple:
    """Tuple/list elements of the source ``sets=`` list, in order."""
    node = _keyword_value(call, 'sets')
    if not isinstance(node, (ast.List, ast.Tuple)):
        return ()
    return tuple(
        elt for elt in node.elts
        if isinstance(elt, (ast.Tuple, ast.List)) and elt.elts
    )


def _fillet_sets_from_call(call) -> tuple:
    """``((radius or None, edges), ...)`` from the source ``sets=`` only.

    A non-plain radius stays None so the groups stay aligned with the
    call. Nothing here reads a built feature's stamps.
    """
    found = []
    for elt in _fillet_group_nodes(call):
        radius = _length_magnitude(elt.elts[0])
        names = ()
        if len(elt.elts) >= 2:
            names, _writable = _openings_from_node(elt.elts[1])
        found.append((radius, names))
    return tuple(found)


def _rounding_selector_from_call(call) -> tuple:
    """The first-arg / ``face=`` selector, when it is a string or list."""
    node = None
    if call.args and _length_magnitude(call.args[0]) is None:
        node = call.args[0]
    if node is None:
        node = _keyword_value(call, 'face')
    names, _writable = _openings_from_node(node)
    return names


def _openings_from_node(node) -> tuple:
    """``(names, writable)`` for a shell openings AST node.

    A string or a list/tuple of strings is writable. Missing is
    writable and empty. Anything else is computed — not guessed.
    """
    if node is None:
        return (), True
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return (node.value,), True
    if isinstance(node, (ast.List, ast.Tuple)):
        names = []
        for elt in node.elts:
            if not (isinstance(elt, ast.Constant)
                    and isinstance(elt.value, str)):
                return (), False
            names.append(elt.value)
        return tuple(names), True
    return (), False


def _format_openings(names) -> str:
    """``'Box.top'`` or ``['A', 'B']``; empty is ``[]``."""
    items = tuple(names or ())
    if len(items) == 1:
        return repr(items[0])
    return '[' + ', '.join(repr(n) for n in items) + ']'


def _face_thickness_from_node(node) -> tuple:
    """``(((ident, magnitude, unit), …), writable)`` for ``face_thickness=``.

    A dict of string keys to ``N * unit`` is writable. Missing is
    writable and empty. Anything else is computed — not guessed.
    """
    if node is None:
        return (), True
    if not isinstance(node, ast.Dict):
        return (), False
    rows = []
    for key, value in zip(node.keys, node.values):
        ident = _const_str(key)
        mag = _length_magnitude(value)
        unit = _unit_of(value) or ''
        if ident is None or mag is None:
            return (), False
        rows.append((ident, mag, unit))
    return tuple(rows), True


def _override_rows_equal(old, new, default_unit: str) -> bool:
    def _norm(rows):
        return tuple(
            (str(row[0]), float(row[1]), _row_unit(row, default_unit))
            for row in rows or ()
        )
    return _norm(old) == _norm(new)


def _override_rows_being_emitted(node, current_rows, new_rows,
                                 default_unit: str) -> tuple:
    """Rows the rewrite will format, not preserved or read-only spans."""
    if _override_rows_equal(current_rows, new_rows, default_unit):
        return ()
    kept = {}
    if isinstance(node, ast.Dict):
        for key, value in zip(node.keys, node.values):
            ident = _const_str(key)
            mag = _length_magnitude(value)
            unit = _unit_of(value) or ''
            if ident is None or mag is None:
                continue
            kept[ident] = (mag, unit)
    changed = []
    for row in new_rows or ():
        ident, mag = row[0], row[1]
        unit = _row_unit(row, default_unit)
        old = kept.get(ident)
        if (old is not None and old[0] == float(mag)
                and (old[1] or default_unit) == unit):
            continue
        changed.append(row)
    return tuple(changed)


def _row_unit(row, default: str) -> str:
    if isinstance(row, (tuple, list)) and len(row) >= 3 and row[2]:
        return str(row[2])
    return default


def _stamp_shell_emit_unit(edit: 'ShellEdit', unit: str) -> 'ShellEdit':
    """Remember the existing Shell expression's unit for the write guard."""
    canon = _canonical_length_unit(unit or '')
    if canon:
        object.__setattr__(edit, '_emit_unit', canon)
    return edit


def _emitted_literal_refusal(literal: str, *, override: bool) -> Optional[str]:
    """Refuse a writer-emitted ``magnitude * unit`` that is inf, nan, or ≤ 0."""
    finite = (
        'Override thickness must be a finite number.' if override
        else 'Shell thickness must be a finite number.')
    small = (
        'Override thickness is too small to save at this precision.' if override
        else 'Shell thickness is too small to save at this precision.')
    number_text = (literal or '').split('*', 1)[0].strip()
    lowered = number_text.lower()
    if not number_text or 'inf' in lowered or 'nan' in lowered:
        return finite
    try:
        number = float(number_text)
    except (TypeError, ValueError):
        return finite
    if not math.isfinite(number):
        return finite
    if not number > 0.0:
        return small
    return None


def _refuse_emitted_shell_quantities(
        thickness, override_rows, *, write_unit: str,
        fallback_unit: str = '') -> Optional[str]:
    """Guard the exact literals ``_apply_shell_edit`` would write.

    ``write_unit`` is the existing Shell expression's unit, not the
    dialog display unit. Overrides use ``_format_override_literal``;
    thickness uses ``format_magnitude``.
    """
    dest = _canonical_length_unit(write_unit or fallback_unit or 'mm')
    if thickness is not None:
        try:
            literal = f'{format_magnitude(float(thickness))} * {dest}'
        except (TypeError, ValueError, OverflowError):
            return 'Shell thickness must be a finite number.'
        reason = _emitted_literal_refusal(literal, override=False)
        if reason:
            return reason
    for row in override_rows or ():
        if not row:
            continue
        mag = row[1]
        from_unit = _row_unit(row, dest)
        try:
            literal = _format_override_literal(
                float(mag), from_unit, dest, fallback_unit)
        except (TypeError, OverflowError):
            return 'Override thickness must be a finite number.'
        except ValueError as exc:
            if 'is not a known length unit' in str(exc):
                continue
            return 'Override thickness must be a finite number.'
        reason = _emitted_literal_refusal(literal, override=True)
        if reason:
            return reason
    return None


def _canonical_length_unit(name: str) -> str:
    """``in`` is a keyword and ``m`` is not imported; write inch / meter."""
    if name == 'in':
        return 'inch'
    if name == 'm':
        return 'meter'
    return name


def _unknown_length_unit_message(name: str) -> str:
    return f'{name!r} is not a known length unit.'


def _known_length_name(name: str) -> str:
    """Canonical length name when ``kenforma.units`` knows it, else ``''``."""
    from kenforma.ui.dimension_drag import _mm_per_unit

    canon = _canonical_length_unit(name or '')
    return canon if canon and _mm_per_unit(canon) else ''


def _convert_to_unit(magnitude: float, from_unit: str, to_unit: str) -> float:
    """Typed override → the file's existing unit. ``in`` means ``inch``.

    Same-unit names pass through before the lookup, so a file-local
    constant such as ``MIL`` still writes ``30.0 * MIL``. Unknown
    typed aliases (``MM``, ``degree``) raise ``ValueError``.
    """
    src = _canonical_length_unit(from_unit or to_unit)
    dst = _canonical_length_unit(to_unit)
    if src == dst:
        return float(magnitude)
    from kenforma.ui.dimension_drag import _mm_per_unit
    src_mm = _mm_per_unit(src)
    dst_mm = _mm_per_unit(dst)
    if not src_mm:
        raise ValueError(_unknown_length_unit_message(src))
    if not dst_mm:
        raise ValueError(_unknown_length_unit_message(dst))
    return float(magnitude) * src_mm / dst_mm


def _format_converted_magnitude(value: float) -> str:
    """Converted magnitude without the 4-decimal ``format_magnitude`` cap.

    12 decimal places is enough for 0.25 mm → meter (``0.00025``) and
    still collapses binary leftovers such as 3 inch → ``76.2`` mm.
    """
    text = f'{float(value):.12f}'.rstrip('0')
    if text.endswith('.'):
        return text + '0'
    return text


def _format_override_literal(magnitude: float, from_unit: str, to_unit: str,
                             fallback_unit: str = '') -> str:
    emit = _canonical_length_unit(to_unit)
    src = _canonical_length_unit(from_unit or emit)
    if src == emit:
        return f'{format_magnitude(float(magnitude))} * {emit}'
    if not _known_length_name(src):
        raise ValueError(_unknown_length_unit_message(src))
    dest = _known_length_name(emit)
    if not dest:
        dest = (
            _known_length_name(fallback_unit)
            or _known_length_name(src)
            or 'mm'
        )
        if dest == src:
            return f'{format_magnitude(float(magnitude))} * {src}'
    converted = _convert_to_unit(float(magnitude), src, dest)
    return f'{_format_converted_magnitude(converted)} * {dest}'


def _format_face_thickness(rows, unit: str, fallback_unit: str = '') -> str:
    """``{'Box.bottom': 3.0 * mm}`` in ``unit``; the caller omits an empty map."""
    parts = []
    for row in rows or ():
        ident, mag = row[0], row[1]
        parts.append(
            f'{ident!r}: {_format_override_literal(mag, _row_unit(row, unit), unit, fallback_unit)}')
    return '{' + ', '.join(parts) + '}'


def _format_face_thickness_preserving(source, node, rows, default_unit: str,
                                      fallback_unit: str = '') -> str:
    """Rebuild the map; unchanged rows keep their source text."""
    kept = {}
    if isinstance(node, ast.Dict):
        for key, value in zip(node.keys, node.values):
            ident = _const_str(key)
            mag = _length_magnitude(value)
            unit = _unit_of(value) or ''
            segment = ast.get_source_segment(source, value)
            if ident is None or mag is None or not segment:
                continue
            kept[ident] = (mag, unit, segment)
    parts = []
    for row in rows or ():
        ident, mag = row[0], row[1]
        unit = _row_unit(row, default_unit)
        old = kept.get(ident)
        if old is not None and old[0] == float(mag) and (old[1] or default_unit) == unit:
            parts.append(f'{ident!r}: {old[2]}')
        else:
            parts.append(
                f'{ident!r}: {_format_override_literal(mag, unit, default_unit, fallback_unit)}')
    return '{' + ', '.join(parts) + '}'


def _module_scope_calls(tree, attrs):
    """``(variable_or_none, attr, call)`` for module-scope ``*.attr(...)``."""
    found = []
    for node in tree.body:
        variable = None
        value = None
        if isinstance(node, ast.Assign) and len(node.targets) == 1 \
                and isinstance(node.targets[0], ast.Name):
            variable, value = node.targets[0].id, node.value
        elif isinstance(node, ast.Expr):
            value = node.value
        if not isinstance(value, ast.Call):
            continue
        func = value.func
        if not (isinstance(func, ast.Attribute) and func.attr in attrs):
            continue
        found.append((variable, func.attr, value))
    return found


def _keyword(call, name: str):
    return next((k for k in call.keywords if k.arg == name), None)


def _keyword_value(call, name: str):
    kw = _keyword(call, name)
    return None if kw is None else kw.value


def _const_str(node) -> Optional[str]:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _const_int(node) -> Optional[int]:
    if isinstance(node, ast.Constant) and isinstance(node.value, int) \
            and not isinstance(node.value, bool):
        return int(node.value)
    return None


def _is_const(node, expect) -> bool:
    if not isinstance(node, ast.Constant):
        return False
    if expect is bool:
        return isinstance(node.value, bool)
    if expect is str:
        return isinstance(node.value, str)
    return isinstance(node.value, expect)


def _length_magnitude(node) -> Optional[float]:
    """``12.0`` from ``12.0 * mm`` or a bare numeric constant."""
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) \
            and not isinstance(node.value, bool):
        return float(node.value)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        inner = _length_magnitude(node.operand)
        return None if inner is None else -inner
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mult):
        for side in (node.left, node.right):
            mag = _length_magnitude(side)
            if mag is not None:
                return mag
    return None


def _unit_of(node) -> Optional[str]:
    """``mm`` from ``12.0 * mm`` or ``u.mm``."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mult):
        for side in (node.left, node.right):
            if isinstance(side, (ast.Name, ast.Attribute)):
                return _unit_of(side)
    return None


def _face_from_plane(node) -> str:
    """``Boss.top`` from ``part.plane_from_face('Boss.top')``."""
    if not isinstance(node, ast.Call):
        return ''
    func = node.func
    if not (isinstance(func, ast.Attribute) and func.attr == 'plane_from_face'):
        return ''
    if node.args and isinstance(node.args[0], ast.Constant) \
            and isinstance(node.args[0].value, str):
        return node.args[0].value
    return ''


def _quantity_literal(value, unit, *, source: str | None = None,
                      value_text: str | None = None):
    """Authoritative quantity fragment. A Refusal when emit cannot proceed."""
    return quantity_text(
        value, unit, source=source, value_text=value_text)


def _authored_from_node(edit, node, source: str, *,
                       mag_attr: str = 'source_magnitude',
                       unit_attr: str = 'source_unit'):
    """Source magnitude/unit from the edit, falling back to the AST node."""
    src_mag = getattr(edit, mag_attr, None)
    src_unit = getattr(edit, unit_attr, '') or ''
    if node is None:
        return src_mag, src_unit
    if src_mag is not None and src_unit:
        return src_mag, src_unit
    parsed = parse_quantity_node(node, source or None)
    if isinstance(parsed, Refusal):
        return src_mag, src_unit
    if parsed is not None:
        return (
            src_mag if src_mag is not None else float(parsed['magnitude']),
            src_unit or str(parsed['unit_name'] or ''),
        )
    return (
        src_mag if src_mag is not None else _length_magnitude(node),
        src_unit or (_unit_of(node) or ''),
    )


def _skip_quantity(edit, entered, entered_unit, node, source, *,
                   unchanged_attr: str, as_unit: str = 'mm') -> bool:
    if bool(getattr(edit, unchanged_attr, False)):
        return True
    src_mag, src_unit = _authored_from_node(edit, node, source)
    return _same_converted(
        src_mag, src_unit, entered, entered_unit,
        source=source, as_unit=as_unit)


def _same_converted(source_mag, source_unit, entered, entered_unit, *,
                    source=None, as_unit='mm') -> bool:
    """True when entered magnitude matches the authored span physically."""
    if source_mag is None or entered is None:
        return False
    if source_unit and entered_unit:
        original = convert_magnitude(
            source_mag, source_unit, as_unit, source=source)
        shown = convert_magnitude(
            entered, entered_unit, as_unit, source=source)
        if (not isinstance(original, Refusal)
                and not isinstance(shown, Refusal)):
            return math.isclose(original, shown, rel_tol=1e-12, abs_tol=0.0)
        if source_unit != entered_unit:
            probe = convert_magnitude(
                source_mag, source_unit, entered_unit, source=source)
            if isinstance(probe, Refusal) and float(source_mag) == float(entered):
                return True
    return (bool(source_unit) and source_unit == entered_unit
            and float(source_mag) == float(entered))


def _read_quantity_for_display(node, source, display_unit):
    """``(display_mag, input_unit, source_unit, source_mag)`` or Refusal."""
    parsed = parse_quantity_node(node, source or None)
    if isinstance(parsed, Refusal):
        return parsed
    if parsed is not None:
        source_magnitude = float(parsed['magnitude'])
        source_unit = str(parsed['unit_name'] or '')
        thickness = source_magnitude
    else:
        thickness = _length_magnitude(node)
        source_unit = _unit_of(node) or display_unit
        source_magnitude = thickness
    input_unit = display_unit or source_unit
    if (thickness is not None and display_unit and source_unit):
        converted = convert_magnitude(
            thickness, source_unit, display_unit, source=source)
        if isinstance(converted, Refusal):
            input_unit = source_unit
        else:
            thickness = converted
            input_unit = display_unit
    elif source_unit:
        input_unit = source_unit
    return thickness, input_unit, source_unit, source_magnitude


def _file_unit(tree, default: str = 'mm', source: str = '') -> str:
    if source:
        return display_length_unit(source, default=default)
    names = _imported_names(tree)
    for candidate in ('inch', 'in', 'mm', 'cm', 'm'):
        if candidate in names:
            return candidate
    return default


def _file_angle_unit(tree, default: str = 'degree', source: str = '') -> str:
    if source:
        return display_angle_unit(source, default=default)
    names = _imported_names(tree)
    for candidate in ('degree', 'deg', 'radian', 'rad'):
        if candidate in names:
            return candidate
    return default


def _angle_unit(unit: str) -> str:
    """``degree`` / ``radian`` when ``unit`` is an angle, else ``''``."""
    return unit if unit in _ANGLE_UNITS else ''


def _si_to_unit(si: float, unit: str) -> float:
    from kenforma.units import Q_
    name = 'inch' if unit == 'in' else unit
    return float(Q_(si, 'meter').to(name).magnitude)


def _si_angle_to_unit(si: float, unit: str) -> float:
    """Radians stored on the feature → the file's angle unit."""
    import math
    if unit in ('radian', 'rad'):
        return float(si)
    return float(si) * 180.0 / math.pi


def _emitted_angle_magnitude(fragment: str, unit: str) -> Optional[float]:
    """Parse an emitted ``N * unit`` fragment back to a magnitude."""
    try:
        tree = ast.parse(fragment, mode='eval')
    except SyntaxError:
        return None
    parsed = parse_quantity_node(tree.body)
    if parsed is None or isinstance(parsed, Refusal):
        return None
    return float(parsed['magnitude'])


def _angle_out_of_range(angle: float, unit: str, *,
                        source: str | None = None) -> bool:
    """True when ``|angle|`` is 90° or more — OCC cannot draft that."""
    deg = convert_magnitude(angle, unit, 'degree', source=source)
    if not isinstance(deg, Refusal):
        return abs(float(deg)) >= 90.0
    kind = resolve_unit_kind(unit, source) or unit
    if kind in ('radian', 'rad'):
        return abs(float(angle)) >= math.pi / 2.0
    return abs(float(angle)) >= 90.0


def _insert_keywords(source: str, call, items: list[str]) -> _Span:
    """Insert ``name=...`` lines immediately before the call's ``)``."""
    close_line = call.end_lineno
    close_col = max((call.end_col_offset or 1) - 1, 0)
    lines = source.splitlines()
    line = lines[close_line - 1] if close_line <= len(lines) else ''
    prefix = line[:close_col]
    if prefix.strip() == '':
        text = ''.join(f'    {item},\n' for item in items)
        return _Span.at(close_line, 0, text)
    text = ', ' + ', '.join(items)
    return _Span.at(close_line, close_col, text)


def _apply(source: str, edits: list[_Span]) -> str:
    lines = source.splitlines(keepends=True)
    for e in sorted(edits, key=lambda e: (e.line, e.col), reverse=True):
        start, end = e.line - 1, e.end_line - 1
        head = lines[start][:e.col] if start < len(lines) else ''
        tail = lines[end][e.end_col:] if end < len(lines) else ''
        lines = lines[:start] + [head + e.text + tail] + lines[end + 1:]
    return ''.join(lines)


__all__ = [
    'ChamferEdit',
    'DraftEdit',
    'ExtrudeEdit',
    'FilletEdit',
    'HoleEdit',
    'LoftEdit',
    'MirrorEdit',
    'PatternCircularEdit',
    'PatternCurveEdit',
    'PatternFillEdit',
    'PatternLinearEdit',
    'PatternSketchEdit',
    'REVOLVE_ANGLE2_NOT_POSITIVE',
    'REVOLVE_SWEEP_TOO_LARGE',
    'REVOLVE_THIN_NOT_POSITIVE',
    'RevolveEdit',
    'ShellEdit',
    'SweepEdit',
    'apply_edit',
    'chamfer_edit_from_feature',
    'chamfer_edit_from_source',
    'draft_edit_from_feature',
    'draft_edit_from_source',
    'edit_action_label',
    'edit_from_source',
    'editable_kind',
    'extrude_edit_from_feature',
    'extrude_edit_from_source',
    'fillet_edit_from_feature',
    'fillet_edit_from_source',
    'format_draft_direction',
    'format_draft_faces',
    'format_draft_neutral',
    'format_loft_guides',
    'format_loft_sections',
    'format_mirror_plane',
    'format_pattern_align',
    'format_pattern_angle',
    'format_pattern_axis',
    'format_pattern_count',
    'format_pattern_curve',
    'format_pattern_direction',
    'format_pattern_equal_spacing',
    'format_pattern_seed',
    'format_pattern_sketch',
    'format_revolve_axis',
    'format_revolve_sketch',
    'format_rounding_selector',
    'format_shell_face_thickness',
    'format_shell_openings',
    'format_sweep_end',
    'format_sweep_spine',
    'format_sweep_start',
    'hole_edit_from_feature',
    'hole_edit_from_source',
    'is_editable_feature',
    'LOFT_NEED_TWO_SECTIONS',
    'loft_edit_from_feature',
    'loft_edit_title',
    'loft_edit_from_source',
    'loft_unknown_section_message',
    'parse_loft_sections',
    'mirror_edit_from_feature',
    'mirror_edit_from_source',
    'pattern_circular_edit_from_feature',
    'pattern_circular_edit_from_source',
    'pattern_curve_edit_from_feature',
    'pattern_curve_edit_from_source',
    'pattern_fill_edit_from_feature',
    'pattern_fill_edit_from_source',
    'pattern_linear_edit_from_feature',
    'pattern_linear_edit_from_source',
    'pattern_sketch_edit_from_feature',
    'pattern_sketch_edit_from_source',
    'revolve_edit_from_feature',
    'revolve_edit_from_source',
    'revolve_edit_refusal',
    'shell_edit_from_feature',
    'shell_edit_from_source',
    'sweep_edit_from_feature',
    'sweep_edit_from_source',
]
