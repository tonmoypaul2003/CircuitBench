"""Compatibility alias for circuitbench.model."""
import sys
from circuitbench import model as _module
sys.modules[__name__] = _module
