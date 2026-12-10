"""
kenforma.ui.dimension_drag
==========================
U1 item 3: drag a dimension on a sheet, and the constant that produced
it changes.

No Qt import, no OpenCASCADE. Same split as :mod:`kenforma.ui.view_drag`
— which dimension the pointer is over, what the drop measures, and what
text it writes, all here; the Qt half is left with the mouse.

**The viewport is an editor for the file, never a second model.** A drag
that lands changes exactly one assignment in the source and nothing in
memory; the sheet the user then sees is the re-render of the edited
file. A drag we cannot express as that one edit is refused with the
reason, not half-applied.

The rule, read backwards
------------------------
Item 6 writes a view's position *out* to a named constant. Item 3 is the
same rule read the other way: a dimension's value is not written in the
source at all — it is measured off geometry the source produced — so the
question is which constant it **came from**::

    WIDTH = 6.0 * inch        # ← this line, and only this line

The value must trace to exactly one length literal in the part source.
Exactly one, by value: every ``<number> * <length unit>`` in the file is
evaluated to millimetres and compared against what the dimension prints.
One match is the parameter. None is a dimension the file does not have a
number for — a span between two holes, a computed inset — and two is a
coincidence this must not resolve by guessing.

That is the outline's rule ("the value must trace to exactly one *named
constant* at module scope") with one addition it also asked for: a
literal at a module-scope call site is **promoted** rather than refused,
exactly as a view's ``pos`` is, so the first drag on a value the author
wrote inline moves it into a name and every drag after it changes one
number.

What it refuses
---------------
Text surgery on a file we do not understand is how an editor eats
somebody's work, so:

- source that does not parse;
- a value **no** length literal in the file holds. Nothing to edit: the
  dimension measures a distance the source computes rather than states,
  which is most spans between two features;
- a value **more than one** literal holds, naming every line it could
  not choose between. Two constants that happen to be equal are a
  coincidence, and picking either silently rewrites the wrong one;
- a literal **inside a function** — a sketch body, normally. Module
  scope is where a constant an author edits next belongs, and lifting
  one out of a nested scope is a bigger edit than a drag should make on
  its own; the refusal names the line and asks for a name first;
- a drag that would make the value zero or negative. A length is not
  either, and the solver's message about it is worse than this one.

Units
-----
The literal keeps the unit the author wrote it in: a drag on a part
dimensioned in inches rewrites inches. Sheet millimetres come in, model
millimetres are compared, and the number written is in whatever
``6.0 * inch`` was already saying. The conversion between sheet and
model is the view's own scale, taken as the ratio of the length the
dimension *prints* to the length it is *drawn* — exact, because the view
transform is a uniform scale, and it keeps this module from having to
know what a view is.
"""

from __future__ import annotations

import ast
import math
from dataclasses import dataclass
from typing import Optional

from kenforma.ui.mate_emit import _last_constant_line, _last_import_line
from kenforma.ui.picking import Refusal
from kenforma.ui.view_drag import (
    _Edit, _apply, _module_bindings, _splice, constant_name_for,
)

#: How far from a dimension's own line a press still grabs it, in sheet
#: mm. Smaller than a view's :data:`view_drag.GRAB_PAD_MM`: dimensions
#: sit close to the geometry they measure and to each other, and a
#: generous pad here grabs the neighbour.
GRAB_PAD_MM = 3.0

#: Sheet millimetres a drag must cover along the dimension before it
#: counts as a resize rather than a click that wobbled. The same
#: threshold, and the same reason, as a dragged view: an accidental
#: rewrite of somebody's parameter is worse than a drag that did not
#: take.
MIN_DRAG_MM = 1.0

#: Model millimetres a literal may differ from the printed value and
#: still be called the same number. A dimension is resolved through
#: float geometry and a unit conversion, so exact equality would refuse
#: ``6.0 * inch`` against its own 152.39999999999998 mm.
MATCH_TOLERANCE_MM = 1.0e-4

#: Model millimetres the new value is rounded to before it is converted
#: back into the literal's own unit. A hundredth of a millimetre is
#: finer than the mouse can express on a B-size sheet and finer than any
#: shop tolerance; the rounding is what keeps the diff one short number.
VALUE_RESOLUTION_MM = 0.01

