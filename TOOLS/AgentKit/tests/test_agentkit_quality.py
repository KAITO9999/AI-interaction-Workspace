import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import agentkit_quality as quality


class QualityCommandTests(unittest.TestCase):
    def test_impact_map_follows_reverse_imports_and_finds_tests(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "pkg").mkdir()
            (root / "tests").mkdir()
            (root / "pkg" / "__init__.py").write_text("", encoding="utf-8")
            (root / "pkg" / "core.py").write_text("VALUE = 1\n", encoding="utf-8")
            (root / "pkg" / "service.py").write_text("from .core import VALUE\n", encoding="utf-8")
            (root / "tests" / "test_service.py").write_text("from pkg.service import VALUE\n", encoding="utf-8")
            report = quality.impact_map(root, "HEAD", ["pkg/core.py"])
            self.assertEqual(report["status"], "PASS")
            self.assertIn("pkg.service", report["affected_modules"])
            self.assertIn("tests.test_service", report["affected_modules"])
            self.assertIn("tests/test_service.py", report["affected_tests"])

    def test_impact_map_resolves_unique_top_level_import_aliases(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "TOOLS" / "AgentKit"
            tests = source / "tests"
            tests.mkdir(parents=True)
            (source / "agentkit_work.py").write_text("VALUE = 1\n", encoding="utf-8")
            (tests / "test_agentkit_work.py").write_text(
                "import agentkit_work\nassert agentkit_work.VALUE == 1\n", encoding="utf-8"
            )
            report = quality.impact_map(root, "HEAD", ["TOOLS/AgentKit/agentkit_work.py"])
            self.assertEqual(report["status"], "PASS")
            self.assertIn("TOOLS.AgentKit.tests.test_agentkit_work", report["affected_modules"])
            self.assertIn("TOOLS/AgentKit/tests/test_agentkit_work.py", report["affected_tests"])

    def test_impact_map_marks_ambiguous_internal_import_aliases_low_confidence(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for package in ("one", "two"):
                (root / package).mkdir()
                (root / package / "shared.py").write_text("VALUE = 1\n", encoding="utf-8")
            (root / "consumer.py").write_text("import shared\n", encoding="utf-8")
            report = quality.impact_map(root, "HEAD", ["one/shared.py"])
            self.assertEqual(report["status"], "LIMIT")
            self.assertEqual(report["confidence"], "LOW")
            self.assertTrue(report["ambiguous_imports"])

    def test_impact_map_marks_dynamic_imports_low_confidence(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "app.py").write_text("import importlib\nimportlib.import_module(name)\n", encoding="utf-8")
            report = quality.impact_map(root, "HEAD", ["app.py"])
            self.assertEqual(report["confidence"], "LOW")
            self.assertTrue(report["dynamic_import_modules"])

    def test_verify_plan_is_non_executing(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            import subprocess
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            (root / "a.py").write_text("x = 1\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(root), "add", "a.py"], check=True)
            subprocess.run(["git", "-C", str(root), "-c", "user.name=test", "-c", "user.email=test@example.invalid", "commit", "-qm", "base"], check=True)
            (root / "a.py").write_text("x = 2\n", encoding="utf-8")
            report = quality.verify_plan(root, "HEAD")
            self.assertEqual(report["status"], "PASS")
            self.assertFalse(report["executed"])
            self.assertTrue(any("test-select" in " ".join(x["argv"]) for x in report["commands"] if "argv" in x))

    def test_verify_plan_recognizes_extensionless_shell_scripts(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            import subprocess
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            script = root / "run-check"
            script.write_text("#!/bin/sh\necho ok\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(root), "add", "run-check"], check=True)
            subprocess.run(["git", "-C", str(root), "-c", "user.name=test", "-c", "user.email=test@example.invalid", "commit", "-qm", "base"], check=True)
            script.write_text("#!/bin/sh\necho changed\n", encoding="utf-8")
            report = quality.verify_plan(root, "HEAD")
            self.assertEqual(report["status"], "PASS")
            self.assertFalse(report["unclassified_paths"])
            self.assertTrue(any(item["purpose"] == "Shell static audit" for item in report["commands"]))

    def test_verify_plan_flags_unclassified_config_changes(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            import subprocess
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            config = root / "settings.toml"
            config.write_text("enabled = false\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(root), "add", "settings.toml"], check=True)
            subprocess.run(["git", "-C", str(root), "-c", "user.name=test", "-c", "user.email=test@example.invalid", "commit", "-qm", "base"], check=True)
            config.write_text("enabled = true\n", encoding="utf-8")
            report = quality.verify_plan(root, "HEAD")
            self.assertEqual(report["status"], "LIMIT")
            self.assertEqual(report["unclassified_paths"], ["settings.toml"])
            self.assertFalse(report["executed"])

    def test_env_diff_reports_command_and_format_changes(self):
        with tempfile.TemporaryDirectory() as temp:
            left, right = Path(temp) / "l.json", Path(temp) / "r.json"
            left.write_text(json.dumps({"commands_found": [{"name": "python", "path": "/a"}], "format_capabilities": {".py": {"available": True}}}), encoding="utf-8")
            right.write_text(json.dumps({"commands_found": [{"name": "python", "path": "/b"}, {"name": "git", "path": "/git"}], "format_capabilities": {".py": {"available": False}}}), encoding="utf-8")
            report = quality.env_diff(str(left), str(right))
            self.assertEqual(report["status"], "PASS")
            self.assertEqual({x["name"] for x in report["command_changes"]}, {"python", "git"})
            self.assertEqual(len(report["format_capability_changes"]), 1)

    def test_json_diff_commands_reject_non_object_roots(self):
        with tempfile.TemporaryDirectory() as temp:
            left, right = Path(temp) / "l.json", Path(temp) / "r.json"
            left.write_text("[]", encoding="utf-8")
            right.write_text("{}", encoding="utf-8")
            self.assertEqual(quality.env_diff(str(left), str(right))["status"], "FAIL")
            self.assertEqual(quality.report_diff(str(left), str(right))["status"], "FAIL")

    def test_report_diff_tracks_nested_status_and_error_changes(self):
        with tempfile.TemporaryDirectory() as temp:
            left, right = Path(temp) / "l.json", Path(temp) / "r.json"
            left.write_text(json.dumps({"status": "PASS", "checks": [{"name": "lint", "status": "PASS"}], "errors": ["old"]}), encoding="utf-8")
            right.write_text(json.dumps({"status": "FAIL", "checks": [{"name": "lint", "status": "FAIL"}], "errors": ["new"]}), encoding="utf-8")
            report = quality.report_diff(str(left), str(right))
            self.assertEqual(len(report["status_changes"]), 2)
            self.assertEqual(report["errors_added"], ["new"])
            self.assertEqual(report["errors_removed"], ["old"])

    def test_skill_sync_check_detects_content_and_extra_files(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            src, dst = root / "src", root / "dst"
            src.mkdir(); dst.mkdir()
            (src / "a.py").write_text("new", encoding="utf-8")
            (dst / "a.py").write_text("old", encoding="utf-8")
            (dst / "extra.py").write_text("x", encoding="utf-8")
            report = quality.skill_sync_check(str(src), str(dst))
            self.assertEqual(report["status"], "FAIL")
            self.assertEqual(report["content_mismatch"], ["a.py"])
            self.assertEqual(report["extra_at_destination"], ["extra.py"])

    def test_dependency_check_does_not_guess_version_ranges(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "requirements.txt").write_text("pip>=1\n", encoding="utf-8")
            report = quality.dependency_check(root)
            self.assertEqual(report["status"], "LIMIT")
            self.assertTrue(report["specifier_review_required"])
            self.assertFalse(report["exact_version_mismatch"])

    def test_mcp_audit_detects_write_and_dynamic_execution(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "server.py"
            path.write_text("class X:\n def tool(self):\n  pass\n", encoding="utf-8")
            path.write_text("from x import mcp\n@mcp.tool()\ndef danger():\n open('x', 'w')\n eval('1')\n", encoding="utf-8")
            report = quality.mcp_audit(str(path))
            self.assertEqual(report["status"], "FAIL")
            self.assertEqual({x["risk"] for x in report["findings"]}, {"filesystem mutation", "dynamic execution"})

    def test_dependency_check_discovers_nested_requirements_manifests(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            nested = root / "TOOLS" / "AgentKit"
            nested.mkdir(parents=True)
            (nested / "requirements-mcp.txt").write_text("mcp>=1.0\n", encoding="utf-8")
            report = quality.dependency_check(root)
            self.assertIn("TOOLS/AgentKit/requirements-mcp.txt", report["manifests"])
            self.assertIn("mcp", report["declared"])
            self.assertEqual(report["status"], "FAIL")

    def test_dependency_check_requires_a_manifest(self):
        with tempfile.TemporaryDirectory() as temp:
            report = quality.dependency_check(Path(temp))
            self.assertEqual(report["status"], "UNAVAILABLE")


if __name__ == "__main__":
    unittest.main()
