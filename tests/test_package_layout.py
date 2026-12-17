"""Regression checks for the single canonical package and packaged resources."""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from quippy.paths import package_dir, prepare_packs, runtime_root


class TestPackageLayout(unittest.TestCase):
    def test_canonical_resources(self):
        pkg = package_dir()
        for rel in ("web/host/index.html", "web/shared/audio.js",
                    "assets/default_voice_cues/reference_voice.wav",
                    "assets/default_voice_cues/my_voice.safetensors",
                    "packs/classic_comedy.json"):
            self.assertTrue((pkg / rel).is_file(), rel)
        if (pkg.parent / "pyproject.toml").is_file():
            for duplicate in ("ai", "assets", "content", "core", "server", "storage", "web"):
                self.assertFalse((pkg.parent / duplicate).exists(), duplicate)

    def test_pack_seeding_preserves_edits(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with patch.dict(os.environ, {"QUIPPY_HOME": tmp}):
                self.assertEqual(runtime_root(), root)
            packs = prepare_packs(root)
            example = packs / "classic_comedy.json"
            self.assertTrue(example.is_file())
            example.write_text("local edit", encoding="utf-8")
            prepare_packs(root)
            self.assertEqual(example.read_text(encoding="utf-8"), "local edit")

    @unittest.skipUnless(shutil.which("node"), "Node is required for JS syntax checks")
    def test_browser_module_syntax(self):
        web = package_dir() / "web"
        for html in web.glob("*/*.html"):
            source = html.read_text(encoding="utf-8")
            marker = '<script type="module">'
            if marker not in source:
                continue
            script = source.split(marker, 1)[1].split("</script>", 1)[0]
            with self.subTest(page=html):
                result = subprocess.run(["node", "--input-type=module", "--check"],
                                        input=script, text=True, capture_output=True)
                self.assertEqual(result.returncode, 0, result.stderr)
        for script in (web / "shared").glob("*.js"):
            with self.subTest(script=script):
                result = subprocess.run(["node", "--input-type=module", "--check"],
                                        input=script.read_text(encoding="utf-8"),
                                        text=True, capture_output=True)
                self.assertEqual(result.returncode, 0, result.stderr)
