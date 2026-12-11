"""Extracted helper module `_aidl_core_15` (Wave 6A monolith burn-down)."""

from __future__ import annotations


from kenforma.solver import aidl as _aidl


def _placement_gap_quantity(ctor: str, args: list, skipped: list[str]):
    """Authored third-arg Quantity, or None for flush.

    A missing third argument is flush — the gap is never invented.
    A present argument that is not a length Quantity is refused.
    """
    return _aidl._optional_ctor_length(ctor, args, skipped, kind='placement')


def _optional_ctor_length(ctor: str, args: list, skipped: list[str],
                          *, kind: str):
    """Authored third-arg Quantity, or None when the ctor is two-arg.

    A missing third argument is flush — the gap is never invented.
    A present argument that is not a length Quantity is refused.
    """
    if len(args) < 3:
        return None, True
    if len(args) > 3:
        skipped.append(
            f'solve_aidl could not apply {ctor}: '
            f'{kind} takes two operands and an optional length'
        )
        return None, False
    try:
        value = _aidl._eval_aidl_expr(args[2])
    except ValueError as exc:
        skipped.append(f'solve_aidl could not apply {ctor}: {exc}')
        return None, False
    units = getattr(value, 'units', None)
    if units not in _aidl._LENGTH_UNITS:
        skipped.append(
            f'solve_aidl could not apply {ctor}: '
            f'third argument must be a length Quantity '
            f'(e.g. 0.375 * inch); the gap is not invented'
        )
        return None, False
    return value, True


def _solve_reconstructed_assembly(assembly, skipped, config):
    """Run ``solve_assembly`` and wrap a ``SolveResult`` with translations."""
    from kenforma.assembly.solver import solve_assembly
    from kenforma.solver.config import SolveResult, SolveStatus

    kwargs = {}
    if config is not None:
        kwargs['tol'] = getattr(config, 'tol', 1e-8)
        kwargs['max_iter'] = getattr(config, 'max_iter', 500)
    mate = solve_assembly(assembly, **kwargs)
    translations = {
        inst.name: (
            float(inst.transform[0, 3]),
            float(inst.transform[1, 3]),
            float(inst.transform[2, 3]),
        )
        for inst in assembly.instances
    }
    result = SolveResult(
        status=(SolveStatus.CONVERGED if mate.converged
                else SolveStatus.MAX_ITER),
        converged=mate.converged,
        residual=mate.residual,
        iterations=mate.n_iter,
        solve_time=mate.solve_time_ms / 1000.0,
        dof_before=6 * mate.n_free_instances,
        dof_after=max(0, 6 * mate.n_free_instances - mate.n_constraints),
        n_constraints=mate.n_constraints,
        n_reduced=0,
        translations=translations,
        warnings=list(skipped),
        warm_start=mate.warm_start,
    )
    return result


def _solve_solid_shape(shape: dict, config):
    """ConstraintSolver on a parsed Solid node."""
    from kenforma.solver.solver import ConstraintSolver

    sketch, skipped = _aidl._sketch_from_shape(shape)
    result = ConstraintSolver(config).solve(sketch)
    if skipped:
        result.warnings.extend(skipped)
    return result


