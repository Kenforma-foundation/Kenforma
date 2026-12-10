"""No-Solve Move & temporary dimension override session for interactive sketch drag."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from kenforma.sketch._entities import SketchArc, SketchCircle, SketchLine, SketchPoint


@dataclass(frozen=True)
class NoSolveMoveReport:
    """Summary of a completed or rolled-back No-Solve Move session."""

    action: str  # "committed" or "rolled_back"
    points_moved: int
    total_displacement_mm: float
    overridden_constraints: int
    suppressed_constraints: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "action": self.action,
            "points_moved": int(self.points_moved),
            "total_displacement_mm": float(self.total_displacement_mm),
            "overridden_constraints": int(self.overridden_constraints),
            "suppressed_constraints": int(self.suppressed_constraints),
        }


def _collect_entity_points(entity: Any) -> list[SketchPoint]:
    """Return all SketchPoint objects owned/referenced by a sketch entity."""
    if isinstance(entity, SketchPoint):
        return [entity]
    if isinstance(entity, SketchLine):
        return [entity.start, entity.end]
    if isinstance(entity, (SketchCircle, SketchArc)):
        return [entity.center]
    raise TypeError(f"Unsupported entity for NoSolveMoveSession: {type(entity).__name__}")


def _set_point_xy_si(pt: SketchPoint, x_m: float, y_m: float) -> None:
    if hasattr(pt, "_x_si") and hasattr(pt, "_y_si"):
        pt._x_si = float(x_m)
        pt._y_si = float(y_m)
    else:
        pt.x = float(x_m)
        pt.y = float(y_m)


def _get_sketch_points(sketch: Any) -> list[SketchPoint]:
    entities = sketch.entities.values() if isinstance(sketch.entities, dict) else sketch.entities
    return [e for e in entities if isinstance(e, SketchPoint)]


def _get_sketch_constraints(sketch: Any) -> list[Any]:
    if hasattr(sketch, "constraints"):
        return list(sketch.constraints)
    return []


class NoSolveMoveSession:
    """Direct-drag No-Solve Move session with temporary dimension overrides & rollback."""

    def __init__(self, sketch: Any) -> None:
        self._sketch = sketch
        self._active = True
        self._point_snapshot: dict[int, tuple[SketchPoint, float, float]] = {}
        for pt in _get_sketch_points(sketch):
            self._point_snapshot[id(pt)] = (pt, float(pt.x), float(pt.y))

        self._moved_point_ids: set[int] = set()
        self._total_disp_mm: float = 0.0
        # constraint_idx -> original target_value
        self._dim_overrides: dict[int, Any] = {}
        # Original constraints list snapshot for temporary suppression
        self._original_constraints: list[Any] = _get_sketch_constraints(sketch)
        self._suppressed_indices: set[int] = set()

    def __enter__(self) -> NoSolveMoveSession:
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        if self._active:
            if exc_type is not None:
                self.rollback()
            else:
                self.commit()

    def _ensure_active(self) -> None:
        if not self._active:
            raise RuntimeError("NoSolveMoveSession has already been closed (committed or rolled back)")

    def move_points(
        self,
        points: list[SketchPoint],
        dx_mm: float,
        dy_mm: float,
        *,
        suppress_conflicting: bool = False,
    ) -> int:
        """Translate SketchPoints directly without invoking the constraint solver."""
        self._ensure_active()
        dx_m = float(dx_mm) * 1e-3
        dy_m = float(dy_mm) * 1e-3
        disp_mm = (float(dx_mm) ** 2 + float(dy_mm) ** 2) ** 0.5
        seen: set[int] = set()
        moved = 0
        for pt in points:
            pid = id(pt)
            if pid in seen:
                continue
            seen.add(pid)
            if pid not in self._point_snapshot:
                self._point_snapshot[pid] = (pt, float(pt.x), float(pt.y))
            _set_point_xy_si(pt, float(pt.x) + dx_m, float(pt.y) + dy_m)
            self._moved_point_ids.add(pid)
            moved += 1
        if moved > 0:
            self._total_disp_mm += disp_mm

        if suppress_conflicting and moved > 0:
            self._suppress_constraints_touching(seen)
        return moved

    def move_entity(
        self,
        entity: Any,
        dx_mm: float,
        dy_mm: float,
        *,
        suppress_conflicting: bool = False,
    ) -> int:
        """Translate a sketch entity (point, line, circle, arc) without running the solver."""
        pts = _collect_entity_points(entity)
        return self.move_points(pts, dx_mm, dy_mm, suppress_conflicting=suppress_conflicting)

    def _suppress_constraints_touching(self, point_ids: set[int]) -> None:
        """Temporarily remove constraints referencing moved points from active sketch list."""
        active_list = getattr(self._sketch, "_constraints", None)
        if not isinstance(active_list, list):
            return
        kept: list[Any] = []
        for idx, con in enumerate(self._original_constraints):
            if idx in self._suppressed_indices:
                continue
            refs: list[Any] = []
            for attr in ("lhs", "rhs"):
                val = getattr(con, attr, None)
                if val is not None:
                    refs.append(val)
            for ent in getattr(con, "entities", ()) or ():
                refs.append(ent)
            touches = False
            for ent in refs:
                if id(ent) in point_ids:
                    touches = True
                    break
                for sub_attr in ("start", "end", "center"):
                    sub = getattr(ent, sub_attr, None)
                    if sub is not None and id(sub) in point_ids:
                        touches = True
                        break
            if touches:
                self._suppressed_indices.add(idx)
            else:
                kept.append(con)
        active_list[:] = kept

    def override_dimension_temp(self, constraint_index: int, temp_value: Any) -> Any:
        """Temporarily override a dimensional constraint's value during drag."""
        self._ensure_active()
        if not (0 <= constraint_index < len(self._original_constraints)):
            raise IndexError(f"constraint_index {constraint_index} out of range")
        con = self._original_constraints[constraint_index]
        for attr in ("rhs", "value", "target", "_value_si"):
            if hasattr(con, attr) and getattr(con, attr) is not None:
                if constraint_index not in self._dim_overrides:
                    self._dim_overrides[constraint_index] = (attr, getattr(con, attr))
                setattr(con, attr, temp_value)
                return self._dim_overrides[constraint_index][1]
        raise TypeError(f"Constraint at index {constraint_index} does not expose an overridable value")

    def commit(self, *, restore_suppressed: bool = True) -> NoSolveMoveReport:
        """Keep dragged coordinates and optionally restore temporarily suppressed constraints."""
        self._ensure_active()
        if restore_suppressed:
            self._restore_constraints_and_dims()
        report = NoSolveMoveReport(
            action="committed",
            points_moved=len(self._moved_point_ids),
            total_displacement_mm=float(self._total_disp_mm),
            overridden_constraints=len(self._dim_overrides),
            suppressed_constraints=len(self._suppressed_indices),
        )
        self._active = False
        return report

    def rollback(self) -> NoSolveMoveReport:
        """Restore exact pre-drag coordinates and all overridden/suppressed constraints."""
        self._ensure_active()
        for pt, ox, oy in self._point_snapshot.values():
            _set_point_xy_si(pt, ox, oy)
        self._restore_constraints_and_dims()
        report = NoSolveMoveReport(
            action="rolled_back",
            points_moved=len(self._moved_point_ids),
            total_displacement_mm=float(self._total_disp_mm),
            overridden_constraints=len(self._dim_overrides),
            suppressed_constraints=len(self._suppressed_indices),
        )
        self._active = False
        return report

    def _restore_constraints_and_dims(self) -> None:
        for idx, (attr, orig_val) in self._dim_overrides.items():
            setattr(self._original_constraints[idx], attr, orig_val)
        active_list = getattr(self._sketch, "_constraints", None)
        if isinstance(active_list, list) and self._suppressed_indices:
            active_list[:] = list(self._original_constraints)
