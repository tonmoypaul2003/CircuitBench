"""Compatibility alias for circuitbench.waveforms."""
import sys
from circuitbench import waveforms as _module
sys.modules[__name__] = _module