def _solve_drawing_shape(shape: dict, config, source=None):
    """Walk Drawing children through Solid / Hole / Assembly / Drawing consume.

    Drawing-root Hole flattens through the Solid sketch path so
    authored ``Diameter`` can consume when the residual matches
    (unary circle; value is 2r). An empty Drawing-root Hole
    still skips — there is no residual to consume, and a fake
    bore / tapped / cbore / csk Diameter is not invented.
    Assembly-child Hole stays skipped (not a mate).
    """
    kind = shape.get('kind') or 'Drawing'
    if kind != 'Drawing':
        raise ValueError(
            f'solve_aidl drawing slice consumes Drawing programs, not {kind}'
        )
    skipped: list[str] = []
    _aidl._refuse_fix_size_constraints(shape.get('constraints'), skipped)
    child_results: list[tuple[str, object]] = []
    for child in shape.get('children') or []:
        child_kind = child.get('kind')
        name = child.get('name') or ''
        ident = child.get('ident') or name
        if child_kind == 'Solid':
            child_results.append((ident, _aidl._solve_solid_shape(child, config)))
            continue
        if child_kind == 'Hole':
            if _aidl._drawing_root_hole_has_residual(child):
                child_results.append((ident, _aidl._solve_solid_shape(child, config)))
            else:
                skipped.append(
                    f'solve_aidl drawing slice skips {child_kind} child '
                    f'{name!r}'
                )
            continue
        if child_kind == 'Assembly':
            assembly, child_skipped = _aidl._assembly_from_shape(
                child, _aidl._drawing_assembly_source(source),
            )
            child_results.append((
                ident,
                _aidl._solve_reconstructed_assembly(assembly, child_skipped, config),
            ))
            continue
        if child_kind == 'Drawing':
            child_results.append((
                ident, _aidl._solve_drawing_shape(child, config, source=None),
            ))
            continue
        skipped.append(
            f'solve_aidl drawing slice skips {child_kind} child {name!r}'
        )
    return _aidl._combine_drawing_results(child_results, skipped)


def _drawing_root_hole_has_residual(node: dict) -> bool:
    """Drawing-root Hole consume only when a sketch residual can match.

    An empty Hole() is not a fake bore / tapped / cbore / csk.
    Nested Structure / Hole children count when they carry
    entities or constraints. Assembly / Drawing children do
    not invent a residual.
    """
    if node.get('entities') or node.get('constraints'):
        return True
    for child in node.get('children') or []:
        if child.get('kind') not in {'Structure', 'Hole'}:
            continue
        if _aidl._drawing_root_hole_has_residual(child):
            return True
    return False


def _drawing_assembly_source(source):
    """The Assembly a Drawing object carries, if emit nested one."""
    if source is None:
        return None
    assembly = getattr(source, 'assembly', None)
    if assembly is not None and _aidl._is_assembly(assembly):
        return assembly
    return None


def _combine_drawing_results(child_results, skipped):
    """One SolveResult from Drawing children. No sheet residual."""
    from kenforma.solver.config import (
        ConstraintSystemStatus,
        SolveResult,
        SolveStatus,
    )

    if not child_results:
        return SolveResult(
            status=SolveStatus.CONVERGED,
            converged=True,
            residual=0.0,
            iterations=0,
            solve_time=0.0,
            dof_before=0,
            dof_after=0,
            n_constraints=0,
            n_reduced=0,
            warnings=list(skipped),
        )
    if len(child_results) == 1:
        result = child_results[0][1]
        if skipped:
            result.warnings.extend(skipped)
        return result

    results = [item[1] for item in child_results]
    positions = {}
    translations = {}
    _aidl._merge_named_maps(
        positions,
        [(name, item.positions) for name, item in child_results
         if item.positions],
    )
    _aidl._merge_named_maps(
        translations,
        [(name, item.translations) for name, item in child_results
         if item.translations],
    )
    converged = all(item.converged for item in results)
    if converged:
        status = SolveStatus.CONVERGED
    else:
        status = next(
            (item.status for item in results if not item.converged),
            SolveStatus.MAX_ITER,
        )
    warnings = list(skipped)
    for item in results:
        warnings.extend(item.warnings)
    return SolveResult(
        status=status,
        converged=converged,
        residual=max(item.residual for item in results),
        iterations=sum(item.iterations for item in results),
        solve_time=sum(item.solve_time for item in results),
        dof_before=sum(item.dof_before for item in results),
        dof_after=sum(item.dof_after for item in results),
        n_constraints=sum(item.n_constraints for item in results),
        n_reduced=sum(item.n_reduced for item in results),
        positions=positions,
        translations=translations,
        warnings=warnings,
        system_status=ConstraintSystemStatus.UNKNOWN,
    )


def _merge_named_maps(dest: dict, named_maps: list) -> None:
    """Copy child maps. Prefix keys when more than one child contributes."""
    if len(named_maps) == 1:
        dest.update(named_maps[0][1])
        return
    for ident, mapping in named_maps:
        prefix = ident or 'child'
        for key, value in mapping.items():
            dest[f'{prefix}.{key}'] = value


