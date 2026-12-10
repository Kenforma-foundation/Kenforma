# Third-party licence map

Kenforma's own grant is the split in [`LICENSE`](../LICENSE):
AGPL-3.0 for the geometry kernel, SDF renderer, and drawings engine
([`LICENSE.kernel`](../LICENSE.kernel)); Apache-2.0 for the format spec,
parser, CLI, conformance suite, and desktop application
([`LICENSE.desktop`](../LICENSE.desktop)). See
[`GOVERNANCE.md`](../GOVERNANCE.md). That split is not remapped here.

This file is the third-party inventory: every declared Python
dependency, the named lockfile roots (OCC, LibreDWG, GL, DejaVu),
vendored derived data, and the fonts / reference assets Kenforma
touches. The machine-readable copy is [`licence-map.json`](licence-map.json).
`tests/test_licence_map.py` fails when a `setup.py` requirement or a
named lockfile root is missing from the JSON, or when a linked entry
is not on the allow or closed-build lists.

No third-party file is edited. Nothing here is a relicensing.

**Usage** is one of `linked` (imported into a shipped component),
`vendored` (bytes in this tree), or `optional` (an extra, a conda
env, a subprocess, or a docs/test reference). Every `install_requires`
name is `linked`. Qt, pythonocc-core, and OCCT are `linked` because
the shipped desktop and export paths load them. The gate is by SPDX
allowlist for a *linked* id, not by the optional flag. An unknown
linked SPDX (CDDL, EPL-1.0, a custom `LicenseRef-*`) fails until
Foundation classifies it.

There is no pip lockfile. Coverage is `setup.py`
(`install_requires` and every extra) plus the named roots in the
two conda explicit locks. Transitive OS packages in those locks
(libgcc, openssl, tzdata, …) are out of scope unless listed.

## Desktop as distributed (Lead / Foundation)

Apache-2.0 desktop sources; the desktop as distributed is subject to GPL-3.0 (PyQt6) and AGPL-3.0 (kernel).

GPL-3.0 is compatible for the combined desktop artefact because it
already links the AGPL-3.0 kernel (GPL-3.0/AGPL-3.0 §13).

A closed commercial desktop build would need a PyQt commercial
licence or PySide6, and could not include the AGPL kernel beyond
code whose rights are held (the project uses DCO, not a CLA).

## Gate (when linked)

Classification is by SPDX allowlist, not by `optional`. A linked id
that is not on the deny, closed-build, or allow lists is denied.
Map entries must not use deprecated SPDX ids (`LGPL-3.0`, `GPL-3.0`,
bare `BSD`); those tokens are still accepted from installed metadata.

| Class | SPDX | Gate |
| --- | --- | --- |
| Deny | `GPL-2.0`, `GPL-2.0-only`, `SSPL-1.0`, proprietary (`LicenseRef-Proprietary`, `LicenseRef-NVIDIA-CUDA`), and any other linked SPDX not listed below | fail when linked |
| Allow, closed-build blocker | `GPL-3.0`, `GPL-3.0-only`, `GPL-3.0-or-later` | allow when linked; must set `closed_build_blocker` |
| Allow | listed LGPL, MIT, BSD, Apache-2.0, and the other ids in `allow_linked_spdx` | allow when linked |

## Runtime Python (`install_requires`)

