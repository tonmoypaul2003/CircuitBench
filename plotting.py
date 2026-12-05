"""Compatibility entry point for circuitbench_gui.plotting."""
import sys
from circuitbench_gui import plotting as _module

sys.modules[__name__] = _module
