"""PLM v9: Design FMEA (RPN & AIAG-VDA Action Priority) & Fault-Tree Minimal Cut-Sets.

Pure-Python reliability & safety engineering module (zero OCC / PyQt6 / OpenGL):
- Design FMEA table: Severity/Occurrence/Detection (1..10), RPN = S*O*D,
  AIAG-VDA 2019 Action Priority (H/M/L), post-mitigation RPN reduction %,
  top-risk ranking, and Markdown dossier.
- Fault-Tree Analyzer (recursive BASIC, AND, OR gates): minimal cut-set (MCS)
  enumeration with subsumption, exact inclusion-exclusion & rare-event top-event
  failure probability, and Birnbaum / Fussell-Vesely basic-event importance.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import itertools
import math
from typing import Any, Mapping, Sequence

_AP_RANK: dict[str, int] = {"H": 3, "M": 2, "L": 1}


def _require_rating(val: Any, name: str) -> int:
    if isinstance(val, bool) or not isinstance(val, int) or not (1 <= val <= 10):
        raise ValueError(f"{name} must be an integer in 1..10, got {val!r}")
    return val


def aiag_vda_action_priority(severity: int, occurrence: int, detection: int) -> str:
    """Return AIAG-VDA Action Priority ('H', 'M', or 'L') from S, O, D in 1..10."""
    s = _require_rating(severity, "severity")
    o = _require_rating(occurrence, "occurrence")
    d = _require_rating(detection, "detection")

    if s >= 9:
        if o >= 4 or (o >= 2 and d >= 5):
            return "H"
        if o >= 2 and d >= 2:
            return "M"
        return "L" if o == 1 else "M"
    if s >= 7:
        if o >= 6 or (o >= 4 and d >= 5):
            return "H"
        if o >= 4 or (o >= 2 and d >= 7):
            return "M"
        return "L"
    if s >= 5:
        if o >= 8 or (o >= 6 and d >= 5):
            return "H"
        if o >= 6 or (o >= 4 and d >= 5):
            return "M"
        return "L"
    if s >= 2:
        if (o >= 8 and d >= 5) or (o >= 6 and d >= 7):
            return "M"
        return "L"
    return "L"


@dataclass(frozen=True)
class FMEAItemSpec:
    """Single Design FMEA failure mode entry."""

    item_id: str
    component: str
    failure_mode: str
    effect: str
    severity: int
    occurrence: int
    detection: int
    recommended_action: str = ""
    mitigated_severity: int | None = None
    mitigated_occurrence: int | None = None
    mitigated_detection: int | None = None


@dataclass(frozen=True)
class FMEAItemResult:
    """Evaluated DFMEA row with initial and post-mitigation RPN & AIAG-VDA AP."""

    item_id: str
    component: str
    failure_mode: str
    effect: str
    severity: int
    occurrence: int
    detection: int
    rpn: int
    action_priority: str
    recommended_action: str
    mitigated_severity: int
    mitigated_occurrence: int
    mitigated_detection: int
    mitigated_rpn: int
    mitigated_action_priority: str
    rpn_reduction_pct: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class FMEAReport:
    """Aggregated Design FMEA risk ranking and mitigation summary."""

    assembly_name: str
    items: tuple[FMEAItemResult, ...]
    total_rpn_before: int
    total_rpn_after: int
    overall_rpn_reduction_pct: float
    priority_counts_before: dict[str, int]
    priority_counts_after: dict[str, int]
    top_risk_id: str

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["items"] = [it.to_dict() for it in self.items]
        return data

    def to_markdown(self) -> str:
        lines = [
            f"### Design FMEA Dossier — {self.assembly_name}",
            "",
            f"- **Total RPN:** {self.total_rpn_before} -> {self.total_rpn_after} ({self.overall_rpn_reduction_pct:.1f}% reduction)",
            f"- **AIAG-VDA AP (Before):** H={self.priority_counts_before['H']}, M={self.priority_counts_before['M']}, L={self.priority_counts_before['L']}",
            f"- **AIAG-VDA AP (After):** H={self.priority_counts_after['H']}, M={self.priority_counts_after['M']}, L={self.priority_counts_after['L']}",
            f"- **Top Risk Item:** `{self.top_risk_id}`",
            "",
            "| ID | Component | Failure Mode | S/O/D | RPN | AP | Mitigated RPN | Mitigated AP | Reduction |",
            "|---|---|---|---:|---:|---|---:|---|---:|",
        ]
        for it in self.items:
            lines.append(
                f"| {it.item_id} | {it.component} | {it.failure_mode} | "
                f"{it.severity}/{it.occurrence}/{it.detection} | {it.rpn} | {it.action_priority} | "
                f"{it.mitigated_rpn} | {it.mitigated_action_priority} | {it.rpn_reduction_pct:.1f}% |"
            )
        return "\n".join(lines)


def _sort_fmea_key(item: FMEAItemResult) -> tuple[int, int, int, str]:
    return (-_AP_RANK[item.action_priority], -item.rpn, -item.severity, item.item_id)


def analyze_dfmea(assembly_name: str, items: Sequence[FMEAItemSpec]) -> FMEAReport:
    """Evaluate a Design FMEA table with RPN, AIAG-VDA AP, and mitigation rollup."""
    if not assembly_name or not assembly_name.strip():
        raise ValueError("assembly_name must be non-empty")
    if not items:
        raise ValueError("items must be non-empty")

    evaluated: list[FMEAItemResult] = []
    for spec in items:
        if not spec.item_id or not spec.item_id.strip():
            raise ValueError("item_id must be non-empty")
        s = _require_rating(spec.severity, "severity")
        o = _require_rating(spec.occurrence, "occurrence")
        d = _require_rating(spec.detection, "detection")
        rpn = s * o * d
        ap = aiag_vda_action_priority(s, o, d)

        ms = _require_rating(spec.mitigated_severity, "mitigated_severity") if spec.mitigated_severity is not None else s
        mo = _require_rating(spec.mitigated_occurrence, "mitigated_occurrence") if spec.mitigated_occurrence is not None else o
        md = _require_rating(spec.mitigated_detection, "mitigated_detection") if spec.mitigated_detection is not None else d
        m_rpn = ms * mo * md
        m_ap = aiag_vda_action_priority(ms, mo, md)
        red_pct = ((rpn - m_rpn) / rpn) * 100.0

        evaluated.append(
            FMEAItemResult(
                item_id=spec.item_id,
                component=spec.component,
                failure_mode=spec.failure_mode,
                effect=spec.effect,
                severity=s,
                occurrence=o,
                detection=d,
                rpn=rpn,
                action_priority=ap,
                recommended_action=spec.recommended_action,
                mitigated_severity=ms,
                mitigated_occurrence=mo,
                mitigated_detection=md,
                mitigated_rpn=m_rpn,
                mitigated_action_priority=m_ap,
                rpn_reduction_pct=red_pct,
            )
        )

    ranked = tuple(sorted(evaluated, key=_sort_fmea_key))
    tot_before = sum(it.rpn for it in ranked)
    tot_after = sum(it.mitigated_rpn for it in ranked)
    overall_red = ((tot_before - tot_after) / tot_before) * 100.0

    counts_before = {"H": 0, "M": 0, "L": 0}
    counts_after = {"H": 0, "M": 0, "L": 0}
    for it in ranked:
        counts_before[it.action_priority] += 1
        counts_after[it.mitigated_action_priority] += 1

    return FMEAReport(
        assembly_name=assembly_name,
        items=ranked,
        total_rpn_before=tot_before,
        total_rpn_after=tot_after,
        overall_rpn_reduction_pct=overall_red,
        priority_counts_before=counts_before,
        priority_counts_after=counts_after,
        top_risk_id=ranked[0].item_id,
    )


@dataclass(frozen=True)
class FaultTreeNode:
    """Recursive fault-tree node: BASIC event, AND gate, or OR gate."""

    name: str
    gate: str = "BASIC"
    probability: float | None = None
    children: tuple[FaultTreeNode, ...] = ()


@dataclass(frozen=True)
class BasicEventImportance:
    """Importance metrics for a single basic event in the fault tree."""

    name: str
    probability: float
    birnbaum_importance: float
    fussell_vesely_importance: float
    min_cut_set_order: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class FaultTreeResult:
    """Minimal cut-sets, exact/rare-event top probability, and event importance."""

    top_event: str
    top_probability_exact: float
    top_probability_rare_event: float
    minimal_cut_sets: tuple[tuple[str, ...], ...]
    single_point_failures: tuple[str, ...]
    basic_events: tuple[BasicEventImportance, ...]

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["minimal_cut_sets"] = [list(cs) for cs in self.minimal_cut_sets]
        data["single_point_failures"] = list(self.single_point_failures)
        data["basic_events"] = [ev.to_dict() for ev in self.basic_events]
        return data

    def to_markdown(self) -> str:
        lines = [
            f"### Fault-Tree Analysis — {self.top_event}",
            "",
            f"- **Top-Event Probability (Exact):** {self.top_probability_exact:.6e}",
            f"- **Top-Event Probability (Rare-Event Bound):** {self.top_probability_rare_event:.6e}",
            f"- **Minimal Cut-Sets:** {len(self.minimal_cut_sets)} (Single-Point Failures: {len(self.single_point_failures)})",
            "",
            "| Basic Event | P(e) | Fussell-Vesely | Birnbaum | Min Cut Order |",
            "|---|---:|---:|---:|---:|",
        ]
        for ev in self.basic_events:
            lines.append(
                f"| {ev.name} | {ev.probability:.4e} | "
                f"{ev.fussell_vesely_importance:.4f} | {ev.birnbaum_importance:.4f} | {ev.min_cut_set_order} |"
            )
        return "\n".join(lines)


def _minimize_cut_sets(sets: Sequence[frozenset[str]]) -> list[frozenset[str]]:
    unique = sorted(set(sets), key=len)
    minimal: list[frozenset[str]] = []
    for cand in unique:
        if not any(existing.issubset(cand) for existing in minimal):
            minimal.append(cand)
    return minimal


def _collect_cut_sets(
    node: FaultTreeNode,
    probs: dict[str, float],
) -> list[frozenset[str]]:
    if not node.name or not node.name.strip():
        raise ValueError("FaultTreeNode name must be non-empty")
    gate = node.gate.strip().upper()
    if gate == "BASIC":
        if node.children:
            raise ValueError(f"BASIC event {node.name!r} must not have children")
        if node.probability is None:
            raise ValueError(f"BASIC event {node.name!r} requires probability in [0, 1]")
        p = float(node.probability)
        if not math.isfinite(p) or not (0.0 <= p <= 1.0):
            raise ValueError(f"BASIC event {node.name!r} probability must be in [0, 1], got {node.probability!r}")
        if node.name in probs and abs(probs[node.name] - p) > 1e-12:
            raise ValueError(f"Inconsistent probabilities for shared BASIC event {node.name!r}")
        probs[node.name] = p
        return [frozenset({node.name})]

    if gate not in ("AND", "OR"):
        raise ValueError(f"Unsupported gate {node.gate!r}; expected 'BASIC', 'AND', or 'OR'")
    if not node.children:
        raise ValueError(f"{gate} gate {node.name!r} must have at least one child")

    child_lists = [_collect_cut_sets(ch, probs) for ch in node.children]
    if gate == "OR":
        combined: list[frozenset[str]] = []
        for cl in child_lists:
            combined.extend(cl)
        return _minimize_cut_sets(combined)

    acc: list[frozenset[str]] = [frozenset()]
    for cl in child_lists:
        next_acc = [a | b for a in acc for b in cl]
        acc = _minimize_cut_sets(next_acc)
    return acc


def _eval_mcs_exact(mcs: Sequence[frozenset[str]], probs: Mapping[str, float]) -> float:
    """Exact probability of union of minimal cut-sets via inclusion-exclusion."""
    m = len(mcs)
    if m == 0:
        return 0.0
    if m <= 16:
        total = 0.0
        for r in range(1, m + 1):
            sign = 1.0 if (r % 2 == 1) else -1.0
            for combo in itertools.combinations(mcs, r):
                union_ev: set[str] = set()
                for cs in combo:
                    union_ev.update(cs)
                p_term = 1.0
                for ev in union_ev:
                    p_term *= probs[ev]
                total += sign * p_term
        return max(0.0, min(1.0, total))

    # Fallback: Sylvester-Poincare / independent cut-set approximation for >16 cut-sets
    prod_fail_free = 1.0
    for cs in mcs:
        p_cs = 1.0
        for ev in cs:
            p_cs *= probs[ev]
        prod_fail_free *= 1.0 - p_cs
    return max(0.0, min(1.0, 1.0 - prod_fail_free))


def _sort_mcs_key(cs: tuple[str, ...]) -> tuple[int, tuple[str, ...]]:
    return (len(cs), cs)


def _sort_importance_key(ev: BasicEventImportance) -> tuple[float, float, str]:
    return (-ev.fussell_vesely_importance, -ev.birnbaum_importance, ev.name)


def analyze_fault_tree(root: FaultTreeNode) -> FaultTreeResult:
    """Compute minimal cut-sets, exact/rare-event probabilities & event importance."""
    probs: dict[str, float] = {}
    mcs = _collect_cut_sets(root, probs)
    p_exact = _eval_mcs_exact(mcs, probs)

    rare_sum = 0.0
    for cs in mcs:
        p_cs = 1.0
        for ev in cs:
            p_cs *= probs[ev]
        rare_sum += p_cs
    p_rare = min(1.0, rare_sum)

    event_rows: list[BasicEventImportance] = []
    for ev_name, p_ev in probs.items():
        p_one = dict(probs)
        p_one[ev_name] = 1.0
        p_zero = dict(probs)
        p_zero[ev_name] = 0.0

        top_one = _eval_mcs_exact(mcs, p_one)
        top_zero = _eval_mcs_exact(mcs, p_zero)
        birnbaum = top_one - top_zero
        fv = (p_exact - top_zero) / p_exact if p_exact > 0.0 else 0.0
        orders = [len(cs) for cs in mcs if ev_name in cs]
        min_order = min(orders) if orders else 0

        event_rows.append(
            BasicEventImportance(
                name=ev_name,
                probability=p_ev,
                birnbaum_importance=birnbaum,
                fussell_vesely_importance=fv,
                min_cut_set_order=min_order,
            )
        )

    sorted_mcs = tuple(sorted((tuple(sorted(cs)) for cs in mcs), key=_sort_mcs_key))
    spfs = tuple(cs[0] for cs in sorted_mcs if len(cs) == 1)
    ranked_events = tuple(sorted(event_rows, key=_sort_importance_key))

    return FaultTreeResult(
        top_event=root.name,
        top_probability_exact=p_exact,
        top_probability_rare_event=p_rare,
        minimal_cut_sets=sorted_mcs,
        single_point_failures=spfs,
        basic_events=ranked_events,
    )
