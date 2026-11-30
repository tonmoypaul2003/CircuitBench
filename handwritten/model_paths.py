"""Locate user-provided local models in source and packaged installations."""
from pathlib import Path
import sys


def model_directory():
    if getattr(sys,"frozen",False):
        directory=Path(sys.executable).resolve().parent
        adjacent=directory/"models"
        if directory.parent.name=="build" and not (adjacent/"best.onnx").is_file():
            return directory.parent.parent/"models"
        return adjacent
    return Path(__file__).resolve().parent.parent/"models"


MODELS=model_directory()
