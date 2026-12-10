"""
kenforma.drawing.annotation.datum_symbol
========================================
The two drawn representations of a datum — Phase D5.4.

``kenforma.geometry.datum.Datum`` is the model fact: this face is
datum A. These are how a sheet says so:

- ``DatumFeatureSymbol`` — the boxed letter with its filled triangle,
  sitting on the feature that establishes the datum.
- ``DatumTarget`` — the divided circle naming a specific area or point
  on a feature, for a datum established by contact at chosen spots
  rather than by a whole surface.

Why they check themselves against the part
------------------------------------------
A feature control frame *references* a letter; these *assert* one. That
asymmetry is the whole reason this module is more suspicious than
``gdt.py``:

- A symbol for a letter the part never declared is a drawing claiming a
  datum the model has never heard of.
- A symbol attached to a different face than the one the part declares
  is worse — the drawing and the model disagree about where datum A is,
  and both look authoritative. Y14.5's reference frame is only
  meaningful if there is exactly one answer to "which face is A", which
  is the point of declaring datums on the part rather than on the sheet
  (design doc D5-3).

Both are render-time checks, for the same reason the frame's datum
check is: a drawing is often written before the part is finished, so
they are only answerable with the part in hand. Both raise
``AnchorUnresolved``, so the sheet still renders and the loss lands in
the export warnings rather than vanishing.

Geometry
--------
The symbol is a square box holding the letter, a short leader, and a
filled equilateral triangle whose **base sits on the feature** and
whose apex points away from it along the leader. The target is a circle
divided by a horizontal chord: the area above, the letter and target
number below, with an X marking the point when the target is a point
rather than an area.

As in ``gdt.py``, placement is computed as pure arithmetic in sheet mm
and the backends only format it, so D5.5's PDF and D5.7's TikZ draw the
same symbol in the same place.

See ``docs/phase-d5-gdt-design.md`` §4 and D5-3.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING, Optional

from kenforma.drawing._abc import Annotation
from kenforma.drawing.annotation.gdt import (
    FCF_CELL_PADDING_MM,
    FCF_TEXT_HEIGHT_MM,
    _backend_wants_ascii,
    _declared_datum_letters,
    _leader_tail,
    validate_datum_letter,
)

if TYPE_CHECKING:
    from kenforma.drawing.document import Drawing
    from kenforma.drawing.backend.svg import SVGBackend


# ── Geometry constants ────────────────────────────────────────────────────────

#: Letter height inside the box, matching a frame's cell text so a
#: datum symbol and the frames referencing it print alike.
DATUM_TEXT_HEIGHT_MM: float = FCF_TEXT_HEIGHT_MM

#: The box is square and sized from the letter it holds. One letter, so
#: this is a constant rather than a measurement — and square is what
#: distinguishes a datum feature symbol from a one-cell frame at a
#: glance.
DATUM_BOX_SIZE_MM: float = DATUM_TEXT_HEIGHT_MM + 2 * FCF_CELL_PADDING_MM

#: Side of the equilateral triangle that sits on the feature. Y14.5
#: draws it filled and roughly the height of the lettering.
DATUM_TRIANGLE_SIDE_MM: float = 3.5

#: Height of that equilateral triangle, apex above base centre.
DATUM_TRIANGLE_HEIGHT_MM: float = DATUM_TRIANGLE_SIDE_MM * math.sqrt(3.0) / 2.0

#: Where a symbol sits relative to its feature when the author gave no
#: ``pos``. Shorter than a frame's offset: a datum symbol belongs
#: against its feature, not floating off it.
DATUM_DEFAULT_OFFSET_MM: tuple = (12.0, 8.0)

#: Diameter of the divided circle of a datum target.
DATUM_TARGET_DIAMETER_MM: float = 10.0

#: Gap between the divided-circle rim and the movable-triangle
#: base. Matches overlay ``MOVABLE_DATUM_TARGET_GAP_MM`` so the
#: shop sheet and the 3D presentation agree.
MOVABLE_DATUM_TARGET_GAP_MM: float = 0.5

#: Half-length of the X's arms marking a datum target *point*.
DATUM_TARGET_X_ARM_MM: float = 1.5

#: Stroke width for both symbols — the thin line Y14.2 gives a frame.
DATUM_STROKE_WIDTH_MM: float = 0.25


# ── Geometry results ──────────────────────────────────────────────────────────

@dataclass(frozen=True)
class DatumSymbolGeometry:
    """A laid-out datum feature symbol, in sheet mm.

    ``triangle`` is ``(base_left, base_right, apex)`` — the base pair
    first so a renderer can draw the base on the feature without
    working out which vertex is which.
    """

    letter:     str
    box_origin: tuple      # lower-left of the square box
    box_size:   float
    triangle:   tuple      # three (x, y) points
    leader:     tuple      # (box attachment, triangle apex)

    @property
    def box_centre(self) -> tuple:
        return (self.box_origin[0] + self.box_size / 2.0,
                self.box_origin[1] + self.box_size / 2.0)

    @property
    def attach_point(self) -> tuple:
        """Where the triangle's base meets the feature — the midpoint of
        its base, which is the point the author asked for."""
        (x0, y0), (x1, y1), _ = self.triangle
        return ((x0 + x1) / 2.0, (y0 + y1) / 2.0)


@dataclass(frozen=True)
class DatumTargetGeometry:
    """A laid-out datum target, in sheet mm."""

    label:      str        # 'A1' — the lower half
    area_text:  str        # '⌀6.000' or '' for a point target
    centre:     tuple      # circle centre
    radius:     float
    leader:     tuple      # (circle edge, the target location)
    target:     tuple      # the located point on the feature
    is_point:   bool       # draw the X
    css_class:  str = 'datum-target'  # + declared / movable
    movable_triangle: Optional[tuple] = None  # (base_left, base_right, apex)

    @property
    def divider(self) -> tuple:
        """The horizontal chord through the centre, as (left, right)."""
        cx, cy = self.centre
        return ((cx - self.radius, cy), (cx + self.radius, cy))


# ── Shared anchoring ──────────────────────────────────────────────────────────

def _resolve_attachment(annotation, drawing, *,
                        default_offset: tuple = None,
                        needs: str = None) -> tuple:
    """``(attach_point, pos)`` in sheet mm for a surface-attached symbol.

    ``applies_to`` is a ``ViewFace`` in the normal case — a datum is
    established by a *surface*, so that is what it attaches to. An
    ``Annotation`` is accepted too, for a symbol placed on a dimension's
    extension line, which Y14.5 allows where the datum is the feature of
    size that dimension controls.

    Shared with ``surface_finish.py``, which asks the same question for
    the same reason: a surface texture requirement applies to a surface.
    ``default_offset`` and ``needs`` are what differ — where the symbol
    sits when the author gave no ``pos``, and the sentence the refusal
    ends with. Sharing the resolution rather than writing a second one
    keeps two symbols that attach to a face from disagreeing about what
    attaching means.
    """
    if default_offset is None:
        default_offset = DATUM_DEFAULT_OFFSET_MM
    if needs is None:
        needs = ('A datum is established by a feature (Y14.5) — pass '
                 'applies_to=view.face(<named face>).')
    from kenforma.drawing.backend._backend_base import AnchorUnresolved
    from kenforma.drawing.view.orthographic import ViewFace

    applies_to = annotation.applies_to
    pos = annotation.pos

    if isinstance(applies_to, ViewFace):
        # Where the symbol sits decides which side of the feature its
        # leader lands on, so the leader never crosses the face to reach
        # the far side (STATUS §4 item 21).
        attach = applies_to.attach_on_sheet(pos, default_offset)
    elif applies_to is not None:
        attach = getattr(applies_to, 'pos', None)
        if attach is None:
            raise AnchorUnresolved(
                f'{type(annotation).__name__} attaches to a '
                f'{type(applies_to).__name__} that has no pos of its own, so '
                f'there is nothing to sit on. Place that annotation, or give '
                f'the symbol an explicit pos.')
    else:
        raise AnchorUnresolved(
            f'{type(annotation).__name__} has no applies_to, so there is no '
            f'feature for it to sit on. {needs}')

    if pos is None:
        pos = (attach[0] + default_offset[0], attach[1] + default_offset[1])
    return tuple(attach), tuple(pos)


def _check_letter_agrees_with_the_part(annotation, drawing) -> None:
    """Raise unless the part declares this letter, on this face.

    Two checks that read as one rule: **the drawing may not disagree
    with the model about a datum.**

    Both stand down when no part in the drawing can answer — a drawing
    built against a part with no datum table gets the pre-D5.1
    behaviour rather than a wall of errors.
    """
    from kenforma.drawing.backend._backend_base import AnchorUnresolved
    from kenforma.drawing.view.orthographic import ViewFace

    declared = _declared_datum_letters(drawing)
    if declared is None:
        return

    letter = annotation.datum
    if letter not in declared:
        raise AnchorUnresolved(
            f'{type(annotation).__name__} declares datum {letter} on the '
            f'sheet, but the part does not declare it. Declared: '
            f'{", ".join(sorted(declared)) or "(none)"}. A drawing may not '
            f'invent a datum the model has never heard of — add '
            f'part.named_face(...).as_datum({letter!r}).')

    # Second check: the same letter, the same face. Only answerable when
    # the symbol attaches to a face and some part declares that letter.
    applies_to = annotation.applies_to
    if not isinstance(applies_to, ViewFace):
        return
    face_id = getattr(applies_to.geom_ref, 'identifier', None)
    if face_id is None:
        return
    for view in getattr(drawing, 'views', ()):
        table = getattr(getattr(view, 'part', None), 'datums', None)
        if not table or letter not in table:
            continue
        declared_face = table[letter].face_id
        if declared_face != face_id:
            raise AnchorUnresolved(
                f'{type(annotation).__name__} puts datum {letter} on '
                f'{face_id!r}, but the part declares it on '
                f'{declared_face!r}. The drawing and the model disagree '
                f'about where datum {letter} is, and both look '
                f'authoritative. Attach the symbol to {declared_face!r}, or '
                f'change the declaration on the part.')
        return


# ── DatumFeatureSymbol ────────────────────────────────────────────────────────

@dataclass
class DatumFeatureSymbol(Annotation):
    """The boxed letter and its filled triangle, on the feature that
    establishes the datum.

    Parameters
    ----------
    datum
        The letter. Validated by the same rule that governs declaring
        and referencing one, so all three agree.
    applies_to
        A ``ViewFace`` — the surface establishing the datum — or an
        ``Annotation`` whose extension line the symbol sits on.
    pos
        Sheet-mm placement of the box. ``None`` puts it a short offset
        from the feature.
    """

    datum:      str = None
    applies_to: object = None
    pos:        Optional[tuple] = None

    def __post_init__(self):
        object.__setattr__(self, 'datum', validate_datum_letter(self.datum))
        if self.pos is not None:
            object.__setattr__(self, 'pos', tuple(self.pos))

    def uses_default_tolerance(self) -> bool:
        """False: a datum symbol carries no tolerance at all."""
        return False

    def render(self, backend: 'SVGBackend', drawing: 'Drawing') -> None:
        geom = compute_datum_symbol_geometry(self, drawing)
        _emit_datum_symbol_svg(backend, geom)

    def render_pdf(self, backend, drawing: 'Drawing') -> None:
        """The same symbol through reportlab (D5.5). A datum letter is
        an ASCII letter either way, so unlike a frame this one loses
        nothing to the font."""
        geom = compute_datum_symbol_geometry(self, drawing)
        _emit_datum_symbol_pdf(backend, geom)

    def render_latex(self, backend, drawing: 'Drawing') -> None:
        """The same symbol through TikZ (D5.7)."""
        geom = compute_datum_symbol_geometry(self, drawing)
        _emit_datum_symbol_latex(backend, geom)


    def render_dxf(self, backend, drawing: 'Drawing') -> None:
        """The same symbol as R12 entities (D6 item 3)."""
        _emit_datum_symbol_dxf(
            backend, compute_datum_symbol_geometry(self, drawing))

    def as_text(self, *, ascii_only: bool = False) -> str:
        """``[A]`` — the frame notation's sibling, one definition again."""
        return f'[{self.datum}]'

    def __str__(self) -> str:
        return self.as_text()


