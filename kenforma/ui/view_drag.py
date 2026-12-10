"""
kenforma.ui.view_drag
=====================
U1 item 6: drag a view on a drawing sheet, and the ``.kendraw`` says so.

No Qt import, no OpenCASCADE. This is the half of the gesture that can
be tested on the cloud tier — which view the pointer is over, and what
text the drop writes — so the Qt half is left with the mouse and
nothing else.

**The viewport is an editor for the file, never a second model.** A drag
that lands changes exactly one expression in the source and nothing in
memory; the sheet the user then sees is the re-run of the edited file,
not a moved picture. A drag we cannot express as that one edit is
refused with the reason, not half-applied.

What a drop writes
------------------
One named constant at module scope, and the call site pointing at it::

    TOP_POS = (216.0, 180.0)          # ← written, or updated in place

    top = d.view(OrthographicView(
        part       = part,
        projection = 'top',
        pos        = TOP_POS,
    ))

That is the same rule U1 item 1 applies to a distance mate and item 3 to
a dragged dimension: the value the author will edit next lives in one
named place, never as a literal at the call site. A file that already
names its position has that name's value rewritten and nothing else
touched. A file with the literal at the call site — which is all four
shipped ``.kendraw`` drawings — has it **promoted** on the first drag:
the constant is inserted and the keyword now reads ``pos = TOP_POS``.
That first drag is the only one that moves a line the author wrote; say
so in the UI before writing, since it is the one edit here that changes
the file's shape rather than a number in it.

What it refuses
---------------
Text surgery on a file we do not understand is how an editor eats
somebody's work, so:

- source that does not parse;
- a sheet whose views were not all made by a ``<drawing>.view(...)``
  call at module scope — ``standard_layout('three_view')`` makes three
  views out of one call and a loop makes them out of none, and in
  neither case can a view on screen be matched to a call in the text.
  The count is the check: fewer registrations than views on the sheet
  and the mapping is a guess;
- a ``pos`` that is computed rather than literal — ``(MARGIN + 40, 180)``
  or ``origin_of(part)``. Item 3's rule exactly: the value must trace to
  one literal, and two constants combined is a refusal naming both
  rather than a coin toss;
- a ``pos`` naming a constant the file assigns more than once, or
  assigns something that is not a pair of numbers;
- a view constructed without ``pos`` at all. It sits at the sheet's
  origin by ``OrthographicView``'s default, and adding a keyword to
  somebody's hand-aligned call is more surgery than this is worth; the
  refusal gives the exact line to paste.

Units
-----
Sheet millimetres throughout, lower-left origin and Y up — the
engineering convention ``View.pos`` and every backend already use. The
SVG the preview shows is emitted with ``viewBox="0 0 width height"`` in
mm under an outer Y-flip, so item-local coordinates are mm with Y down;
:func:`sheet_point` is that one subtraction, in one place.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from typing import Optional, Sequence

from kenforma.ui.mate_emit import _last_constant_line, _last_import_line
from kenforma.ui.picking import Refusal

#: How far outside a view's own footprint a press still grabs it, in mm.
#: A view's dimensions and leaders live outside its geometry bbox, and a
#: user aiming at "that view" aims at the drawing, not at the extent of
#: its visible lines.
GRAB_PAD_MM = 4.0

#: Sheet millimetres a drag must cover before it counts as a move rather
#: than a click that wobbled. Below this the drop is ignored and the file
#: is not touched — an accidental 0.2 mm rewrite of somebody's source is
#: worse than a drag that did not take.
MIN_DRAG_MM = 1.0

#: Decimals kept when a position is written. A tenth of a millimetre is
#: already finer than any sheet tolerance, and it keeps the number short
#: enough to read in the diff.
POSITION_DECIMALS = 1


# ── Where a view sits on the sheet ────────────────────────────────────────────

@dataclass(frozen=True)
class ViewBox:
    """One view's footprint on the sheet, in mm, lower-left origin.

    ``index`` is the view's position in ``Drawing.views``, which is also
    its position among the registration calls in the source — that
    correspondence is what :func:`apply_move` checks before it edits.

    ``exact`` is True when the footprint came from the view's own
    hidden-line bbox and False when it came from the part's analytic
    bounding box. The analytic one over-estimates (patterns are not
    expanded, an off-axis revolve grows), so a False box is a little
    generous about what the pointer grabbed — which is the harmless
    direction, and the only one available without OpenCASCADE.
    """

    index: int
    label: str
    x_min: float
    y_min: float
    x_max: float
    y_max: float
    exact: bool = False

    @property
    def centre(self) -> tuple:
        return ((self.x_min + self.x_max) / 2.0,
                (self.y_min + self.y_max) / 2.0)

    @property
    def area(self) -> float:
        return max(0.0, self.x_max - self.x_min) * \
            max(0.0, self.y_max - self.y_min)

    def contains(self, x: float, y: float, *, pad: float = 0.0) -> bool:
        return (self.x_min - pad <= x <= self.x_max + pad
                and self.y_min - pad <= y <= self.y_max + pad)

    def moved_to(self, x: float, y: float) -> 'ViewBox':
        """The same footprint with its centre at ``(x, y)``."""
        cx, cy = self.centre
        return ViewBox(self.index, self.label,
                       self.x_min + (x - cx), self.y_min + (y - cy),
                       self.x_max + (x - cx), self.y_max + (y - cy),
                       self.exact)


def sheet_point(item_x: float, item_y: float, sheet_height_mm: float) -> tuple:
    """A point in the rendered SVG's own coordinates, as sheet mm.

    The SVG is emitted with ``viewBox="0 0 width_mm height_mm"`` and an
    outer ``translate(0,h) scale(1,-1)``, so its user units are already
    millimetres and only Y is upside down relative to the sheet.
    """
    return (float(item_x), float(sheet_height_mm) - float(item_y))


def sheet_from_item(point, item_size, sheet_size_mm) -> tuple:
    """A point in the rendered item's own units, as sheet millimetres.

    The viewBox is in millimetres but the ``width``/``height``
    attributes are in ``mm``, so ``QSvgRenderer`` reports a default size
    in *pixels* — 431.8 mm comes back as about 1632 at 96 dpi. Taking
    the item's units for millimetres would put every grab a factor of
    3.78 out, which on a B-size sheet means every click lands in the
    lower-left corner. So the ratio is measured from the item rather
    than assumed, and there is one place that does it.
    """
    iw, ih = (float(v) for v in item_size)
    sw, sh = (float(v) for v in sheet_size_mm)
    if iw <= 0 or ih <= 0:
        return sheet_point(point[0], point[1], sh)
    return sheet_point(float(point[0]) * sw / iw,
                       float(point[1]) * sh / ih, sh)


def item_from_sheet(point_mm, item_size, sheet_size_mm) -> tuple:
    """The inverse of :func:`sheet_from_item`, for drawing on the sheet."""
    iw, ih = (float(v) for v in item_size)
    sw, sh = (float(v) for v in sheet_size_mm)
    if sw <= 0 or sh <= 0:
        return (float(point_mm[0]), float(point_mm[1]))
    return (float(point_mm[0]) * iw / sw,
            (sh - float(point_mm[1])) * ih / sh)


def item_rect(box: ViewBox, item_size, sheet_size_mm) -> tuple:
    """``(x, y, width, height)`` of a footprint in the item's own units.

    Y is flipped, so the box's *upper* sheet edge is the rect's top.
    """
    x0, y0 = item_from_sheet((box.x_min, box.y_max), item_size, sheet_size_mm)
    x1, y1 = item_from_sheet((box.x_max, box.y_min), item_size, sheet_size_mm)
    return (x0, y0, x1 - x0, y1 - y0)


def _extent_mm(view) -> Optional[tuple]:
    """``(width, height, exact)`` of what this view draws, in sheet mm.

    Prefers the hidden-line bbox the view has already computed — the
    preview has just rendered, so it usually has one — and never
    triggers the computation, because that is an OpenCASCADE call and
    this module does not make those. Falls back to the analytic part
    bbox the auto-layout pass uses, which needs no OCC either.
    """
    scale = float(getattr(view, 'effective_scale', 1.0) or 1.0)

    data = getattr(view, '_hidden_line_data', None)
    bbox = getattr(data, 'bbox', None) if data is not None else None
    if bbox is not None:
        xmin, ymin, xmax, ymax = bbox
        return ((xmax - xmin) * scale, (ymax - ymin) * scale, True)

    part = getattr(view, 'part', None)
    if part is None or not hasattr(part, 'bbox_si'):
        return None
    try:
        from kenforma.drawing.layout.auto import M_TO_MM, _projected_extent
        # bbox_si is ((min...), (max...)) in metres; _projected_extent
        # takes the flat six in mm, the same conversion auto.py makes at
        # its own boundary.
        (lo, hi) = part.bbox_si()
        bbox_mm = tuple(v * M_TO_MM for v in (*lo, *hi))
        w, h = _projected_extent(bbox_mm, getattr(view, 'projection', 'front'))
    except Exception:
        # A part whose bbox will not compute is not a reason to break a
        # mouse press; that view simply cannot be grabbed.
        return None
    return (w * scale, h * scale, False)


def view_boxes(drawing) -> list:
    """A :class:`ViewBox` for every view on ``drawing`` that has an extent.

    Views whose extent cannot be worked out are left out rather than
    given a zero-sized box: a box nobody can hit is the same as no box,
    and a zero box at the right centre would silently win ties.
    """
    boxes = []
    for i, view in enumerate(getattr(drawing, 'views', []) or []):
        extent = _extent_mm(view)
        if extent is None:
            continue
        w, h, exact = extent
        try:
            px, py = (float(v) for v in tuple(view.pos)[:2])
        except (TypeError, ValueError, AttributeError):
            continue
        boxes.append(ViewBox(
            index=i,
            label=str(getattr(view, 'projection', '') or f'view {i + 1}'),
            x_min=px - w / 2.0, y_min=py - h / 2.0,
            x_max=px + w / 2.0, y_max=py + h / 2.0,
            exact=exact,
        ))
    return boxes


def view_at(boxes: Sequence[ViewBox], x: float, y: float,
            *, pad: float = GRAB_PAD_MM) -> Optional[ViewBox]:
    """The view under a sheet point, or None.

    The **smallest** containing box wins. Views overlap on a crowded
    sheet — a detail view sits on top of the view it details — and the
    smaller one is the one the user is pointing at, because the larger
    one is reachable everywhere else.
    """
    hits = [b for b in boxes if b.contains(x, y, pad=pad)]
    if not hits:
        return None
    return min(hits, key=lambda b: (b.area, b.index))


# ── The edit ──────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class PositionEdit:
    """The file as it will be, and where to put the cursor.

    ``constant_line`` is the 1-based line of the named constant — the
    line that was inserted on a promoting drag, or the line that was
    rewritten on every drag after it. ``promoted`` says which of those
    happened, because the first one changes the file's shape and is
    worth telling the user about before it is written.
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
            f'{exc.msg} on line {exc.lineno} of this drawing.',
            'A view cannot be moved in source that does not parse. Fix '
            'the error and run again (F5).')


