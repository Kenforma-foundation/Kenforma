"""
kenforma.features.pattern_table
===============================
Self-registering plugin for ``kind='pattern_table'``
(``Part.pattern_table``) plus ``load_pattern_table_csv`` helper.

Places patterned copies of a feature or body at arbitrary ``(x, y)`` or
``(x, y, z)`` Pint length coordinates (for coordinate-table / CSV-driven
patterns). Pure Python at module load time — zero OCC, PyQt6, or OpenGL
imports.
"""

from __future__ import annotations

import csv
import io
import math
from pathlib import Path
from typing import Optional

from kenforma.features.registry import FeatureSpec, register_feature


def load_pattern_table_csv(
    csv_text_or_path,
    *,
    unit=None,
) -> list[tuple]:
    """Parse a CSV coordinate table (``x,y`` or ``x,y,z``) into Pint tuples.

    Parameters
    ----------
    csv_text_or_path : str or Path
        CSV text (if it contains a newline or comma and is not an existing
        file) or path to a ``.csv`` file. Optional header row ``x,y[,z]``
        is skipped automatically.
    unit : Pint Unit, optional
        Length unit applied to numeric CSV entries (defaults to ``mm``).
    """
    from kenforma.units import mm

    u = mm if unit is None else unit
    if isinstance(csv_text_or_path, Path):
        text = csv_text_or_path.read_text(encoding='utf-8')
    elif isinstance(csv_text_or_path, str):
        p = Path(csv_text_or_path)
        if '\n' not in csv_text_or_path and ',' not in csv_text_or_path and p.exists():
            text = p.read_text(encoding='utf-8')
        else:
            text = csv_text_or_path
    else:
        raise TypeError(
            f'load_pattern_table_csv: expected str or Path, got {type(csv_text_or_path).__name__}.'
        )

    rows: list[tuple] = []
    reader = csv.reader(io.StringIO(text.strip()))
    for row in reader:
        cells = [c.strip() for c in row if c.strip() != '']
        if not cells:
            continue
        try:
            vals = [float(c) for c in cells]
        except ValueError:
            # Header row such as "x,y,z"
            continue
        if len(vals) == 2:
            rows.append((vals[0] * u, vals[1] * u, 0.0 * u))
        elif len(vals) == 3:
            rows.append((vals[0] * u, vals[1] * u, vals[2] * u))
        else:
            raise ValueError(
                f'load_pattern_table_csv: expected 2 or 3 columns, got {len(vals)}.'
            )
    if not rows:
        raise ValueError('load_pattern_table_csv: CSV contained no coordinate rows.')
    return rows


def _parse_coord_row(part, row) -> tuple[float, float, float]:
    if isinstance(row, (str, bytes)) or not hasattr(row, '__iter__'):
        raise TypeError(
            f'Part.pattern_table: each coordinate row must be a 2- or 3-tuple, '
            f'got {type(row).__name__}.'
        )
    elems = list(row)
    if len(elems) == 2:
        dx = part._to_si_length(elems[0], _method='Part.pattern_table', _arg_name='coordinates.x')
        dy = part._to_si_length(elems[1], _method='Part.pattern_table', _arg_name='coordinates.y')
        dz = 0.0
    elif len(elems) == 3:
        dx = part._to_si_length(elems[0], _method='Part.pattern_table', _arg_name='coordinates.x')
        dy = part._to_si_length(elems[1], _method='Part.pattern_table', _arg_name='coordinates.y')
        dz = part._to_si_length(elems[2], _method='Part.pattern_table', _arg_name='coordinates.z')
    else:
        raise ValueError(
            f'Part.pattern_table: coordinate row must have 2 or 3 entries, got {len(elems)}.'
        )
    vals = (float(dx), float(dy), float(dz))
    if not all(math.isfinite(v) for v in vals):
        raise ValueError('Part.pattern_table: coordinates must be finite.')
    return vals