def compute_datum_symbol_geometry(symbol: DatumFeatureSymbol,
                                  drawing) -> DatumSymbolGeometry:
    """Lay out a datum feature symbol in sheet mm.

    The triangle's **base sits on the feature** and its apex points away
    along the leader, which is what Y14.5 draws and what makes the
    symbol read as "this surface is the datum" rather than "something
    near this surface".
    """
    _check_letter_agrees_with_the_part(symbol, drawing)
    attach, pos = _resolve_attachment(symbol, drawing)

    size = DATUM_BOX_SIZE_MM
    origin = (pos[0] - size / 2.0, pos[1] - size / 2.0)

    # Unit vector from the feature toward the box: the direction the
    # triangle points and the leader runs.
    dx, dy = pos[0] - attach[0], pos[1] - attach[1]
    norm = math.hypot(dx, dy)
    if norm < 1e-9:
        # Box centred on the feature. Any direction is arbitrary, so
        # pick +Y and be deterministic about it rather than dividing by
        # zero or letting floating-point noise choose.
        ux, uy = 0.0, 1.0
    else:
        ux, uy = dx / norm, dy / norm
    px, py = -uy, ux                      # base direction, perpendicular

    half = DATUM_TRIANGLE_SIDE_MM / 2.0
    base_left  = (attach[0] - half * px, attach[1] - half * py)
    base_right = (attach[0] + half * px, attach[1] + half * py)
    apex = (attach[0] + DATUM_TRIANGLE_HEIGHT_MM * ux,
            attach[1] + DATUM_TRIANGLE_HEIGHT_MM * uy)

    tail = _leader_tail(origin, size, size, apex)
    return DatumSymbolGeometry(
        letter=symbol.datum,
        box_origin=origin,
        box_size=size,
        triangle=(base_left, base_right, apex),
        leader=(tail, apex),
    )


