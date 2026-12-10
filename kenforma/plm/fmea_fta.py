"""PLM: Design FMEA (RPN + AIAG-VDA Action Priority) & Fault Tree Analysis (FTA).

Pure Python reliability & safety analysis engine (zero OCC, PyQt6, or OpenGL):
- Design FMEA: RPN = S*O*D, AIAG-VDA Action Priority (HIGH / MEDIUM / LOW),
  risk-sorted Pareto, and Markdown audit report
- Fault Tree Analysis (AND / OR / basic event tree): MOCUS minimal cut-set
  extraction (with superset absorption), exact top-event probability (via
  inclusion-exclusion on minimal cut sets for shared basic events), and
  Fussell-Vesely basic-event importance ranking
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any, Sequence


@dataclass(frozen=True)
class FMEARowInput:
    """One Design FMEA failure mode entry (S, O, D rated 1..10)."""

    item_id: str
    subsystem: str
    failure_mode: str
    effect: str
    cause: str
    severity: int
    occurrence: int
    detection: int
    recommended_action: str = ''

    def __post_init__(self) -> None:
        if not self.item_id.strip() or not self.failure_mode.strip():
            raise ValueError('item_id and failure_mode must be non-empty.')
        for fname in ('severity', 'occurrence', 'detection'):
            v = getattr(self, fname)
            if not isinstance(v, int) or isinstance(v, bool) or not (1 <= v <= 10):
                raise ValueError(f'{fname} must be an integer in [1, 10], got {v!r}.')


@dataclass(frozen=True)
class FMEARowResult:
    """Evaluated Design FMEA row with RPN and AIAG-VDA Action Priority."""

    item_id: str
    subsystem: str
    failure_mode: str
    effect: str
    cause: str
    severity: int
    occurrence: int
    detection: int
    rpn: int
    action_priority: str
    recommended_action: str


@dataclass(frozen=True)
class FMEAReportResult:
    """Complete Design FMEA analysis & Markdown summary."""

    title: str
    total_items: int
    max_rpn: int
    mean_rpn: float
    counts_by_ap: dict[str, int]
    rows: tuple[FMEARowResult, ...]
    markdown: str

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data['rows'] = [asdict(r) for r in self.rows]
        return data


def aiag_vda_action_priority(severity: int, occurrence: int, detection: int) -> str:
    """Compute AIAG-VDA 2019 Action Priority ('HIGH', 'MEDIUM', or 'LOW')."""
    if severity >= 9:
        if occurrence >= 4 or (occurrence >= 2 and detection >= 5):
            return 'HIGH'
        if occurrence >= 2:
            return 'MEDIUM'
        return 'LOW'
    if severity >= 7:
        if occurrence >= 6 or (occurrence >= 4 and detection >= 5):
            return 'HIGH'
        if occurrence >= 4 or (occurrence >= 2 and detection >= 5):
            return 'MEDIUM'
        return 'LOW'
    if severity >= 5:
        if occurrence >= 8 or (occurrence >= 6 and detection >= 7):
            return 'HIGH'
        if occurrence >= 6 or (occurrence >= 4 and detection >= 5):
            return 'MEDIUM'
        return 'LOW'
    if severity >= 2:
        if occurrence >= 8 and detection >= 5:
            return 'MEDIUM'
        return 'LOW'
    return 'LOW'


def analyze_design_fmea(
    items: Sequence[FMEARowInput],
    *,
    title: str = 'DESIGN FMEA & AIAG-VDA ACTION PRIORITY',
) -> FMEAReportResult:
    """Evaluate Design FMEA rows, sort by AP/RPN descending, and emit Markdown."""
    if not items:
        raise ValueError('items must be a non-empty sequence.')

    ap_rank = {'HIGH': 0, 'MEDIUM': 1, 'LOW': 2}
    counts = {'HIGH': 0, 'MEDIUM': 0, 'LOW': 0}
    evaluated: list[tuple[int, int, str, FMEARowResult]] = []

    for idx, it in enumerate(items):
        if not isinstance(it, FMEARowInput):
            raise TypeError(f'items[{idx}] must be FMEARowInput, got {type(it).__name__}.')
        rpn = it.severity * it.occurrence * it.detection
        ap = aiag_vda_action_priority(it.severity, it.occurrence, it.detection)
        counts[ap] += 1
        row = FMEARowResult(
            it.item_id.strip(), it.subsystem.strip(), it.failure_mode.strip(),
            it.effect.strip(), it.cause.strip(), it.severity, it.occurrence,
            it.detection, rpn, ap, it.recommended_action.strip(),
        )
        evaluated.append((ap_rank[ap], -rpn, row.item_id, row))

    ordered = tuple(item[3] for item in sorted(evaluated))
    max_rpn = max(r.rpn for r in ordered)
    mean_rpn = sum(r.rpn for r in ordered) / float(len(ordered))

    md = [
        f'### {title}',
        f'- **Items:** {len(ordered)} | **AP Counts:** HIGH={counts["HIGH"]}, MEDIUM={counts["MEDIUM"]}, LOW={counts["LOW"]} | **Max RPN:** {max_rpn}',
        '',
        '| ID | Subsystem | Failure Mode | S | O | D | RPN | AP |',
        '| --- | --- | --- | ---: | ---: | ---: | ---: | --- |',
    ]
    for r in ordered:
        md.append(
            f'| {r.item_id} | {r.subsystem} | {r.failure_mode} | '
            f'{r.severity} | {r.occurrence} | {r.detection} | {r.rpn} | **{r.action_priority}** |'
        )

    return FMEAReportResult(
        title=title,
        total_items=len(ordered),
        max_rpn=max_rpn,
        mean_rpn=mean_rpn,
        counts_by_ap=counts,
        rows=ordered,
        markdown='\n'.join(md),
    )


@dataclass(frozen=True)
class FTANode:
    """Fault Tree Analysis node ('basic', 'AND', or 'OR')."""

    node_id: str
    kind: str
    probability: float | None = None
    children: tuple['FTANode', ...] = ()

    def __post_init__(self) -> None:
        if not self.node_id.strip():
            raise ValueError('FTANode.node_id must be non-empty.')
        k = self.kind.strip().upper()
        if k == 'BASIC':
            if self.probability is None or not math.isfinite(self.probability) or not (0.0 <= self.probability <= 1.0):
                raise ValueError(f'Basic event {self.node_id!r} requires probability in [0, 1].')
        elif k in ('AND', 'OR'):
            if not self.children:
                raise ValueError(f'Gate {self.node_id!r} ({k}) requires >= 1 child.')
        else:
            raise ValueError(f"FTANode.kind must be 'basic', 'AND', or 'OR', got {self.kind!r}.")


@dataclass(frozen=True)
class CutSetSummary:
    """One minimal cut set and its occurrence probability."""

    events: tuple[str, ...]
    order: int
    probability: float


@dataclass(frozen=True)
class FTAResult:
    """Fault Tree Analysis top-event probability, minimal cut sets & FV importance."""

    top_event_id: str
    top_event_probability: float
    rare_event_upper_bound: float
    minimal_cut_sets: tuple[CutSetSummary, ...]
    single_point_failures: tuple[str, ...]
    basic_event_probabilities: dict[str, float]
    fussell_vesely_importance: dict[str, float]

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data['minimal_cut_sets'] = [
            {'events': list(cs.events), 'order': cs.order, 'probability': cs.probability}
            for cs in self.minimal_cut_sets
        ]
        data['single_point_failures'] = list(self.single_point_failures)
        return data


def _collect_basic_probs(node: FTANode, out: dict[str, float]) -> None:
    if node.kind.strip().upper() == 'BASIC':
        p = float(node.probability)  # type: ignore[arg-type]
        if node.node_id in out and abs(out[node.node_id] - p) > 1e-12:
            raise ValueError(f'Conflicting probabilities for shared basic event {node.node_id!r}.')
        out[node.node_id] = p
    else:
        for ch in node.children:
            _collect_basic_probs(ch, out)


def _mocus_cut_sets(node: FTANode) -> list[frozenset[str]]:
    """Top-down MOCUS expansion returning absorbed minimal cut sets."""
    k = node.kind.strip().upper()
    if k == 'BASIC':
        return [frozenset((node.node_id,))]
    if k == 'OR':
        raw: list[frozenset[str]] = []
        for ch in node.children:
            raw.extend(_mocus_cut_sets(ch))
    else:
        # AND gate: Cartesian union of child cut sets
        raw = [frozenset()]
        for ch in node.children:
            ch_sets = _mocus_cut_sets(ch)
            raw = [a | b for a in raw for b in ch_sets]

    # Absorb supersets so only minimal cut sets remain
    unique = sorted(set(raw), key=len)
    minimal: list[frozenset[str]] = []
    for cs in unique:
        if not any(m <= cs for m in minimal):
            minimal.append(cs)
    return minimal


def _cut_set_prob(events: frozenset[str], probs: dict[str, float]) -> float:
    return math.prod(probs[e] for e in events)


def _exact_union_prob(cut_sets: Sequence[frozenset[str]], probs: dict[str, float]) -> float:
    """Exact inclusion-exclusion probability of union of minimal cut sets (or Esary-Proschan if > 14)."""
    n = len(cut_sets)
    if n == 0:
        return 0.0
    if n <= 14:
        total = 0.0
        for mask in range(1, 1 << n):
            union_ev: set[str] = set()
            bits = 0
            for idx in range(n):
                if mask & (1 << idx):
                    union_ev.update(cut_sets[idx])
                    bits += 1
            p_term = math.prod(probs[e] for e in union_ev)
            total += p_term if (bits % 2 == 1) else -p_term
        return max(0.0, min(1.0, total))
    # Independent-cut-set upper bound fallback for very large trees
    prod_surv = 1.0
    for cs in cut_sets:
        prod_surv *= (1.0 - _cut_set_prob(cs, probs))
    return max(0.0, min(1.0, 1.0 - prod_surv))


def analyze_fault_tree(root: FTANode) -> FTAResult:
    """Extract minimal cut sets, top-event probability & Fussell-Vesely importance."""
    if not isinstance(root, FTANode):
        raise TypeError(f'root must be FTANode, got {type(root).__name__}.')

    probs: dict[str, float] = {}
    _collect_basic_probs(root, probs)
    min_sets = _mocus_cut_sets(root)

    summaries: list[tuple[int, tuple[str, ...], CutSetSummary]] = []
    for cs in min_sets:
        ev_sorted = tuple(sorted(cs))
        p_cs = _cut_set_prob(cs, probs)
        summaries.append((len(ev_sorted), ev_sorted, CutSetSummary(ev_sorted, len(ev_sorted), p_cs)))
    ordered_cs = tuple(item[2] for item in sorted(summaries))

    p_top = _exact_union_prob(min_sets, probs)
    rare_bound = min(1.0, sum(cs.probability for cs in ordered_cs))
    spfs = tuple(cs.events[0] for cs in ordered_cs if cs.order == 1)

    fv_imp: dict[str, float] = {}
    for ev in sorted(probs):
        ev_sets = [cs for cs in min_sets if ev in cs]
        p_ev_union = _exact_union_prob(ev_sets, probs)
        fv_imp[ev] = (p_ev_union / p_top) if p_top > 0.0 else 0.0

    return FTAResult(
        top_event_id=root.node_id,
        top_event_probability=p_top,
        rare_event_upper_bound=rare_bound,
        minimal_cut_sets=ordered_cs,
        single_point_failures=spfs,
        basic_event_probabilities=dict(sorted(probs.items())),
        fussell_vesely_importance=fv_imp,
    )
