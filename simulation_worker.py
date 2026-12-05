"""Compatibility entry point for circuitbench_gui.simulation_worker."""
import sys
from circuitbench_gui import simulation_worker as _module

sys.modules[__name__] = _module