# ── DatumTarget ───────────────────────────────────────────────────────────────

@dataclass
class DatumTarget(Annotation):
    """The divided circle naming one target area or point on a feature.

    Used where a datum is established by contact at chosen spots rather
    than by a whole surface — a casting located on three pads, say.

    Parameters
    ----------
    datum
        The letter this target contributes to.
    index
        Which target: ``A1``, ``A2``, ``A3``. One-based, because that
        is how the standard numbers them and how a fixture drawing
        reads.
    area
        Diameter in mm of a circular target area. ``None`` means a
        target *point*, which is drawn as an X on the feature and
        leaves the circle's upper half empty — Y14.5 expresses a point
        target by that emptiness, the same way it expresses RFS by
        omitting a modifier.

    Wave 225 leftover: :meth:`of` also consumes ``movable=True``
    — the Y14.5 §4.24 filled triangle on the leader. Wave 224
    already consumed letter / index / area. Overlay movable
    triangle stays #1034. Overlay divided circle stays #1023.
    ``as_text`` stays ``(A1)`` / ``(A1 ⌀6.000)`` — the triangle
    is the furniture, not a second spelling.
    """

    datum:      str = None
    index:      int = 1
    area:       Optional[float] = None
    movable:    bool = False
    applies_to: object = None
    pos:        Optional[tuple] = None
    precision:  int = 3

    def __post_init__(self):
        object.__setattr__(self, 'datum', validate_datum_letter(self.datum))
        object.__setattr__(self, 'movable', bool(self.movable))
        if not isinstance(self.index, int) or isinstance(self.index, bool):
            raise ValueError(
                f'DatumTarget index must be an integer, got {self.index!r}.')
        if self.index < 1:
            raise ValueError(
                f'DatumTarget index is one-based — A1 is the first target, '
                f'not A0. Got {self.index}.')
        if self.area is not None:
            if not isinstance(self.area, (int, float)) or \
                    isinstance(self.area, bool):
                raise ValueError(
                    f'DatumTarget area must be a number of millimetres, got '
                    f'{self.area!r}.')
            if self.area <= 0:
                raise ValueError(
                    f'DatumTarget area must be positive, got {self.area}. '
                    f'Omit it for a target point rather than passing zero.')
        if self.pos is not None:
            object.__setattr__(self, 'pos', tuple(self.pos))

    @classmethod
    def of(cls, named_face, index=None, *, applies_to=None,
           pos=None) -> 'DatumTarget':
        """The target that draws a Y14.5 §4.24 fact the **part** declares::

            part.named_face('Boss1.top').as_datum('A')
            part.named_face('Boss1.top').datum_target(1, area=6.0)
            ...
            d.annotate(DatumTarget.of(
                part.named_face('Boss1.top'), applies_to=view.face(face)))

        Under Andrew's D7 answer to Q2 a datum target is a fact about
        the part, so a divided circle on a sheet stops being the
        definition and becomes a *view* of one. This is that lookup.
        It refuses when the part declares nothing, for the reason
        ``FeatureControlFrame.of`` refuses an undeclared tolerance:
        a target that silently drew a pad nobody declared would be
        a fixture invented by the drawing.

        ``index`` may be omitted when the face declares exactly one
        target, and is required when it declares several — A1 and A2
        on the same face are two pads, and guessing which one a
        bare call meant is the silent wrongness a released drawing
        cannot carry.

        ``applies_to`` and ``pos`` are the target's own, unchanged:
        where the target is *declared* is a fact about the part,
        and where it is *drawn* is a fact about the sheet.

        Letter, index, area, and movable come from the
        declaration. Overlay movable stays #1034; this leftover
        is the shop-sheet triangle, not a second overlay table.
        Constructing a ``DatumTarget`` directly still works and is
        not deprecated. A part that declares no targets is not a
        wrong part; it is a part nobody has done this leftover for.
        """
        from kenforma.geometry.datum import DatumTargetNotDeclaredError

        declared = tuple(getattr(named_face, 'datum_targets', ()) or ())
        identifier = getattr(named_face, 'identifier', named_face)

        if not declared:
            raise DatumTargetNotDeclaredError(
                f'Face {identifier!r} declares no datum target, so '
                f'there is nothing for DatumTarget.of to draw. '
                f'Declare it on the part — '
                f'part.named_face({identifier!r}).as_datum(...).'
                f'datum_target(...) — or build the target directly '
                f'if this one really belongs to the sheet rather '
                f'than to the part.')

        if index is None:
            if len(declared) > 1:
                labels = ', '.join(target.label for target in declared)
                raise DatumTargetNotDeclaredError(
                    f'Face {identifier!r} declares {len(declared)} '
                    f'datum targets ({labels}), so DatumTarget.of '
                    f'needs to be told which one: pass index=.')
            match = declared[0]
        else:
            matches = [target for target in declared
                       if target.index == int(index)]
            if not matches:
                labels = ', '.join(target.label for target in declared)
                raise DatumTargetNotDeclaredError(
                    f'Face {identifier!r} declares no datum target '
                    f'{int(index)}. It declares: {labels}.')
            match = matches[0]

        return cls(datum=match.letter, index=match.index, area=match.area,
                   movable=match.movable, applies_to=applies_to, pos=pos)

    @property
    def label(self) -> str:
        """``A1`` — the lower half of the divided circle."""
        return f'{self.datum}{self.index}'

    @property
    def is_point(self) -> bool:
        """True when no area was given: a target point, drawn as an X."""
        return self.area is None

    def area_text(self, *, ascii_only: bool = False) -> str:
        """``⌀6.000`` / ``D6.000``; empty for a target point."""
        if self.area is None:
            return ''
        prefix = 'D' if ascii_only else '⌀'
        return f'{prefix}{self.area:.{self.precision}f}'

    def uses_default_tolerance(self) -> bool:
        return False

    def render(self, backend: 'SVGBackend', drawing: 'Drawing') -> None:
        geom = compute_datum_target_geometry(
            self, drawing, ascii_only=_backend_wants_ascii(backend))
        _emit_datum_target_svg(backend, geom)

    def render_pdf(self, backend, drawing: 'Drawing') -> None:
        """The same target through reportlab (D5.5)."""
        geom = compute_datum_target_geometry(
            self, drawing, ascii_only=_backend_wants_ascii(backend))
        _emit_datum_target_pdf(backend, geom)

    def render_latex(self, backend, drawing: 'Drawing') -> None:
        """The same target through TikZ (D5.7)."""
        geom = compute_datum_target_geometry(
            self, drawing, ascii_only=_backend_wants_ascii(backend))
        _emit_datum_target_latex(backend, geom)


    def render_dxf(self, backend, drawing: 'Drawing') -> None:
        """The same target as R12 entities (D6 item 3)."""
        _emit_datum_target_dxf(backend, compute_datum_target_geometry(
            self, drawing, ascii_only=_backend_wants_ascii(backend)))

    def as_text(self, *, ascii_only: bool = False) -> str:
        """``(A1)`` for a point, ``(A1 ⌀6.000)`` for an area."""
        area = self.area_text(ascii_only=ascii_only)
        return f'({self.label} {area})' if area else f'({self.label})'

    def __str__(self) -> str:
        return self.as_text()


