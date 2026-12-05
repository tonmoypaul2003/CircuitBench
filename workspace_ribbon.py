"""Compatibility entry point for circuitbench_gui.workspace_ribbon."""
import sys
from circuitbench_gui import workspace_ribbon as _module

sys.modules[__name__] = _module
