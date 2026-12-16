"""Real-part end-to-end measured benchmarks across Wave 1 + Wave 2 live hot paths.

Run with the OCC 8.0.1.2 environment:
    PYTHONPATH=. MPLCONFIGDIR=/tmp/mpl QT_QPA_PLATFORM=offscreen \
      python scripts/benchmark_real_parts.py [--markdown-out docs/performance-benchmarks.md]
"""

from __future__ import annotations

import argparse
import contextlib
from dataclasses import asdict, dataclass
import io
import json
from pathlib import Path
import platform
import sys
import tempfile
import time
from typing import Any

import numpy as np

REPO_ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class BenchmarkRow:
    """Single measured benchmark row."""

    category: str
    name: str
    cold_ms: float
    warm_ms: float | None = None
    speedup_x: float | None = None
    detail: str = ""


def _occ_version() -> str:
    try:
        import OCC

        return str(getattr(OCC, "VERSION", "unknown"))
    except Exception:
        return "unavailable"


def bench_solver_and_assembly() -> list[BenchmarkRow]:
    """Benchmark wired solver cluster_memo_cache + assembly sparse_se3 & spatial_hash."""
    from kenforma.assembly.spatial_hash_broadphase import spatial_hash_broadphase
    from kenforma.assembly.sparse_se3_solver import MateConstraintSE3, SE3Pose, solve_sparse_se3_mates
    from kenforma.sketch import Sketch
    from kenforma.solver.solver import ConstraintSolver
    from kenforma.units import mm

    rows: list[BenchmarkRow] = []

    sk = Sketch("bench_rect")
    a = sk.point(0.0 * mm, 0.0 * mm)
    b = sk.point(48.0 * mm, 1.5 * mm)
    c = sk.point(51.0 * mm, 29.0 * mm)
    d = sk.point(1.0 * mm, 31.0 * mm)
    l1, l2, l3, l4 = sk.line(a, b), sk.line(b, c), sk.line(c, d), sk.line(d, a)
    sk.constrain(
        sk.coincident(a, sk.origin),
        sk.horizontal(l1),
        sk.horizontal(l3),
        sk.vertical(l2),
        sk.vertical(l4),
        sk.length(l1) == 50.0 * mm,
        sk.length(l2) == 30.0 * mm,
    )
    solver = ConstraintSolver()
    t0 = time.perf_counter()
    r1 = solver.solve(sk)
    cold_ms = (time.perf_counter() - t0) * 1000.0
    t1 = time.perf_counter()
    r2 = solver.solve(sk)
    warm_ms = (time.perf_counter() - t1) * 1000.0
    spd = cold_ms / max(warm_ms, 1e-4)
    rows.append(
        BenchmarkRow(
            "Solver",
            "ConstraintSolver + cluster_memo_cache",
            cold_ms,
            warm_ms,
            spd,
            f"converged={r1.converged and r2.converged}",
        )
    )

    n_bodies = 40
    poses = [
        SE3Pose(
            rotation=np.eye(3, dtype=np.float64),
            translation=np.array([i * 10.0 + (0.2 if i > 0 else 0.0), 0.0, 0.0], dtype=np.float64),
        )
        for i in range(n_bodies)
    ]
    mates = [MateConstraintSE3(kind="ground", body1=0)] + [
        MateConstraintSE3(
            kind="coincident_point",
            body1=i,
            body2=i + 1,
            p1=(10.0, 0.0, 0.0),
            p2=(0.0, 0.0, 0.0),
        )
        for i in range(n_bodies - 1)
    ]
    t2 = time.perf_counter()
    se3_res = solve_sparse_se3_mates(poses, mates, tol=1e-9, max_iterations=30)
    se3_ms = (time.perf_counter() - t2) * 1000.0
    rows.append(
        BenchmarkRow(
            "Assembly",
            f"sparse_se3_solver ({n_bodies} bodies / {len(mates)} mates)",
            se3_ms,
            detail=f"iters={se3_res.iterations}, residual={se3_res.residual_norm:.2e}, converged={se3_res.converged}",
        )
    )

    rng = np.random.default_rng(154)
    centers = rng.uniform(0.0, 200.0, size=(2000, 3))
    lo = centers - 1.5
    hi = centers + 1.5
    t3 = time.perf_counter()
    sh_res = spatial_hash_broadphase(lo, hi, cell_size=6.0)
    sh_ms = (time.perf_counter() - t3) * 1000.0
    rows.append(
        BenchmarkRow(
            "Assembly",
            "spatial_hash_broadphase (2,000 AABBs)",
            sh_ms,
            detail=f"{len(sh_res.pairs)} candidate pairs",
        )
    )
    return rows