def compute_datum_target_geometry(target: DatumTarget, drawing, *,
                                  ascii_only: bool = False
                                  ) -> DatumTargetGeometry:
    """Lay out a datum target in sheet mm."""
    _check_letter_agrees_with_the_part(target, drawing)
    _check_target_declared(target, drawing)
    attach, pos = _resolve_attachment(target, drawing)

    radius = DATUM_TARGET_DIAMETER_MM / 2.0
    tail = _leader_tail((pos[0] - radius, pos[1] - radius),
                        2 * radius, 2 * radius, attach)
    from kenforma.geometry.datum import declared_datum_target_for
    css_class = 'datum-target'
    if declared_datum_target_for(target, drawing):
        # Wave 224 leftover: a sheet that drops the
        # declaration is not a view. Token is
        # regex-friendly (``\bdeclared\b``).
        css_class = 'datum-target declared'
    if target.movable:
        # Wave 225 leftover: a sheet that drops the
        # triangle is not a view of a movable
        # declaration. Token is regex-friendly
        # (``\bmovable\b``).
        css_class = f'{css_class} movable'
    return DatumTargetGeometry(
        label=target.label,
        area_text=target.area_text(ascii_only=ascii_only),
        centre=tuple(pos),
        radius=radius,
        leader=(tail, attach),
        target=tuple(attach),
        is_point=target.is_point,
        css_class=css_class,
        movable_triangle=_movable_triangle_mm(pos, attach)
        if target.movable else None,
    )


