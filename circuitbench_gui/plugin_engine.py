"""Local plugin installation and lazy loading for the desktop edition."""

from dataclasses import dataclass
from hashlib import sha256
import importlib.util
import json
from pathlib import Path, PurePosixPath
import re
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4
from zipfile import ZipFile

API_VERSION = 1
MAX_BYTES = 32 * 1024 * 1024
TOKEN = re.compile(r"[a-z][a-z0-9_-]{0,63}")
FILE_COMPONENT = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*")
RESERVED = re.compile(r'(?:CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9])(?:\.|$)', re.IGNORECASE)
IDENTIFIER = re.compile(r"[a-zA-Z_][a-zA-Z_0-9]*")


@dataclass(frozen=True)
class Plugin:
    identifier: str
    name: str
    version: str
    commands: tuple[tuple[str, str], ...]
    ribbon: tuple[str, ...] = ()
    settings: tuple[tuple[str, str, bool], ...] = ()

    @classmethod
    def read(cls, data):
        raw = json.loads(data)
        if not isinstance(raw, dict) or type(raw.get("api")) is not int or raw["api"] != API_VERSION:
            raise ValueError(f"Plugin must target GUI plugin API {API_VERSION}.")
        identifier, name, version = (raw.get(key) for key in ("id", "name", "version"))
        if not isinstance(identifier, str) or not TOKEN.fullmatch(identifier):
            raise ValueError("Plugin id must contain lowercase letters, digits, hyphens or underscores.")
        if any(not isinstance(value, str) or not value.strip() or len(value) > 80
               for value in (name, version)):
            raise ValueError("Plugin name and version are required.")
        commands = raw.get("commands")
        if not isinstance(commands, dict) or not 1 <= len(commands) <= 30:
            raise ValueError("Declare between one and thirty commands.")
        if any(not label.strip() or len(label) > 80 or not isinstance(handler, str)
               or not IDENTIFIER.fullmatch(handler) for label, handler in commands.items()):
            raise ValueError("Commands must map display labels to Python functions.")
        ribbon = raw.get("ribbon", [])
        if (not isinstance(ribbon, list) or len(ribbon) > 8
                or any(not isinstance(label, str) or label not in commands for label in ribbon)
                or len(set(ribbon)) != len(ribbon)):
            raise ValueError("Ribbon entries must name up to eight distinct declared commands.")
        raw_settings = raw.get("settings", {})
        if not isinstance(raw_settings, dict) or len(raw_settings) > 20:
            raise ValueError("A plugin can declare up to twenty boolean settings.")
        settings = []
        for key, field in raw_settings.items():
            if not TOKEN.fullmatch(key) or not isinstance(field, dict):
                raise ValueError("Invalid plugin settings key or descriptor.")
            label, default = field.get("label"), field.get("default")
            if not isinstance(label, str) or not label.strip() or len(label) > 80 or type(default) is not bool:
                raise ValueError("Plugin settings require a label and a boolean default.")
            settings.append((key, label, default))
        return cls(identifier, name, version, tuple(commands.items()), tuple(ribbon), tuple(settings))


