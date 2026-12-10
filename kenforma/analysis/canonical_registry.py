"""Canonical Engineering Engine Registry & Deduplication Facade (Sprint 100).

Authoritative single-source discovery catalog mapping canonical engineering
domains (rotordynamics, 5-axis swarf, LCA, acoustics, HV busbar, bolted flange,
hydraulic manifold, datum-shift tolerance, cam-follower, ERP BOM, AS9102 FAIR,
design-review pack, FMEA/FTA, cleanroom HVAC, nozzle cooling, hexapod,
composite delamination, aeroelastic flutter, EBM, wire EDM, SMC molding,
GD&T/weld SVG, sparse solvers, GPU Hi-Z, incremental tessellation, parallel HLR,
and perf suite v2) to their latest authoritative module + callable with alias
and legacy-module deduplication resolution.

Zero OCC, PyQt6, or OpenGL imports at module load (all callables lazy-loaded).
"""

from __future__ import annotations

from dataclasses import dataclass
import importlib
from typing import Any, Callable, Dict, List, Optional, Tuple


@dataclass(frozen=True)
class EngineEntry:
    canonical_name: str
    discipline: str
    module_path: str
    entrypoint: str
    summary: str
    aliases: Tuple[str, ...] = ()
    legacy_modules: Tuple[str, ...] = ()
    requires_occ: bool = False


