#!/usr/bin/env python3
"""
Migrate a .kenforma (or .py) file to strict-units mode.

Walks the file's Python AST, finds bare-numeric literals that appear at
"dimensional" positions in kenforma API calls (e.g. ``depth=`` on
``Part.extrude``, ``angle=`` on ``Part.revolve``), and rewrites them as
explicit pint Quantities (e.g. ``0.5`` → ``0.5 * inch``).

Also rewrites top-level numeric variable assignments whose names are
referenced at dimensional positions later in the file.

Outputs to a new file (or in-place with ``--in-place``). Preserves
formatting, comments, and blank lines (operates on the original source
text using AST node positions, not on the AST tree itself).

Usage::

    python -m kenforma.tools.migrate_units bracket.kenforma
    python -m kenforma.tools.migrate_units bracket.kenforma --in-place
    python -m kenforma.tools.migrate_units examples/*.kenforma --in-place

For repos in bulk::

    find examples -name '*.kenforma' -exec \\
        python -m kenforma.tools.migrate_units {} --in-place \\;
"""

from __future__ import annotations

import argparse
import ast
import os
import sys
from typing import Optional


# ── Argument classification: source of truth ──────────────────────────────────
#
# Maps (qualified_method, parameter_name) → 'length' | 'angle'.
# Classes are matched by suffix (e.g. 'Part.extrude' matches any object
# named 'part' or 'self' with .extrude(...)). Methods not in this dict
# are left alone — bare floats in unknown calls are not rewritten.

DIMENSIONAL_ARGS: dict[tuple[str, str], str] = {
    # Sketch primitives
    ('Sketch.point',       'x'):              'length',
    ('Sketch.point',       'y'):              'length',
    ('Sketch.arc',         'radius'):         'length',
    ('Sketch.arc',         'start_angle'):    'angle',
    ('Sketch.arc',         'sweep_angle'):    'angle',
    ('Sketch.circle',      'radius'):         'length',
    ('Sketch.ellipse',     'semi_major'):     'length',
    ('Sketch.ellipse',     'semi_minor'):     'length',
    ('Sketch.ellipse',     'angle'):          'angle',
    ('Sketch.above',       'gap'):            'length',
    ('Sketch.left_of',     'gap'):            'length',
    ('Sketch.taller',      'delta'):          'length',
    ('Sketch.inside',      'clearance'):      'length',

    # Part feature methods
    ('Part.extrude',           'depth'):          'length',
    ('Part.extrude',           'depth_1'):        'length',
    ('Part.extrude',           'depth_2'):        'length',
    ('Part.extrude',           'thickness'):      'length',
    ('Part.cut_extrude',       'depth'):          'length',
    ('Part.cut_extrude',       'thin'):           'length',
    ('Part.cut_extrude',       'draft'):          'angle',
    ('Part.smooth_union',      'blend_radius'):   'length',
    ('Part.sweep',             'length'):         'length',
    ('Part.sweep',             'start_offset'):   'length',
    ('Part.cut_sweep',         'length'):         'length',
    ('Part.cut_sweep',         'z_offset'):       'length',
    ('Part.revolve',           'angle'):          'angle',
    ('Part.cut_revolve',       'angle'):          'angle',
    ('Part.pattern_linear',    'spacing'):        'length',
    ('Part.pattern_linear',    'spacing_2'):      'length',
    ('Part.pattern_circular',  'angle'):          'angle',
    ('Part.offset_plane',      'offset'):         'length',
    ('Part.thread_hole',       'depth'):          'length',
    ('Part.thread_hole',       'engagement'):     'length',
    ('Part.thread',            'length'):         'length',
    ('Part.thread',            'offset'):         'length',
    ('Part.thread_bolt',       'length'):         'length',
    ('Part.thread_bolt',       'thread_length'):  'length',
    ('Part.thread_bolt',       'runout'):         'length',
    ('Part.oring_groove',      'bore_dia'):       'length',
    ('Part.oring_groove_radial',  'seal_dia'):    'length',
    ('Part.oring_groove_radial',  'z_center'):    'length',
    ('Part.flange',            'bolt_clearance'): 'length',

    # PartInstance
    ('PartInstance.translate',  'x'):  'length',
    ('PartInstance.translate',  'y'):  'length',
    ('PartInstance.translate',  'z'):  'length',
    ('PartInstance.rotate_x',   'angle'): 'angle',
    ('PartInstance.rotate_y',   'angle'): 'angle',
    ('PartInstance.rotate_z',   'angle'): 'angle',
    ('PartInstance.set_pose',   'tx'): 'length',
    ('PartInstance.set_pose',   'ty'): 'length',
    ('PartInstance.set_pose',   'tz'): 'length',
    ('PartInstance.set_pose',   'rx'): 'angle',
    ('PartInstance.set_pose',   'ry'): 'angle',
    ('PartInstance.set_pose',   'rz'): 'angle',
    ('Part.set_pose',           'tx'): 'length',
    ('Part.set_pose',           'ty'): 'length',
    ('Part.set_pose',           'tz'): 'length',
    ('Part.set_pose',           'rx'): 'angle',
    ('Part.set_pose',           'ry'): 'angle',
    ('Part.set_pose',           'rz'): 'angle',

    # Assembly
    ('Assembly.mate_distance', 'distance'): 'length',
    ('Assembly.mate_offset',  'offset'): 'length',   # deprecated alias
    ('Assembly.mate_angle',   'angle'):  'angle',
    ('Assembly.pattern_linear',    'spacing'):   'length',
    ('Assembly.pattern_linear',    'spacing_2'): 'length',
    ('Assembly.pattern_circular',  'angle'):     'angle',
    ('Assembly.solve',        'tol'):    'length',
}