def _movable_triangle_mm(centre: tuple, attach: tuple
                         ) -> Optional[tuple]:
    """Filled Y14.5 §4.24 movable-target triangle, sheet mm.

    Base sits just outside the divided circle toward the
    feature; apex points at the contact. Side matches the
    #756 datum-feature triangle so the two forms agree.
    ``None`` when the leader is degenerate — omitted rather
    than invented.
    """
    dx, dy = attach[0] - centre[0], attach[1] - centre[1]
    norm = math.hypot(dx, dy)
    if norm < 1e-9:
        return None
    ux, uy = dx / norm, dy / norm
    px, py = -uy, ux
    radius = DATUM_TARGET_DIAMETER_MM / 2.0
    gap = MOVABLE_DATUM_TARGET_GAP_MM
    half = DATUM_TRIANGLE_SIDE_MM / 2.0
    base_cx = centre[0] + (radius + gap) * ux
    base_cy = centre[1] + (radius + gap) * uy
    base_left = (base_cx - half * px, base_cy - half * py)
    base_right = (base_cx + half * px, base_cy + half * py)
    apex = (base_cx + DATUM_TRIANGLE_HEIGHT_MM * ux,
            base_cy + DATUM_TRIANGLE_HEIGHT_MM * uy)
    return (base_left, base_right, apex)


def _check_target_declared(target, drawing) -> None:
    """Raise ``AnchorUnresolved`` if the target is not a view of the part.

    Andrew's D7 Q2: a datum target is a fact about the part, so a
    divided circle on a sheet that disagrees with
    ``Part.datum_targets`` is a fixture the drawing invented.
    Overlay #1023 already paints that table; this is the Document
    consume of the same one.

    Stands down when no loaded part has declared a target — a part
    that declares nothing is not a wrong part, and
    ``DatumTarget(...)`` with an inline letter / index / area keeps
    working, exactly as a drawing of a part with no datum table
    keeps working today.

    A skip rather than a crash, for ``_check_letter_agrees_with_the_part``'s
    reason: the rest of the sheet still renders and the invented
    target shows up in the export warnings.
    """
    from kenforma.drawing.backend._backend_base import AnchorUnresolved
    from kenforma.geometry.datum import (
        _face_id_of_target,
        target_is_view_of,
    )

    reader = getattr(drawing, 'declared_datum_targets', None)
    declared = tuple(reader() if callable(reader) else ())
    if not declared:
        return

    face_id = _face_id_of_target(target)
    if face_id is not None:
        candidates = tuple(
            item for item in declared
            if getattr(item, 'face_id', None) == face_id)
    else:
        candidates = declared

    if any(target_is_view_of(target, item) for item in candidates):
        return

    labels = ', '.join(
        getattr(item, 'as_text', lambda: '?')() for item in candidates
    ) or '(none)'
    letter = getattr(target, 'label', '?')
    area = getattr(target, 'area_text', lambda **_: '')()
    drawn = f'{letter} {area}'.strip() if area else letter
    if face_id is not None:
        raise AnchorUnresolved(
            f'DatumTarget draws {drawn} as if it applied to '
            f'{face_id!r}, which the part does not declare that '
            f'way. Declared on that face: {labels}. A datum target '
            f'is a fact about the part (D7 Q2); draw a view of one '
            f'with DatumTarget.of(...) or correct the target.')
    raise AnchorUnresolved(
        f'DatumTarget draws {drawn}, which the part does not '
        f'declare. Declared: {labels}. A datum target is a fact '
        f'about the part (D7 Q2); draw a view of one with '
        f'DatumTarget.of(...) or correct the target.')


# ── SVG rendering ─────────────────────────────────────────────────────────────

def _emit_leader_svg(backend, tail: tuple, tip: tuple) -> None:
    """Leader line with an arrowhead at the tip. Shared by both symbols."""
    from kenforma.drawing.annotation.dimension import _arrowhead_svg, _line_svg
    from kenforma.drawing.backend._styles import (
        ARROWHEAD_FILL, DIM_ARROWHEAD_HALF_WIDTH, DIM_ARROWHEAD_LENGTH,
    )

    backend.emit_line(_line_svg(tail, tip))
    ux, uy = tail[0] - tip[0], tail[1] - tip[1]
    norm = math.hypot(ux, uy)
    if norm < 1e-9:
        return
    ux, uy = ux / norm, uy / norm
    backend.emit_line(_arrowhead_svg(
        tip=tip, u_inward=(ux, uy), u_perp=(-uy, ux),
        length=DIM_ARROWHEAD_LENGTH, half_width=DIM_ARROWHEAD_HALF_WIDTH,
        fill=ARROWHEAD_FILL,
    ))


def _emit_text_svg(backend, at: tuple, text: str, height: float) -> None:
    """One centred text run, locally unflipped so it reads right-side-up
    under the backend's outer engineering-convention Y flip."""
    from kenforma.drawing.annotation._svg_helpers import svg_font_size
    from kenforma.drawing.backend._styles import fmt
    from kenforma.drawing.backend.svg import _xml_escape

    backend.emit_line(
        f'      <g transform="translate({fmt(at[0])},{fmt(at[1])}) '
        f'scale(1,-1)" stroke="none" fill="black">'
    )
    backend.emit_line(
        f'        <text x="0" y="{fmt(height / 3.0)}" '
        f'font-family="DejaVu Sans, Helvetica, Arial, Liberation Sans, sans-serif" font-size="{svg_font_size(height)}" '
        f'text-anchor="middle">{_xml_escape(text)}</text>'
    )
    backend.emit_line('      </g>')


