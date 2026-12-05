"""Compatibility entry point for circuitbench_gui.studies."""
import sys
from circuitbench_gui import studies as _module

sys.modules[__name__] = _module