# Special methods where one of the positional/keyword args is a tuple
# of (length, length). The tool rewrites the WHOLE tuple as ``(..) * unit``.
TUPLE_DIMENSIONAL_ARGS: dict[tuple[str, str], str] = {
    ('Part.thread_hole',           'center'): 'length',
    ('Part.oring_groove',          'center'): 'length',
    ('Part.sae_port',              'center'): 'length',
}

# Methods where one positional/keyword arg takes a list of (x, y) tuples
# representing a polyline. The tool rewrites the WHOLE list as ``[..] * unit``
# when all entries are numeric.
LIST_OF_TUPLES_DIMENSIONAL: dict[tuple[str, str], str] = {
    ('Sketch.polyline', 'points'): 'length',
}

# Positional parameter order for each method. Index 0 = arg right after `self`.
# Used so that `sk.point(0.0, 0.0)` (positional) is handled the same as
# `sk.point(x=0.0, y=0.0)` (keyword).
POSITIONAL_PARAMS: dict[str, list[str]] = {
    'Sketch.point':       ['x', 'y'],
    'Sketch.line':        ['start', 'end'],
    'Sketch.arc':         ['center', 'radius', 'start_angle', 'sweep_angle'],
    'Sketch.circle':      ['center', 'radius'],
    'Sketch.ellipse':     ['center', 'semi_major', 'semi_minor', 'angle'],
    'Sketch.polyline':    ['points'],

    'Part.extrude':       ['sketch_or_func', 'depth'],
    'Part.cut_extrude':   ['sketch_or_func', 'depth'],
    'Part.smooth_union':  ['a', 'b', 'blend_radius'],
    'Part.sweep':         ['sketch_start', 'sketch_end', 'length'],
    'Part.cut_sweep':     ['sketch_start', 'sketch_end', 'length'],
    'Part.revolve':       ['sketch'],   # angle is keyword-only in practice
    'Part.cut_revolve':   ['sketch'],
    'Part.pattern_linear':   ['feature'],
    'Part.pattern_circular': ['feature'],
    'Part.offset_plane':  ['from_plane', 'offset'],

    'PartInstance.translate':  ['x', 'y', 'z'],
    'PartInstance.rotate_x':   ['angle'],
    'PartInstance.rotate_y':   ['angle'],
    'PartInstance.rotate_z':   ['angle'],
    'PartInstance.set_pose':   ['tx', 'ty', 'tz', 'rx', 'ry', 'rz'],
    'Part.set_pose':           ['tx', 'ty', 'tz', 'rx', 'ry', 'rz'],

    'Assembly.pattern_linear':   ['instance'],
    'Assembly.pattern_circular': ['instance'],
}

# Class methods that we recognize when called on a `self.<method>` form
# (i.e. inside Part/Sketch internal definitions). Mostly used to support
# .py test files that subclass or use Part directly.
CLASS_NAMES = {'Part', 'Sketch', 'PartInstance', 'Assembly'}

# Counts/flags/strings that are never wrapped (sanity belt-and-braces).
NEVER_WRAP = {
    'count', 'count_2', 'n_holes', 'n', 'idx', 'index', 'i', 'j', 'k',
    'symmetric', 'blind', 'through', 'merge', 'closed', 'thin',
    'name', 'direction', 'axis', 'spec', 'face_type', 'seal_type',
    'pressure_class', 'nps',
    'color_hue', 'metallic', 'roughness', 'clearcoat', 'ior',
    'alpha', 'transparency',
    'draft_dir', 'thin_dir', 'up_to', 'skip',
}


# ── Edit data structure ───────────────────────────────────────────────────────

class Edit:
    """A single source-text rewrite: replace [start, end) with new_text.

    Edits are applied in REVERSE order (right-to-left, bottom-up) so that
    earlier edits don't shift later positions.
    """
    __slots__ = ('start_line', 'start_col', 'end_line', 'end_col', 'new_text', 'kind')

    def __init__(self, start_line, start_col, end_line, end_col, new_text, kind=''):
        self.start_line = start_line
        self.start_col = start_col
        self.end_line = end_line
        self.end_col = end_col
        self.new_text = new_text
        self.kind = kind

    def __repr__(self):
        return f'Edit({self.start_line}:{self.start_col}-{self.end_line}:{self.end_col}, {self.kind!r})'


# ── Migrator class ────────────────────────────────────────────────────────────

