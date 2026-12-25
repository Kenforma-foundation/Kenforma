from pathlib import Path
import re
from setuptools import setup, find_packages


def _read_version() -> str:
    init_py = Path(__file__).resolve().parent / 'kenforma' / '__init__.py'
    text = init_py.read_text(encoding='utf-8')
    match = re.search(r"^__version__\s*=\s*['\"]([^'\"]+)['\"]", text, re.MULTILINE)
    if match is None:
        raise RuntimeError(f'Unable to find __version__ in {init_py}')
    return match.group(1)


setup(
    name         = 'kenforma',
    version      = _read_version(),
    description  = 'GPU-native, text-driven parametric CAD',
    author       = 'Andrew Duggleby',
    author_email = 'hello@kenforma.org',
    packages     = find_packages(),
    # The auto-dim rubric scaffold is data, not code: `kenforma autodim
    # --init-rubric` reads it out of the installed package. Without this
    # it survives an editable install and vanishes from a wheel.
    #
    # The Y14.5 TikZ symbol library (D5.6) is the same shape of thing:
    # the LaTeX backend copies it next to a generated .tex, which
    # \inputs it by bare filename, so a released drawing and its macro
    # library travel together. A wheel without it produces .tex files
    # that cannot compile — and the failure would only show up at
    # release time, on someone else's machine.
    package_data = {
        'kenforma.ui': ['cursors/*.svg'],
        'kenforma.drawing.autodim': ['rubric_template.md'],
        'kenforma.drawing.backend': ['_tikz_y14_5.tex'],
        # Look-loop eval fixtures are data, not code: evaluate_look_loop
        # loads them from next to kenforma.ai._look_loop. Same shape as
        # the autodim rubric — an editable install sees the tree; a
        # wheel without this entry drops the JSON.
        'kenforma.ai': [
            'look_loop_fixtures/*.json',
            'cadena_gym_fixtures/*.json',
        ],
        # Bundled DejaVu Sans Regular/Bold so sk.text hashes are
        # portable and do not depend on whichever system face
        # happens to match first.
        'kenforma.sketch': ['fonts/*.ttf', 'fonts/LICENSE'],
        # Fastener catalogue part files are data: fastener_path() reads
        # them from next to kenforma.fasteners (#4488 NIT).
        'kenforma.fasteners': ['catalog/*.kenforma'],
    },
    python_requires = '>=3.12',
    install_requires = [
        'pint',
        'numpy',
        'sympy',
        'scipy',
        'threadpoolctl>=3.1.0',  # pin BLAS to one thread during DOF factorisation
        'reportlab>=4.0',   # PDF backend (Phase D3 Thread C)
        'ezdxf>=1.1,<2',    # DXF backend (Phase D6 item 3); U12 pins <2
    ],
    extras_require = {
        'export': [
            'pythonocc-core',   # STEP/IGES B-rep export (conda: conda-forge)
        ],
        'pid': [
            'networkx>=3.0',    # P&ID graph checks (python -m kenforma.pid)
            'PyYAML',           # tag register / connection model / interlocks
            'shapely>=2.0',     # multi-sheet layout checks and label placement geometry
            'fonttools',        # glyph ink boxes from the bundled DejaVu Sans
            'cairosvg',         # sheet SVG -> drawing-set PDF (needs system libcairo)
        ],
        'dexpi': [
            'pydexpi>=2.1,<3',  # DEXPI XML export (kenforma.pid.dexpi); AGPL-3.0
        ],
        'routing': [
            'networkx>=3.0',    # pipe routing graph (kenforma.routing.pid)
        ],
        'fem': [
            'gmsh',             # StudyMesh (OCC BRep → Gmsh 2.2 .msh)
        ],
        'gmsh': [
            'gmsh',             # alias of fem; pip install '.[gmsh]'
        ],
        'ui': [
            'PyQt6',
            'PyQt6-QScintilla',
            'PyOpenGL',
            'PyOpenGL_accelerate',
        ],
        'gpu': [
            'jax[cuda12]',      # GPU solver backend (install separately)
            'cupy-cuda12x',     # CUDA SDF kernel
            # Sequential-QP step for the sparse mate solver backend,
            # solve_assembly(backend='osqp'). Optional: backend='sparse'
            # gives the same sparse Jacobian using scipy alone, and is the
            # faster of the two — see
            # docs/phase-g1-sparse-mate-solver-design.md. Nothing else in
            # kenforma imports osqp, and the backend raises an ImportError
            # naming this extra when it is missing.
            'osqp>=0.6',
        ],
        'dev': [
            'pytest',
            'PyYAML',           # workflow pin tests parse ci.yml with yaml.safe_load
            'pytest-cov',
            'pytest-xdist',     # parallel pure-Python runs; stay at or below 4 workers on a shared machine
            'pytest-timeout>=2.2,<3',  # tested with 2.4.0. ci.yml does not install it; hardware.yml is disabled.
            'pytest-qt',        # qtbot for the rollback-camera display tests
            'hypothesis',       # property-based tests (test_assembly_properties.py, etc.)
            'black',
            'ruff',
            'mypy',
            'matplotlib',
        ],
    },
    entry_points = {
        'console_scripts': [
            'kenforma=kenforma.runner:main',
            'kenforma-ui=kenforma.ui:launch',
            'kenforma-dof-worker=kenforma.ui.dof_process:console_main',
        ],
    },
    classifiers = [
        'Development Status :: 2 - Pre-Alpha',
        'Intended Audience :: Science/Research',
        'Topic :: Scientific/Engineering :: Computer Aided Design',
        'Programming Language :: Python :: 3.12',
    ],
)