def _is_view_constructor(call) -> bool:
    """True when this call looks like ``<Something>View(...)``.

    The check is the name, because that is all the text says: every view
    type the drawings package ships — ``OrthographicView``,
    ``SectionView``, ``DetailView``, ``AssemblyView`` — ends in ``View``,
    and a factory of the author's own (``make_view(part)``) does not.
    Getting this wrong is not a near miss: a factory call has no ``pos``
    keyword either, so without the check it is refused as "this view has
    no pos=, it is drawn at the sheet origin" — a sentence that is not
    true and that sends the author to add a keyword to the wrong call.
    """
    func = call.func
    name = func.id if isinstance(func, ast.Name) else \
        func.attr if isinstance(func, ast.Attribute) else ''
    return name.endswith('View') and len(name) > len('View')


# What ``_registrations`` records for an ``x.auxiliary_view(...)`` call.
_AUXILIARY = object()

#: ``Refusal.error_code`` for a drag that grabbed an auxiliary view.
AUXILIARY_VIEW_CODE = 'auxiliary_view'


def _registrations(tree) -> list:
    """``(variable, constructor_call)`` per module-scope ``x.view(...)``.

    ``variable`` is the name the author bound the registration to, or
    None. The constructor is the call handed to ``view()``, resolved
    through one level of indirection so ``d.view(top)`` after
    ``top = OrthographicView(...)`` still finds it.

    ``x.auxiliary_view(...)`` registers one view too (it calls
    ``self.view(view)`` itself), so it counts, in source order, with
    ``_AUXILIARY`` in place of a constructor: its place comes from its
    parent view and ``distance=``, not from a ``pos=``.

    Only calls on the drawing count. ``Drawing.views`` is the first
    sheet's list, and a ``s2.view(...)`` on a sheet from
    ``d.add_sheet()`` lands on that other sheet, not in it. Counting
    every receiver let a file whose calls happened to add up rewrite the
    wrong view. Binding applies only when the file both binds one name
    to ``Drawing(...)`` and calls ``add_sheet``: then a call counts if
    its receiver is that name, a simple ``s = d`` alias, ``d.sheet``,
    or ``d.sheets[0]``. A single-sheet file, a factory, two drawings,
    or a rebinding keeps every receiver, as on main, because there is
    no second sheet (or no name) to tell them apart by.
    """
    owner = _bound_drawing_name(tree)
    aliases = (_sheet1_names(tree, owner)
               if owner is not None and _has_add_sheet(tree) else None)
    made: dict = {}
    found: list = []

    for node in tree.body:
        value = None
        variable = None
        if isinstance(node, ast.Assign) and len(node.targets) == 1 \
                and isinstance(node.targets[0], ast.Name):
            value = node.value
            variable = node.targets[0].id
        elif isinstance(node, ast.Expr):
            value = node.value

        if not isinstance(value, ast.Call):
            continue

        func = value.func
        mine = isinstance(func, ast.Attribute) and (
            aliases is None or _is_sheet1_receiver(func.value, aliases))
        if mine and func.attr == 'auxiliary_view':
            found.append((variable, _AUXILIARY))
            continue
        if mine and func.attr == 'view' and value.args:
            arg = value.args[0]
            if isinstance(arg, ast.Call) and _is_view_constructor(arg):
                found.append((variable, arg))
            elif isinstance(arg, ast.Name) and arg.id in made \
                    and _is_view_constructor(made[arg.id]):
                found.append((variable or arg.id, made[arg.id]))
            else:
                # Something we cannot follow. Recorded as a registration
                # anyway so the count still matches and the refusal that
                # follows names this view rather than blaming the sheet.
                found.append((variable, None))
        elif variable is not None:
            made[variable] = value

    return found


