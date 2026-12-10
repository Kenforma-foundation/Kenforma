"""
tests/test_gpu.py
=================
Tests for kenforma.gpu — GPU backend stubs.

All tests are designed to pass on CPU-only machines.
GPU-specific tests are skipped if CUDA is not available.
"""

import sys
import types

import numpy as np
import pytest

from kenforma.gpu import DeviceInfo, get_device_info, gpu_available
from kenforma.gpu.utils import require_gpu
from kenforma.gpu.sdf import (
    SDFGrid, SDFResult, KernelEvaluator,
    sdf_box, sdf_sphere, sdf_cylinder,
    sdf_union, sdf_subtract, sdf_intersect, sdf_smooth_union,
)
from kenforma.gpu.raymarcher import Camera, RenderConfig, RenderResult, SDFRaymarcher
from kenforma.gpu.solver import GPUSolverBackend, GPUSolverInfo


_MISSING = object()


def _install_fake_cupy(
    monkeypatch,
    *,
    attributes,
    compute_capability=_MISSING,
    device_error=None,
    runtime_version=12090,
):
    """Put a CuPy stand-in in sys.modules so get_device_info() never touches a GPU."""

    class FakeDevice:
        def __init__(self, _index):
            if device_error is not None:
                raise device_error
            self.attributes = attributes
            self.mem_info = (0, 8 * 1024 ** 3)
            if compute_capability is not _MISSING:
                self.compute_capability = compute_capability

    class FakeRuntime:
        @staticmethod
        def getDeviceProperties(_index):
            return {'name': b'NVIDIA GeForce RTX 5070 Laptop GPU'}

        @staticmethod
        def driverGetVersion():
            return 12090

    if runtime_version is not _MISSING:
        FakeRuntime.runtimeGetVersion = staticmethod(lambda: runtime_version)

    cupy = types.ModuleType('cupy')
    cupy.cuda = types.SimpleNamespace(Device=FakeDevice, runtime=FakeRuntime)
    monkeypatch.setitem(sys.modules, 'cupy', cupy)

    # The JAX-only fallback must not find a real GPU on a laptop CI host.
    jax = types.ModuleType('jax')

    def _no_gpu(_kind='gpu'):
        raise RuntimeError('no GPU in fixture')

    jax.devices = _no_gpu
    monkeypatch.setitem(sys.modules, 'jax', jax)


# ── DeviceInfo / utils ────────────────────────────────────────────────────────

