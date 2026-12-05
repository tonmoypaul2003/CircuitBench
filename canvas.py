"""Compatibility entry point for circuitbench_gui.canvas."""
import sys
from circuitbench_gui import canvas as _module

sys.modules[__name__] = _module