#: Most decimals a rewritten number is written with, in its own unit.
#: 0.0001 in is 2.5 nm; the cap exists to stop a float artefact from
#: writing sixteen digits, not to limit the author.
VALUE_DECIMALS = 4


# ── Where a dimension sits on the sheet ───────────────────────────────────────

@dataclass(frozen=True)
class DimensionBox:
    """One linear dimension, as the pointer meets it.

    ``index`` is the annotation's position in ``Drawing.annotations``;
    it is what a drag emits and what nothing else in this module needs.

    ``a`` and ``b`` are the measured endpoints in sheet mm, and
    ``text_pos`` is where the value is printed. The line the user
    actually aims at is neither: it runs through ``text_pos`` parallel
    to a→b, which is what :meth:`dim_line` returns.

    ``length_mm`` is the number the dimension **prints** — model mm —
    and ``drawn_mm`` is how far apart its endpoints are **on the
    paper**. Both, because their ratio is the view's scale, and carrying
    it this way means a drag can be converted without this module
    knowing what a view is.
    """

    index:      int
    label:      str
    a:          tuple
    b:          tuple
    text_pos:   tuple
    length_mm:  float
    drawn_mm:   float
    #: ``linear`` for a sheet dimension. Sketch dimensions say which
    #: kind they are so an angle is not dragged as millimetres.
    kind:       str = 'linear'
    #: Arc centre in the same millimetres as ``a`` and ``b``, when
    #: ``kind`` is ``angle``. Absent on a linear dimension.
    arc_centre: Optional[tuple] = None
    #: K4 reference (non-driving) dimension. Caption draws parentheses.
    reference: bool = False
    #: K6 named this extra. Paint a ⚠ beside the caption.
    warning: bool = False
    #: Authored signed sweep in degrees for ``arc_length``. Start and
    #: end alone cannot tell +180° from −180°; paint uses this to keep
    #: the half the user drew.
    sweep_deg: Optional[float] = None

    @property
    def direction(self) -> tuple:
        """Unit vector along a→b, the direction a drag lengthens in."""
        (ax, ay), (bx, by) = self.a, self.b
        d = math.hypot(bx - ax, by - ay)
        return (0.0, 0.0) if d < 1e-9 else ((bx - ax) / d, (by - ay) / d)

    def dim_line(self) -> tuple:
        """The drawn dimension line, as two sheet-mm points.

        Through ``text_pos``, parallel to a→b, spanning the projections
        of both endpoints onto it — which is where the arrows are and
        therefore what the user is aiming at. ``LinearDimension``
        computes the same line to render it; this recomputes rather than
        importing, because a private of the drawings seat's renderer is
        not a contract and the arithmetic is three lines.
        """
        ux, uy = self.direction
        px, py = self.text_pos
        out = []
        for (x, y) in (self.a, self.b):
            t = (x - px) * ux + (y - py) * uy
            out.append((px + t * ux, py + t * uy))
        return tuple(out)

    def to_model_mm(self, sheet_mm: float) -> float:
        """A length on the paper, in the model's millimetres."""
        if self.drawn_mm < 1e-9:
            return 0.0
        return sheet_mm * self.length_mm / self.drawn_mm

    def resized_to(self, dx_mm: float, dy_mm: float) -> float:
        """The value this dimension would print after a drag.

        Only the component **along** the dimension counts: dragging
        across it moves the label, which is a different gesture and not
        this one. Positive is away from ``a``, so a drag in the
        direction the arrow points makes the part bigger, which is the
        only mapping that does not have to be learned.
        """
        ux, uy = self.direction
        return self.length_mm + self.to_model_mm(dx_mm * ux + dy_mm * uy)


def _annotation_label(ann, index: int) -> str:
    """What to call this dimension in a message."""
    for attr in ('name', 'label'):
        text = getattr(ann, attr, '')
        if text:
            return str(text)
    return f'dimension {index + 1}'