def _is_drawing_call(node) -> bool:
    """True when ``node`` is a ``Drawing(...)`` call (bare or dotted)."""
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    name = func.id if isinstance(func, ast.Name) else \
        func.attr if isinstance(func, ast.Attribute) else ''
    return name == 'Drawing'


def _bound_drawing_name(tree) -> Optional[str]:
    """The one module-scope name bound to ``Drawing(...)``, else None.

    None when no name is, when two names are, or when the name is also
    bound to something else at module scope: in each case the receiver
    of a ``.view(...)`` call no longer says which drawing it is on.
    Stricter than ``drawing.commands._drawing_name``, which picks a
    name for inserting code and falls back to the first ``.view``
    receiver; here a guess would undo the fallback to every receiver.
    """
    names = []
    for node in tree.body:
        if isinstance(node, ast.Assign) and _is_drawing_call(node.value):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id not in names:
                    names.append(target.id)
    if len(names) != 1:
        return None
    for node in _module_assignments(tree, names[0]):
        if not _is_drawing_call(node.value):
            return None
    return names[0]


def _has_add_sheet(tree) -> bool:
    """True when a module-scope statement calls ``.add_sheet(...)``."""
    for node in tree.body:
        value = None
        if isinstance(node, ast.Assign):
            value = node.value
        elif isinstance(node, ast.Expr):
            value = node.value
        if isinstance(value, ast.Call) \
                and isinstance(value.func, ast.Attribute) \
                and value.func.attr == 'add_sheet':
            return True
    return False


