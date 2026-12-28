"""Flask entry point for the independent CircuitBench Vercel edition."""
from pathlib import Path
import sys

from flask import Flask, jsonify, request, send_from_directory

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from bridge import action

app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = 4_000_000
OPERATIONS = frozenset({
    "init", "example", "validate", "netlist", "edited_netlist", "waveform",
    "expression", "move", "edit_part", "profile", "place", "rotate", "import",
})


@app.post("/api/engine")
def engine():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or not isinstance(payload.get("op"), str):
        return jsonify(error="Send a JSON object with an operation."), 400
    if payload["op"] not in OPERATIONS:
        return jsonify(error="Unsupported CB-Engine operation."), 400
    try:
        return jsonify(action(payload))
    except (ValueError, TypeError, KeyError, IndexError, ArithmeticError, RecursionError) as error:
        return jsonify(error=str(error)), 400


@app.errorhandler(413)
def oversized(_error):
    return jsonify(error="Request exceeds 4 MB."), 413


@app.get("/")
@app.get("/<path:asset>")
def frontend(asset="index.html"):
    return send_from_directory(ROOT / "dist", asset)