def pattern_table(
    self,
    feature_or_body,
    coordinates,
    *,
    merge: bool = True,
    name: Optional[str] = None,
):
    """Pattern a feature or solid body across a table of Pint ``(x, y[, z])`` offsets.

    Parameters
    ----------
    feature_or_body : FeatureNode, str, or None
        Feature (or feature name) whose seed geometry is patterned, or
        ``None`` / ``'body'`` to pattern the active solid body.
    coordinates : sequence of ``(x, y)`` or ``(x, y, z)`` Pint length tuples
        Translation offsets relative to the seed feature/body. Bare floats
        raise ``TypeError``.
    merge : bool, default True
        When ``True``, boolean-fuses (or cuts, for cut features) copies
        into the active solid. When ``False``, emits a multi-body compound.
    name : str, optional
        Feature name. Auto-generated as ``PatternTable1`` if omitted.
    """
    from kenforma.part import FeatureNode

    if feature_or_body is None or feature_or_body == 'body':
        target_name = None
    elif isinstance(feature_or_body, str):
        feat = self.get_feature(feature_or_body)
        target_name = feat.name
    else:
        fname = getattr(feature_or_body, 'name', None)
        if not isinstance(fname, str) or not fname:
            raise TypeError(
                'Part.pattern_table: feature_or_body must be a FeatureNode, '
                f'feature name string, or None, got {type(feature_or_body).__name__}.'
            )
        target_name = self.get_feature(fname).name

    if isinstance(coordinates, (str, bytes)) or not hasattr(coordinates, '__iter__'):
        raise TypeError(
            'Part.pattern_table: coordinates must be a sequence of (x, y[, z]) '
            f'Pint Quantity tuples, got {type(coordinates).__name__}.'
        )
    coord_list = list(coordinates)
    if not coord_list:
        raise ValueError('Part.pattern_table: coordinates must be non-empty.')

    coords_si = tuple(_parse_coord_row(self, row) for row in coord_list)

    feature_name = name or self._next_name('PatternTable')
    node = FeatureNode(
        name=feature_name,
        kind='pattern_table',
        params={
            'target': target_name,
            'coordinates_si': coords_si,
            'merge': bool(merge),
        },
    )
    return self._register_feature(node)


def propagate_pattern_table(reg, node, part) -> None:
    """Register ``<stem>.instance_<i>`` anchors for every coordinate row."""
    from kenforma.geometry._propagation import _add, _stem

    stem = _stem(node)
    coords = (node.params or {}).get('coordinates_si') or ()
    for idx in range(len(coords)):
        _add(reg, f'{stem}.instance_{idx}', node.name)


def eval_pattern_table(evaluator, node, params, current_solid):
    """FeatureSpec ``occ_eval`` entry point for ``kind='pattern_table'``."""
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.TopoDS import TopoDS_Compound
    from OCC.Core.gp import gp_Trsf, gp_Vec

    from kenforma.export._step.errors import FeatureBuildError

    feat_name = getattr(node, 'name', 'pattern_table')
    if current_solid is None:
        raise FeatureBuildError(
            f"'{feat_name}': pattern_table requires an existing solid body."
        )

    target = params.get('target')
    coords_si = params.get('coordinates_si') or ()
    merge = bool(params.get('merge', True))

    seed_shape = current_solid
    additive = True
    if target is not None:
        seed_cache = getattr(evaluator, '_seed_shapes', {}) or {}
        entry = seed_cache.get(target)
        if entry is not None:
            seed_shape, additive = entry[0], bool(entry[1])

    copies = []
    for dx_m, dy_m, dz_m in coords_si:
        trsf = gp_Trsf()
        trsf.SetTranslation(gp_Vec(dx_m * 1000.0, dy_m * 1000.0, dz_m * 1000.0))
        moved = BRepBuilderAPI_Transform(seed_shape, trsf, True).Shape()
        copies.append(moved)

    result = current_solid
    if not additive:
        for tool in copies:
            cut = BRepAlgoAPI_Cut(result, tool)
            cut.Build()
            if not cut.IsDone():
                raise FeatureBuildError(
                    f"'{feat_name}': pattern_table cut instance failed."
                )
            result = cut.Shape()
    elif merge:
        for copy_shape in copies:
            fuse = BRepAlgoAPI_Fuse(result, copy_shape)
            fuse.Build()
            if not fuse.IsDone():
                raise FeatureBuildError(
                    f"'{feat_name}': pattern_table fuse instance failed."
                )
            result = fuse.Shape()
    else:
        comp = TopoDS_Compound()
        builder = BRep_Builder()
        builder.MakeCompound(comp)
        builder.Add(comp, current_solid)
        for copy_shape in copies:
            builder.Add(comp, copy_shape)
        result = comp

    if not BRepCheck_Analyzer(result).IsValid():
        raise FeatureBuildError(
            f"'{feat_name}': pattern_table result failed BRepCheck_Analyzer."
        )
    return result


PATTERN_TABLE_SPEC = register_feature(
    FeatureSpec(
        kind='pattern_table',
        part_method='pattern_table',
        part_builder=pattern_table,
        propagate=propagate_pattern_table,
        occ_eval='kenforma.features.pattern_table:eval_pattern_table',
        format_spec_shipped=True,
        is_body_op=True,
        modifies_faces=True,
    )
)
