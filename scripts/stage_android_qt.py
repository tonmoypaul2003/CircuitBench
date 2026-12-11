"""Stage the shared CircuitBench workspace for Qt for Python on Android."""

from argparse import ArgumentParser
import io
from pathlib import Path
import shutil
import tokenize

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = ("circuitbench", "circuitbench_gui", "handwritten")
PYTHON_RENAMES = {
    "PyQt6": "PySide6",
    "pyqtSignal": "Signal",
    "pyqtSlot": "Slot",
    "pyqtProperty": "Property",
}
RESOURCES = (
    "circuitbench_gui/CircuitBench.qss",
    "handwritten/web_canvas.html",
    "runtime/CircuitBench.ico",
    "LICENSE",
)


def translate(source):
    """Adapt binding identifiers while leaving strings and comments intact."""
    tokens = tokenize.generate_tokens(io.StringIO(source).readline)
    return tokenize.untokenize([
        token._replace(string=PYTHON_RENAMES.get(token.string, token.string))
        if token.type == tokenize.NAME else token for token in tokens
    ])


def stage(destination):
    destination.mkdir(parents=True)
    for package in PACKAGES:
        for source in sorted((ROOT / package).rglob("*.py")):
            relative = source.relative_to(ROOT)
            target = destination / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            content = translate(source.read_text(encoding="utf-8-sig"))
            compile(content, str(relative), "exec")
            target.write_text(content, encoding="utf-8", newline="\n")
    for relative in RESOURCES:
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / relative, target)
    shutil.copytree(ROOT / "runtime/models", destination / "runtime/models")
    (destination / "main.py").write_text(
        '"""Qt for Python deployment entry point."""\n\n'
        'from circuitbench_gui.app import main\n\n'
        'if __name__ == "__main__":\n    raise SystemExit(main())\n',
        encoding="utf-8", newline="\n",
    )


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("destination", nargs="?", type=Path, default=ROOT / "build/android/qt-port")
    args = parser.parse_args()
    destination = args.destination.resolve()
    if destination.exists():
        parser.error(f"Choose an unused staging directory: {destination}")
    stage(destination)
    print(destination)


if __name__ == "__main__":
    main()
