"""Route default application settings to an empty temporary INI file."""
import sys, tempfile, unittest
from pathlib import Path
from PyQt6 import QtCore
sys.path.insert(0, str(Path.cwd()))
original = QtCore.QSettings
with tempfile.TemporaryDirectory() as tmp:
    class Settings(original):
        def __init__(self, *args, **kwargs):
            if args == ("CircuitBench","CircuitBench"):
                args = (str(Path(tmp)/"desktop.ini"), original.Format.IniFormat)
            super().__init__(*args, **kwargs)
    QtCore.QSettings = Settings
    result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.discover("tests"))
    sys.exit(not result.wasSuccessful())