class TestDeviceInfo:

    def test_get_device_info_returns_device_info(self):
        info = get_device_info()
        assert isinstance(info, DeviceInfo)

    def test_device_info_has_backend(self):
        info = get_device_info()
        assert info.backend in ('cpu', 'cuda')

    def test_gpu_available_returns_bool(self):
        assert isinstance(gpu_available(), bool)

    def test_device_info_str(self):
        info = get_device_info()
        s = str(info)
        assert isinstance(s, str)
        assert len(s) > 0

    def test_device_info_warnings_are_list(self):
        info = get_device_info()
        assert isinstance(info.warnings, list)

    def test_require_gpu_raises_without_gpu(self):
        if gpu_available():
            pytest.skip("GPU available — not testing CPU fallback")
        with pytest.raises(RuntimeError, match='CUDA GPU is required'):
            require_gpu()

    @pytest.mark.gpu
    def test_require_gpu_returns_info_with_gpu(self):
        if not gpu_available():
            pytest.skip("No GPU — cannot test require_gpu success path")
        info = require_gpu()
        assert info.available is True

    def test_cpu_device_not_available(self):
        """On most CI machines there's no GPU."""
        info = get_device_info()
        if not info.available:
            assert info.name == 'CPU (no GPU detected)'
            assert info.total_memory_gb == 0.0
            assert info.backend == 'cpu'

    def test_cupy14_compute_capability_string(self, monkeypatch):
        """CuPy 14: empty attributes + compute_capability '120' → (12, 0)."""
        _install_fake_cupy(monkeypatch, attributes={}, compute_capability='120')
        info = get_device_info()
        assert info.available is True
        assert info.compute_capability == (12, 0)
        assert info.cuda_version == '12.9'
        assert info.backend == 'cuda'

    def test_cupy14_missing_capability_falls_back(self, monkeypatch):
        """Empty attributes and no compute_capability → CPU fallback, no raise."""
        _install_fake_cupy(monkeypatch, attributes={})
        info = get_device_info()
        assert info.available is False
        assert info.backend == 'cpu'
        assert info.warnings
        assert any('GPU probe failed' in w for w in info.warnings)

    def test_garbage_compute_capability_falls_back(self, monkeypatch):
        """Malformed compute_capability string → CPU fallback, no raise."""
        _install_fake_cupy(monkeypatch, attributes={}, compute_capability='garbage')
        info = get_device_info()
        assert info.available is False
        assert info.backend == 'cpu'
        assert info.warnings
        assert any('GPU probe failed' in w for w in info.warnings)

    def test_legacy_attributes_compute_capability(self, monkeypatch):
        """Older CuPy: ComputeCapabilityMajor/Minor still give the tuple."""
        _install_fake_cupy(
            monkeypatch,
            attributes={
                'ComputeCapabilityMajor': 8,
                'ComputeCapabilityMinor': 9,
            },
        )
        info = get_device_info()
        assert info.available is True
        assert info.compute_capability == (8, 9)
        assert info.cuda_version == '12.9'
        assert info.backend == 'cuda'

    def test_device_probe_field_pins(self, monkeypatch):
        """Happy-path DeviceInfo fields from the fake CuPy probe, including cuda_ver."""
        _install_fake_cupy(monkeypatch, attributes={}, compute_capability='120')
        info = get_device_info()
        assert info.available is True
        assert info.name == 'NVIDIA GeForce RTX 5070 Laptop GPU'
        assert info.cuda_version == '12.9'
        assert info.driver_version == '12090'
        assert info.total_memory_gb == 8.0
        assert info.compute_capability == (12, 0)
        assert info.jax_available is False
        assert info.cupy_available is True
        assert info.backend == 'cuda'

    def test_missing_cuda_version_is_unknown(self, monkeypatch):
        """No runtimeGetVersion → cuda_version 'unknown'; the rest of the probe still succeeds."""
        _install_fake_cupy(
            monkeypatch,
            attributes={},
            compute_capability='120',
            runtime_version=_MISSING,
        )
        info = get_device_info()
        assert info.available is True
        assert info.cuda_version == 'unknown'
        assert info.backend == 'cuda'

    def test_int_compute_capability_falls_back(self, monkeypatch):
        """A3 / #3348: compute_capability=120 (int) → TypeError → CPU fallback."""
        _install_fake_cupy(monkeypatch, attributes={}, compute_capability=120)
        info = get_device_info()
        assert info.available is False
        assert info.backend == 'cpu'
        assert info.warnings
        assert any('GPU probe failed' in w for w in info.warnings)

    def test_compute_capability_string_precedes_legacy_attrs(self, monkeypatch):
        """N1 / #3348: string path wins when both sources are present ('86' + attrs 8/9)."""
        _install_fake_cupy(
            monkeypatch,
            attributes={
                'ComputeCapabilityMajor': 8,
                'ComputeCapabilityMinor': 9,
            },
            compute_capability='86',
        )
        info = get_device_info()
        assert info.available is True
        assert info.compute_capability == (8, 6)
        assert info.backend == 'cuda'

    @pytest.mark.parametrize(
        'err',
        [
            RuntimeError('CUDA runtime broken'),
            OSError('CUDA libraries cannot load'),
            AttributeError('Device.attributes missing'),
        ],
        ids=['RuntimeError', 'OSError', 'AttributeError'],
    )
    def test_cupy_probe_exception_falls_back(self, monkeypatch, err):
        """N4b / #3348: RuntimeError, OSError and AttributeError → CPU fallback."""
        _install_fake_cupy(monkeypatch, attributes={}, device_error=err)
        info = get_device_info()
        assert info.available is False
        assert info.backend == 'cpu'
        assert info.warnings
        assert any('GPU probe failed' in w for w in info.warnings)


# ── SDFGrid ───────────────────────────────────────────────────────────────────

class TestSDFGrid:

    def test_default_grid(self):
        g = SDFGrid()
        assert g.resolution == (64, 64, 64)
        assert g.n_cells == 64**3

    def test_custom_grid(self):
        g = SDFGrid(origin=(0, 0, 0), extent=(1, 1, 1), resolution=(32, 32, 32))
        assert g.n_cells == 32**3

    def test_cell_size(self):
        g = SDFGrid(extent=(1.0, 2.0, 4.0), resolution=(10, 20, 40))
        cs = g.cell_size
        assert abs(cs[0] - 0.1) < 1e-9
        assert abs(cs[1] - 0.1) < 1e-9
        assert abs(cs[2] - 0.1) < 1e-9

    def test_sample_points_shape(self):
        g = SDFGrid(resolution=(4, 5, 6))
        pts = g.sample_points()
        assert pts.shape == (4, 5, 6, 3)
        assert pts.dtype == np.float32

    def test_sample_points_range(self):
        g = SDFGrid(origin=(0.0, 0.0, 0.0), extent=(1.0, 1.0, 1.0),
                    resolution=(10, 10, 10))
        pts = g.sample_points()
        assert pts[..., 0].min() >= 0.0
        assert pts[..., 0].max() <= 1.0