def _sheet1_names(tree, owner: str) -> set:
    """``owner`` and every module-scope ``s = owner`` alias."""
    names = {owner}
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        if not (isinstance(node.value, ast.Name)
                and node.value.id == owner):
            continue
        for target in node.targets:
            if isinstance(target, ast.Name):
                names.add(target.id)
    for name in list(names - {owner}):
        for node in _module_assignments(tree, name):
            if not (isinstance(node.value, ast.Name)
                    and node.value.id == owner):
                names.discard(name)
                break
    return names


def _is_sheet1_receiver(node, aliases: set) -> bool:
    """True when ``node`` is the bound drawing, an alias, or sheet 1."""
    if isinstance(node, ast.Name) and node.id in aliases:
        return True
    if isinstance(node, ast.Attribute) and node.attr == 'sheet' \
            and isinstance(node.value, ast.Name) \
            and node.value.id in aliases:
        return True
    if isinstance(node, ast.Subscript):
        idx = node.slice
        if isinstance(idx, ast.Constant) and isinstance(idx.value, int) \
                and not isinstance(idx.value, bool) and idx.value == 0:
            base = node.value
            if isinstance(base, ast.Attribute) and base.attr == 'sheets' \
                    and isinstance(base.value, ast.Name) \
                    and base.value.id in aliases:
                return True
    return False