class UnitsMigrator:
    """Orchestrates the migration of a single file."""

    def __init__(self, source: str, filename: str = '<file>'):
        self.source = source
        self.filename = filename
        self.lines = source.splitlines(keepends=True)
        self.tree = ast.parse(source, filename=filename)
        self.length_unit: Optional[str] = None   # e.g. 'inch'
        self.angle_unit: Optional[str] = None    # e.g. 'degree'
        self.edits: list[Edit] = []
        self.warnings: list[str] = []
        # Pending Name warnings — emitted in migrate() after propagation,
        # so derived toplevel names (e.g. R_TOP_IN = R_TOP - WALL) don't
        # generate false "non-toplevel" warnings.
        self._pending_name_warnings: list[tuple] = []
        # Top-level variables that are bare numeric. Maps name → (lineno, col,
        # end_lineno, end_col, value_node). After AST walk we know which are
        # used at dimensional positions and need their RHS wrapped.
        self.toplevel_numerics: dict[str, tuple] = {}
        # Variables used at dimensional positions: name → 'length' | 'angle'
        self.dimensional_uses: dict[str, str] = {}

    # ── Phase 1: find unit system and top-level numerics ─────────────────────

    def detect_unit_system(self):
        """Find ``units = UnitSystem('inch', 'degree')`` style assignment."""
        for node in ast.walk(self.tree):
            if not isinstance(node, ast.Assign):
                continue
            for target in node.targets:
                if not (isinstance(target, ast.Name) and target.id == 'units'):
                    continue
                if not isinstance(node.value, ast.Call):
                    continue
                if not (isinstance(node.value.func, ast.Name)
                        and node.value.func.id == 'UnitSystem'):
                    continue
                # Pull out the two string args
                args = node.value.args
                if len(args) >= 1 and isinstance(args[0], ast.Constant):
                    self.length_unit = args[0].value
                if len(args) >= 2 and isinstance(args[1], ast.Constant):
                    self.angle_unit = args[1].value
                # Also check kwargs
                for kw in node.value.keywords:
                    if kw.arg == 'length' and isinstance(kw.value, ast.Constant):
                        self.length_unit = kw.value.value
                    elif kw.arg == 'angle' and isinstance(kw.value, ast.Constant):
                        self.angle_unit = kw.value.value
                return
        self.warnings.append(
            "Could not find a 'units = UnitSystem(...)' declaration. "
            "Defaulting to inch/degree."
        )
        self.length_unit = 'inch'
        self.angle_unit = 'degree'

    def collect_toplevel_numerics(self):
        """Find ``WIDTH = 6.0`` style top-level numeric assignments.

        Also recognizes the kenforma legacy idiom ``WIDTH = math.fabs(6.0)``
        which was used to bypass the AST transformer in non-strict mode.
        After migration, ``math.fabs(N)`` is rewritten to ``N * inch`` for
        dimensional uses.

        Records name → location info for later wrapping.
        """
        for node in self.tree.body:
            if not isinstance(node, ast.Assign):
                continue
            if len(node.targets) != 1:
                continue
            tgt = node.targets[0]
            if not isinstance(tgt, ast.Name):
                continue
            value_to_wrap = None
            if _is_numeric_expr(node.value):
                # Skip values already wrapped
                if _value_is_wrapped(node.value):
                    continue
                value_to_wrap = node.value
            elif _is_math_fabs_of_number(node.value):
                # math.fabs(N) — wrap the OUTER call (replace whole expression)
                value_to_wrap = node.value
            else:
                continue

            self.toplevel_numerics[tgt.id] = (
                value_to_wrap.lineno,
                value_to_wrap.col_offset,
                value_to_wrap.end_lineno,
                value_to_wrap.end_col_offset,
                value_to_wrap,
            )

    # ── Phase 2: walk calls, record dimensional uses ────────────────────────

    def walk_calls(self):
        """For every ast.Call, look up dimensional positions and either:
           (a) wrap the bare numeric argument directly
           (b) record the variable use so its definition gets wrapped later
        """
        for node in ast.walk(self.tree):
            if not isinstance(node, ast.Call):
                continue
            method = self._resolve_method(node.func)
            if method is None:
                continue

            # Keyword arguments
            for kw in node.keywords:
                if kw.arg is None:
                    continue   # **kwargs
                self._handle_arg(method, kw.arg, kw.value)

            # Positional arguments — map by POSITIONAL_PARAMS table
            param_order = POSITIONAL_PARAMS.get(method, [])
            for pos_idx, arg in enumerate(node.args):
                if pos_idx < len(param_order):
                    param_name = param_order[pos_idx]
                    self._handle_arg(method, param_name, arg)
                else:
                    # Beyond the known param order — could be *args.
                    # If it's a bare numeric, warn.
                    if isinstance(arg, ast.Constant) and \
                            isinstance(arg.value, (int, float)) and \
                            not isinstance(arg.value, bool):
                        self.warnings.append(
                            f"{self.filename}:{arg.lineno} — bare numeric in "
                            f"positional position {pos_idx} of {method}() not "
                            f"auto-migrated. If it's a dimensional argument, "
                            f"rewrite manually."
                        )

    def _handle_arg(self, method: str, arg_name: str, value: ast.expr):
        """Decide if ``method(arg_name=value)`` is dimensional and wrap if so."""
        if arg_name in NEVER_WRAP:
            return

        # Tuple-of-Quantities (center=...)
        kind = TUPLE_DIMENSIONAL_ARGS.get((method, arg_name))
        if kind is not None and isinstance(value, ast.Tuple):
            self._wrap_tuple(value, kind)
            return

        # List-of-tuples (polyline points=...)
        kind = LIST_OF_TUPLES_DIMENSIONAL.get((method, arg_name))
        if kind is not None and isinstance(value, ast.List):
            self._wrap_list_of_tuples(value, kind)
            return

        # Plain dimensional arg
        kind = DIMENSIONAL_ARGS.get((method, arg_name))
        if kind is None:
            return

        if _is_bare_numeric(value):
            self._wrap_constant(value, kind)
        elif _is_math_fabs_of_number(value):
            # math.fabs(N) → N * unit. Replace the WHOLE call with N * unit.
            inner = value.args[0]
            inner_text = self._get_text(
                inner.lineno, inner.col_offset,
                inner.end_lineno, inner.end_col_offset,
            )
            unit = self._unit_for(kind)
            self.edits.append(Edit(
                value.lineno, value.col_offset,
                value.end_lineno, value.end_col_offset,
                f'{inner_text} * {unit}',
                kind=f'unwrap-fabs-{kind}',
            ))
        elif isinstance(value, ast.Name):
            # Track for later. If it's a top-level numeric (or becomes one
            # via dependency propagation), its definition gets wrapped.
            # Otherwise we'll warn at the end of migrate() once we know
            # the full set of resolvable names.
            self.dimensional_uses[value.id] = kind
            self._pending_name_warnings.append(
                (value.lineno, method, arg_name, value.id, self.filename)
            )
        elif isinstance(value, ast.Attribute):
            # ``foo.bar`` — like ``SMALL.OD``. Mark the leftmost Name as
            # dimensional if it's top-level, in case downstream ends up
            # dimensional. This is best-effort.
            recv = _get_recv_name(value)
            if recv and recv in self.toplevel_numerics:
                self.dimensional_uses[recv] = kind
        elif isinstance(value, (ast.BinOp, ast.UnaryOp)):
            # Expression like ``HOLE_DIA / 2.0``, ``BORE // 2 + KD / 2``,
            # ``SMALL.OD / 2``, ``H_THICK + math.fabs(0.20)``. Walk the
            # expression looking for: (a) Name references that are top-level
            # numerics — mark those dimensional; (b) inline ``math.fabs(N)``
            # calls — unwrap each to ``N * unit``.
            for sub in ast.walk(value):
                if isinstance(sub, ast.Name) and sub.id in self.toplevel_numerics:
                    self.dimensional_uses[sub.id] = kind
                if isinstance(sub, ast.Attribute):
                    recv = _get_recv_name(sub)
                    if recv and recv in self.toplevel_numerics:
                        self.dimensional_uses[recv] = kind
                if _is_math_fabs_of_number(sub):
                    inner = sub.args[0]
                    inner_text = self._get_text(
                        inner.lineno, inner.col_offset,
                        inner.end_lineno, inner.end_col_offset,
                    )
                    unit = self._unit_for(kind)
                    self.edits.append(Edit(
                        sub.lineno, sub.col_offset,
                        sub.end_lineno, sub.end_col_offset,
                        f'{inner_text} * {unit}',
                        kind=f'unwrap-fabs-inline-{kind}',
                    ))
            # If the expression has NO Names at all (purely literal arithmetic
            # like ``radius=2.0``), warn — that needs manual attention.
            has_any_name = any(isinstance(s, (ast.Name, ast.Attribute))
                               for s in ast.walk(value))
            if not has_any_name and not _expr_uses_quantity(value):
                self.warnings.append(
                    f"{self.filename}:{value.lineno} — {method}({arg_name}=...) is a "
                    f"pure-numeric expression with no variable. Wrap manually."
                )

    def _resolve_method(self, func: ast.expr) -> Optional[str]:
        """Resolve an ast.Call's func to a 'Class.method' string we recognize.

        Strategy:
          1. Pull the trailing method name (e.g. 'translate' from 'inst.translate')
          2. Look for a class.method match in our dimensional registries
          3. If multiple classes have the same method name, disambiguate by
             receiver name heuristics

        Returns None if the method is not in our registries.
        """
        if not isinstance(func, ast.Attribute):
            return None
        method_name = func.attr

        # Build a list of all qualified methods that match by suffix
        all_methods = (
            set(m for (m, _) in DIMENSIONAL_ARGS) |
            set(m for (m, _) in TUPLE_DIMENSIONAL_ARGS) |
            set(m for (m, _) in LIST_OF_TUPLES_DIMENSIONAL) |
            set(POSITIONAL_PARAMS.keys())
        )
        candidates = [m for m in all_methods if m.endswith('.' + method_name)]
        if not candidates:
            return None

        # Single candidate: easy
        if len(candidates) == 1:
            return candidates[0]

        # Multiple — need to disambiguate by receiver name
        recv_name = _get_recv_name(func.value)
        if recv_name is None:
            return candidates[0]   # best guess
        for prefix, cls in (
            ('part', 'Part'), ('sk', 'Sketch'), ('sketch', 'Sketch'),
            ('inst', 'PartInstance'), ('instance', 'PartInstance'),
            ('assembly', 'Assembly'), ('assy', 'Assembly'),
        ):
            if recv_name == prefix or recv_name.startswith(prefix + '_'):
                qualified = f'{cls}.{method_name}'
                if qualified in candidates:
                    return qualified

        # Receiver doesn't match any prefix. Pick the first candidate as
        # best-effort. This handles cases like ``bracket_v.set_pose(...)``
        # where the receiver name is arbitrary.
        return candidates[0]

    # ── Phase 3: emit edits ──────────────────────────────────────────────────

    def _wrap_constant(self, node: ast.Constant, kind: str):
        unit = self._unit_for(kind)
        # Original literal text
        original = self._get_text(node.lineno, node.col_offset,
                                   node.end_lineno, node.end_col_offset)
        new_text = f'{original} * {unit}'
        self.edits.append(Edit(
            node.lineno, node.col_offset,
            node.end_lineno, node.end_col_offset,
            new_text, kind=f'wrap-{kind}',
        ))

    def _wrap_tuple(self, node: ast.Tuple, kind: str):
        unit = self._unit_for(kind)
        # Three paths:
        #   (a) ALL elements are bare numerics → wrap the whole tuple
        #   (b) Mixed Names + numerics → mark Names dimensional, wrap the bare numerics
        #   (c) Contains a Quantity already → leave alone
        all_numeric = True
        any_quantity = False
        for elt in node.elts:
            if _expr_uses_quantity(elt):
                any_quantity = True
            elif _is_bare_numeric(elt):
                pass
            elif _is_math_fabs_of_number(elt):
                pass   # treat math.fabs(N) as bare numeric — will be unwrapped below
            elif isinstance(elt, ast.Name):
                all_numeric = False
                self.dimensional_uses[elt.id] = kind
            else:
                all_numeric = False

        if any_quantity:
            return
        if all_numeric:
            # Wrap the whole tuple as ``(...) * unit``. If any element is
            # math.fabs(N), inline-replace it inside the new text so we
            # only emit ONE edit (avoiding overlapping ranges).
            original = self._get_text(node.lineno, node.col_offset,
                                       node.end_lineno, node.end_col_offset)
            # Inline-unwrap each math.fabs(N) inside the original text by
            # working backwards through the elts (so position offsets are
            # still valid as we mutate the local copy).
            new_text = original
            # Build line_starts relative to ORIGINAL source so we can
            # compute the substring offsets within `original`.
            elts_to_inline = [e for e in node.elts if _is_math_fabs_of_number(e)]
            elts_to_inline.sort(
                key=lambda e: (e.lineno, e.col_offset),
                reverse=True,
            )
            for elt in elts_to_inline:
                inner = elt.args[0]
                inner_text = self._get_text(
                    inner.lineno, inner.col_offset,
                    inner.end_lineno, inner.end_col_offset,
                )
                # Original text of the math.fabs(N) call within the tuple
                fabs_text = self._get_text(
                    elt.lineno, elt.col_offset,
                    elt.end_lineno, elt.end_col_offset,
                )
                # Replace inside `new_text` (works because fabs_text occurs
                # uniquely — the `1.5` literal it wraps is unique, and the
                # call form makes it unambiguous).
                new_text = new_text.replace(fabs_text, inner_text, 1)
            new_text = f'{new_text} * {unit}'
            self.edits.append(Edit(
                node.lineno, node.col_offset,
                node.end_lineno, node.end_col_offset,
                new_text, kind=f'wrap-tuple-{kind}',
            ))
        else:
            # Path (b): wrap each bare numeric individually; also unwrap math.fabs
            for elt in node.elts:
                if _is_bare_numeric(elt):
                    self._wrap_constant(elt, kind)
                elif _is_math_fabs_of_number(elt):
                    inner = elt.args[0]
                    inner_text = self._get_text(
                        inner.lineno, inner.col_offset,
                        inner.end_lineno, inner.end_col_offset,
                    )
                    self.edits.append(Edit(
                        elt.lineno, elt.col_offset,
                        elt.end_lineno, elt.end_col_offset,
                        f'{inner_text} * {unit}',
                        kind='unwrap-fabs-in-tuple',
                    ))

    def _wrap_list_of_tuples(self, node: ast.List, kind: str):
        unit = self._unit_for(kind)
        # Inspect every entry. Three paths:
        #   (a) ALL entries are bare-numeric tuples → wrap the whole list
        #   (b) Mixed (Names/BinOps/Quantities) → mark Names dimensional,
        #       wrap each remaining bare numeric Constant individually.
        #       BinOps containing top-level Names get those Names marked.
        #   (c) Already contains a Quantity → don't wrap whole list, but
        #       still walk for Names to mark
        all_numeric = True
        any_quantity = False
        for elt in node.elts:
            if not isinstance(elt, (ast.Tuple, ast.List)):
                return  # unrecognized shape, skip
            for sub in elt.elts:
                if _expr_uses_quantity(sub):
                    any_quantity = True
                    all_numeric = False
                elif _is_bare_numeric(sub):
                    pass   # bare numeric — fine for path (a)
                elif isinstance(sub, ast.Name):
                    all_numeric = False
                    self.dimensional_uses[sub.id] = kind
                elif isinstance(sub, (ast.BinOp, ast.UnaryOp, ast.Attribute)):
                    # Walk the expression and mark any Name references that
                    # are top-level numerics as dimensional. E.g. 
                    # ``(BORE_DIA / 2, LEN)`` — both BORE_DIA and LEN get marked.
                    all_numeric = False
                    for s in ast.walk(sub):
                        if isinstance(s, ast.Name):
                            self.dimensional_uses[s.id] = kind
                else:
                    # call / etc. — can't auto-handle
                    all_numeric = False

        if all_numeric and not any_quantity:
            # path (a) — wrap the whole list
            original = self._get_text(node.lineno, node.col_offset,
                                       node.end_lineno, node.end_col_offset)
            new_text = f'{original} * {unit}'
            self.edits.append(Edit(
                node.lineno, node.col_offset,
                node.end_lineno, node.end_col_offset,
                new_text, kind=f'wrap-list-{kind}',
            ))
        else:
            # path (b) — wrap each bare-numeric individually so
            # the polyline becomes [(WIDTH, 0*inch), (15*mm, -10*mm)]
            for elt in node.elts:
                for sub in elt.elts:
                    if _is_bare_numeric(sub):
                        self._wrap_constant(sub, kind)

    def propagate_dimensional_names(self):
        """Fixed-point iteration: if a top-level variable X is used in
        an expression that's dimensional, AND X's RHS references other
        top-level Names, those references also become dimensional.

        Example:
            R_TOP = math.fabs(1.75)
            WALL  = math.fabs(0.20)
            R_TOP_IN = R_TOP - WALL    # if R_TOP_IN is used dimensionally,
                                       # then both R_TOP and WALL must be too

        Walks the AST collecting top-level assignments where the RHS is
        a BinOp/UnaryOp/Attribute/Name expression referencing other Names.
        Then propagates dimensionality across those edges until a fixed
        point.
        """
        # Build dependency graph: name → set of Names referenced in its RHS
        deps: dict[str, set[str]] = {}
        # Track derived assignments separately — these are computed from
        # other names and should NOT be wrapped themselves; only their
        # leaf-operand dependencies should propagate.
        derived: set[str] = set()
        # Walk ALL Assign nodes (top-level + inside for-loops, functions,
        # if-blocks, etc.). This catches loop-local variables that are
        # later passed to dimensional API calls — e.g.
        #     for i in range(N):
        #         cx = (PCD / 2) * math.cos(angle_rad)
        #         part.thread_hole(center=(cx, cy), ...)
        # Marking cx as dimensional means PCD must also be dimensional,
        # so PCD's top-level definition gets wrapped.
        for node in ast.walk(self.tree):
            if not isinstance(node, ast.Assign) or len(node.targets) != 1:
                continue
            tgt = node.targets[0]
            if not isinstance(tgt, ast.Name):
                continue
            refs = set()
            for sub in ast.walk(node.value):
                if isinstance(sub, ast.Name):
                    refs.add(sub.id)
            if refs:
                # Merge: a name might be assigned in multiple places (e.g.
                # both top-level and inside a function). Union the refs.
                if tgt.id in deps:
                    deps[tgt.id] |= refs
                else:
                    deps[tgt.id] = refs
                # If the RHS is a BinOp/UnaryOp referencing Names, this
                # is a derived expression. (Note: Call expressions like
                # math.fabs(N) are NOT derived — they're leaf forms that
                # collect_toplevel_numerics will recognize and unwrap.)
                if isinstance(node.value, (ast.BinOp, ast.UnaryOp)):
                    derived.add(tgt.id)

        # Fixed-point: for each name in dimensional_uses, propagate to its deps
        changed = True
        while changed:
            changed = False
            for name in list(self.dimensional_uses.keys()):
                kind = self.dimensional_uses[name]
                for dep in deps.get(name, ()):
                    # Filter: counts/indices/strings should never propagate
                    # to dimensional, even if used in a dimensional expression.
                    # E.g. ``HOLE_SPACING = (WIDTH - HOLE_EDGE) / (N_HOLES - 1)``
                    # — N_HOLES is a count, not a length.
                    if dep in NEVER_WRAP:
                        continue
                    if dep not in self.dimensional_uses and \
                            (dep in self.toplevel_numerics or dep in deps):
                        self.dimensional_uses[dep] = kind
                        changed = True

        # Remove derived names from dimensional_uses — they don't need
        # wrapping; their leaf operands carry the units automatically.
        for name in derived:
            self.dimensional_uses.pop(name, None)

        # Also filter any direct dimensional_uses entry that's a NEVER_WRAP name
        # (e.g. user passed ``count=4`` via a variable). Defensive belt-and-braces.
        for name in NEVER_WRAP:
            self.dimensional_uses.pop(name, None)

    def wrap_toplevel_numerics(self):
        """For each variable used at a dimensional position, wrap its definition."""
        for name, kind in self.dimensional_uses.items():
            if name not in self.toplevel_numerics:
                continue
            ln_s, col_s, ln_e, col_e, value_node = self.toplevel_numerics[name]
            # Skip if already a wrapped expression
            if _value_is_wrapped(value_node):
                continue
            # Skip integer-typed top-level assignments that are clearly counts
            # (e.g. N_HOLES = 4). Detection rules:
            #   - Variable name in NEVER_WRAP (count, n_holes, etc.)
            #   - Variable name matches count patterns: N_*, *_N, *_COUNT,
            #     N (single letter)
            # Other integers (e.g. ZERO=0, BORE=14) are treated as dimensional
            # and get wrapped.
            if isinstance(value_node, ast.Constant) and \
                    isinstance(value_node.value, int) and \
                    not isinstance(value_node.value, bool):
                lname = name.lower()
                if (lname in NEVER_WRAP or
                        lname.startswith('n_') or
                        lname.endswith('_n') or
                        lname.endswith('_count') or
                        name == 'N' or name == 'n'):
                    continue
            unit = self._unit_for(kind)
            # Special case: ``math.fabs(N)`` → replace the WHOLE call with
            # ``N * unit`` (the math.fabs was a workaround for the AST
            # transformer; once strict, it's redundant).
            if _is_math_fabs_of_number(value_node):
                inner = value_node.args[0]
                inner_text = self._get_text(
                    inner.lineno, inner.col_offset,
                    inner.end_lineno, inner.end_col_offset,
                )
                new_text = f'{inner_text} * {unit}'
            else:
                original = self._get_text(ln_s, col_s, ln_e, col_e)
                new_text = f'{original} * {unit}'
            self.edits.append(Edit(
                ln_s, col_s, ln_e, col_e,
                new_text, kind=f'wrap-toplevel-{kind}',
            ))

    def _unit_for(self, kind: str) -> str:
        return self.length_unit if kind == 'length' else self.angle_unit

    def _get_text(self, ln_s, col_s, ln_e, col_e) -> str:
        if ln_s == ln_e:
            return self.lines[ln_s - 1][col_s:col_e]
        out = [self.lines[ln_s - 1][col_s:]]
        for ln in range(ln_s, ln_e - 1):
            out.append(self.lines[ln])
        out.append(self.lines[ln_e - 1][:col_e])
        return ''.join(out)

    # ── Phase 4: ensure imports ──────────────────────────────────────────────

    def ensure_imports(self):
        """Add ``inch, degree`` (or whatever the unit names are) to the
        ``from kenforma.units import ...`` line if missing.
        """
        unit_names = {self.length_unit, self.angle_unit} - {None}
        if not unit_names:
            return
        # Find the existing import
        import_node = None
        for node in self.tree.body:
            if isinstance(node, ast.ImportFrom) and node.module == 'kenforma.units':
                import_node = node
                break
        if import_node is None:
            # No kenforma.units import? Add one as the first non-comment/non-docstring
            # statement. Skip — leave a warning.
            self.warnings.append(
                f"{self.filename}: no 'from kenforma.units import ...' line found. "
                f"Add one manually with: from kenforma.units import "
                f"{', '.join(sorted(unit_names))}."
            )
            return

        existing = {alias.name for alias in import_node.names}
        missing = unit_names - existing
        if not missing:
            return
        # Compute the new import line
        new_names = sorted(existing | missing)
        new_line = f'from kenforma.units import {", ".join(new_names)}\n'
        # Replace the entire import statement's line range
        ln_s = import_node.lineno
        ln_e = import_node.end_lineno
        # Compute char range
        col_s = 0
        col_e = len(self.lines[ln_e - 1])
        # Strip trailing newline from new_line so the existing line ending is preserved
        if not new_line.endswith('\n'):
            new_line += '\n'
        self.edits.append(Edit(
            ln_s, col_s, ln_e, col_e,
            new_line.rstrip('\n') + '\n',  # preserve newline
            kind='import',
        ))

    # ── Phase 5: apply edits ─────────────────────────────────────────────────

    def apply_edits(self) -> str:
        """Apply all edits in reverse order and return the rewritten source."""
        # Sort by start position descending
        edits = sorted(self.edits,
                        key=lambda e: (e.start_line, e.start_col),
                        reverse=True)
        # Convert to flat character offsets for splice
        # Build line-start offsets
        line_starts = [0]
        for line in self.lines:
            line_starts.append(line_starts[-1] + len(line))
        # Apply
        out = self.source
        for e in edits:
            start = line_starts[e.start_line - 1] + e.start_col
            end   = line_starts[e.end_line - 1] + e.end_col
            out = out[:start] + e.new_text + out[end:]
        return out

    def migrate(self) -> str:
        self.detect_unit_system()
        self.collect_toplevel_numerics()
        self.walk_calls()
        self.propagate_dimensional_names()
        self.wrap_toplevel_numerics()
        self.ensure_imports()
        # Now emit Name warnings for any name that's used dimensionally
        # but isn't resolvable as a top-level numeric (likely loop var,
        # function param, or destructured tuple element).
        for ln, method, arg_name, name_id, fname in self._pending_name_warnings:
            if name_id not in self.toplevel_numerics:
                self.warnings.append(
                    f"{fname}:{ln} — {method}({arg_name}={name_id}) references "
                    f"a non-toplevel name. If '{name_id}' is a loop variable "
                    f"from a list of tuples (e.g. 'for (bx, by) in positions:'), "
                    f"wrap the source list manually as 'positions = [(...)] * inch' "
                    f"or convert each tuple to explicit Quantities."
                )
        return self.apply_edits()