# ── SDF primitives ────────────────────────────────────────────────────────────

class TestSDFPrimitives:

    def _pts(self, n=8):
        """Random 3D test points."""
        rng = np.random.default_rng(42)
        return rng.uniform(-1, 1, (n, 3)).astype(np.float32)

    def test_sphere_origin_is_negative_r(self):
        p = np.array([[0.0, 0.0, 0.0]], dtype=np.float32)
        d = sdf_sphere(p, r=0.5)
        assert abs(d[0] - (-0.5)) < 1e-6

    def test_sphere_outside(self):
        p = np.array([[1.0, 0.0, 0.0]], dtype=np.float32)
        d = sdf_sphere(p, r=0.5)
        assert d[0] > 0

    def test_sphere_surface(self):
        p = np.array([[0.5, 0.0, 0.0]], dtype=np.float32)
        d = sdf_sphere(p, r=0.5)
        assert abs(d[0]) < 1e-5

    def test_box_inside(self):
        p = np.array([[0.0, 0.0, 0.0]], dtype=np.float32)
        d = sdf_box(p, half=np.array([0.5, 0.5, 0.5]))
        assert d[0] < 0

    def test_box_outside(self):
        p = np.array([[1.0, 0.0, 0.0]], dtype=np.float32)
        d = sdf_box(p, half=np.array([0.5, 0.5, 0.5]))
        assert d[0] > 0

    def test_cylinder_inside(self):
        p = np.array([[0.0, 0.0, 0.0]], dtype=np.float32)
        d = sdf_cylinder(p, r=0.5, h=1.0)
        assert d[0] < 0

    def test_union_is_min(self):
        a = np.array([1.0, -0.5, 0.3], dtype=np.float32)
        b = np.array([0.5,  0.5, 0.1], dtype=np.float32)
        u = sdf_union(a, b)
        assert np.allclose(u, np.minimum(a, b))

    def test_subtract_is_max_neg(self):
        a = np.array([1.0, -0.5, 0.3], dtype=np.float32)
        b = np.array([0.5,  0.5, 0.1], dtype=np.float32)
        s = sdf_subtract(a, b)
        assert np.allclose(s, np.maximum(a, -b))

    def test_intersect_is_max(self):
        a = np.array([1.0, -0.5, 0.3], dtype=np.float32)
        b = np.array([0.5,  0.5, 0.1], dtype=np.float32)
        i = sdf_intersect(a, b)
        assert np.allclose(i, np.maximum(a, b))

    def test_smooth_union_between_min_and_max(self):
        a = np.array([0.5], dtype=np.float32)
        b = np.array([0.5], dtype=np.float32)
        s = sdf_smooth_union(a, b, k=0.2)
        # Smooth union of equal values should be <= min(a,b)
        assert s[0] <= 0.5 + 1e-6

    def test_smooth_union_k0_approaches_union(self):
        """As k → 0, smooth_union approaches regular union."""
        a = np.array([0.8, -0.2], dtype=np.float32)
        b = np.array([0.3,  0.5], dtype=np.float32)
        s = sdf_smooth_union(a, b, k=1e-6)
        u = sdf_union(a, b)
        assert np.allclose(s, u, atol=1e-3)

    def test_primitives_vectorized(self):
        """Primitives should work on (N, 3) arrays."""
        pts = self._pts(100)
        d = sdf_sphere(pts, r=0.5)
        assert d.shape == (100,)
        d2 = sdf_box(pts, np.array([0.5, 0.5, 0.5]))
        assert d2.shape == (100,)


# ── KernelEvaluator ───────────────────────────────────────────────────────────