def _emit_datum_symbol_svg(backend, geom: DatumSymbolGeometry) -> None:
    """Emit a laid-out datum feature symbol.

    A pure formatting pass — every coordinate was decided by
    ``compute_datum_symbol_geometry``, so D5.5 and D5.7 draw the same
    symbol in the same place.
    """
    from kenforma.drawing.backend._styles import fmt
    from kenforma.drawing.backend.svg import _xml_escape

    ox, oy = geom.box_origin
    backend.emit_line(
        f'    <g class="datum-feature-symbol" stroke="black" '
        f'stroke-width="{fmt(DATUM_STROKE_WIDTH_MM)}" fill="none">'
    )
    backend.emit_line(f'      <desc>[{_xml_escape(geom.letter)}]</desc>')
    backend.emit_line(
        f'      <rect x="{fmt(ox)}" y="{fmt(oy)}" '
        f'width="{fmt(geom.box_size)}" height="{fmt(geom.box_size)}"/>'
    )
    _emit_leader_svg(backend, geom.leader[0], geom.leader[1])

    # The filled triangle, base on the feature.
    points = ' '.join(f'{fmt(x)},{fmt(y)}' for (x, y) in geom.triangle)
    backend.emit_line(
        f'      <polygon points="{points}" fill="black" stroke="none"/>'
    )
    _emit_text_svg(backend, geom.box_centre, geom.letter, DATUM_TEXT_HEIGHT_MM)
    backend.emit_line('    </g>')


def _emit_datum_target_svg(backend, geom: DatumTargetGeometry) -> None:
    """Emit a laid-out datum target."""
    from kenforma.drawing.annotation.dimension import _line_svg
    from kenforma.drawing.backend._styles import fmt
    from kenforma.drawing.backend.svg import _xml_escape

    cx, cy = geom.centre
    css_class = getattr(geom, 'css_class', None) or 'datum-target'
    backend.emit_line(
        f'    <g class="{css_class}" stroke="black" '
        f'stroke-width="{fmt(DATUM_STROKE_WIDTH_MM)}" fill="none">'
    )
    desc = (f'({geom.label} {geom.area_text})' if geom.area_text
            else f'({geom.label})')
    backend.emit_line(f'      <desc>{_xml_escape(desc)}</desc>')
    backend.emit_line(
        f'      <circle cx="{fmt(cx)}" cy="{fmt(cy)}" '
        f'r="{fmt(geom.radius)}"/>'
    )
    backend.emit_line(_line_svg(*geom.divider))
    _emit_leader_svg(backend, geom.leader[0], geom.leader[1])

    # An X marks a target *point*; an area target's extent is stated in
    # the upper half instead, so there is nothing to mark.
    if geom.is_point:
        tx, ty = geom.target
        a = DATUM_TARGET_X_ARM_MM
        backend.emit_line(_line_svg((tx - a, ty - a), (tx + a, ty + a)))
        backend.emit_line(_line_svg((tx - a, ty + a), (tx + a, ty - a)))

    triangle = getattr(geom, 'movable_triangle', None)
    if triangle is not None:
        # Filled, per Y14.5 §4.24 — an outlined triangle reads
        # as the #756 datum-feature symbol, so this is a fill
        # and not a stroke.
        points = ' '.join(f'{fmt(x)},{fmt(y)}' for (x, y) in triangle)
        backend.emit_line(
            f'      <polygon points="{points}" fill="black" stroke="none"/>'
        )

    quarter = geom.radius / 2.0
    if geom.area_text:
        _emit_text_svg(backend, (cx, cy + quarter), geom.area_text,
                       DATUM_TEXT_HEIGHT_MM)
    _emit_text_svg(backend, (cx, cy - quarter), geom.label,
                   DATUM_TEXT_HEIGHT_MM)
    backend.emit_line('    </g>')


# ── PDF rendering (D5.5) ──────────────────────────────────────────────────────

def _pdf_leader(canvas, tail: tuple, tip: tuple) -> None:
    """Leader line with an arrowhead, the reportlab twin of
    ``_emit_leader_svg``."""
    from kenforma.drawing.annotation._pdf_helpers import (
        pdf_draw_arrowhead, pdf_draw_line,
    )
    from kenforma.drawing.backend._styles import (
        DIM_ARROWHEAD_HALF_WIDTH, DIM_ARROWHEAD_LENGTH,
    )

    pdf_draw_line(canvas, tail, tip)
    ux, uy = tail[0] - tip[0], tail[1] - tip[1]
    norm = math.hypot(ux, uy)
    if norm < 1e-9:
        return
    ux, uy = ux / norm, uy / norm
    pdf_draw_arrowhead(canvas, tip=tip, u_inward=(ux, uy), u_perp=(-uy, ux),
                       length=DIM_ARROWHEAD_LENGTH,
                       half_width=DIM_ARROWHEAD_HALF_WIDTH)


def _emit_datum_symbol_pdf(backend, geom: DatumSymbolGeometry) -> None:
    """Emit a laid-out datum feature symbol through reportlab."""
    from kenforma.drawing.annotation._pdf_helpers import pdf_draw_text

    canvas = backend._canvas
    ox, oy = geom.box_origin

    canvas.saveState()
    canvas.setStrokeColorRGB(0, 0, 0)
    canvas.setLineWidth(DATUM_STROKE_WIDTH_MM)
    canvas.rect(ox, oy, geom.box_size, geom.box_size, stroke=1, fill=0)
    _pdf_leader(canvas, geom.leader[0], geom.leader[1])

    # The triangle is filled, per Y14.5. An outline reads as a
    # different symbol, so this is a fill and not a stroke.
    canvas.setFillColorRGB(0, 0, 0)
    path = canvas.beginPath()
    (x0, y0), (x1, y1), (x2, y2) = geom.triangle
    path.moveTo(x0, y0)
    path.lineTo(x1, y1)
    path.lineTo(x2, y2)
    path.close()
    canvas.drawPath(path, stroke=0, fill=1)
    canvas.restoreState()

    cx, cy = geom.box_centre
    pdf_draw_text(canvas, cx, cy - DATUM_TEXT_HEIGHT_MM / 3.0, geom.letter,
                  size=DATUM_TEXT_HEIGHT_MM, anchor='middle')