def dimension_boxes(drawing) -> list:
    """Every linear dimension on ``drawing``, as :class:`DimensionBox`.

    Anything that will not resolve is skipped rather than raised on: a
    sheet that renders with a skipped annotation still opens in the
    preview, and a gesture that crashed on the annotation the render
    already gave up on would be the panel's fault twice.
    """
    from kenforma.drawing.annotation.dimension import LinearDimension

    boxes = []
    for index, ann in enumerate(getattr(drawing, 'annotations', ()) or ()):
        if not isinstance(ann, LinearDimension):
            continue
        try:
            view = ann.from_.view
            ax, ay = view.to_sheet(ann.from_.resolve())
            bx, by = view.to_sheet(ann.to_.resolve())
            drawn = math.hypot(bx - ax, by - ay)
            if drawn < 1e-6:
                continue            # nothing drawn; nothing to grab
            from kenforma.drawing.annotation.dimension import to_model_mm
            boxes.append(DimensionBox(
                index=index,
                label=_annotation_label(ann, index),
                a=(ax, ay), b=(bx, by),
                text_pos=tuple(float(v) for v in ann.pos),
                length_mm=to_model_mm(drawn, view),
                drawn_mm=drawn,
            ))
        except Exception:                              # pragma: no cover
            # Deliberately broad, and deliberately silent: this is the
            # same set of failures the renderer reports as a skip, and
            # it has already reported them.
            continue
    return boxes


def _distance_to_segment(px, py, p0, p1) -> float:
    (x0, y0), (x1, y1) = p0, p1
    dx, dy = x1 - x0, y1 - y0
    span = dx * dx + dy * dy
    if span < 1e-12:
        return math.hypot(px - x0, py - y0)
    t = max(0.0, min(1.0, ((px - x0) * dx + (py - y0) * dy) / span))
    return math.hypot(px - (x0 + t * dx), py - (y0 + t * dy))


def dimension_at(boxes, x: float, y: float,
                 pad: float = GRAB_PAD_MM) -> Optional[DimensionBox]:
    """The dimension a press at sheet ``(x, y)`` grabs, or None.

    The nearest within ``pad`` of its own dimension line, not the first
    — dimensions on a crowded sheet overlap, and "the one I clicked on"
    is the closest one every time.
    """
    best, best_d = None, pad
    for box in boxes:
        d = _distance_to_segment(x, y, *box.dim_line())
        if d <= best_d:
            best, best_d = box, d
    return best


# ── The edit ──────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class ParameterEdit:
    """The part source as it will be, and where to put the cursor.

    The same shape as :class:`view_drag.PositionEdit`, and for the same
    reason: the caller shows a summary, moves to a line, and re-runs.
    ``promoted`` says the first drag moved a literal the author wrote
    inline into a name — the one edit here that changes the file's shape
    rather than a number in it.
    """

    text:          str
    constant_line: int
    constant_name: str
    promoted:      bool = False
    summary:       str = ''


def _parse(source: str):
    try:
        return ast.parse(source)
    except SyntaxError as exc:
        return Refusal(
            f'{exc.msg} on line {exc.lineno} of the part.',
            'A dimension cannot be traced through source that does not '
            'parse. Fix the error and run again (F5).')


def _mm_per_unit(name: str) -> Optional[float]:
    """Millimetres in one ``name``, or None when it is not a length.

    ``degree`` is not a length and neither is ``kg``; a linear dimension
    that matched one would be matching a number, not a value.
    """
    import kenforma.units as units

    unit = getattr(units, name, None)
    if unit is None:
        return None
    try:
        return float(units.Q_(1.0, unit).to('mm').magnitude)
    except Exception:
        return None


