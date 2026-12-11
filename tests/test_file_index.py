"""Navigation files must match actual source paths and symbols."""

from pathlib import Path
import subprocess
import sys
import unittest


class FileIndexTests(unittest.TestCase):
    def test_generated_navigation_is_current(self):
        root = Path(__file__).resolve().parents[1]
        if not (root / ".git").exists():
            self.skipTest("Navigation verification requires a Git checkout")
        result = subprocess.run(
            [sys.executable, "scripts/update_file_index.py", "--check"],
            cwd=root, capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
