"""Compatibility entry point for circuitbench_gui.inspector."""
import sys
from circuitbench_gui import inspector as _module

sys.modules[__name__] = _module
