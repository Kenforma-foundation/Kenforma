"""Master-Hull -> Manufacturable Sheet-Metal Panel Extractor (``kenforma.sheet_metal.from_hull``).

Implements Issue #70 Feature 1:
  - ``MasterHull.from_mesh(path_or_arrays, target_units="mm")``
  - ``hull.align_to_frame(wheelbase_x, track_y, floor_z=0)``
  - ``hull.split_panels(cut_curves=..., shutline_gap=3.0 * mm, hem_return=8.0 * mm)``
  - ``panels.fit_manufacturable(thickness=1.2 * mm, max_deviation_mm=1.5, allowed_processes=...)``
  - ``panels.export_step(path)`` and ``panels.export_dxf_pack(out_dir)``
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Sequence

from kenforma.sheet_metal.hull_curvature import (
    CurvatureField,
    HullMesh,
    align_mesh_to_frame,
    compute_discrete_curvature,
    load_hull_mesh,
    quantity_to_mm,
)
from kenforma.sheet_metal.hull_panel_export import (
    export_panels_dxf_pack,
    export_panels_glb,
    export_panels_step,
)
from kenforma.sheet_metal.hull_panel_fit import (
    ExtractedPanel,
    PanelFitMetrics,
    PanelFitReport,
    PanelSpec,
    fit_panel_manufacturable,
    split_hull_into_panels,
)

__all__ = [
    'ExtractedPanel',
    'MasterHull',
    'PanelFitMetrics',
    'PanelFitReport',
    'PanelSet',
    'PanelSpec',
]


class PanelSet:
    """Collection of trimmed exterior panels extracted from a ``MasterHull``."""

    def __init__(self, panels: Sequence[ExtractedPanel]) -> None:
        self._panels: list[ExtractedPanel] = list(panels)
        self._last_report: PanelFitReport | None = None

    @property
    def panels(self) -> tuple[ExtractedPanel, ...]:
        return tuple(self._panels)

    def __len__(self) -> int:
        return len(self._panels)

    def __iter__(self):
        return iter(self._panels)

    def get_panel(self, name: str) -> ExtractedPanel:
        for p in self._panels:
            if p.name == name:
                return p
        raise KeyError(f'Panel {name!r} not found in PanelSet')

    def fit_manufacturable(
        self,
        *,
        thickness: Any = 1.2,
        max_deviation_mm: float = 1.5,
        allowed_processes: Sequence[str] = ('press_brake', 'slip_roll', 'stamp'),
        build_occ: bool = False,
    ) -> PanelFitReport:
        """Fit manufacturable surfaces to every panel and audit deviation & DXF readiness."""
        thick_mm = quantity_to_mm(thickness)
        metrics = tuple(
            fit_panel_manufacturable(
                panel,
                thickness_mm=thick_mm,
                max_deviation_mm=float(max_deviation_mm),
                allowed_processes=allowed_processes,
                build_occ=build_occ,
            )
            for panel in self._panels
        )
        all_ok = all(m.within_tolerance for m in metrics)
        dxf_cnt = sum(1 for m in metrics if m.dxf_ready)
        report = PanelFitReport(
            thickness_mm=thick_mm,
            max_deviation_mm=float(max_deviation_mm),
            panels=metrics,
            all_within_tolerance=all_ok,
            dxf_ready_count=dxf_cnt,
        )
        self._last_report = report
        return report

    def export_step(self, path: str | Path) -> Path:
        """Export all fitted panels as a combined OCC STEP file."""
        return export_panels_step(self._panels, path)

    def export_glb(self, path: str | Path) -> Path:
        """Export all panels as a glTF 2.0 binary ``.glb`` with per-panel names & material tags."""
        return export_panels_glb(self._panels, path)

    def export_dxf_pack(self, out_dir: str | Path) -> dict[str, Path]:
        """Export CNC DXF flat patterns for all developable (press_brake & slip_roll) panels."""
        return export_panels_dxf_pack(self._panels, out_dir)

    def write_report_json(self, path: str | Path) -> Path:
        """Write the most recent ``PanelFitReport`` to a JSON file."""
        if self._last_report is None:
            self.fit_manufacturable()
        assert self._last_report is not None
        dest = Path(path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(self._last_report.to_dict(), indent=2), encoding='utf-8')
        return dest


class MasterHull:
    """Watertight styling master hull supporting alignment, curvature segmentation, and panel splitting."""

    def __init__(self, mesh: HullMesh) -> None:
        self._mesh = mesh
        self._curvature: CurvatureField | None = None

    @classmethod
    def from_mesh(
        cls,
        source: str | Path | tuple[Any, Any],
        *,
        target_units: str = 'mm',
        source_units: str | None = None,
        yup_to_zup: bool = False,
    ) -> MasterHull:
        """Load a master hull from ``.glb``, ``.stl``, ``.obj``, or ``(vertices, faces)``."""
        mesh = load_hull_mesh(
            source,
            target_units=target_units,
            source_units=source_units,
            yup_to_zup=yup_to_zup,
        )
        return cls(mesh)

    @property
    def mesh(self) -> HullMesh:
        return self._mesh

    def align_to_frame(
        self,
        wheelbase_x: Sequence[Any],
        track_y: Any,
        floor_z: Any = 0.0,
    ) -> MasterHull:
        """Align the hull to the vehicle coordinate frame and invalidate cached curvature."""
        align_mesh_to_frame(self._mesh, wheelbase_x=wheelbase_x, track_y=track_y, floor_z=floor_z)
        self._curvature = None
        return self

    def segment_curvature(
        self,
        *,
        eps_k: float = 1e-5,
        eps_h: float = 2e-3,
    ) -> CurvatureField:
        """Compute discrete Gaussian (K) and Mean (H) curvature segmentation."""
        self._curvature = compute_discrete_curvature(self._mesh, eps_k=eps_k, eps_h=eps_h)
        return self._curvature

    def split_panels(
        self,
        *,
        cut_curves: Any = None,
        shutline_gap: Any = 3.0,
        hem_return: Any = 8.0,
        eps_k: float = 1e-5,
        eps_h: float = 2e-3,
    ) -> PanelSet:
        """Split the master hull into trimmed manufacturable panels with inward hem flanges."""
        curv = self._curvature
        if curv is None or curv.eps_k != eps_k or curv.eps_h != eps_h:
            curv = self.segment_curvature(eps_k=eps_k, eps_h=eps_h)
        gap_mm = quantity_to_mm(shutline_gap)
        hem_mm = quantity_to_mm(hem_return)
        extracted = split_hull_into_panels(
            self._mesh,
            curv,
            cut_curves=cut_curves,
            shutline_gap_mm=gap_mm,
            hem_return_mm=hem_mm,
        )
        return PanelSet(extracted)