class PluginEngine:
    def __init__(self, root=None):
        if root is None:
            from PyQt6.QtCore import QStandardPaths

            directory = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.GenericDataLocation)
            root = Path(directory) / "CircuitBench" / "gui-plugins"
        self.root = Path(root)

    def installed(self):
        plugins = []
        for manifest in self.root.glob("*/plugin.json"):
            try:
                plugin = Plugin.read(manifest.read_bytes())
                if plugin.identifier == manifest.parent.name:
                    plugins.append(plugin)
            except (OSError, ValueError):
                continue
        return sorted(plugins, key=lambda plugin: plugin.name.casefold())

    def enabled(self, plugin):
        folder = self.root / plugin.identifier
        return (folder / "plugin.json").is_file() and not (folder / ".disabled").exists()

    def set_enabled(self, plugin, enabled):
        marker = self.root / plugin.identifier / ".disabled"
        if enabled:
            marker.unlink(missing_ok=True)
        else:
            marker.touch()

    def install(self, archive):
        self.root.mkdir(parents=True, exist_ok=True)
        with ZipFile(archive) as package, TemporaryDirectory(dir=self.root) as temporary:
            seen = set()
            total = 0
            staging = Path(temporary) / "contents"
            staging.mkdir()
            for member in package.infolist():
                name = member.filename.rstrip("/")
                path = PurePosixPath(name)
                if (not path.parts or name != path.as_posix()
                        or any(not FILE_COMPONENT.fullmatch(part) or part.endswith(".")
                               or RESERVED.match(part) for part in path.parts)):
                    raise ValueError(f"Invalid plugin archive path: {name}")
                key = name.casefold()
                if key in seen:
                    raise ValueError(f"Duplicate plugin archive path: {name}")
                seen.add(key)
                total += member.file_size
                if total > MAX_BYTES or len(seen) > 1000:
                    raise ValueError("Plugin archive exceeds 32 MiB or 1,000 entries.")
                if member.is_dir():
                    continue
                target = staging.joinpath(*path.parts)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(package.read(member))
            plugin = Plugin.read((staging / "plugin.json").read_bytes())
            if not (staging / "plugin" / "__init__.py").is_file():
                raise ValueError("The archive must contain plugin/__init__.py.")
            target = self.root / plugin.identifier
            if target.exists():
                raise ValueError(f"{plugin.identifier} is already installed.")
            staging.rename(target)
        return plugin

    def remove(self, plugin):
        """Remove an installation from discovery while retaining a recovery copy."""
        folder = self.root / plugin.identifier
        if not (folder / "plugin.json").is_file():
            raise ValueError("This plugin is already removed.")
        trash = self.root / ".removed"
        trash.mkdir(exist_ok=True)
        module_name = self.module_name(plugin)
        folder.rename(trash / f"{plugin.identifier}-{uuid4().hex}")
        for name in tuple(sys.modules):
            if name == module_name or name.startswith(module_name + "."):
                sys.modules.pop(name, None)

    def removed(self):
        copies = []
        for manifest in (self.root / ".removed").glob("*/plugin.json"):
            try:
                copies.append((Plugin.read(manifest.read_bytes()), manifest.parent))
            except (OSError, ValueError):
                continue
        return sorted(copies, key=lambda item: item[0].name.casefold())

    def restore(self, path):
        path = Path(path)
        plugin = next((plugin for plugin, folder in self.removed() if folder == path), None)
        if plugin is None:
            raise ValueError("This plugin recovery copy is unavailable.")
        target = self.root / plugin.identifier
        if target.exists():
            raise ValueError(f"{plugin.identifier} is already installed.")
        path.rename(target)
        return plugin

    def module_name(self, plugin):
        entry = self.root / plugin.identifier / "plugin" / "__init__.py"
        return "_circuitbench_plugin_" + sha256(str(entry.resolve()).encode()).hexdigest()

    def run(self, plugin, handler, editor):
        if not self.enabled(plugin) or handler not in dict(plugin.commands).values():
            raise ValueError("This plugin command is unavailable.")
        entry = self.root / plugin.identifier / "plugin" / "__init__.py"
        import_name = self.module_name(plugin)
        module = sys.modules.get(import_name)
        if module is None:
            spec = importlib.util.spec_from_file_location(import_name, entry)
            module = importlib.util.module_from_spec(spec)
            sys.modules[import_name] = module
            try:
                spec.loader.exec_module(module)
            except Exception:
                for name in tuple(sys.modules):
                    if name == import_name or name.startswith(import_name + "."):
                        sys.modules.pop(name, None)
                raise
        command = getattr(module, handler, None)
        if not callable(command):
            raise ValueError(f"Plugin command {handler!r} is missing.")
        return command(editor)
