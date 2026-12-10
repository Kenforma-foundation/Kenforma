"""Tests for parallel multi-view HLR scheduler & fast mesh-silhouette projector."""

from __future__ import annotations

import threading
import numpy as np
import pytest

from kenforma.drawing.parallel_hlr import (
    HlrCancelledError,
    ProjectionViewSpec,
    project_mesh_draft_view,
    project_views_parallel,
)


def _unit_cube_mesh():
    verts = np.array(
        [
            [0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0],
            [0, 0, 1], [1, 0, 1], [1, 1, 1], [0, 1, 1],
        ],
        dtype=np.float64,
    )
    tris = np.array(
        [
            [0, 2, 1], [0, 3, 2],  # -Z
            [4, 5, 6], [4, 6, 7],  # +Z
            [0, 1, 5], [0, 5, 4],  # -Y
            [2, 3, 7], [2, 7, 6],  # +Y
            [0, 4, 7], [0, 7, 3],  # -X
            [1, 2, 6], [1, 6, 5],  # +X
        ],
        dtype=np.int32,
    )
    return verts, tris


def test_cube_orthographic_and_isometric_draft_projection() -> None:
    verts, tris = _unit_cube_mesh()
    front = project_mesh_draft_view(verts, tris, ProjectionViewSpec("Front", (0.0, 0.0, 1.0)))
    assert front.view_name == "Front"
    assert front.silhouette_count == 4
    assert len(front.edges) == 4
    assert front.bbox_2d[2] - front.bbox_2d[0] == pytest.approx(1.0)
    assert front.bbox_2d[3] - front.bbox_2d[1] == pytest.approx(1.0)

    iso = project_mesh_draft_view(verts, tris, ProjectionViewSpec("Iso", (1.0, 1.0, 1.0)))
    assert iso.silhouette_count == 6
    assert iso.crease_count == 3
    assert len(iso.edges) == 9


def test_parallel_multi_view_scheduler_preserves_order() -> None:
    verts, tris = _unit_cube_mesh()
    views = [
        ProjectionViewSpec("Front", (0.0, 0.0, 1.0)),
        ProjectionViewSpec("Right", (1.0, 0.0, 0.0)),
        ProjectionViewSpec("Top", (0.0, 1.0, 0.0)),
        ProjectionViewSpec("Iso", (1.0, 1.0, 1.0)),
    ]
    def _proj(spec: ProjectionViewSpec):
        return project_mesh_draft_view(verts, tris, spec)

    batch = project_views_parallel(views, _proj, max_workers=4)
    assert [v.view_name for v in batch.views] == ["Front", "Right", "Top", "Iso"]
    assert batch.worker_count == 4
    assert batch.total_edges == 4 + 4 + 4 + 9


def test_parallel_hlr_cancellation_raises() -> None:
    verts, tris = _unit_cube_mesh()
    ev = threading.Event()
    ev.set()
    views = [ProjectionViewSpec("Front", (0.0, 0.0, 1.0))]

    def _proj(spec: ProjectionViewSpec):
        return project_mesh_draft_view(verts, tris, spec)

    with pytest.raises(HlrCancelledError):
        project_views_parallel(views, _proj, cancel_event=ev)
