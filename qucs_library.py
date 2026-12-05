"""Compatibility alias for circuitbench.qucs_library."""
import sys
from circuitbench import qucs_library as _module
sys.modules[__name__] = _module