def _unit_name(node) -> Optional[str]:
    """``inch`` from ``inch`` or from ``u.inch``."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def _number(node) -> Optional[float]:
    """``node`` as a float when it is a numeric literal, else None.

    The unary minus is its own node, so ``-0.5 * inch`` is a literal
    like any other — and a negative length is refused later, on its
    value, rather than here on its shape.
    """
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) \
            and not isinstance(node.value, bool):
        return float(node.value)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        inner = _number(node.operand)
        return None if inner is None else -inner
    return None


@dataclass(frozen=True)
class _Length:
    """One ``<number> * <length unit>`` literal, located and evaluated."""

    node:      ast.BinOp
    magnitude: float
    unit:      str
    #: The unit's own AST node, so the literal is rewritten with the
    #: spelling the author used — ``u.inch`` stays ``u.inch``, and only
    #: the attribute name is what :func:`_mm_per_unit` looks up.
    unit_node: ast.expr
    mm:        float
    #: The module-scope constant this literal *is* the whole value of,
    #: or None when it sits inside a call, a tuple, or an expression.
    name:      Optional[str] = None
    #: The assignment statement, when ``name`` is set.
    assign:    Optional[ast.Assign] = None
    #: True when the literal is inside a function or class body, where
    #: promoting it is a bigger edit than a drag should make.
    nested:    bool = False


def _quantity(node) -> Optional[tuple]:
    """``(magnitude, unit_name, unit_node, mm)`` for a length literal."""
    if not isinstance(node, ast.BinOp) or not isinstance(node.op, ast.Mult):
        return None
    for value_node, unit_node in ((node.left, node.right),
                                  (node.right, node.left)):
        magnitude = _number(value_node)
        unit = _unit_name(unit_node)
        if magnitude is None or unit is None:
            continue
        mm_per = _mm_per_unit(unit)
        if mm_per is None:
            continue
        return magnitude, unit, unit_node, magnitude * mm_per
    return None


def _lengths(tree) -> list:
    """Every length literal in the file, module-scope ones named.

    One walk. A module-scope ``NAME = <literal>`` is recorded with its
    name so it can be rewritten in place; everything else is recorded
    with where it sits, so a call-site literal can be promoted and one
    inside a function can be refused for the right reason.
    """
    named: dict = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 \
                and isinstance(node.targets[0], ast.Name):
            named[id(node.value)] = (node.targets[0].id, node)

    nested: set = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                             ast.ClassDef, ast.Lambda)):
            for sub in ast.walk(node):
                nested.add(id(sub))

    out = []
    for node in ast.walk(tree):
        found = _quantity(node)
        if found is None:
            continue
        magnitude, unit, unit_node, mm = found
        name, assign = named.get(id(node), (None, None))
        out.append(_Length(node=node, magnitude=magnitude, unit=unit,
                           unit_node=unit_node, mm=mm,
                           name=name, assign=assign,
                           nested=id(node) in nested))
    return out


def format_magnitude(value: float) -> str:
    """The number a rewritten literal is written as.

    Short enough to read in a diff: trailing zeros go, but a bare
    integer keeps one decimal place so a length still looks like one.
    """
    text = f'{round(value, VALUE_DECIMALS):.{VALUE_DECIMALS}f}'
    text = text.rstrip('0')
    return text + '0' if text.endswith('.') else text


def _literal_text(source: str, length: _Length, mm: float) -> str:
    """``6.25 * inch`` for ``mm``, spelled the way the author spelled it.

    The unit comes back out of the source rather than out of the parsed
    name, so a file that says ``u.inch`` keeps saying ``u.inch``.
    Writing the bare attribute name back would be a ``NameError`` in
    exactly the file that took the trouble to qualify it.
    """
    mm_per = _mm_per_unit(length.unit) or 1.0
    unit = ast.get_source_segment(source, length.unit_node) or length.unit
    return f'{format_magnitude(mm / mm_per)} * {unit}'


def _name_for(keyword: Optional[str], label: str, taken: set) -> str:
    """A module-scope name for a literal being promoted.

    The keyword it was passed as, when it was passed as one
    (``depth=0.25 * inch`` becomes ``DEPTH``) — the author's own word,
    which is the same preference ``view_drag`` and ``mate_emit`` apply
    to a variable. Otherwise the dimension's label.
    """
    return constant_name_for(keyword or label, label, 0, taken)


def _keyword_of(tree, target: ast.BinOp) -> Optional[str]:
    """The keyword argument ``target`` was passed as, if it was one."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            for kw in node.keywords:
                if kw.value is target and kw.arg:
                    return kw.arg
    return None