CANONICAL_ENGINES: Tuple[EngineEntry, ...] = (
    EngineEntry(
        "rotordynamics_campbell",
        "physics",
        "kenforma.physics.rotordynamics_campbell",
        "analyze_rotordynamics_campbell",
        "Jeffcott rotor Campbell diagram, forward/backward whirl critical speeds & ISO 1940 balance",
        aliases=("rotordynamics", "campbell", "whirl"),
    ),
    EngineEntry(
        "acoustics_muffler",
        "physics",
        "kenforma.physics.acoustics_muffler",
        "analyze_muffler_system",
        "4-pole transfer-matrix expansion chamber, Helmholtz resonator & concentric perforated muffler TL",
        aliases=("muffler", "acoustics", "transmission_loss"),
    ),
    EngineEntry(
        "rocket_nozzle_cooling",
        "physics",
        "kenforma.physics.rocket_nozzle_cooling",
        "analyze_rocket_nozzle_cooling",
        "Isentropic nozzle flow, Bartz heat-transfer & regenerative coolant channel solver",
        aliases=("nozzle_cooling", "bartz", "rocket_cooling"),
    ),
    EngineEntry(
        "aeroelastic_flutter",
        "physics",
        "kenforma.physics.aeroelastic_flutter",
        "analyze_aeroelastic_flutter",
        "Wing divergence, binary bending-torsion flutter & control-reversal margin solver",
        aliases=("flutter", "aeroelasticity"),
    ),
    EngineEntry(
        "bolted_flange_gasket",
        "fem",
        "kenforma.fem.bolted_flange_gasket",
        "analyze_bolted_flange_gasket",
        "ASME PCC-1 / EN 1591 bolted flange gasket seating, bolt preload & hydrostatic end-force check",
        aliases=("bolted_flange", "gasket", "flange_seating"),
    ),
    EngineEntry(
        "composite_delamination",
        "fem",
        "kenforma.fem.composite_delamination",
        "analyze_composite_delamination",
        "Benzeggagh-Kenane mixed-mode interlaminar fracture, free-edge onset & CAI damage tolerance",
        aliases=("delamination", "composite_cai", "bk_fracture"),
    ),
    EngineEntry(
        "five_axis_swarf",
        "cam",
        "kenforma.cam.five_axis_swarf",
        "plan_five_axis_swarf",
        "5-axis ruled-surface flank/swarf milling kinematics, scallop height & gouge clearance",
        aliases=("swarf", "5axis_swarf", "flank_milling"),
    ),
    EngineEntry(
        "wire_edm_process",
        "cam",
        "kenforma.cam.wire_edm_process",
        "plan_wire_edm_process",
        "Multi-pass Wire EDM rough/skim offset planner, UV taper & wire-breakage risk",
        aliases=("wire_edm", "edm"),
    ),
    EngineEntry(
        "ebm_thermal",
        "additive",
        "kenforma.additive.ebm_thermal",
        "analyze_ebm_thermal",
        "Electron-Beam Melting preheat window, melt-pool geometry & powder-smoke charge index",
        aliases=("ebm", "electron_beam_melting"),
    ),
    EngineEntry(
        "compression_molding",
        "mold",
        "kenforma.mold.compression_molding",
        "analyze_compression_molding",
        "SMC/BMC compression molding squeeze-flow press tonnage, cure kinetics & warpage risk",
        aliases=("smc_molding", "compression_mold"),
    ),
    EngineEntry(
        "hv_busbar",
        "routing",
        "kenforma.routing.hv_busbar",
        "analyze_hv_busbar",
        "EV/HV copper/aluminum busbar ampacity, skin/proximity AC loss, short-circuit force & IEC 60664 clearance",
        aliases=("busbar", "busbar_ampacity"),
    ),
    EngineEntry(
        "cleanroom_hvac",
        "routing",
        "kenforma.routing.cleanroom_hvac",
        "evaluate_cleanroom_hvac",
        "ISO 14644 cleanroom ACH sizing, Darcy-Weisbach duct friction, pressure cascade & EN 13779 SFP",
        aliases=("cleanroom", "hvac_cleanroom"),
        legacy_modules=("kenforma.routing.cleanroom_hvac_fan",),
    ),
    EngineEntry(
        "datum_shift_mmc",
        "tolerance",
        "kenforma.tolerance.datum_shift_mmc",
        "analyze_datum_shift_mmc",
        "ASME Y14.5 MMC/LMC bonus tolerance & datum shift stack-up with Monte Carlo yield",
        aliases=("datum_shift", "mmc_bonus"),
    ),
    EngineEntry(
        "hydraulic_manifold",
        "toolbox",
        "kenforma.toolbox.hydraulic_manifold",
        "analyze_hydraulic_manifold",
        "Hydraulic manifold gallery velocity, orifice/valve pressure drop, heat rejection & wall thickness",
        aliases=("manifold", "hydraulics"),
    ),
    EngineEntry(
        "cam_follower",
        "toolbox",
        "kenforma.toolbox.cam_follower",
        "analyze_cam_follower",
        "Cam motion laws (cycloidal/3-4-5/SHM), pressure angle, undercut, jump speed & Hertz contact life",
        aliases=("cam", "cam_mechanism"),
    ),
    EngineEntry(
        "hexapod_kinematics",
        "assembly",
        "kenforma.assembly.hexapod_kinematics",
        "solve_hexapod_ik",
        "6-DOF Stewart-Gough hexapod inverse kinematics, Jacobian manipulability & actuator loads",
        aliases=("hexapod", "stewart_platform"),
    ),
    EngineEntry(
        "sparse_se3_solver",
        "assembly",
        "kenforma.assembly.sparse_se3_solver",
        "solve_sparse_se3_mates",
        "Block-sparse Lie-algebra SE(3) assembly mate solver with active-set limits for 500+ mates",
        aliases=("se3_mates", "sparse_mates"),
    ),
    EngineEntry(
        "sparse_lm_solver",
        "solver",
        "kenforma.solver.sparse_lm_solver",
        "solve_sparse_sketch_lm",
        "CSC sparse-Jacobian Levenberg-Marquardt 2D sketch solver with drag warm-start for 1,000+ constraints",
        aliases=("sparse_sketch", "lm_sketch"),
    ),
    EngineEntry(
        "lifecycle_lca",
        "plm",
        "kenforma.plm.lifecycle_lca",
        "evaluate_lifecycle_lca",
        "ISO 14040 embodied carbon LCA (A1-A3/A4/C/D), EoL disassembly grading & EU CBAM sensitivity",
        aliases=("lca", "embodied_carbon", "cbam"),
        legacy_modules=("kenforma.plm.embodied_carbon_lca",),
    ),
    EngineEntry(
        "fmea_fta",
        "plm",
        "kenforma.plm.fmea_fta",
        "analyze_design_fmea",
        "AIAG-VDA Design FMEA (RPN + Action Priority) & MOCUS minimal cut-set Fault Tree Analysis",
        aliases=("fmea", "fta", "dfmea"),
        legacy_modules=("kenforma.plm.fmea_fault_tree",),
    ),
    EngineEntry(
        "gdt_frame_svg",
        "drawing",
        "kenforma.drawing.gdt_frame_svg",
        "render_fcf_svg",
        "ASME Y14.5-2018 single/composite Feature Control Frame & datum target vector SVG generator",
        aliases=("fcf_svg", "gdt_svg"),
    ),
    EngineEntry(
        "weld_symbol_svg",
        "drawing",
        "kenforma.drawing.weld_symbol_svg",
        "build_weld_map_svg",
        "AWS A2.4 / ISO 2553 weld symbol callout & multi-joint weld map SVG generator",
        aliases=("weld_svg", "weld_symbols"),
    ),
    EngineEntry(
        "parallel_hlr",
        "drawing",
        "kenforma.drawing.parallel_hlr",
        "project_views_parallel",
        "Parallel multi-view HLR scheduler & vectorized mesh-silhouette draft projector",
        aliases=("hlr_parallel", "draft_projector"),
    ),
    EngineEntry(
        "erp_bom_exporter",
        "export",
        "kenforma.export.erp_bom_exporter",
        "rollup_erp_bom",
        "Multi-level indented ERP BOM rollup (cost, mass, critical path) & CSV/JSON/XML export",
        aliases=("erp_bom", "bom_rollup"),
    ),
    EngineEntry(
        "as9102_fair_export",
        "export",
        "kenforma.export.as9102_fair_export",
        "evaluate_fair_package",
        "AS9102 Rev C First Article Inspection Report (Forms 1/2/3) & CoC dossier with SHA-256 seal",
        aliases=("as9102", "fair", "qa_certificate"),
    ),
    EngineEntry(
        "design_review_pack",
        "export",
        "kenforma.export.design_review_pack",
        "build_design_review_pack",
        "Automated PDR/CDR/PRR design-review sign-off dossier aggregating BOM, FAIR, FMEA & LCA",
        aliases=("design_review", "pdr_cdr_prr"),
    ),
    EngineEntry(
        "hiz_mdi_culler",
        "gpu",
        "kenforma.gpu.hiz_mdi_culler",
        "cull_and_compact_instances",
        "Vectorized frustum + Hi-Z depth-pyramid occlusion culler & MDI command-buffer compactor",
        aliases=("hiz_cull", "mdi_culler"),
    ),
    EngineEntry(
        "incremental_tess_cache",
        "geometry",
        "kenforma.geometry.incremental_tess_cache",
        "compute_face_content_hash",
        "Per-face B-Rep content-hash & TNP incremental tessellation LRU cache",
        aliases=("tess_cache", "incremental_tess"),
    ),
    EngineEntry(
        "perf_suite_v2",
        "analysis",
        "kenforma.analysis.perf_suite_v2",
        "run_perf_suite_v2",
        "Deterministic Performance Regression Benchmark Suite v2 across all 5 Track C pillars",
        aliases=("perf_suite", "perf_benchmarks"),
    ),
)