def bench_part_convenience_api() -> list[BenchmarkRow]:
    """Benchmark wired Part.* convenience methods on examples/filleted_block.kenforma."""
    from kenforma.runner import KenformaRunner

    res = KenformaRunner().run(str(REPO_ROOT / "examples/filleted_block.kenforma"))
    assert res.success and res.part is not None
    part = res.part
    rows: list[BenchmarkRow] = []

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for label, fn in (
            ("Part.export_glb", lambda: part.export_glb(root / "block.glb")),
            ("Part.export_3mf", lambda: part.export_3mf(root / "block.3mf")),
            ("Part.export_usda", lambda: part.export_usda(root / "block.usda")),
            ("Part.export_parasolid", lambda: part.export_parasolid(root / "block.x_t")),
            ("Part.analyze_dfm", lambda: part.analyze_dfm(use_occ=False)),
            ("Part.release_gate", lambda: part.release_gate(use_occ=False)),
        ):
            t0 = time.perf_counter()
            fn()
            dt = (time.perf_counter() - t0) * 1000.0
            rows.append(BenchmarkRow("Part API", label, dt, detail="filleted_block.kenforma"))
    return rows


def bench_cli_subcommands(include_occ: bool = True) -> list[BenchmarkRow]:
    """Benchmark wired kenforma export / analyze / diff CLI subcommands."""
    from kenforma.runner import main as cli_main

    part_a = str(REPO_ROOT / "examples/filleted_block.kenforma")
    part_b = str(REPO_ROOT / "examples/open_box.kenforma")
    rows: list[BenchmarkRow] = []

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        cmds: list[tuple[str, list[str]]] = [
            ("kenforma export --format glb", ["export", part_a, "--format", "glb", "--out", str(root / "a.glb")]),
            ("kenforma export --format 3mf", ["export", part_a, "--format", "3mf", "--out", str(root / "a.3mf")]),
            ("kenforma export --format usda", ["export", part_a, "--format", "usda", "--out", str(root / "a.usda")]),
            ("kenforma export --format parasolid", ["export", part_a, "--format", "parasolid", "--out", str(root / "a.x_t")]),
            ("kenforma analyze --mode dfm", ["analyze", part_a, "--mode", "dfm", "--json"]),
            ("kenforma analyze --mode bom", ["analyze", part_a, "--mode", "bom", "--json"]),
            ("kenforma analyze --mode release-gate", ["analyze", part_a, "--mode", "release-gate", "--json"]),
            ("kenforma diff (filleted_block vs open_box)", ["diff", part_a, part_b, "--json"]),
        ]
        if include_occ:
            cmds.insert(0, ("kenforma export --format step", ["export", part_a, "--format", "step", "--out", str(root / "a.step")]))

        for label, argv in cmds:
            buf_out = io.StringIO()
            buf_err = io.StringIO()
            old_argv = sys.argv
            sys.argv = ["kenforma", *argv]
            t0 = time.perf_counter()
            try:
                with contextlib.redirect_stdout(buf_out), contextlib.redirect_stderr(buf_err):
                    rc = cli_main()
            except SystemExit as exc:
                rc = exc.code if isinstance(exc.code, int) else 0
            finally:
                sys.argv = old_argv
            dt = (time.perf_counter() - t0) * 1000.0
            rows.append(BenchmarkRow("CLI", label, dt, detail=f"exit={rc}"))
    return rows


