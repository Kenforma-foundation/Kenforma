"""Imported-operand Union / Difference / Intersection helpers.

``FeatureEvaluator`` mixes this in. A multi-solid import is
self-fused to true material before the public boolean: overlapping
children become one solid; disjoint children stay N solids. The
self-fuse is refused as ``invalid_result`` only when Fuse itself
fails. A free face, shell, edge, wire or vertex in the same import
is also ``invalid_result`` — one solid plus a free child and
two solids plus a free child both refuse by name, rather than
one refusing and the other silently dropping the child.
Volume bounds then
use that material volume, never a GProp sum that double-counts
overlap.

Difference keeps ``_imported_cut_volume_failure``. Union cannot
shrink below the largest operand or grow past the sum.
Intersection cannot exceed the smaller operand. Same
inequalities as ``_validate_boolean_volumes`` for native fuse /
common, raised as ``invalid_result`` so the imported retry path
applies.
"""

from __future__ import annotations


class ImportedBoolean:
    """Self-fuse and volume bounds for an imported boolean operand."""

    def _imported_operand_solids(self, shape):
        """Distinct ``TopAbs_SOLID`` children of ``shape``."""
        if shape is None:
            return []
        try:
            if shape.IsNull():
                return []
        except Exception:
            return []
        try:
            from OCC.Core.TopAbs import TopAbs_SOLID
            from OCC.Core.TopExp import TopExp_Explorer
            from OCC.Core.TopoDS import topods
        except ImportError:
            return []
        solids = []
        walk = TopExp_Explorer(shape, TopAbs_SOLID)
        while walk.More():
            current = walk.Current()
            try:
                solids.append(topods.Solid(current))
            except Exception:
                solids.append(current)
            walk.Next()
        return solids

    def _imported_operand_has_free_face(self, shape):
        """True when a child is not part of a solid.

        Faces and shells not under a solid, and wires / edges /
        vertices not under a face, all count. One solid plus a
        free child and two solids plus a free child both hit
        this; a lone solid, a seamed cylinder or sphere, or a
        CompSolid does not. An explore exception is a refuse
        (fail closed), not a pass.
        """
        if shape is None:
            return False
        try:
            if shape.IsNull():
                return False
        except Exception:
            return False
        try:
            return self._imported_operand_free_children(shape)
        except Exception:
            return True

    def _imported_operand_free_children(self, shape):
        """Walk free faces / shells / wires / edges / vertices."""
        from OCC.Core.TopAbs import (
            TopAbs_EDGE, TopAbs_FACE, TopAbs_SHELL, TopAbs_SOLID,
            TopAbs_VERTEX, TopAbs_WIRE,
        )
        from OCC.Core.TopExp import TopExp_Explorer

        if TopExp_Explorer(shape, TopAbs_FACE, TopAbs_SOLID).More():
            return True
        if TopExp_Explorer(shape, TopAbs_SHELL, TopAbs_SOLID).More():
            return True
        if TopExp_Explorer(shape, TopAbs_WIRE, TopAbs_FACE).More():
            return True
        if TopExp_Explorer(shape, TopAbs_EDGE, TopAbs_FACE).More():
            return True
        if TopExp_Explorer(shape, TopAbs_VERTEX, TopAbs_FACE).More():
            return True
        return False

    def _self_fuse_imported_operand(self, shape):
        """Fuse overlapping solids inside one imported operand.

        One solid, a dummy, or a missing OCC wrap is a no-op.
        Two or more solids are fused in tree order with one
        ``SetFuzzyValue(1e-6)`` retry. A failed self-fuse raises
        ``RuntimeError`` naming the overlap; the caller turns that
        into ``BooleanBuildError(invalid_result)``.
        """
        solids = self._imported_operand_solids(shape)
        if len(solids) <= 1:
            return shape
        from kenforma.export.step import _BOOLEAN_FUZZY_TOLERANCE_MM

        result = solids[0]
        for extra in solids[1:]:
            fused = None
            last_err = None
            for fuzzy in (None, _BOOLEAN_FUZZY_TOLERANCE_MM):
                try:
                    candidate = self._boolean_op(
                        'union', result, extra, fuzzy)
                except Exception as exc:
                    last_err = exc
                    continue
                if candidate is None:
                    last_err = RuntimeError(
                        'imported operand self-fuse returned no shape')
                    continue
                try:
                    if candidate.IsNull():
                        last_err = RuntimeError(
                            'imported operand self-fuse returned a '
                            'null shape')
                        continue
                except AttributeError:
                    pass
                except Exception as exc:
                    last_err = exc
                    continue
                if not self._shape_is_valid(candidate):
                    last_err = RuntimeError(
                        'imported operand self-fuse produced a '
                        'BRepCheck-invalid result')
                    continue
                fused = candidate
                break
            if fused is None:
                raise RuntimeError(
                    'imported operand solids overlap and could '
                    'not be fused'
                ) from last_err
            result = fused
        return result

    def _prepare_imported_boolean_shapes(self, node, names, shapes):
        """Self-fuse each operand; refuse a free face or failed fuse by name."""
        prepared = []
        for shape in shapes:
            if self._imported_operand_has_free_face(shape):
                from kenforma.export.step import (
                    BooleanBuildError, _boolean_build_error_message,
                )
                raise BooleanBuildError(
                    _boolean_build_error_message(
                        node.name, node.kind, names, 'invalid_result'),
                    op=node.kind,
                    operands=names,
                    reason='invalid_result',
                    first_error=RuntimeError(
                        'imported operand contains a free face, shell, '
                        'edge, wire or vertex'),
                )
            try:
                prepared.append(self._self_fuse_imported_operand(shape))
            except RuntimeError as exc:
                from kenforma.export.step import (
                    BooleanBuildError, _boolean_build_error_message,
                )
                raise BooleanBuildError(
                    _boolean_build_error_message(
                        node.name, node.kind, names, 'invalid_result'),
                    op=node.kind,
                    operands=names,
                    reason='invalid_result',
                    first_error=exc,
                ) from exc
        return prepared

    def _imported_boolean_volume_failure(self, kind, volume, shapes):
        """``RuntimeError`` when an imported boolean fails volume bounds.

        Operand volumes are the self-fused material volumes, not a
        sum over overlapping children.
        """
        if kind == 'difference' and len(shapes) >= 2:
            return self._imported_cut_volume_failure(
                kind, volume, shapes[0], shapes[1:])
        if kind == 'union' and len(shapes) >= 2:
            vols = [self._solid_volume(shape) for shape in shapes]
            largest = max(vols)
            total = sum(vols)
            tol = self._boolean_volume_tol(volume, *vols)
            if volume + tol < largest:
                return RuntimeError(
                    f'BRepAlgoAPI {kind} volume {volume:.3f} mm3 is '
                    f'smaller than its largest operand {largest:.3f} '
                    f'mm3. The operation is volume-inconsistent.'
                )
            if volume > total + tol:
                return RuntimeError(
                    f'BRepAlgoAPI {kind} volume {volume:.3f} mm3 '
                    f'exceeds the sum of its operands {total:.3f} '
                    f'mm3. The operation is volume-inconsistent.'
                )
            return None
        if kind == 'intersection' and len(shapes) >= 2:
            vols = [self._solid_volume(shape) for shape in shapes]
            smallest = min(vols)
            tol = self._boolean_volume_tol(volume, *vols)
            if volume > smallest + tol:
                return RuntimeError(
                    f'BRepAlgoAPI {kind} volume {volume:.3f} mm3 '
                    f'exceeds the smaller operand {smallest:.3f} '
                    f'mm3. The operation is volume-inconsistent.'
                )
            return None
        return None