def apply_resize(source: str, length_mm: float, new_length_mm: float,
                 *, label: str = '') -> 'ParameterEdit | Refusal':
    """Rewrite the one constant that produced ``length_mm``.

    ``source`` is the **part** source — the file the dimension measures,
    which is not in general the ``.kendraw`` the dimension is written
    in. ``length_mm`` is what the dimension prints today and
    ``new_length_mm`` what the drag asks for, both in model millimetres.

    ``label`` is what to call the dimension in a refusal. Only messages
    use it.
    """
    label = label or 'that dimension'
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    new_mm = round(float(new_length_mm) / VALUE_RESOLUTION_MM) \
        * VALUE_RESOLUTION_MM
    if new_mm <= 0.0:
        return Refusal(
            f'That would make {label} {format_magnitude(new_mm)} mm.',
            'A length is a positive number. Drag the other way, or edit '
            'the constant by hand if the feature itself should go.')

    candidates = [q for q in _lengths(tree)
                  if abs(q.mm - float(length_mm)) <= MATCH_TOLERANCE_MM]

    if not candidates:
        return Refusal(
            f'No length in this part is {format_magnitude(length_mm)} mm, '
            f'which is what {label} measures.',
            'The value is computed from other numbers rather than stated '
            'as one — a span between two features, or an inset off an '
            'edge. Give it its own constant and dimension to that, or '
            'edit the constants it is made of.')

    if len(candidates) > 1:
        lines = ', '.join(
            f'{q.name} on line {q.node.lineno}' if q.name
            else f'line {q.node.lineno}'
            for q in candidates)
        return Refusal(
            f'{format_magnitude(length_mm)} mm is written '
            f'{len(candidates)} times in this part: {lines}.',
            'Moving it would have to choose one of them, and two numbers '
            'that agree today are not the same number. Give the one this '
            'dimension measures its own name and drag again.')

    return rewrite_length(source, tree, candidates[0], new_mm, label=label)


def rewrite_length(source: str, tree, found: '_Length', new_mm: float,
                   *, label: str) -> 'ParameterEdit | Refusal':
    """The edit, once the literal to change has been found.

    Split out because **U1 item 5 and the mate-triad first slice find
    it a different way**. A dragged dimension has only a number to go
    on and has to search the file for it; a dragged feature or
    distance mate *names* its own parameter, so it reaches the literal
    by reference. Everything after that is the same rule — a named
    constant is rewritten where it stands, a module-scope call-site
    literal is promoted, one inside a function is refused — and it
    should stay one piece of code rather than three that agree today.
    """
    if found.nested and found.name is None:
        return Refusal(
            f'{label} traces to a literal on line {found.node.lineno}, '
            f'inside a function.',
            f'Lift it out first — '
            f'{_name_for(_keyword_of(tree, found.node), label, set())} = '
            f'{_literal_text(source, found, found.mm)} at module scope, '
            f'and the name in its place — then drag again.')

    replacement = _literal_text(source, found, new_mm)

    if found.name is not None:
        return ParameterEdit(
            text=_splice(source, found.node, replacement),
            constant_line=found.node.lineno,
            constant_name=found.name,
            promoted=False,
            summary=f'{found.name} = {replacement}',
        )

    return _promote(source, tree, found, label, replacement)


def _promote(source: str, tree, found: _Length, label: str,
             replacement: str) -> ParameterEdit:
    """Lift a module-scope call-site literal into a named constant.

    Item 6's ``_promote``, on a different keyword: two edits on one
    text, both located against the original source and applied
    later-first, so neither has to know what the other did to the line
    numbering.
    """
    name = _name_for(_keyword_of(tree, found.node), label,
                     _module_bindings(tree))

    lines = source.splitlines(keepends=True)
    after = _last_constant_line(tree) or _last_import_line(tree)
    block = f'{name} = {replacement}\n'
    if after > 0 and after <= len(lines) and lines[after - 1].strip():
        block = '\n' + block

    out = _apply(source, [
        _Edit.over(found.node, name),
        _Edit.insert_after_line(after, block),
    ])

    constant_line = after + len(block.splitlines())
    if found.node.lineno < after:
        constant_line -= found.node.end_lineno - found.node.lineno

    return ParameterEdit(
        text=out,
        constant_line=constant_line,
        constant_name=name,
        promoted=True,
        summary=f'{name} = {replacement}',
    )


__all__ = [
    'DimensionBox', 'ParameterEdit',
    'GRAB_PAD_MM', 'MIN_DRAG_MM', 'VALUE_DECIMALS', 'VALUE_RESOLUTION_MM',
    'apply_resize', 'dimension_at', 'dimension_boxes', 'format_magnitude',
    'rewrite_length',
]
