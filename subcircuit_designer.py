"""Compatibility entry point for circuitbench_gui.subcircuit_designer."""
import sys
from circuitbench_gui import subcircuit_designer as _module

sys.modules[__name__] = _module
