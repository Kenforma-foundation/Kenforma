"""Default Layer-1 ``BRepTools_History`` face-binding entrypoint.

Wires :class:`kenforma.export._step.evaluator.FeatureEvaluator` (with
``track_history=True`` by default) directly into
:func:`kenforma.drawing.binding.match.assign_matches_multi` so native
``extrude``, ``cut_extrude``, ``union``, ``difference``, ``intersection``,
``fillet``, and ``chamfer`` faces bind in O(1) at score ``0.0``, while foreign
S1 STEP imports, ``alongside=True`` roles, and history-less operations fall
through seamlessly to Layer-2 ``occ_attrs`` geometric matching.

Zero OCC imports at module load: all ``OCC.Core`` imports happen lazily inside
:func:`bind_part_faces_with_history`.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from kenforma.drawing.binding.expected import expected_attrs
from kenforma.drawing.binding.match import (
    ABS_THRESHOLD,
    GAP_THRESHOLD,
    assign_matches_multi,
)
from kenforma.drawing.binding.solid_probe import refine_cut_floors


@dataclass(frozen=True)
class PartFaceBindingResult:
    """Result of :func:`bind_part_faces_with_history`."""

    assignments: dict[Any, tuple[Any, ...]]
    single_assignments: dict[Any, Any]
    compound: Any
    lineage: Any
    layer1_bound_ids: tuple[str, ...]
    layer2_bound_ids: tuple[str, ...]
    retired_ids: tuple[str, ...]
    used_history: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            'used_history': self.used_history,
            'n_bound': len(self.assignments),
            'n_layer1': len(self.layer1_bound_ids),
            'n_layer2': len(self.layer2_bound_ids),
            'n_retired': len(self.retired_ids),
            'layer1_bound_ids': list(self.layer1_bound_ids),
            'layer2_bound_ids': list(self.layer2_bound_ids),
            'retired_ids': list(self.retired_ids),
        }


def _collect_occ_faces_with_attrs(compound: Any) -> list[tuple[Any, Any]]:
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods
    from kenforma.drawing.binding.occ_attrs import occ_face_attrs

    occ_faces_with_attrs: list[tuple[Any, Any]] = []
    seen: list[Any] = []
    walk = TopExp_Explorer(compound, TopAbs_FACE)
    while walk.More():
        face = topods.Face(walk.Current())
        if not any(face.IsSame(prev) for prev in seen):
            seen.append(face)
            occ_faces_with_attrs.append((face, occ_face_attrs(face)))
        walk.Next()
    return occ_faces_with_attrs


def _classify_layer1_vs_layer2(
    assignments: dict[Any, tuple[Any, ...]],
    expected_by_nf: dict[Any, Any],
    lineage: Any,
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Split bound identifiers into Layer-1 exact history hits vs Layer-2 fallbacks."""
    l1: list[str] = []
    l2: list[str] = []
    for nf, faces in assignments.items():
        fid = str(getattr(nf, 'identifier', str(nf)))
        exp = expected_by_nf.get(nf)
        alongside = bool(getattr(exp, 'alongside', False)) if exp is not None else False
        matched_l1 = False
        if lineage is not None and not alongside and not lineage.is_retired(fid):
            tracked = lineage.faces_for_id(fid)
            if tracked:
                for bound_face in faces:
                    if any(
                        hasattr(bound_face, 'IsSame') and bound_face.IsSame(tf)
                        for tf in tracked
                    ):
                        matched_l1 = True
                        break
        if matched_l1:
            l1.append(fid)
        else:
            l2.append(fid)
    return tuple(sorted(l1)), tuple(sorted(l2))


def bind_part_faces_with_history(
    part: Any,
    *,
    use_history: bool = True,
    compound: Any = None,
    lineage: Any = None,
    abs_threshold: float = ABS_THRESHOLD,
    gap_threshold: float = GAP_THRESHOLD,
    refine_floors: bool = True,
    use_seam_groups: bool = True,
) -> PartFaceBindingResult:
    """Evaluate *part* (if needed) and bind ``NamedFace``s using Layer-1 history + Layer-2 fallback.

    Parameters
    ----------
    part : Part
        Kenforma ``Part`` whose active named faces should be bound.
    use_history : bool, default True
        When True, evaluate with ``FeatureEvaluator(part, track_history=True)``
        (unless *compound* and *lineage* are already supplied) and pass the
        resulting :class:`FaceLineageMap` to ``assign_matches_multi``.
    compound : TopoDS_Shape | None
        Optional pre-evaluated OCC compound.
    lineage : FaceLineageMap | None
        Optional pre-computed lineage snapshot paired with *compound*.
    abs_threshold, gap_threshold : float
        Layer-2 confidence thresholds forwarded to ``assign_matches_multi``.
    refine_floors : bool, default True
        Whether to run :func:`refine_cut_floors` before matching.
    use_seam_groups : bool, default True
        Whether to group seam-split surfaces via ``seam_split_groups``.
    """
    from kenforma.drawing.binding.occ_attrs import seam_split_groups

    if compound is None:
        from kenforma.export._step.evaluator import FeatureEvaluator

        ev = FeatureEvaluator(part, track_history=bool(use_history))
        compound, _solids = ev.evaluate(use_cache=not bool(use_history))
        if use_history and lineage is None:
            lineage = ev.lineage

    active_lineage = lineage if use_history else None
    occ_faces_with_attrs = _collect_occ_faces_with_attrs(compound)
    groups = (
        seam_split_groups([f for f, _a in occ_faces_with_attrs])
        if use_seam_groups
        else None
    )

    named_faces = list(part.named_faces())
    named_with_expected = [(nf, expected_attrs(nf, part)) for nf in named_faces]
    if refine_floors and named_with_expected:
        try:
            named_with_expected = refine_cut_floors(named_with_expected, compound)
        except Exception:
            pass

    assignments = assign_matches_multi(
        named_with_expected,
        occ_faces_with_attrs,
        abs_threshold=abs_threshold,
        gap_threshold=gap_threshold,
        groups=groups,
        lineage=active_lineage,
    )
    single_assignments = {nf: faces[0] for nf, faces in assignments.items() if faces}
    expected_by_nf = dict(named_with_expected)
    l1_ids, l2_ids = _classify_layer1_vs_layer2(assignments, expected_by_nf, active_lineage)
    retired_ids = (
        tuple(sorted(active_lineage.retired_ids().keys()))
        if active_lineage is not None
        else ()
    )

    return PartFaceBindingResult(
        assignments=assignments,
        single_assignments=single_assignments,
        compound=compound,
        lineage=active_lineage,
        layer1_bound_ids=l1_ids,
        layer2_bound_ids=l2_ids,
        retired_ids=retired_ids,
        used_history=bool(use_history and active_lineage is not None),
    )
