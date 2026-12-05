"""Compatibility entry point for circuitbench_gui.device_symbols."""
import sys
from circuitbench_gui import device_symbols as _module

sys.modules[__name__] = _module
