import importlib.util
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "agentkit_mcp.py"
sys.path.insert(0, str(SCRIPT.parent))


def load_connector():
    fake_mcp = types.ModuleType("mcp")
    fake_server = types.ModuleType("mcp.server")
    fake_types = types.ModuleType("mcp.types")

    class FakeMCPServer:
        def __init__(self, *args, **kwargs):
            pass

        def tool(self, **kwargs):
            return lambda function: function

        def run(self, **kwargs):
            pass

    class FakeToolAnnotations:
        def __init__(self, **kwargs):
            self.values = kwargs

    fake_server.MCPServer = FakeMCPServer
    fake_types.ToolAnnotations = FakeToolAnnotations
    fake_mcp.server = fake_server
    fake_mcp.types = fake_types

    with patch.dict(sys.modules, {
        "mcp": fake_mcp,
        "mcp.server": fake_server,
        "mcp.types": fake_types,
    }):
        spec = importlib.util.spec_from_file_location("agentkit_mcp_under_test", SCRIPT)
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
    return module


class AgentKitMCPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.connector = load_connector()

    def test_locate_reads_file_without_resolver_task_reference(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "sample.txt").write_text("one\\ntwo\\n", encoding="utf-8")
            with patch.object(self.connector, "get_root", return_value=root), patch.object(
                self.connector, "invoke", return_value={"status": "PASS"}
            ) as invoke:
                result = self.connector.agentkit_locate("project", "sample.txt", 1, 2)
            self.assertEqual(result["status"], "PASS")
            self.assertEqual(invoke.call_args.args[0], "agentkit.py")
            self.assertEqual(invoke.call_args.args[1][:2], ["locate", str(root / "sample.txt")])

    def test_resolve_applies_json_size_limit_before_invoking(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target = root / "large.json"
            with target.open("wb") as handle:
                handle.truncate(16 * 1024 * 1024 + 1)
            with patch.object(self.connector, "get_root", return_value=root), patch.object(
                self.connector, "invoke"
            ) as invoke:
                with self.assertRaisesRegex(ValueError, "16 MiB"):
                    self.connector.agentkit_resolve("project", "json-check", "large.json")
                invoke.assert_not_called()

    def test_resolve_applies_sha256_size_limit_before_invoking(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target = root / "large.bin"
            with target.open("wb") as handle:
                handle.truncate(256 * 1024 * 1024 + 1)
            with patch.object(self.connector, "get_root", return_value=root), patch.object(
                self.connector, "invoke"
            ) as invoke:
                with self.assertRaisesRegex(ValueError, "256 MiB"):
                    self.connector.agentkit_resolve("project", "sha256", "large.bin")
                invoke.assert_not_called()


if __name__ == "__main__":
    unittest.main()
