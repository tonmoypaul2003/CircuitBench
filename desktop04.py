"""Compatibility entry point for circuitbench_gui.desktop04."""
import sys
from circuitbench_gui import desktop04 as _module

sys.modules[__name__] = _module