def _flatten_solid(node: dict, skipped: list[str]) -> tuple[list, list]:
    """Entities and constraints of a Solid, flattening Structure / Hole children.

    Hole children carry the ``Part.hole`` bore / tapped
    tap-drill sketch plus cbore / csk sibling circles.
    Flattening them lets authored Hole-child ``Diameter``
    consume as the unary circle residual (value is the
    bore / tapped tap-drill / cbore / csk) when the
    operand is a circle. Mismatched Hole Diameter refuses
    through the existing Diameter honesty path — OnCurve /
    Radius / Coincident / Length / Fixed / Distance / Equal /
    Angle / Tangent / Concentric / bore Diameter / thread-major
    Diameter are not invented from a mismatched tapped /
    cbore / csk Diameter.     Nested Assembly / Drawing children
    still skip. Drawing-root Hole consume lives
    on the Drawing walk, not here.
    """
    entities = list(node.get('entities') or [])
    constraints = list(node.get('constraints') or [])
    for child in node.get('children') or []:
        kind = child.get('kind')
        if kind not in {'Structure', 'Hole'}:
            skipped.append(
                f'solve_aidl first slice skips {kind} child '
                f'{child.get("name")!r}'
            )
            continue
        child_entities, child_constraints = _aidl._flatten_solid(child, skipped)
        entities.extend(child_entities)
        constraints.extend(child_constraints)
    return entities, constraints


def _infer_units(entities: list, constraints: list) -> _aidl.UnitSystem:
    """Ambient UnitSystem from the first length / angle quantities."""
    length = None
    angle = None
    for text in _aidl._quantity_texts(entities, constraints):
        try:
            value = _aidl._eval_aidl_expr(text)
        except ValueError:
            continue
        for qty in _aidl._walk_values(value):
            units = getattr(qty, 'units', None)
            if units is None:
                continue
            if length is None and units in _aidl._LENGTH_UNITS:
                length = units
            elif angle is None and units in _aidl._ANGLE_UNITS:
                angle = units
        if length is not None and angle is not None:
            break
    return _aidl.UnitSystem(length or _aidl.inch, angle or _aidl.degree)


def _quantity_texts(entities: list, constraints: list):
    for entity in entities:
        for arg in entity.get('args') or ():
            yield arg
    for constraint in constraints:
        for arg in constraint.get('args') or ():
            yield arg


def _walk_values(value):
    if isinstance(value, tuple):
        for item in value:
            yield from _aidl._walk_values(item)
    else:
        yield value


def _add_entities(sketch: _aidl.Sketch, entities: list, skipped: list[str]) -> dict:
    """Declare points first, then lines, circles, and arcs. Name → entity.

    Authored ``Arc(center, start, end)`` reconstructs as
    ``sk.arc`` when the three operands are points and the
    start / end radii match. Mismatched Arc refuses — do
    not invent Circle / Diameter / Radius / Length /
    OnCurve / Hole Diameter (no AABB invent).
    """
    names: dict = {}
    deferred: list = []
    for entity in entities:
        kind = entity.get('kind')
        if kind == 'Point':
            point = _aidl._add_point(sketch, entity)
            names[point.name] = point
        else:
            deferred.append(entity)
    for entity in deferred:
        kind = entity.get('kind')
        name = entity.get('name') or ''
        args = entity.get('args') or []
        if kind == 'Line':
            start_name, end_name = _aidl._line_names(args, name)
            line = sketch.line(names[start_name], names[end_name], name=name)
            names[line.name] = line
        elif kind == 'Circle':
            center_name, radius = _aidl._circle_args(args, name)
            circle = sketch.circle(
                names[center_name], radius, name=name,
            )
            names[circle.name] = circle
        elif kind == 'Arc':
            arc = _aidl._try_add_arc(sketch, names, entity, skipped)
            if arc is not None:
                names[arc.name] = arc
        else:
            raise ValueError(f'solve_aidl: unsupported entity {kind}')
    return names
