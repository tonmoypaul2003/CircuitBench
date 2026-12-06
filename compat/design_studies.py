"""Compatibility entry point for circuitbench_gui.design_studies."""
import sys
from circuitbench_gui import design_studies as _module

sys.modules[__name__] = _module
