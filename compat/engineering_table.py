"""Compatibility entry point for circuitbench_gui.engineering_table."""
import sys
from circuitbench_gui import engineering_table as _module

sys.modules[__name__] = _module