def _module_assignments(tree, name: str) -> list:
    """Every module-scope ``name = ...`` statement, in source order."""
    out = []
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id == name
                for t in node.targets):
            out.append(node)
    return out


def _module_bindings(tree) -> set:
    """Every name bound at module scope, for collision avoidance."""
    names: set = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            names.add(node.id)
        elif isinstance(node, ast.Import):
            for a in node.names:
                names.add(a.asname or a.name.split('.')[0])
        elif isinstance(node, ast.ImportFrom):
            for a in node.names:
                names.add(a.asname or a.name)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                               ast.ClassDef)):
            names.add(node.name)
    return names


def _number(node) -> Optional[float]:
    """``node`` as a float when it is a numeric literal, else None.

    Handles the unary minus, which the parser keeps as its own node, so
    ``(-10, 20)`` is a literal pair like any other.
    """
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) \
            and not isinstance(node.value, bool):
        return float(node.value)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        inner = _number(node.operand)
        return None if inner is None else -inner
    return None


def _literal_pair(node) -> Optional[tuple]:
    """``node`` as ``(x, y)`` when it is a literal pair of numbers."""
    if not isinstance(node, (ast.Tuple, ast.List)) or len(node.elts) != 2:
        return None
    a, b = (_number(e) for e in node.elts)
    return None if a is None or b is None else (a, b)


def _segment(source: str, node) -> str:
    return ast.get_source_segment(source, node) or '<the position>'


@dataclass(frozen=True)
class _Edit:
    """One replacement, located in the *original* source.

    Line numbers are 1-based, matching ``ast``. A zero-width span is an
    insertion. Several of these are applied later-first so that no edit
    has to know what another did to the line numbering — which matters
    here because a ``pos=`` written across four lines collapses to one
    when it is replaced by a name, and an insertion point computed after
    that collapse lands somewhere else entirely.
    """

    line:     int
    col:      int
    end_line: int
    end_col:  int
    text:     str

    @classmethod
    def over(cls, node, text: str) -> '_Edit':
        """Replace an AST node's own source span."""
        return cls(node.lineno, node.col_offset,
                   node.end_lineno, node.end_col_offset, text)

    @classmethod
    def insert_after_line(cls, line: int, text: str) -> '_Edit':
        """Insert ``text`` after 1-based ``line``; 0 means at the top."""
        return cls(line + 1, 0, line + 1, 0, text)


