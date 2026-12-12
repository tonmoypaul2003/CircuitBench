import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from circuitbench_gui.plugin_engine import PluginEngine


class PluginEngineTests(unittest.TestCase):
    def test_package_install_load_and_disable(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            archive = root / "extension.zip"
            manifest = dict(api=1, id="sample", name="Sample", version="1", commands={"Echo": "echo"}, ribbon=["Echo"])
            with ZipFile(archive, "w") as package:
                package.writestr("plugin.json", json.dumps(manifest))
                package.writestr("plugin/__init__.py", "from .helper import echo\n")
                package.writestr("plugin/helper.py", "def echo(editor):\n    return editor\n")
            engine = PluginEngine(root / "plugins")
            plugin = engine.install(archive)
            self.assertEqual(engine.installed(), [plugin])
            self.assertEqual(plugin.ribbon, ("Echo",))
            self.assertEqual(engine.run(plugin, "echo", "active editor"), "active editor")
            engine.set_enabled(plugin, False)
            with self.assertRaisesRegex(ValueError, "unavailable"):
                engine.run(plugin, "echo", None)
            engine.set_enabled(plugin, True)
            self.assertTrue(engine.enabled(plugin))
            with self.assertRaisesRegex(ValueError, "already installed"):
                engine.install(archive)
            engine.remove(plugin)
            self.assertEqual(engine.installed(), [])
            self.assertFalse(engine.enabled(plugin))
            with self.assertRaisesRegex(ValueError, "unavailable"):
                engine.run(plugin, "echo", None)
            self.assertEqual(engine.install(archive), plugin)
            self.assertEqual(engine.run(plugin, "echo", "reinstalled"), "reinstalled")

    def test_plugin_paths_cannot_escape_installation_folder(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            archive = root / "extension.zip"
            engine = PluginEngine(root / "plugins")
            for filename in ("../outside.py", "C:/outside.py", "plugin/aux.txt", "plugin/file.py:stream"):
                with self.subTest(filename=filename):
                    with ZipFile(archive, "w") as package:
                        package.writestr(filename, "payload")
                    with self.assertRaisesRegex(ValueError, "Invalid plugin archive path"):
                        engine.install(archive)
            self.assertEqual(engine.installed(), [])
            self.assertFalse((root / "outside.py").exists())