# ── Helpers ───────────────────────────────────────────────────────────────────

def _is_numeric_expr(node: ast.expr) -> bool:
    """True iff the expression is a numeric literal (int/float)."""
    if isinstance(node, ast.Constant):
        return isinstance(node.value, (int, float)) and not isinstance(node.value, bool)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        return _is_numeric_expr(node.operand)
    return False


def _is_bare_numeric(node: ast.expr) -> bool:
    """True iff the expression is a bare numeric literal — either a
    ``Constant(value=number)`` or a ``UnaryOp(USub|UAdd, Constant)``.
    The latter form covers negative literals like ``-10``."""
    return _is_numeric_expr(node)


def _is_math_fabs_of_number(node: ast.expr) -> bool:
    """True iff the expression is ``math.fabs(N)`` where N is numeric.

    This idiom was used in pre-strict-mode kenforma files to bypass the
    AST transformer and keep a value as a bare float. After migration
    we replace the whole call with ``N * unit``.
    """
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    if not isinstance(func, ast.Attribute) or func.attr != 'fabs':
        return False
    if not isinstance(func.value, ast.Name) or func.value.id != 'math':
        return False
    if len(node.args) != 1:
        return False
    return _is_numeric_expr(node.args[0])


def _value_is_wrapped(node: ast.expr) -> bool:
    """True iff the expression already has a unit somewhere (e.g. ``6.0 * inch``)."""
    return _expr_uses_quantity(node)


