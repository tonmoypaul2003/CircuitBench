"""Compatibility entry point for circuitbench_gui.desktop_theme."""
import sys
from circuitbench_gui import desktop_theme as _module

sys.modules[__name__] = _module
