"""Wave 51 PR 3/3: regression & LOC ratchet tests for GL monolith decomposition.

Verifies that:
- ``kenforma/ui/gl/viewport.py`` stays below 6,500 LOC (extracted into
  ``_ViewportBrickMixin`` and ``_ViewportCameraMixin``).
- ``kenforma/ui/gl/compiler.py`` stays below 5,500 LOC (extracted into
  ``_CompilerRoundingMixin`` and ``_CompilerAssemblyMixin``).
- Host classes include their extracted mixins in MRO with zero duplicate
  member definitions across host/mixins.
- Every extracted mixin and host module imports cleanly in a fresh Python
  process with zero circular-import errors.
- ``GlslSdfCompiler`` produces deterministic, valid GLSL on representative
  example parts including filleted/chamfered geometry.
"""

from __future__ import annotations

import importlib
import os
import subprocess
import sys
from pathlib import Path

import pytest

from kenforma.runner import KenformaRunner
from kenforma.ui.gl._compiler_assembly_mixin import _CompilerAssemblyMixin
from kenforma.ui.gl._compiler_rounding_mixin import _CompilerRoundingMixin
from kenforma.ui.gl._viewport_brick_mixin import _ViewportBrickMixin
from kenforma.ui.gl._viewport_camera_mixin import _ViewportCameraMixin
from kenforma.ui.gl.compiler import GlslSdfCompiler

REPO_ROOT = Path(__file__).resolve().parent.parent

_DUNDER_SKIP = frozenset({
    "__module__",
    "__dict__",
    "__weakref__",
    "__doc__",
    "__annotations__",
    "__firstlineno__",
    "__static_attributes__",
})


def _class_own_members(cls: type) -> set[str]:
    return set(cls.__dict__.keys()) - _DUNDER_SKIP


def test_viewport_and_compiler_loc_ceilings() -> None:
    """Viewport (< 6,500 LOC) and compiler (< 5,500 LOC) stay under Wave 51 targets."""
    viewport_path = REPO_ROOT / "kenforma/ui/gl/viewport.py"
    compiler_path = REPO_ROOT / "kenforma/ui/gl/compiler.py"

    viewport_loc = len(viewport_path.read_text(encoding="utf-8").splitlines())
    compiler_loc = len(compiler_path.read_text(encoding="utf-8").splitlines())

    assert viewport_loc < 6_500, f"viewport.py is {viewport_loc} LOC (must be < 6,500)"
    assert compiler_loc < 5_500, f"compiler.py is {compiler_loc} LOC (must be < 5,500)"

    for rel in (
        "kenforma/ui/gl/_viewport_brick_mixin.py",
        "kenforma/ui/gl/_viewport_camera_mixin.py",
        "kenforma/ui/gl/_compiler_rounding_mixin.py",
        "kenforma/ui/gl/_compiler_assembly_mixin.py",
    ):
        mixin_path = REPO_ROOT / rel
        assert mixin_path.is_file(), f"Missing extracted mixin module: {rel}"
        assert len(mixin_path.read_text(encoding="utf-8").splitlines()) > 100


def test_compiler_mro_and_disjoint_members() -> None:
    """GlslSdfCompiler inherits both mixins with zero duplicate member definitions."""
    assert issubclass(GlslSdfCompiler, _CompilerRoundingMixin)
    assert issubclass(GlslSdfCompiler, _CompilerAssemblyMixin)

    host_members = _class_own_members(GlslSdfCompiler)
    rounding_members = _class_own_members(_CompilerRoundingMixin)
    assembly_members = _class_own_members(_CompilerAssemblyMixin)

    assert len(rounding_members) >= 40
    assert len(assembly_members) >= 40
    assert (rounding_members & assembly_members) == set()
    assert (host_members & rounding_members) == set()
    assert (host_members & assembly_members) == set()


def test_viewport_mro_and_disjoint_members() -> None:
    """KenformaGLViewport inherits both mixins with zero duplicate member definitions."""
    vp_mod = importlib.import_module("kenforma.ui.gl.viewport")
    vp_cls = getattr(vp_mod, "KenformaGLViewport")

    assert issubclass(vp_cls, _ViewportBrickMixin)
    assert issubclass(vp_cls, _ViewportCameraMixin)

    host_members = _class_own_members(vp_cls)
    brick_members = _class_own_members(_ViewportBrickMixin)
    camera_members = _class_own_members(_ViewportCameraMixin)

    assert len(brick_members) >= 40
    assert len(camera_members) >= 40
    assert (brick_members & camera_members) == set()
    assert (host_members & brick_members) == set()
    assert (host_members & camera_members) == set()


@pytest.mark.parametrize(
    "module_name",
    [
        "kenforma.ui.gl._compiler_rounding_mixin",
        "kenforma.ui.gl._compiler_assembly_mixin",
        "kenforma.ui.gl.compiler",
        "kenforma.ui.gl._viewport_brick_mixin",
        "kenforma.ui.gl._viewport_camera_mixin",
        "kenforma.ui.gl.viewport",
    ],
)
def test_no_circular_imports_on_fresh_import(module_name: str) -> None:
    """Each split module imports cleanly in a fresh Python interpreter."""
    env = dict(os.environ)
    env["QT_QPA_PLATFORM"] = "offscreen"
    env["PYTHONPATH"] = str(REPO_ROOT)
    proc = subprocess.run(
        [sys.executable, "-c", f"import {module_name}"],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert proc.returncode == 0, (
        f"Importing {module_name} failed (rc={proc.returncode}):\n"
        f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"
    )


@pytest.mark.parametrize(
    "example_rel",
    [
        "examples/first_hour.kenforma",
        "examples/filleted_block.kenforma",
        "examples/open_box.kenforma",
    ],
)
def test_compiler_glsl_output_deterministic(example_rel: str) -> None:
    """GlslSdfCompiler emits identical, valid GLSL across fresh compiler instances."""
    runner = KenformaRunner()
    res = runner.run(str(REPO_ROOT / example_rel))
    assert res.success and res.part is not None, f"{example_rel} failed to build"

    glsl_a = GlslSdfCompiler().compile(res.part)
    glsl_b = GlslSdfCompiler().compile(res.part)

    assert isinstance(glsl_a, str) and len(glsl_a) > 200
    assert "float sdf_scene(vec3 p)" in glsl_a
    assert glsl_a == glsl_b