def _apply(source: str, edits) -> str:
    """``source`` with every edit applied, later ones first."""
    lines = source.splitlines(keepends=True)
    for e in sorted(edits, key=lambda e: (e.line, e.col), reverse=True):
        start, end = e.line - 1, e.end_line - 1
        head = lines[start][:e.col] if start < len(lines) else ''
        tail = lines[end][e.end_col:] if end < len(lines) else ''
        lines = lines[:start] + [head + e.text + tail] + lines[end + 1:]
    return ''.join(lines)


def _splice(source: str, node, replacement: str) -> str:
    """``source`` with ``node``'s own text replaced, spanning lines."""
    return _apply(source, [_Edit.over(node, replacement)])


def format_position(x: float, y: float) -> str:
    """``(216.0, 180.0)`` — the text a position is written as."""
    return (f'({round(float(x), POSITION_DECIMALS)}, '
            f'{round(float(y), POSITION_DECIMALS)})')


def constant_name_for(variable: Optional[str], label: str,
                      index: int, taken: set) -> str:
    """A free module-scope name for this view's position.

    The author's own variable first — the same rule ``mate_emit`` uses
    for instances, and for the same reason: a name they chose reads back
    to them, and a name we invented does not.
    """
    stem = (variable or label or f'view_{index + 1}').strip()
    # \w keeps characters a name cannot contain (a superscript ²), and a
    # label may start with a digit ('2x hole spacing'): either would
    # write a constant that does not parse.
    stem = ''.join(ch if f'_{ch}'.isidentifier() else '_' for ch in stem)
    stem = re.sub(r'_+', '_', stem).strip('_').upper() or f'VIEW_{index + 1}'
    if stem[0].isdigit():
        stem = f'_{stem}'
    base = f'{stem}_POS'
    if base not in taken:
        return base
    n = 2
    while f'{base}_{n}' in taken:
        n += 1
    return f'{base}_{n}'


