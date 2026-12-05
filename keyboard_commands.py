"""Compatibility entry point for circuitbench_gui.keyboard_commands."""
import sys
from circuitbench_gui import keyboard_commands as _module

sys.modules[__name__] = _module