def _emit_datum_target_pdf(backend, geom: DatumTargetGeometry) -> None:
    """Emit a laid-out datum target through reportlab."""
    from kenforma.drawing.annotation._pdf_helpers import (
        pdf_draw_line, pdf_draw_text,
    )

    canvas = backend._canvas
    cx, cy = geom.centre

    canvas.saveState()
    canvas.setStrokeColorRGB(0, 0, 0)
    canvas.setLineWidth(DATUM_STROKE_WIDTH_MM)
    canvas.circle(cx, cy, geom.radius, stroke=1, fill=0)
    pdf_draw_line(canvas, *geom.divider)
    _pdf_leader(canvas, geom.leader[0], geom.leader[1])
    if geom.is_point:
        tx, ty = geom.target
        a = DATUM_TARGET_X_ARM_MM
        pdf_draw_line(canvas, (tx - a, ty - a), (tx + a, ty + a))
        pdf_draw_line(canvas, (tx - a, ty + a), (tx + a, ty - a))
    triangle = getattr(geom, 'movable_triangle', None)
    if triangle is not None:
        canvas.setFillColorRGB(0, 0, 0)
        path = canvas.beginPath()
        (x0, y0), (x1, y1), (x2, y2) = triangle
        path.moveTo(x0, y0)
        path.lineTo(x1, y1)
        path.lineTo(x2, y2)
        path.close()
        canvas.drawPath(path, stroke=0, fill=1)
    canvas.restoreState()

    quarter = geom.radius / 2.0
    baseline = DATUM_TEXT_HEIGHT_MM / 3.0
    if geom.area_text:
        pdf_draw_text(canvas, cx, cy + quarter - baseline, geom.area_text,
                      size=DATUM_TEXT_HEIGHT_MM, anchor='middle')
    pdf_draw_text(canvas, cx, cy - quarter - baseline, geom.label,
                  size=DATUM_TEXT_HEIGHT_MM, anchor='middle')


# ── TikZ rendering (D5.7) ─────────────────────────────────────────────────────

def _latex_leader(backend, tail: tuple, tip: tuple) -> None:
    """Leader line with an arrowhead — the TikZ twin of ``_pdf_leader``."""
    from kenforma.drawing.annotation._latex_helpers import (
        tex_draw_arrowhead, tex_draw_line,
    )
    from kenforma.drawing.backend._styles import (
        DIM_ARROWHEAD_HALF_WIDTH, DIM_ARROWHEAD_LENGTH,
    )

    tex_draw_line(backend, tail, tip, width_mm=DATUM_STROKE_WIDTH_MM)
    ux, uy = tail[0] - tip[0], tail[1] - tip[1]
    norm = math.hypot(ux, uy)
    if norm < 1e-9:
        return
    ux, uy = ux / norm, uy / norm
    tex_draw_arrowhead(backend, tip=tip, u_inward=(ux, uy), u_perp=(-uy, ux),
                       length=DIM_ARROWHEAD_LENGTH,
                       half_width=DIM_ARROWHEAD_HALF_WIDTH)


def _emit_datum_symbol_latex(backend, geom: DatumSymbolGeometry) -> None:
    """Emit a laid-out datum feature symbol as TikZ.

    Nothing here is constructed from the symbol library: a datum
    feature symbol is a square, a filled triangle and a Latin letter,
    and all three are things TeX draws natively. The library exists for
    the shapes that are not letters (D5-8), and this is not one of
    them.
    """
    from kenforma.drawing.annotation._latex_helpers import (
        tex_draw_polygon, tex_draw_text,
    )

    ox, oy = geom.box_origin
    backend.emit_line(f'  % datum feature symbol [{geom.letter}]')
    backend.emit_line(
        f'  \\draw[line width={DATUM_STROKE_WIDTH_MM}mm, black] '
        f'({ox},{oy}) rectangle '
        f'({ox + geom.box_size},{oy + geom.box_size});'
    )
    _latex_leader(backend, geom.leader[0], geom.leader[1])

    # Filled, per Y14.5 — an outlined triangle reads as a different
    # symbol, so this is a fill and not a stroke.
    tex_draw_polygon(backend, geom.triangle, fill=True)

    cx, cy = geom.box_centre
    tex_draw_text(backend, cx, cy - DATUM_TEXT_HEIGHT_MM / 3.0, geom.letter,
                  size=DATUM_TEXT_HEIGHT_MM, anchor='middle')