def bench_occ_build_and_drawing() -> list[BenchmarkRow]:
    """Benchmark real OCC B-Rep build + STEP export (cold vs warm) and parallel HLR drawing."""
    from kenforma.drawing import Drawing
    from kenforma.export import export_step
    from kenforma.export._step.evaluator import FeatureEvaluator
    from kenforma.geometry.incremental_tess_cache import IncrementalTessCache
    from kenforma.geometry.persistent_brep_cache import PersistentBRepDiskCache
    from kenforma.runner import KenformaRunner

    rows: list[BenchmarkRow] = []
    shipped = [
        "examples/first_hour.kenforma",
        "examples/filleted_block.kenforma",
        "examples/open_box.kenforma",
        "examples/castle_dice_tower.kenforma",
    ]
    runner = KenformaRunner()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        pcache = PersistentBRepDiskCache(root / "brep_cache")
        tcache = IncrementalTessCache()

        for rel in shipped:
            res = runner.run(str(REPO_ROOT / rel))
            if not res.success or res.part is None:
                continue
            part = res.part
            t0 = time.perf_counter()
            ev_cold = FeatureEvaluator(part, persistent_cache=pcache, tess_cache=tcache)
            ev_cold.evaluate()
            cold_ms = (time.perf_counter() - t0) * 1000.0

            t1 = time.perf_counter()
            ev_warm = FeatureEvaluator(part, persistent_cache=pcache, tess_cache=tcache)
            ev_warm.evaluate()
            warm_ms = (time.perf_counter() - t1) * 1000.0

            step_path = root / f"{Path(rel).stem}.step"
            step_warm_path = root / f"{Path(rel).stem}_warm.step"
            from kenforma.export.step import clear_step_output_cache

            clear_step_output_cache()
            t2 = time.perf_counter()
            step_res = export_step(part, str(step_path))
            step_cold_ms = (time.perf_counter() - t2) * 1000.0

            t2w = time.perf_counter()
            step_warm_res = export_step(part, str(step_warm_path))
            step_warm_ms = (time.perf_counter() - t2w) * 1000.0
            size_kb = step_path.stat().st_size / 1024.0 if step_path.exists() else 0.0

            rows.append(
                BenchmarkRow(
                    "OCC Build + Cache",
                    Path(rel).name,
                    cold_ms,
                    warm_ms,
                    cold_ms / max(warm_ms, 1e-4),
                    f"STEP {step_cold_ms:.1f} ms -> {step_warm_ms:.2f} ms ({size_kb:.1f} KB, ok={step_res.success and step_warm_res.success})",
                )
            )
            if Path(rel).name == "castle_dice_tower.kenforma":
                rows.append(
                    BenchmarkRow(
                        "OCC STEP Cache",
                        "castle_dice_tower.kenforma (STEP export)",
                        step_cold_ms,
                        step_warm_ms,
                        step_cold_ms / max(step_warm_ms, 1e-4),
                        f"{size_kb:.1f} KB STEP, ok={step_res.success and step_warm_res.success}",
                    )
                )

        # Real multi-view drawing parallel HLR + HLR visibility cache (cold vs warm)
        kendraw = REPO_ROOT / "drawings/bracket.kendraw"
        if kendraw.is_file():
            ns: dict[str, Any] = {"__file__": str(kendraw)}
            exec(compile(kendraw.read_text(encoding="utf-8"), str(kendraw), "exec"), ns)
            drawing = next((v for v in ns.values() if isinstance(v, Drawing)), None)
            if drawing is not None:
                svg_a = root / "bracket_cold.svg"
                svg_b = root / "bracket_warm.svg"
                t3 = time.perf_counter()
                drawing.export(str(svg_a), backend="svg")
                hlr_cold_ms = (time.perf_counter() - t3) * 1000.0

                t4 = time.perf_counter()
                drawing.export(str(svg_b), backend="svg")
                hlr_warm_ms = (time.perf_counter() - t4) * 1000.0
                rows.append(
                    BenchmarkRow(
                        "Drawing Parallel HLR",
                        "drawings/bracket.kendraw (SVG)",
                        hlr_cold_ms,
                        hlr_warm_ms,
                        hlr_cold_ms / max(hlr_warm_ms, 1e-4),
                        f"{svg_a.stat().st_size / 1024.0:.1f} KB SVG",
                    )
                )
    return rows


