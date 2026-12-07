import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

AGENTKIT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AGENTKIT_DIR))
import agentkit_work


def git(root: Path, *args: str) -> str:
    result = subprocess.run(["git", "-C", str(root), *args],
                            capture_output=True, text=True, check=False)
    if result.returncode:
        raise AssertionError(result.stderr)
    return result.stdout


class AgentKitTestSelectTests(unittest.TestCase):
    def setUp(self):
        if not shutil.which("git"):
            self.skipTest("git is unavailable")
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "src").mkdir()
        (self.root / "tests").mkdir()
        (self.root / "src" / "agentkit_work.py").write_text("VALUE = 1" + chr(10), encoding="utf-8")
        (self.root / "tests" / "test_agentkit_work.py").write_text(
            "import agentkit_work" + chr(10), encoding="utf-8")
        (self.root / "tests" / "test_unrelated.py").write_text(
            "import unittest" + chr(10), encoding="utf-8")
        git(self.root, "init")
        git(self.root, "config", "user.email", "agentkit-tests@example.invalid")
        git(self.root, "config", "user.name", "AgentKit tests")
        git(self.root, "add", ".")
        git(self.root, "commit", "-m", "baseline")

    def test_selects_tests_that_import_changed_module(self):
        (self.root / "src" / "agentkit_work.py").write_text("VALUE = 2" + chr(10), encoding="utf-8")
        report = agentkit_work.test_select(self.root)
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(report["strategy"], "targeted")
        self.assertEqual(report["selected_tests"], ["tests/test_agentkit_work.py"])
        self.assertIn("test_agentkit_work.py", report["commands"][0])
        self.assertFalse(report.get("executed", False))

    def test_ambiguous_module_mapping_falls_back_to_full_suite(self):
        (self.root / "src" / "new_module.py").write_text("VALUE = 1" + chr(10), encoding="utf-8")
        report = agentkit_work.test_select(self.root)
        self.assertEqual(report["strategy"], "full-suite")
        self.assertIn("No test imports", report["warnings"][0])
        self.assertTrue(report["commands"])

    def test_mixed_mapped_and_unmapped_source_changes_fall_back(self):
        (self.root / "src" / "agentkit_work.py").write_text("VALUE = 2" + chr(10), encoding="utf-8")
        (self.root / "src" / "new_module.py").write_text("VALUE = 1" + chr(10), encoding="utf-8")
        (self.root / "tests" / "test_unrelated.py").write_text(
            "import unittest" + chr(10) + "# changed" + chr(10), encoding="utf-8")
        report = agentkit_work.test_select(self.root)
        self.assertEqual(report["strategy"], "full-suite")
        self.assertIn("At least one changed Python module", report["warnings"][0])

    def test_documentation_only_change_selects_no_tests(self):
        (self.root / "README.md").write_text("Documentation update" + chr(10), encoding="utf-8")
        report = agentkit_work.test_select(self.root)
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(report["strategy"], "none")
        self.assertEqual(report["commands"], [])

    def test_untracked_test_file_is_selected(self):
        path = self.root / "tests" / "test_new.py"
        path.write_text("import unittest" + chr(10), encoding="utf-8")
        report = agentkit_work.test_select(self.root)
        self.assertEqual(report["strategy"], "targeted")
        self.assertIn("tests/test_new.py", report["selected_tests"])

    def test_truncated_git_change_list_requires_full_ci(self):
        from unittest.mock import patch
        normal = {"returncode": 0, "stdout": "true", "stdout_truncated": False}
        truncated = {"returncode": 0, "stdout": "src/agentkit_work.py" + chr(0),
                     "stdout_truncated": True}
        with patch.object(agentkit_work, "run_argv",
                          side_effect=[normal, normal, truncated, normal]):
            report = agentkit_work.test_select(self.root)
        self.assertEqual(report["status"], "LIMIT")
        self.assertEqual(report["strategy"], "full-suite-required")
        self.assertEqual(report["commands"], [])
        self.assertFalse(report["executed"])

    def test_symlinked_changed_test_forces_full_suite(self):
        external = Path(self.temp.name).parent / (Path(self.temp.name).name + "-external-test.py")
        external.write_text("import unittest" + chr(10), encoding="utf-8")
        self.addCleanup(lambda: external.unlink(missing_ok=True))
        link = self.root / "tests" / "test_link.py"
        try:
            link.symlink_to(external)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks unavailable")
        report = agentkit_work.test_select(self.root)
        self.assertEqual(report["strategy"], "full-suite")
        self.assertIn("deleted or renamed", report["warnings"][0])

    def test_invalid_base_is_rejected(self):
        report = agentkit_work.test_select(self.root, "missing-base")
        self.assertEqual(report["status"], "FAIL")
        self.assertIn("not a resolvable commit", report["errors"][0])


if __name__ == "__main__":
    unittest.main(verbosity=2)