def _emit_datum_target_latex(backend, geom: DatumTargetGeometry) -> None:
    """Emit a laid-out datum target as TikZ."""
    from kenforma.drawing.annotation._latex_helpers import (
        tex_draw_circle, tex_draw_line, tex_draw_polygon, tex_draw_text,
    )

    cx, cy = geom.centre
    backend.emit_line(f'  % datum target ({geom.label})')
    tex_draw_circle(backend, cx, cy, geom.radius,
                    width_mm=DATUM_STROKE_WIDTH_MM)
    tex_draw_line(backend, *geom.divider, width_mm=DATUM_STROKE_WIDTH_MM)
    _latex_leader(backend, geom.leader[0], geom.leader[1])

    if geom.is_point:
        tx, ty = geom.target
        a = DATUM_TARGET_X_ARM_MM
        tex_draw_line(backend, (tx - a, ty - a), (tx + a, ty + a),
                      width_mm=DATUM_STROKE_WIDTH_MM)
        tex_draw_line(backend, (tx - a, ty + a), (tx + a, ty - a),
                      width_mm=DATUM_STROKE_WIDTH_MM)
    triangle = getattr(geom, 'movable_triangle', None)
    if triangle is not None:
        tex_draw_polygon(backend, triangle, fill=True)

    quarter = geom.radius / 2.0
    baseline = DATUM_TEXT_HEIGHT_MM / 3.0
    if geom.area_text:
        _emit_target_area_latex(backend, geom, (cx, cy + quarter))
    tex_draw_text(backend, cx, cy - quarter - baseline, geom.label,
                  size=DATUM_TEXT_HEIGHT_MM, anchor='middle')


def _emit_target_area_latex(backend, geom: DatumTargetGeometry,
                            centre: tuple) -> None:
    """The upper half of a target circle: ⌀ then the area.

    The one place a target needs the symbol library. ``area_text`` is
    computed with ``ascii_only=True`` for this backend, so it arrives as
    ``D6.000``; the ``D`` is replaced by the constructed diameter
    symbol rather than printed, for the same reason a frame's is.
    Reusing the frame's run machinery keeps one implementation of
    "symbol then text, centred".
    """
    from kenforma.drawing.annotation.gdt import _emit_runs_latex
    from kenforma.drawing.backend._tikz_symbols import DIAMETER_MACRO

    text = geom.area_text
    runs: list = []
    if text.startswith('D'):
        runs.append(('sym', DIAMETER_MACRO))
        text = text[1:]
    if text:
        runs.append(('text', text))
    _emit_runs_latex(backend, runs, centre)


def _dxf_leader(backend, tail: tuple, tip: tuple) -> None:
    """Leader line with an arrowhead — the DXF twin of ``_pdf_leader``."""
    from kenforma.drawing.annotation._dxf_helpers import (
        dxf_draw_arrowhead, dxf_draw_line,
    )
    from kenforma.drawing.backend._styles import (
        DIM_ARROWHEAD_HALF_WIDTH, DIM_ARROWHEAD_LENGTH,
    )

    dxf_draw_line(backend, tail, tip, width_mm=DATUM_STROKE_WIDTH_MM)
    ux, uy = tail[0] - tip[0], tail[1] - tip[1]
    norm = math.hypot(ux, uy)
    if norm < 1e-9:
        return
    ux, uy = ux / norm, uy / norm
    dxf_draw_arrowhead(backend, tip=tip, u_inward=(ux, uy), u_perp=(-uy, ux),
                       length=DIM_ARROWHEAD_LENGTH,
                       half_width=DIM_ARROWHEAD_HALF_WIDTH)


def _emit_datum_symbol_dxf(backend, geom: DatumSymbolGeometry) -> None:
    """Emit a laid-out datum feature symbol as R12 entities."""
    from kenforma.drawing.annotation._dxf_helpers import (
        dxf_draw_polygon, dxf_draw_polyline, dxf_draw_text,
    )

    ox, oy = geom.box_origin
    size = geom.box_size
    dxf_draw_polyline(backend,
                      [(ox, oy), (ox + size, oy),
                       (ox + size, oy + size), (ox, oy + size)],
                      width_mm=DATUM_STROKE_WIDTH_MM, close=True)
    _dxf_leader(backend, geom.leader[0], geom.leader[1])

    # Filled, per Y14.5 — an outlined triangle reads as a different
    # symbol, so this is a SOLID and not a stroked outline.
    dxf_draw_polygon(backend, geom.triangle, fill=True)

    cx, cy = geom.box_centre
    dxf_draw_text(backend, cx, cy - DATUM_TEXT_HEIGHT_MM / 3.0, geom.letter,
                  size=DATUM_TEXT_HEIGHT_MM, anchor='middle')


def _emit_datum_target_dxf(backend, geom: DatumTargetGeometry) -> None:
    """Emit a laid-out datum target as R12 entities.

    The circle is a true ``CIRCLE``: it is a real circle on the sheet,
    not a sampled one, so there is nothing to approximate.
    """
    from kenforma.drawing.annotation._dxf_helpers import (
        dxf_draw_circle, dxf_draw_line, dxf_draw_polygon, dxf_draw_text,
    )

    cx, cy = geom.centre
    dxf_draw_circle(backend, cx, cy, geom.radius)
    dxf_draw_line(backend, *geom.divider, width_mm=DATUM_STROKE_WIDTH_MM)
    _dxf_leader(backend, geom.leader[0], geom.leader[1])

    if geom.is_point:
        tx, ty = geom.target
        a = DATUM_TARGET_X_ARM_MM
        dxf_draw_line(backend, (tx - a, ty - a), (tx + a, ty + a),
                      width_mm=DATUM_STROKE_WIDTH_MM)
        dxf_draw_line(backend, (tx - a, ty + a), (tx + a, ty - a),
                      width_mm=DATUM_STROKE_WIDTH_MM)
    triangle = getattr(geom, 'movable_triangle', None)
    if triangle is not None:
        dxf_draw_polygon(backend, triangle, fill=True)

    quarter = geom.radius / 2.0
    baseline = DATUM_TEXT_HEIGHT_MM / 3.0
    if geom.area_text:
        dxf_draw_text(backend, cx, cy + quarter - baseline, geom.area_text,
                      size=DATUM_TEXT_HEIGHT_MM, anchor='middle')
    dxf_draw_text(backend, cx, cy - quarter - baseline, geom.label,
                  size=DATUM_TEXT_HEIGHT_MM, anchor='middle')
