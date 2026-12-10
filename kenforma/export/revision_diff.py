"""Export v7: Parametric Revision Diff, Mass/CG Delta & Change-Impact Analyzer.

Pure Python CAD revision comparison & ECO impact engine (zero OCC, PyQt6, or OpenGL):
- Diffs two part/assembly revision snapshots (rev_a vs rev_b):
  - Added, removed, and modified features with numeric parameter deltas
  - Removed/added named faces (downstream drawing & mating breakage detection)
  - Multi-line BOM qty, unit-cost, extended-mass & material/rev deltas
  - Part mass delta (%) and 3D Center-of-Gravity Euclidean shift (mm)
- Deterministic severity classification (COSMETIC / MINOR / MAJOR / BREAKING)
- Downstream impact checklist + deterministic JSON & Markdown ECO report
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
import math
from typing import Any, Sequence

_SEVERITY_RANK = {'COSMETIC': 0, 'MINOR': 1, 'MAJOR': 2, 'BREAKING': 3}


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _bump_severity(current: str, candidate: str) -> str:
    return candidate if _SEVERITY_RANK[candidate] > _SEVERITY_RANK[current] else current


@dataclass(frozen=True)
class FeatureSnapshot:
    """Serializable snapshot of one parametric feature node."""

    name: str
    kind: str
    params: dict[str, Any] = field(default_factory=dict)
    suppressed: bool = False
    named_faces: tuple[str, ...] = ()


@dataclass(frozen=True)
class BOMItemSnapshot:
    """Serializable snapshot of one BOM line item."""

    part_number: str
    description: str
    quantity: int
    unit_mass_kg: float
    unit_cost_usd: float
    material: str = ''
    revision: str = ''

    def __post_init__(self) -> None:
        if not self.part_number.strip():
            raise ValueError('part_number must be non-empty.')
        if not isinstance(self.quantity, int) or isinstance(self.quantity, bool) or self.quantity < 0:
            raise ValueError(f'quantity must be an int >= 0, got {self.quantity!r}.')
        if not (math.isfinite(self.unit_mass_kg) and self.unit_mass_kg >= 0.0):
            raise ValueError('unit_mass_kg must be finite and >= 0.')
        if not (math.isfinite(self.unit_cost_usd) and self.unit_cost_usd >= 0.0):
            raise ValueError('unit_cost_usd must be finite and >= 0.')


@dataclass(frozen=True)
class RevisionSnapshot:
    """Complete snapshot of a CAD part or assembly revision."""

    part_number: str
    revision: str
    material: str = ''
    mass_kg: float = 0.0
    cg_mm: tuple[float, float, float] = (0.0, 0.0, 0.0)
    features: tuple[FeatureSnapshot, ...] = ()
    bom: tuple[BOMItemSnapshot, ...] = ()
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.part_number.strip() or not self.revision.strip():
            raise ValueError('part_number and revision must be non-empty.')
        if not math.isfinite(self.mass_kg) or self.mass_kg < 0.0:
            raise ValueError('mass_kg must be finite and >= 0.')
        if len(self.cg_mm) != 3 or not all(math.isfinite(float(c)) for c in self.cg_mm):
            raise ValueError('cg_mm must be a 3-tuple of finite coordinates.')


@dataclass(frozen=True)
class ParameterDelta:
    """One modified parameter on a feature."""

    key: str
    old_value: Any
    new_value: Any
    rel_delta_pct: float | None


@dataclass(frozen=True)
class FeatureDelta:
    """Difference for one feature between rev_a and rev_b."""

    name: str
    change_kind: str
    old_kind: str | None
    new_kind: str | None
    suppressed_changed: bool
    param_deltas: tuple[ParameterDelta, ...]
    removed_faces: tuple[str, ...]
    added_faces: tuple[str, ...]


@dataclass(frozen=True)
class BOMDelta:
    """Difference for one BOM part number between rev_a and rev_b."""

    part_number: str
    change_kind: str
    old_qty: int
    new_qty: int
    qty_delta: int
    extended_mass_delta_kg: float
    extended_cost_delta_usd: float
    material_changed: bool
    revision_changed: bool


@dataclass(frozen=True)
class RevisionDiffResult:
    """Complete ECO revision diff, severity & downstream impact analysis."""

    part_number: str
    rev_a: str
    rev_b: str
    material_changed: bool
    old_material: str
    new_material: str
    mass_a_kg: float
    mass_b_kg: float
    mass_delta_kg: float
    mass_delta_pct: float
    cg_a_mm: tuple[float, float, float]
    cg_b_mm: tuple[float, float, float]
    cg_delta_mm: tuple[float, float, float]
    cg_shift_mm: float
    bom_cost_a_usd: float
    bom_cost_b_usd: float
    bom_cost_delta_usd: float
    bom_cost_delta_pct: float
    feature_deltas: tuple[FeatureDelta, ...]
    bom_deltas: tuple[BOMDelta, ...]
    removed_named_faces: tuple[str, ...]
    severity: str
    impacted_checks: tuple[str, ...]
    markdown: str

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data['cg_a_mm'] = list(self.cg_a_mm)
        data['cg_b_mm'] = list(self.cg_b_mm)
        data['cg_delta_mm'] = list(self.cg_delta_mm)
        data['feature_deltas'] = [
            {
                **asdict(fd),
                'param_deltas': [asdict(pd) for pd in fd.param_deltas],
                'removed_faces': list(fd.removed_faces),
                'added_faces': list(fd.added_faces),
            }
            for fd in self.feature_deltas
        ]
        data['bom_deltas'] = [asdict(bd) for bd in self.bom_deltas]
        data['removed_named_faces'] = list(self.removed_named_faces)
        data['impacted_checks'] = list(self.impacted_checks)
        return data

    def to_json(self, *, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), indent=indent, sort_keys=True)


def snapshot_from_part(
    part: Any,
    *,
    revision: str = 'A',
    mass_kg: float = 0.0,
    cg_mm: tuple[float, float, float] = (0.0, 0.0, 0.0),
    bom: Sequence[BOMItemSnapshot] = (),
) -> RevisionSnapshot:
    """Build a RevisionSnapshot from a duck-typed Kenforma Part object."""
    p_name = str(getattr(part, 'name', 'PART'))
    mat_obj = getattr(part, 'material', None)
    mat_name = str(getattr(mat_obj, 'name', mat_obj or ''))
    raw_features = getattr(part, '_features', None) or getattr(part, 'features', ()) or ()
    all_faces: tuple[str, ...] = ()
    if callable(getattr(part, 'named_faces', None)):
        try:
            all_faces = tuple(sorted(str(f) for f in part.named_faces()))
        except Exception:
            all_faces = ()

    f_snaps: list[FeatureSnapshot] = []
    for node in raw_features:
        fname, fkind = str(getattr(node, 'name', '')), str(getattr(node, 'kind', ''))
        raw_params = getattr(node, 'params', None) or {}
        clean_params = {
            str(k): v
            for k, v in raw_params.items()
            if isinstance(v, (int, float, str, bool, type(None)))
        }
        owned = tuple(f for f in all_faces if f.startswith(f'{fname}.'))
        f_snaps.append(FeatureSnapshot(fname, fkind, clean_params, bool(getattr(node, 'suppressed', False)), owned))

    return RevisionSnapshot(
        part_number=p_name,
        revision=revision,
        material=mat_name,
        mass_kg=float(mass_kg),
        cg_mm=(float(cg_mm[0]), float(cg_mm[1]), float(cg_mm[2])),
        features=tuple(f_snaps),
        bom=tuple(bom),
    )


def _render_eco_markdown(
    pn: str,
    rev_a: str,
    rev_b: str,
    severity: str,
    mass_a: float,
    mass_b: float,
    mass_pct: float,
    cg_shift: float,
    cost_a: float,
    cost_b: float,
    f_deltas: Sequence[FeatureDelta],
    b_deltas: Sequence[BOMDelta],
    impacted: Sequence[str],
) -> str:
    lines = [
        f'# ECO Revision Diff: {pn} ({rev_a} -> {rev_b})',
        '',
        f'- **Severity:** `{severity}`',
        f'- **Mass:** `{mass_a:.4f} kg` -> `{mass_b:.4f} kg` (`{mass_b - mass_a:+.4f} kg`, `{mass_pct:+.2f}%`)',
        f'- **CG Shift:** `{cg_shift:.3f} mm`',
        f'- **BOM Extended Cost:** `${cost_a:.2f}` -> `${cost_b:.2f}` (`${cost_b - cost_a:+.2f}`)',
        f'- **Impacted Downstream Checks:** {", ".join(impacted) if impacted else "None"}',
        '',
        '## Feature Tree Changes',
    ]
    if not f_deltas:
        lines.append('_No feature changes._')
    else:
        lines.extend(['| Feature | Change | Kind | Details |', '| --- | --- | --- | --- |'])
        for fd in f_deltas:
            details = ', '.join(f'{p.key}: {p.old_value}->{p.new_value}' for p in fd.param_deltas)
            if fd.suppressed_changed:
                details = (details + '; ' if details else '') + 'suppressed toggled'
            if fd.removed_faces:
                details = (details + '; ' if details else '') + f'removed faces: {", ".join(fd.removed_faces)}'
            lines.append(f'| {fd.name} | {fd.change_kind} | {fd.new_kind or fd.old_kind or "-"} | {details or "-"} |')

    lines.extend(['', '## BOM Changes'])
    if not b_deltas:
        lines.append('_No BOM changes._')
    else:
        lines.extend(['| Part Number | Change | Qty | Mass Delta (kg) | Cost Delta ($) |', '| --- | --- | --- | ---: | ---: |'])
        for bd in b_deltas:
            lines.append(
                f'| {bd.part_number} | {bd.change_kind} | {bd.old_qty}->{bd.new_qty} | '
                f'{bd.extended_mass_delta_kg:+.4f} | {bd.extended_cost_delta_usd:+.2f} |'
            )
    return '\n'.join(lines)


def diff_revisions(
    rev_a: RevisionSnapshot,
    rev_b: RevisionSnapshot,
    *,
    numeric_tol: float = 1e-6,
) -> RevisionDiffResult:
    """Compare two CAD revision snapshots and classify change severity & impact."""
    if not isinstance(rev_a, RevisionSnapshot) or not isinstance(rev_b, RevisionSnapshot):
        raise TypeError('rev_a and rev_b must be RevisionSnapshot instances.')
    if not math.isfinite(numeric_tol) or numeric_tol < 0.0:
        raise ValueError(f'numeric_tol must be finite and >= 0, got {numeric_tol}.')

    severity = 'COSMETIC'
    impacted: set[str] = set()

    mat_changed = rev_a.material.strip().lower() != rev_b.material.strip().lower()
    if mat_changed:
        severity = _bump_severity(severity, 'BREAKING')
        impacted.update(('FEM_RECHECK', 'BOM_PROCUREMENT', 'DRAWING_REBUILD'))

    mass_delta = rev_b.mass_kg - rev_a.mass_kg
    mass_pct = (mass_delta / rev_a.mass_kg * 100.0) if rev_a.mass_kg > 0.0 else (100.0 if mass_delta > 0.0 else 0.0)
    if abs(mass_pct) >= 5.0:
        severity = _bump_severity(severity, 'MAJOR')
        impacted.update(('FEM_RECHECK', 'DRAWING_REBUILD'))
    elif abs(mass_delta) > numeric_tol:
        severity = _bump_severity(severity, 'MINOR')
        if abs(mass_pct) >= 2.0:
            impacted.add('FEM_RECHECK')

    cg_delta = tuple(rev_b.cg_mm[i] - rev_a.cg_mm[i] for i in range(3))
    cg_shift = math.sqrt(sum(c * c for c in cg_delta))
    if cg_shift >= 2.0:
        severity = _bump_severity(severity, 'MAJOR')
        impacted.update(('ASSEMBLY_MATING', 'FEM_RECHECK'))
    elif cg_shift > numeric_tol:
        severity = _bump_severity(severity, 'MINOR')

    fa_map = {f.name: f for f in rev_a.features}
    fb_map = {f.name: f for f in rev_b.features}
    f_deltas: list[FeatureDelta] = []
    all_removed_faces: list[str] = []

    for name in sorted(set(fa_map) | set(fb_map)):
        fa, fb = fa_map.get(name), fb_map.get(name)
        if fa is None and fb is not None:
            f_deltas.append(FeatureDelta(name, 'added', None, fb.kind, False, (), (), tuple(sorted(fb.named_faces))))
            severity = _bump_severity(severity, 'MAJOR')
            impacted.update(('DRAWING_REBUILD', 'TOOLPATH_REGEN', 'FEM_RECHECK', 'ASSEMBLY_MATING'))
        elif fb is None and fa is not None:
            rem_f = tuple(sorted(fa.named_faces))
            all_removed_faces.extend(rem_f)
            f_deltas.append(FeatureDelta(name, 'removed', fa.kind, None, False, (), rem_f, ()))
            severity = _bump_severity(severity, 'BREAKING')
            impacted.update(('DRAWING_REBUILD', 'TOOLPATH_REGEN', 'FEM_RECHECK', 'ASSEMBLY_MATING'))
        elif fa is not None and fb is not None:
            p_deltas: list[ParameterDelta] = []
            for k in sorted(set(fa.params) | set(fb.params)):
                va, vb = fa.params.get(k), fb.params.get(k)
                if _is_number(va) and _is_number(vb):
                    if abs(float(vb) - float(va)) > numeric_tol:
                        rel = ((float(vb) - float(va)) / abs(float(va)) * 100.0) if abs(float(va)) > 0.0 else None
                        p_deltas.append(ParameterDelta(k, va, vb, rel))
                elif va != vb:
                    p_deltas.append(ParameterDelta(k, va, vb, None))

            rem_f = tuple(sorted(set(fa.named_faces) - set(fb.named_faces)))
            add_f = tuple(sorted(set(fb.named_faces) - set(fa.named_faces)))
            sup_chg, kind_chg = (fa.suppressed != fb.suppressed), (fa.kind != fb.kind)
            if p_deltas or rem_f or add_f or sup_chg or kind_chg:
                all_removed_faces.extend(rem_f)
                f_deltas.append(FeatureDelta(name, 'modified', fa.kind, fb.kind, sup_chg, tuple(p_deltas), rem_f, add_f))
                impacted.update(('DRAWING_REBUILD', 'TOOLPATH_REGEN', 'FEM_RECHECK'))
                if kind_chg or rem_f:
                    severity = _bump_severity(severity, 'BREAKING')
                    impacted.add('ASSEMBLY_MATING')
                elif sup_chg or any(pd.rel_delta_pct is not None and abs(pd.rel_delta_pct) >= 5.0 for pd in p_deltas):
                    severity = _bump_severity(severity, 'MAJOR')
                else:
                    severity = _bump_severity(severity, 'MINOR')

    ba_map = {b.part_number: b for b in rev_a.bom}
    bb_map = {b.part_number: b for b in rev_b.bom}
    cost_a = sum(b.quantity * b.unit_cost_usd for b in rev_a.bom)
    cost_b = sum(b.quantity * b.unit_cost_usd for b in rev_b.bom)
    cost_delta = cost_b - cost_a
    cost_pct = (cost_delta / cost_a * 100.0) if cost_a > 0.0 else (100.0 if cost_delta > 0.0 else 0.0)

    b_deltas: list[BOMDelta] = []
    for pn in sorted(set(ba_map) | set(bb_map)):
        ba, bb = ba_map.get(pn), bb_map.get(pn)
        if ba is None and bb is not None:
            b_deltas.append(BOMDelta(pn, 'added', 0, bb.quantity, bb.quantity, bb.quantity * bb.unit_mass_kg, bb.quantity * bb.unit_cost_usd, False, False))
            severity = _bump_severity(severity, 'MAJOR')
            impacted.add('BOM_PROCUREMENT')
        elif bb is None and ba is not None:
            b_deltas.append(BOMDelta(pn, 'removed', ba.quantity, 0, -ba.quantity, -ba.quantity * ba.unit_mass_kg, -ba.quantity * ba.unit_cost_usd, False, False))
            severity = _bump_severity(severity, 'MAJOR')
            impacted.add('BOM_PROCUREMENT')
        elif ba is not None and bb is not None:
            dm = bb.quantity * bb.unit_mass_kg - ba.quantity * ba.unit_mass_kg
            dc = bb.quantity * bb.unit_cost_usd - ba.quantity * ba.unit_cost_usd
            m_chg = ba.material.strip().lower() != bb.material.strip().lower()
            r_chg = ba.revision.strip() != bb.revision.strip()
            if ba.quantity != bb.quantity or abs(dm) > numeric_tol or abs(dc) > numeric_tol or m_chg or r_chg:
                b_deltas.append(BOMDelta(pn, 'modified', ba.quantity, bb.quantity, bb.quantity - ba.quantity, dm, dc, m_chg, r_chg))
                impacted.add('BOM_PROCUREMENT')
                severity = _bump_severity(severity, 'MAJOR' if (ba.quantity != bb.quantity or m_chg) else 'MINOR')

    ordered_checks = tuple(sorted(impacted))
    md = _render_eco_markdown(
        rev_b.part_number, rev_a.revision, rev_b.revision, severity,
        rev_a.mass_kg, rev_b.mass_kg, mass_pct, cg_shift, cost_a, cost_b,
        f_deltas, b_deltas, ordered_checks,
    )

    return RevisionDiffResult(
        part_number=rev_b.part_number,
        rev_a=rev_a.revision,
        rev_b=rev_b.revision,
        material_changed=mat_changed,
        old_material=rev_a.material,
        new_material=rev_b.material,
        mass_a_kg=rev_a.mass_kg,
        mass_b_kg=rev_b.mass_kg,
        mass_delta_kg=mass_delta,
        mass_delta_pct=mass_pct,
        cg_a_mm=rev_a.cg_mm,
        cg_b_mm=rev_b.cg_mm,
        cg_delta_mm=(cg_delta[0], cg_delta[1], cg_delta[2]),
        cg_shift_mm=cg_shift,
        bom_cost_a_usd=cost_a,
        bom_cost_b_usd=cost_b,
        bom_cost_delta_usd=cost_delta,
        bom_cost_delta_pct=cost_pct,
        feature_deltas=tuple(f_deltas),
        bom_deltas=tuple(b_deltas),
        removed_named_faces=tuple(sorted(set(all_removed_faces))),
        severity=severity,
        impacted_checks=ordered_checks,
        markdown=md,
    )