def _load_scale_helpers() -> Any:
    import importlib.util

    p = Path(__file__).resolve().parent / "_bench_scale_gpu.py"
    spec = importlib.util.spec_from_file_location("_bench_scale_gpu", p)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["_bench_scale_gpu"] = mod
    spec.loader.exec_module(mod)
    return mod


def run_all_benchmarks(*, include_occ: bool = True, include_scale: bool = True) -> dict[str, Any]:
    """Execute all real-part benchmarks and return structured metadata + rows."""
    scale_mod = _load_scale_helpers()
    rows: list[dict[str, Any]] = []
    if include_occ:
        rows.extend(asdict(r) for r in bench_occ_build_and_drawing())
        rows.extend(scale_mod.bench_occ_prefix_checkpoint_partial_rebuild())
    rows.extend(asdict(r) for r in bench_cli_subcommands(include_occ=include_occ))
    rows.extend(asdict(r) for r in bench_part_convenience_api())
    rows.extend(asdict(r) for r in bench_solver_and_assembly())
    rows.extend(scale_mod.bench_multiphysics_cli_and_part_api(REPO_ROOT))
    if include_scale:
        rows.extend(scale_mod.bench_scale_gpu_pipeline())
        rows.extend(scale_mod.bench_gpu_compute_kernels())
        rows.extend(scale_mod.bench_gpu_steady_state_kernels())
        rows.extend(scale_mod.bench_scale_assembly())
    return {
        "environment": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "processor": platform.processor() or platform.machine(),
            "accelerator": scale_mod.detect_accelerator_device(),
            "occ_version": _occ_version() if include_occ else "skipped",
        },
        "rows": rows,
    }


def render_markdown_report(data: dict[str, Any]) -> str:
    """Format measured benchmark data into a clean GitHub-flavored Markdown report."""
    env = data["environment"]
    lines = [
        "# Kenforma Real-Part End-to-End Performance Benchmarks",
        "",
        "Measured live on shipped `.kenforma` / `.kendraw` assets and 100k-1M GPU compute scale kernels (v0.5.0)",
        "(generated by `scripts/benchmark_real_parts.py` — zero synthetic/fabricated numbers).",
        "",
        "## Environment",
        "",
        f"- **Python:** `{env['python']}`",
        f"- **Platform:** `{env['platform']}`",
        f"- **CPU / Arch:** `{env['processor']}`",
        f"- **Accelerator / Compute Device:** `{env.get('accelerator', env['processor'])}`",
        f"- **OpenCASCADE (`pythonocc-core`):** `{env['occ_version']}`",
        "",
        "## Measured Results",
        "",
        "| Category | Benchmark | Cold (ms) | Warm (ms) | Speedup | Details |",
        "|---|---|---:|---:|---:|---|",
    ]
    for r in data["rows"]:
        warm = f"{r['warm_ms']:.2f}" if r["warm_ms"] is not None else "—"
        spd = f"{r['speedup_x']:.2f}x" if r["speedup_x"] is not None else "—"
        lines.append(
            f"| {r['category']} | `{r['name']}` | {r['cold_ms']:.2f} | {warm} | {spd} | {r['detail']} |"
        )
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run Kenforma real-part end-to-end benchmarks.")
    parser.add_argument("--no-occ", action="store_true", help="Skip OpenCASCADE benchmarks.")
    parser.add_argument("--markdown-out", type=Path, default=None, help="Write Markdown report to path.")
    parser.add_argument("--json-out", type=Path, default=None, help="Write JSON report to path.")
    args = parser.parse_args(argv)

    data = run_all_benchmarks(include_occ=not args.no_occ)
    md = render_markdown_report(data)
    if args.markdown_out is not None:
        args.markdown_out.parent.mkdir(parents=True, exist_ok=True)
        args.markdown_out.write_text(md, encoding="utf-8")
    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(data, indent=2), encoding="utf-8")
    sys.stdout.write(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
