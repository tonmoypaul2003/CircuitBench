"""Compatibility alias for circuitbench.spice_library."""
import sys
from circuitbench import spice_library as _module
sys.modules[__name__] = _module