def apply_move(source: str, index: int, x_mm: float, y_mm: float,
               *, view_count: int,
               label: str = '') -> 'PositionEdit | Refusal':
    """Move view ``index`` to ``(x_mm, y_mm)`` in the source.

    ``index`` is a view's position in ``Drawing.views`` — a
    :class:`ViewBox`'s ``index``, and what the drag emits. The footprint
    itself is not wanted here: where a view *was* has no bearing on the
    text, and taking a whole box would invite a caller to build a fake
    one just to make the call.

    ``view_count`` is how many views the sheet on screen has. It is not
    redundant with ``index``: the check that makes the index mean
    anything is that the file makes exactly that many views by hand, so
    the caller has to say what it saw.

    ``label`` is what to call this view in a refusal — its projection,
    normally. Only messages use it.
    """
    label = label or f'view {index + 1}'
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    registrations = _registrations(tree)
    if len(registrations) != view_count:
        return Refusal(
            f'This sheet has {view_count} view'
            f'{"" if view_count == 1 else "s"} but the file makes '
            f'{len(registrations)} of them by hand, so there is no way to '
            f'tell which call drew the one you moved.',
            'A view from standard_layout() or from a loop has no pos= of '
            'its own to rewrite. Give this view its own '
            'd.view(OrthographicView(..., pos=(x, y))) call and drag '
            'again.')

    if not 0 <= index < len(registrations):
        return Refusal('That view is not in this file any more.',
                       'Run the drawing again (F5) and drag it again.')

    variable, constructor = registrations[index]
    if constructor is _AUXILIARY:
        return Refusal(
            'This auxiliary view is placed at a set distance from its '
            "parent, so it can't be dragged.",
            'Change its distance (distance=) in the drawing, or drag the '
            'parent view and it will follow.',
            error_code=AUXILIARY_VIEW_CODE)

    if constructor is None:
        return Refusal(
            f'The {label} view is registered from something this '
            f'editor cannot follow back to a view constructor.',
            'Pass an OrthographicView (or SectionView, DetailView, '
            'AssemblyView) to d.view(...) directly, or assign one to a '
            'name at module scope first, so there is a pos= to rewrite.')

    keyword = next((k for k in constructor.keywords if k.arg == 'pos'), None)
    if keyword is None:
        name = constant_name_for(variable, label, index,
                                 _module_bindings(tree))
        return Refusal(
            f'The {label} view has no pos= to rewrite, so it is drawn '
            f'at the sheet origin by default.',
            f'Add {name} = {format_position(x_mm, y_mm)} near the other '
            f'constants and pos = {name} to the call, then drag again.')

    # Where does the position's value actually live?
    pair = _literal_pair(keyword.value)
    if pair is not None:
        return _promote(source, tree, keyword, variable, index, label,
                        x_mm, y_mm)

    if not isinstance(keyword.value, ast.Name):
        return Refusal(
            f"The {label} view's position is computed, not a literal: "
            f'{_segment(source, keyword.value)}.',
            'Moving it would have to guess which part of that expression '
            'you meant. Replace it with a pair of numbers, or with one '
            'name holding a pair, and drag again.')

    name = keyword.value.id
    assignments = _module_assignments(tree, name)
    if not assignments:
        return Refusal(
            f"The {label} view's position is {name}, which is not "
            f'assigned at module scope in this file.',
            f'Moving it would rewrite something this file does not own. '
            f'Assign {name} here, or use a pair of numbers, and drag '
            f'again.')
    if len(assignments) > 1:
        lines = ', '.join(str(a.lineno) for a in assignments)
        return Refusal(
            f"The {label} view's position is {name}, and this file "
            f'assigns {name} on more than one line ({lines}).',
            'Moving it would have to choose one of them. Leave a single '
            'assignment and drag again.')

    assignment = assignments[0]
    if _literal_pair(assignment.value) is None:
        return Refusal(
            f'{name} is not a pair of numbers: '
            f'{_segment(source, assignment.value)}.',
            'A dragged view writes sheet millimetres, so its constant has '
            'to hold two numbers and nothing else.')

    text = _splice(source, assignment.value, format_position(x_mm, y_mm))
    return PositionEdit(
        text=text,
        constant_line=assignment.value.lineno,
        constant_name=name,
        promoted=False,
        summary=f'{name} = {format_position(x_mm, y_mm)}',
    )


def _promote(source: str, tree, keyword, variable: Optional[str],
             index: int, label: str,
             x_mm: float, y_mm: float) -> PositionEdit:
    """Lift a call-site literal into a named constant, and set it.

    Two edits on one text: the keyword's value becomes the name, and the
    assignment is inserted after the last module-scope constant — after
    the imports in a file that has none, which is where an author would
    put the first one. Both are located against the original source and
    applied later-first by :func:`_apply`, so neither has to know what
    the other did to the line numbers.
    """
    name = constant_name_for(variable, label, index,
                             _module_bindings(tree))

    lines = source.splitlines(keepends=True)
    after = _last_constant_line(tree) or _last_import_line(tree)
    block = f'{name} = {format_position(x_mm, y_mm)}\n'
    if after > 0 and after <= len(lines) and lines[after - 1].strip():
        block = '\n' + block

    out = _apply(source, [
        _Edit.over(keyword.value, name),
        _Edit.insert_after_line(after, block),
    ])

    # The constant is on the last line of its own inserted block, and the
    # keyword's collapse only moves it when the keyword came first.
    constant_line = after + len(block.splitlines())
    if keyword.value.lineno < after:
        constant_line -= keyword.value.end_lineno - keyword.value.lineno

    return PositionEdit(
        text=out,
        constant_line=constant_line,
        constant_name=name,
        promoted=True,
        summary=f'{name} = {format_position(x_mm, y_mm)}',
    )
