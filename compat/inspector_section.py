"""Compatibility entry point for circuitbench_gui.inspector_section."""
import sys
from circuitbench_gui import inspector_section as _module

sys.modules[__name__] = _module
