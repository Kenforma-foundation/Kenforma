"""
kenforma.ui
===========
Qt6 user interface for Kenforma.

Structure
---------
app         — KenformaApplication (QApplication subclass, theme, fonts)
mainwindow  — KenformaMainWindow (main window, dock layout)
editor      — KenformaEditor (QScintilla DSL editor with syntax highlighting)
viewport    — KenformaViewport (QOpenGLWidget, SDF raymarcher placeholder)
statusbar   — KenformaStatusBar (DOF, solve time, classification badge)
jarvis_panel — JARVIS dock: offline named tools / look-loop (no live LLM)

Entry point
-----------
    python -m kenforma.ui          # launches the GUI
    kenforma-ui                    # installed console script (setup.py)
"""

def launch():
    """Launch the Kenforma GUI."""
    from kenforma.ui.dof_process import maybe_run_worker
    maybe_run_worker()
    try:
        from kenforma.tools.clash_subprocess import enable_frozen_workers
        enable_frozen_workers()
        from kenforma.ui.app import KenformaApplication
        import sys
        app = KenformaApplication(sys.argv)
        app.exec()
    except ImportError as e:
        print("Kenforma UI requires PyQt6: pip install PyQt6 PyQt6-QScintilla")
        print(f"  {e}")
        raise SystemExit(1)