class TestKernelEvaluator:

    @pytest.fixture
    def evaluator(self):
        from kenforma.units import UnitSystem
        from kenforma.color import ColorRegistry
        from kenforma.part import Part

        units = UnitSystem('inch', 'degree')
        reg   = ColorRegistry()
        part  = Part(name='eval_test', units=units, registry=reg)
        return KernelEvaluator(part, use_gpu=False)

    def test_evaluate_returns_sdf_result(self, evaluator):
        grid   = SDFGrid(resolution=(8, 8, 8))
        result = evaluator.evaluate(grid)
        assert isinstance(result, SDFResult)

    def test_sdf_result_shape(self, evaluator):
        grid   = SDFGrid(resolution=(4, 5, 6))
        result = evaluator.evaluate(grid)
        assert result.values.shape == (4, 5, 6)

    def test_sdf_result_dtype_float32(self, evaluator):
        result = evaluator.evaluate(SDFGrid(resolution=(4, 4, 4)))
        assert result.values.dtype == np.float32

    def test_sdf_result_device_cpu(self, evaluator):
        result = evaluator.evaluate(SDFGrid(resolution=(4, 4, 4)))
        assert result.device == 'cpu'

    def test_eval_time_positive(self, evaluator):
        result = evaluator.evaluate(SDFGrid(resolution=(4, 4, 4)))
        assert result.eval_time_ms >= 0.0

    def test_default_grid_used_when_none(self, evaluator):
        result = evaluator.evaluate()
        assert result.grid.resolution == (64, 64, 64)

    def test_gradients_none_by_default(self, evaluator):
        result = evaluator.evaluate(SDFGrid(resolution=(4, 4, 4)))
        assert result.gradients is None

    def test_gradients_computed_when_requested(self):
        from kenforma.units import UnitSystem
        from kenforma.color import ColorRegistry
        from kenforma.part import Part

        units    = UnitSystem('mm', 'degree')
        reg      = ColorRegistry()
        part     = Part(name='grad_test', units=units, registry=reg)
        evaluator = KernelEvaluator(part, use_gpu=False, compute_gradients=True)
        result   = evaluator.evaluate(SDFGrid(resolution=(4, 4, 4)))
        assert result.gradients is not None
        assert result.gradients.shape == (4, 4, 4, 3)

    def test_placeholder_sdf_all_large_positive(self, evaluator):
        """Round 1 stub SDF returns large positive values (empty space)."""
        result = evaluator.evaluate(SDFGrid(resolution=(4, 4, 4)))
        assert (result.values > 0).all()


# ── SDFRaymarcher ─────────────────────────────────────────────────────────────

class TestSDFRaymarcher:

    @pytest.fixture
    def raymarcher(self):
        from kenforma.units import UnitSystem
        from kenforma.color import ColorRegistry
        from kenforma.part import Part

        units    = UnitSystem('inch', 'degree')
        reg      = ColorRegistry()
        part     = Part(name='render_test', units=units, registry=reg)
        evaluator = KernelEvaluator(part, use_gpu=False)
        return SDFRaymarcher(evaluator, RenderConfig(width=64, height=64,
                                                      use_gpu=False))

    def test_render_returns_render_result(self, raymarcher):
        result = raymarcher.render()
        assert isinstance(result, RenderResult)

    def test_render_image_shape(self, raymarcher):
        result = raymarcher.render()
        assert result.image.shape == (64, 64, 4)

    def test_render_image_dtype_uint8(self, raymarcher):
        result = raymarcher.render()
        assert result.image.dtype == np.uint8

    def test_render_image_values_valid(self, raymarcher):
        result = raymarcher.render()
        assert result.image.min() >= 0
        assert result.image.max() <= 255

    def test_render_time_positive(self, raymarcher):
        result = raymarcher.render()
        assert result.render_time_ms >= 0.0

    def test_render_device_cpu(self, raymarcher):
        result = raymarcher.render()
        assert result.device == 'cpu'

    def test_render_n_rays(self, raymarcher):
        result = raymarcher.render()
        assert result.n_rays == 64 * 64


# ── Camera ────────────────────────────────────────────────────────────────────

class TestCamera:

    def test_default_camera(self):
        cam = Camera()
        assert cam.fov_deg == 45.0
        assert cam.near    == 0.001
        assert cam.far     == 100.0

    def test_view_matrix_shape(self):
        cam = Camera()
        M   = cam.view_matrix()
        assert M.shape == (4, 4)
        assert M.dtype == np.float32

    def test_view_matrix_identity_like(self):
        """Position at origin, target along -Z, up Y → standard camera."""
        cam = Camera(
            position = np.array([0.0, 0.0, 1.0]),
            target   = np.array([0.0, 0.0, 0.0]),
            up       = np.array([0.0, 1.0, 0.0]),
        )
        M = cam.view_matrix()
        assert M.shape == (4, 4)


# ── GPUSolverBackend ──────────────────────────────────────────────────────────

class TestGPUSolverBackend:

    def test_init(self):
        backend = GPUSolverBackend()
        assert isinstance(backend, GPUSolverBackend)

    def test_available_is_bool(self):
        backend = GPUSolverBackend()
        assert isinstance(backend.available, bool)

    def test_info_is_gpu_solver_info(self):
        backend = GPUSolverBackend()
        assert isinstance(backend.info, GPUSolverInfo)

    def test_solve_falls_back_to_cpu_without_gpu(self):
        """Without GPU, solve() falls back to scipy CPU solver gracefully."""
        from kenforma.units import UnitSystem
        from kenforma.color import ColorRegistry
        from kenforma.sketch import Sketch, SketchPlane

        backend = GPUSolverBackend()
        units  = UnitSystem('mm', 'degree')
        reg    = ColorRegistry()
        sketch = Sketch(plane=SketchPlane.XY, units=units, registry=reg)
        # solve() should always succeed — raises only on bad sketch, not missing GPU
        result = backend.solve(sketch)
        assert result is not None
