"""Generate and query the first-party CircuitBench source index."""

import argparse
import ast
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
ARCH = ROOT / "docs/architecture"
INDEX = ARCH / "file-index.json"
TREE = ARCH / "FILE-TREE.md"
OWNERS = ARCH / "feature-ownership.json"
PACKAGES = {
    "circuitbench": "Headless API, electrical models, simulation and results",
    "circuitbench_gui": "Qt application, construction, rendering and presentation",
    "handwritten": "Optional recognition, drawing inputs and schematic reconstruction",
    "circuitbench_extensions": "Optional extensions",
    "compat": "Legacy import and launch compatibility",
    "packages": "Distribution packaging",
    "tests": "Verification",
    "examples": "Runnable examples",
    "scripts": "Developer tools",
}
SUFFIXES = {".py", ".ps1", ".toml", ".qss", ".html", ".v", ".sv", ".cwb"}


def sources():
    listed = subprocess.check_output(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=ROOT
    ).decode("utf-8").split("\0")
    return sorted({name for name in listed if name and Path(name).suffix in SUFFIXES
                   and ("/" not in name or name.split("/")[0] in PACKAGES)
                   and (ROOT / name).is_file()})


def python_module(name):
    return name.removesuffix(".py").removesuffix("/__init__").replace("/", ".")


def symbols(nodes, parent=""):
    for node in nodes:
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            name = f"{parent}.{node.name}" if parent else node.name
            kind = "class" if isinstance(node, ast.ClassDef) else "method" if parent else "function"
            yield {"name": name, "kind": kind, "line_start": node.lineno, "line_end": node.end_lineno}
            if isinstance(node, ast.ClassDef):
                yield from symbols(node.body, name)


def internal_imports(tree, name, modules):
    package = python_module(name)
    if not name.endswith("/__init__.py"):
        package = package.rpartition(".")[0]
    imports = set()
    for item in ast.walk(tree):
        if isinstance(item, ast.Import):
            imports.update(entry.name for entry in item.names)
        elif isinstance(item, ast.ImportFrom):
            base = item.module or ""
            if item.level:
                try:
                    base = importlib.util.resolve_name("." * item.level + base, package)
                except ImportError:
                    continue
            imports.add(base)
            imports.update(f"{base}.{entry.name}" for entry in item.names)
    return sorted({modules[module] for module in imports if module in modules} - {name})


def build():
    names = sources()
    modules = {python_module(name): name for name in names if name.endswith(".py")}
    files = {}
    fingerprint = sha256()
    owners = json.loads(OWNERS.read_text(encoding="utf-8"))
    for name in names:
        source = (ROOT / name).read_text(encoding="utf-8-sig")
        fingerprint.update((name + "\0" + source + "\0").encode())
        package = name.split("/")[0] if "/" in name else "root"
        record = files[name] = {
            "package": package, "subsystem": Path(name).stem,
            "responsibility": Path(name).stem.replace("_", " ").replace("-", " "),
            "symbols": [], "imports": [], "consumers": [], "tests": [],
        }
        if name.endswith(".py"):
            tree = ast.parse(source, filename=name)
            doc = ast.get_docstring(tree)
            if doc:
                record["responsibility"] = doc.splitlines()[0]
            record["symbols"] = list(symbols(tree.body))
            record["imports"] = internal_imports(tree, name, modules)
    for name, record in files.items():
        for dependency in record["imports"]:
            files[dependency]["consumers"].append(name)
            if name.startswith("tests/"):
                files[dependency]["tests"].append(name)
    for feature, entry in owners.items():
        primary = entry["primary_file"]
        for path in [primary, *entry["related_files"], *entry["tests"]]:
            if path not in files or path in entry["tests"] and not path.startswith("tests/"):
                raise ValueError(f"{feature}: invalid file reference {path}")
        if entry["primary_symbol"] not in {item["name"] for item in files[primary]["symbols"]}:
            raise ValueError(f"{feature}: missing symbol {entry['primary_symbol']}")
        files[primary]["tests"] = sorted(set(files[primary]["tests"]) | set(entry["tests"]))
    return {"schema_version": 1, "source_fingerprint": fingerprint.hexdigest(),
            "packages": PACKAGES, "files": files, "features": owners}


def markdown(index):
    lines = [
        "# File tree and function navigation", "",
        "CB-GUI builds and renders schematics, then calls the headless CircuitBench API.",
        "The engine compiles snapshots and runs ngspice, native digital logic, or Icarus.",
        "The desktop invokes optional handwriting recognition and applies its schematic draft.",
        "The current project model still stores electrical and graphical state together.",
        "Bundled solver and model assets live under runtime/ and models/.", "",
        "Run the navigation utility with --query before opening implementation files.",
        "Use --file, --symbol, and --impact to inspect a narrower set of references.",
        "The JSON index includes qualified symbols and source ranges. Static imports do not",
        "capture dynamic calls. Feature ownership and associated tests are curated.", "",
        "## Feature ownership", "",
    ]
    for name, entry in index["features"].items():
        path = entry["primary_file"]
        lines.append(f"- **{name}** — [{path}](../../{path}) · `{entry['primary_symbol']}`")
    lines.extend(["", "## First-party files", ""])
    for package in ("root", *PACKAGES):
        members = [(path, details) for path, details in index["files"].items()
                   if details["package"] == package]
        if members:
            lines.extend([f"### {package}", "", PACKAGES.get(package, "Repository entry points"), ""])
            for path, details in members:
                lines.append(f"- [{path}](../../{path}) — {details['responsibility']}")
            lines.append("")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true")
    for flag in ("query", "file", "symbol", "impact"):
        mode.add_argument("--" + flag)
    args = parser.parse_args()
    if args.query or args.file or args.symbol or args.impact:
        index = json.loads(INDEX.read_text(encoding="utf-8"))
        files = index["files"]
        if args.file or args.impact:
            path = (args.file or args.impact).replace(chr(92), "/")
            if path not in files:
                parser.error(f"File not indexed: {path}")
            record = files[path]
            result = {key: record[key] for key in ("imports", "consumers", "tests")} if args.impact else record
        elif args.symbol:
            result = [{"file": path, **symbol} for path, record in files.items()
                      for symbol in record["symbols"] if symbol["name"] == args.symbol]
        else:
            words = args.query.lower().replace("-", " ").split()
            candidates = [(sum(word in (name + json.dumps(entry)).lower() for word in words), name, entry)
                          for name, entry in index["features"].items()]
            result = [{"feature": name, **entry} for score, name, entry in sorted(
                candidates, key=lambda row: (-row[0], row[1]))[:8] if score]
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return
    try:
        index = build()
    except (SyntaxError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    outputs = {INDEX: json.dumps(index, ensure_ascii=False, indent=2) + "\n", TREE: markdown(index)}
    if args.check:
        stale = [path.name for path, content in outputs.items()
                 if not path.is_file() or path.read_text(encoding="utf-8") != content]
        if stale:
            parser.exit(1, "Regenerate stale navigation files: " + ", ".join(stale) + "\n")
    else:
        for path, content in outputs.items():
            path.write_text(content, encoding="utf-8", newline="\n")
    print(f"{len(index['files'])} files, {sum(len(file['symbols']) for file in index['files'].values())} symbols, "
          f"{len(index['features'])} features")


if __name__ == "__main__":
    main()