| Name | SPDX | Usage | Source |
| --- | --- | --- | --- |
| pint | BSD-3-Clause | linked | [PyPI](https://pypi.org/project/Pint/) |
| numpy | BSD-3-Clause | linked | [PyPI](https://pypi.org/project/numpy/) |
| sympy | BSD-3-Clause | linked | [PyPI](https://pypi.org/project/sympy/) |
| scipy | BSD-3-Clause | linked | [PyPI](https://pypi.org/project/scipy/) |
| threadpoolctl | BSD-3-Clause | linked | [PyPI](https://pypi.org/project/threadpoolctl/) |
| reportlab | BSD-3-Clause | linked | [PyPI](https://pypi.org/project/reportlab/) |
| ezdxf | MIT | linked | [PyPI](https://pypi.org/project/ezdxf/) |

## Shipped UI (linked)

| Name | SPDX | Extra | Notes |
| --- | --- | --- | --- |
| PyQt6 | GPL-3.0-only | ui | PyPI 6.11.0 `License-Expression: GPL-3.0-only`. Linked. Closed-build blocker. |
| PyQt6-QScintilla | GPL-3.0-only | ui | PyPI 2.14.1 `GPL v3`. Linked. Closed-build blocker. |

## Shipped OCC / Qt (linked)

| Name | SPDX | Extra | Notes |
| --- | --- | --- | --- |
| pythonocc-core | LGPL-3.0-or-later | export | CMakeLists.txt is LGPL v3 or later. Linked. |
| occt | LGPL-2.1-only WITH OCCT-exception-1.0 | native | Loaded through pythonocc-core. Linked. |
| Qt | LGPL-3.0-only | native | Loaded through PyQt6. Linked. |

## Optional extras

| Name | SPDX | Extra | Notes |
| --- | --- | --- | --- |
| PyOpenGL | BSD-3-Clause | ui | |
| PyOpenGL_accelerate | BSD-3-Clause | ui | |
| jax | Apache-2.0 | gpu | `jax[cuda12]` |
| cupy-cuda12x | MIT | gpu | |
| osqp | Apache-2.0 | gpu | Optional mate-solver backend |
| gmsh | GPL-2.0-or-later | fem, gmsh | StudyMesh; not linked into the default desktop |
| networkx | BSD-3-Clause | pid, routing | P&ID graph checks; lazy import |
| shapely | BSD-3-Clause | pid | Multi-sheet P&ID checks and label placement; lazy import |
| fonttools | MIT | pid | P&ID glyph ink boxes; lazy import |
| cairosvg | LGPL-3.0-or-later | pid | P&ID sheet SVG to PDF; lazy import; needs system cairo |
| pydexpi | AGPL-3.0-only | dexpi | DEXPI XML export; lazy import, skips when absent |
| pytest | MIT | dev | |
| PyYAML | MIT | dev, pid | |
| pytest-cov | MIT | dev | |
| pytest-xdist | MIT | dev | |
| pytest-timeout | MIT | dev | |
| pytest-qt | MIT | dev | |
| hypothesis | MPL-2.0 | dev | Tests only |
| black | MIT | dev | |
| ruff | MIT | dev | |
| mypy | MIT | dev | |
| matplotlib | LicenseRef-Matplotlib | dev | PSF-based custom licence |

## Native, GL, fonts, converters

| Name | SPDX | Usage | How Kenforma uses it |
| --- | --- | --- | --- |
| libglvnd | MIT | optional | GLVND dispatch in the OCC lock |
| mesa-llvmpipe | MIT | optional | Software GL for headless tests |
| cairo | LGPL-2.1-only OR MPL-1.1 | optional | Native libcairo for cairosvg ([pid] extra) |
| font-ttf-dejavu-sans-mono | Bitstream-Vera | optional | System / conda font; TTF not bundled |
| dejavu-sans-advances | Bitstream-Vera | vendored | [`_dejavu_advances.py`](../kenforma/drawing/layout/_dejavu_advances.py) |
| dejavu-sans-ttf | Bitstream-Vera | vendored | [`DejaVuSans.ttf`](../kenforma/sketch/fonts/DejaVuSans.ttf) |
| libredwg | GPL-3.0-or-later | optional | CLI subprocess only |
| nvidia-cuda-runtime | LicenseRef-NVIDIA-CUDA | optional | Transitive GPU wheels; proprietary |
| drawing-references | mixed (see JSON) | optional | Docs corpus; not packaged |
| step-foreign-corpus | CC0-1.0 | optional | NIST MBE PMI test files |

## Other notes

`GOVERNANCE.md` names `geometry`, `gpu`, and `drawing` as AGPL and
does not name `kenforma/solver/`. G30 recorded that wording gap as a
later item. This file is the third-party inventory, not that remap.

LibreDWG stays a subprocess (not linked). NVIDIA CUDA stays a GPU
extra (proprietary; deny if it were linked). hypothesis and
matplotlib stay dev-only.

## How the test reads licences

`tests/test_licence_map.py` does not use the network. It reads
`setup.py`, the two lockfiles, this JSON, and — when a mapped
package is installed — `importlib.metadata`. Vendored paths are
checked on disk. Installed `License-Expression` values that look
like SPDX are classified when `usage` is `linked`; a messy
`License:` blob is ignored. A linked id that is not on the deny,
closed-build, or allow lists is denied.
