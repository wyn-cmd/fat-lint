# Tests for fat-lint, run with: python3 -m unittest discover -s tests
import json
import os
import subprocess
import sys
import tempfile
import unittest

# Make the module next to this package importable without installing it.
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import fatlint


# Create a file inside tmp with a name that ext4 accepts but FAT does not.
def touch(tmp, name):
    path = os.path.join(tmp, name)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("x")
    return path


class NameRuleTests(unittest.TestCase):
    def codes(self, name):
        return [p["code"] for p in fatlint.name_problems(name, name)]

    def test_clean_name_has_no_problems(self):
        self.assertEqual(self.codes("Game Pak.nds"), [])

    def test_illegal_characters_are_rejected(self):
        self.assertIn("invalid-character", self.codes("rom:fix.nds"))

    def test_control_characters_are_rejected(self):
        self.assertIn("invalid-character", self.codes("rom\x01.nds"))

    def test_trailing_dot_is_rejected(self):
        self.assertIn("trailing-dot-or-space", self.codes("readme."))

    def test_trailing_space_is_rejected(self):
        self.assertIn("trailing-dot-or-space", self.codes("readme "))

    def test_reserved_device_name_is_rejected(self):
        self.assertIn("reserved-name", self.codes("CON"))
        self.assertIn("reserved-name", self.codes("nul.txt"))
        self.assertIn("reserved-name", self.codes("com3.log"))

    def test_name_over_limit_is_rejected(self):
        self.assertIn("name-too-long", self.codes("a" * 256))

    def test_name_at_limit_is_accepted(self):
        self.assertNotIn("name-too-long", self.codes("a" * 255))


class ScanTests(unittest.TestCase):
    def test_clean_tree_reports_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            touch(tmp, "Game.nds")
            os.mkdir(os.path.join(tmp, "saves"))
            self.assertEqual(fatlint.scan_tree(tmp), [])

    def test_case_collision_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            touch(tmp, "Game.nds")
            touch(tmp, "game.NDS")
            found = [p for p in fatlint.scan_tree(tmp) if p["code"] == "case-collision"]
            self.assertEqual(len(found), 1)

    def test_trailing_trim_collision_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            touch(tmp, "notes")
            touch(tmp, "notes.")
            found = [p for p in fatlint.scan_tree(tmp) if p["code"] == "case-collision"]
            self.assertEqual(len(found), 1)

    def test_nested_files_are_checked(self):
        with tempfile.TemporaryDirectory() as tmp:
            sub = os.path.join(tmp, "roms")
            os.mkdir(sub)
            touch(sub, "bad?name.nds")
            found = fatlint.scan_tree(tmp)
            self.assertIn("roms/bad?name.nds", [p["path"].replace(os.sep, "/") for p in found])

    def test_path_length_warning(self):
        with tempfile.TemporaryDirectory() as tmp:
            long_dir = "d" * 130
            sub = os.path.join(tmp, long_dir)
            os.mkdir(sub)
            touch(sub, "f" * 130)
            found = [p for p in fatlint.scan_tree(tmp) if p["code"] == "path-too-long"]
            self.assertEqual(len(found), 1)
            self.assertEqual(found[0]["severity"], "warning")


class CliTests(unittest.TestCase):
    # Run the module as a script so the tested path matches what users run.
    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, os.path.join(ROOT, "fatlint.py")] + list(args),
            capture_output=True, text=True,
        )

    def test_json_output_and_exit_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            touch(tmp, "rom:bad.nds")
            result = self.run_cli(tmp, "--json")
            self.assertEqual(result.returncode, 1)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["summary"]["errors"], 1)
            self.assertEqual(payload["problems"][0]["code"], "invalid-character")

    def test_clean_tree_exits_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            touch(tmp, "Game.nds")
            result = self.run_cli(tmp)
            self.assertEqual(result.returncode, 0)
            self.assertIn("no problems found", result.stdout)

    def test_strict_mode_fails_on_warnings(self):
        with tempfile.TemporaryDirectory() as tmp:
            touch(tmp, "a" * 200)
            result = self.run_cli(tmp, "--strict", "--max-path", "10")
            self.assertEqual(result.returncode, 1)


if __name__ == "__main__":
    unittest.main()
