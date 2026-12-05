"""Compatibility entry point for circuitbench_gui.app."""
import sys
from circuitbench_gui import app as _module

if __name__ == "__main__":
    raise SystemExit(_module.main())

sys.modules[__name__] = _module