def _expr_uses_quantity(node: ast.expr) -> bool:
    """True iff the expression references a known unit name (inch, degree, etc.)."""
    UNIT_NAMES = {'mm', 'cm', 'meter', 'inch', 'ft', 'yard',
                  'degree', 'radian',
                  'kg', 'g', 'lbm',
                  'N', 'kN', 'lbf',
                  'Pa', 'kPa', 'MPa', 'GPa', 'psi', 'bar',
                  'kelvin', 'celsius', 'fahrenheit',
                  'second', 'ms'}
    for sub in ast.walk(node):
        if isinstance(sub, ast.Name) and sub.id in UNIT_NAMES:
            return True
    return False


def _get_recv_name(recv: ast.expr) -> Optional[str]:
    """Pull out the name of the receiver in a method call, if any."""
    if isinstance(recv, ast.Name):
        return recv.id
    if isinstance(recv, ast.Attribute):
        return _get_recv_name(recv.value)   # use the leftmost name
    if isinstance(recv, ast.Call):
        return _get_recv_name(recv.func)    # method-chain — recurse
    return None


# ── CLI ───────────────────────────────────────────────────────────────────────

def main(argv: Optional[list[str]] = None) -> int:
    p = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('files', nargs='+', help='File(s) to migrate (.kenforma or .py).')
    p.add_argument('--in-place', action='store_true',
                    help='Modify files in place. Without this, output goes to <file>.migrated.')
    p.add_argument('--dry-run', action='store_true',
                    help='Print what would change but do not write files.')
    p.add_argument('--quiet', '-q', action='store_true',
                    help='Suppress per-file progress messages.')
    args = p.parse_args(argv)

    n_changed = 0
    n_warnings = 0

    for path in args.files:
        if not os.path.exists(path):
            print(f'ERROR: {path}: file not found', file=sys.stderr)
            return 2
        with open(path) as f:
            source = f.read()
        try:
            mig = UnitsMigrator(source, filename=path)
            new_source = mig.migrate()
        except SyntaxError as e:
            print(f'ERROR: {path}: parse failed: {e}', file=sys.stderr)
            return 2

        if mig.warnings:
            n_warnings += len(mig.warnings)
            for w in mig.warnings:
                print(f'  WARNING: {w}', file=sys.stderr)

        if new_source == source:
            if not args.quiet:
                print(f'  unchanged: {path}')
            continue

        n_changed += 1
        if args.dry_run:
            print(f'  would change: {path} ({len(mig.edits)} edits)')
            continue

        out_path = path if args.in_place else path + '.migrated'
        with open(out_path, 'w') as f:
            f.write(new_source)
        if not args.quiet:
            print(f'  migrated: {path} -> {out_path} ({len(mig.edits)} edits)')

    print(f'\nDone. {n_changed} file(s) changed. {n_warnings} warning(s).')
    return 0


if __name__ == '__main__':
    sys.exit(main())
