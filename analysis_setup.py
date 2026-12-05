"""Compatibility entry point for circuitbench_gui.analysis_setup."""
import sys
from circuitbench_gui import analysis_setup as _module

sys.modules[__name__] = _module
