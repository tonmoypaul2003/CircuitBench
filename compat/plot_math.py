"""Compatibility alias for circuitbench.plot_math."""
import sys
from circuitbench import plot_math as _module
sys.modules[__name__] = _module