class CanonicalEngineRegistry:
    """Lookup, alias/legacy deduplication & lazy-loader for canonical Kenforma engines."""

    def __init__(self, entries: Tuple[EngineEntry, ...] = CANONICAL_ENGINES) -> None:
        self._entries: Dict[str, EngineEntry] = {}
        self._lookup: Dict[str, str] = {}
        for entry in entries:
            key = entry.canonical_name.lower()
            if key in self._entries:
                raise ValueError(f"Duplicate canonical engine name {entry.canonical_name!r}")
            self._entries[key] = entry
            self._lookup[key] = key
            self._lookup[entry.module_path.lower()] = key
            for alias in entry.aliases:
                al = alias.lower()
                if al in self._lookup and self._lookup[al] != key:
                    raise ValueError(f"Alias collision {alias!r} between {self._lookup[al]!r} and {key!r}")
                self._lookup[al] = key
            for legacy in entry.legacy_modules:
                self._lookup[legacy.lower()] = key

    def resolve(self, name_or_alias: str) -> EngineEntry:
        norm = name_or_alias.strip().lower()
        if norm not in self._lookup:
            raise KeyError(f"Unknown canonical engine, alias, or legacy module {name_or_alias!r}")
        return self._entries[self._lookup[norm]]

    def load_callable(self, name_or_alias: str) -> Callable[..., Any]:
        entry = self.resolve(name_or_alias)
        mod = importlib.import_module(entry.module_path)
        fn = getattr(mod, entry.entrypoint, None)
        if not callable(fn):
            raise AttributeError(f"Entrypoint {entry.entrypoint!r} not callable on {entry.module_path!r}")
        return fn

    def list_domains(self, discipline: Optional[str] = None) -> Tuple[EngineEntry, ...]:
        if discipline is None:
            return tuple(self._entries.values())
        disc = discipline.strip().lower()
        return tuple(e for e in self._entries.values() if e.discipline.lower() == disc)

    def list_disciplines(self) -> Tuple[str, ...]:
        return tuple(sorted({e.discipline for e in self._entries.values()}))

    def search(self, query: str) -> Tuple[EngineEntry, ...]:
        q = query.strip().lower()
        if not q:
            return tuple(self._entries.values())
        hits: List[EngineEntry] = []
        for e in self._entries.values():
            haystack = " ".join((e.canonical_name, e.discipline, e.module_path, e.summary, " ".join(e.aliases))).lower()
            if q in haystack:
                hits.append(e)
        return tuple(hits)

    def audit_registry(self) -> Dict[str, Any]:
        resolved = 0
        failures: List[str] = []
        for entry in self._entries.values():
            try:
                self.load_callable(entry.canonical_name)
                resolved += 1
            except Exception as exc:
                failures.append(f"{entry.canonical_name}: {exc}")
        return {
            "total_engines": len(self._entries),
            "resolved": resolved,
            "failures": failures,
            "disciplines": list(self.list_disciplines()),
            "ok": len(failures) == 0,
        }

    def to_catalog_dict(self) -> Dict[str, Any]:
        return {
            "schema": "kenforma.canonical_engine_registry.v1",
            "total_engines": len(self._entries),
            "disciplines": list(self.list_disciplines()),
            "engines": [
                {
                    "canonical_name": e.canonical_name,
                    "discipline": e.discipline,
                    "module_path": e.module_path,
                    "entrypoint": e.entrypoint,
                    "aliases": list(e.aliases),
                    "legacy_modules": list(e.legacy_modules),
                    "requires_occ": e.requires_occ,
                }
                for e in self._entries.values()
            ],
        }


CANONICAL_REGISTRY = CanonicalEngineRegistry()


def resolve_engine(name_or_alias: str) -> EngineEntry:
    return CANONICAL_REGISTRY.resolve(name_or_alias)


def load_engine_callable(name_or_alias: str) -> Callable[..., Any]:
    return CANONICAL_REGISTRY.load_callable(name_or_alias)


def list_canonical_engines(discipline: Optional[str] = None) -> Tuple[EngineEntry, ...]:
    return CANONICAL_REGISTRY.list_domains(discipline=discipline)
