#!/usr/bin/env python3
"""Bounded, read-only AgentKit quality workflows (standard library only)."""
from __future__ import annotations

import argparse
import ast
import hashlib
import importlib.metadata
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from agentkit_process import run_process

try:
    import tomllib
except ImportError:  # Python 3.9/3.10 can still inspect requirements.txt
    tomllib = None

VERSION = "0.1.0"
SKIP_DIRS = {".git", ".hg", ".svn", ".venv", "venv", "node_modules", "__pycache__", "dist", "build", "target", ".cache"}
MAX_FILES = 10_000
MAX_FILE_BYTES = 1_000_000
MAX_TOTAL_BYTES = 50_000_000


def _walk(root: Path) -> tuple[list[Path], bool, str | None]:
    files: list[Path] = []
    total = 0
    for current, dirs, names in os.walk(root, topdown=True, followlinks=False):
        base = Path(current)
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not (base / d).is_symlink())
        for name in sorted(names):
            path = base / name
            if path.is_symlink() or not path.is_file():
                continue
            try:
                size = path.stat().st_size
            except OSError as exc:
                return files, False, f"cannot stat {path}: {type(exc).__name__}"
            if size > MAX_FILE_BYTES:
                return files, True, f"file exceeds {MAX_FILE_BYTES} byte scan limit: {path}"
            total += size
            if total > MAX_TOTAL_BYTES:
                return files, True, "aggregate scan byte budget exceeded"
            files.append(path)
            if len(files) > MAX_FILES:
                return files[:MAX_FILES], True, "file scan budget exceeded"
    return files, False, None


def _git_changed(root: Path, base: str) -> tuple[list[str], str | None]:
    git = shutil.which("git")
    if not git:
        return [], "git is unavailable"
    if not base or base.startswith("-"):
        return [], "base must be a non-option commit/ref"
    verify = run_process([git, "-C", str(root), "rev-parse", "--verify", f"{base}^{{commit}}"],
                         timeout=10, output_limit=4096)
    if verify.get("timed_out") or verify.get("returncode") != 0:
        return [], f"base is not a resolvable commit: {base}"
    tracked = run_process([git, "-C", str(root), "diff", "--name-only", "-z",
                           "--diff-filter=ACMRTD", "--no-renames", base, "--"],
                          timeout=20, output_limit=2_000_000)
    untracked = run_process([git, "-C", str(root), "ls-files", "--others",
                             "--exclude-standard", "-z"],
                            timeout=20, output_limit=2_000_000)
    if (tracked.get("timed_out") or untracked.get("timed_out") or
            tracked.get("returncode") or untracked.get("returncode")):
        return [], "Git could not enumerate changed paths completely"
    if tracked.get("stdout_truncated") or untracked.get("stdout_truncated"):
        return [], "Git changed-path output exceeded its limit"
    names = set()
    for raw in (tracked.get("stdout", ""), untracked.get("stdout", "")):
        names.update(x for x in raw.split("\0") if x)
    return sorted(names), None


def _module_name(path: Path, root: Path) -> str | None:
    try:
        rel = path.relative_to(root).with_suffix("")
    except ValueError:
        return None
    parts = list(rel.parts)
    if parts[-1] == "__init__":
        parts.pop()
    if not parts or not all(p.isidentifier() for p in parts):
        return None
    return ".".join(parts)


def _imports(tree: ast.AST, module: str, is_package: bool) -> tuple[set[str], bool]:
    found: set[str] = set()
    dynamic = False
    package = module if is_package else module.rpartition(".")[0]
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                parts = package.split(".") if package else []
                cut = max(0, len(parts) - node.level + 1)
                base = ".".join(parts[:cut] + ([base] if base else []))
            if base:
                found.add(base)
                for alias in node.names:
                    if alias.name != "*":
                        found.add(f"{base}.{alias.name}")
        elif isinstance(node, ast.Call):
            func = node.func
            if (isinstance(func, ast.Name) and func.id == "__import__") or (
                isinstance(func, ast.Attribute) and func.attr == "import_module"
            ):
                dynamic = True
    return found, dynamic


def impact_map(root: Path, base: str, changed: list[str]) -> dict[str, Any]:
    root = root.expanduser().resolve()
    if not root.is_dir():
        return {"status": "UNAVAILABLE", "summary": "root is not a directory", "errors": [str(root)]}
    if not changed:
        changed, error = _git_changed(root, base)
        if error:
            return {"status": "UNAVAILABLE", "summary": "cannot determine changed files", "errors": [error]}
    files, limited, error = _walk(root)
    if limited:
        return {"status": "LIMIT", "summary": "dependency scan incomplete", "errors": [error or "scan limit"]}
    py_files = [p for p in files if p.suffix == ".py"]
    module_paths: dict[str, Path] = {}
    parsed: dict[str, set[str]] = {}
    dynamic_modules: list[str] = []
    parse_errors: list[str] = []
    for path in py_files:
        module = _module_name(path, root)
        if not module:
            continue
        if module in module_paths:
            parse_errors.append(f"ambiguous module name: {module}")
            continue
        module_paths[module] = path
        try:
            tree = ast.parse(path.read_bytes(), filename=str(path))
            imports, dynamic = _imports(tree, module, path.name == "__init__.py")
            parsed[module] = imports
            if dynamic:
                dynamic_modules.append(module)
        except (OSError, SyntaxError, UnicodeError) as exc:
            parse_errors.append(f"{path.relative_to(root)}: {type(exc).__name__}")
    # Resolve both package-qualified imports and unique basename imports.
    # AgentKit tests intentionally add their source directory to sys.path,
    # so `import agentkit_work` must map to TOOLS.AgentKit.agentkit_work.
    basename_candidates: dict[str, list[str]] = {}
    for module in module_paths:
        basename_candidates.setdefault(module.rsplit(".", 1)[-1], []).append(module)
    module_aliases = {
        basename: candidates[0]
        for basename, candidates in basename_candidates.items()
        if len(candidates) == 1
    }
    ambiguous_basenames = {name for name, candidates in basename_candidates.items()
                           if len(candidates) > 1}

    def resolve_import(imported: str) -> str | None:
        if imported in module_paths:
            return imported
        parts = imported.split(".")
        for end in range(len(parts), 0, -1):
            prefix = ".".join(parts[:end])
            alias = module_aliases.get(prefix)
            if alias:
                suffix = ".".join(parts[end:])
                candidate = f"{alias}.{suffix}" if suffix else alias
                return candidate if candidate in module_paths else alias
        return None

    reverse: dict[str, set[str]] = {}
    ambiguous_imports: list[str] = []
    for importer, imports in parsed.items():
        for imported in imports:
            resolved = resolve_import(imported)
            if resolved:
                reverse.setdefault(resolved, set()).add(importer)
            elif imported.split(".", 1)[0] in ambiguous_basenames:
                ambiguous_imports.append(f"{importer}: {imported}")
    targets: set[str] = set()
    unknown: list[str] = []
    for raw in changed:
        path = (root / raw).resolve()
        try:
            path.relative_to(root)
        except ValueError:
            unknown.append(raw)
            continue
        if path.suffix != ".py" or not path.exists():
            unknown.append(raw)
            continue
        name = _module_name(path, root)
        if name in module_paths:
            targets.add(name)
        else:
            unknown.append(raw)
    affected = set(targets)
    queue = list(targets)
    while queue:
        current = queue.pop()
        for dependent in reverse.get(current, ()):
            if dependent not in affected:
                affected.add(dependent)
                queue.append(dependent)
    tests = sorted(str(module_paths[m].relative_to(root)) for m in affected
                   if "tests" in module_paths[m].relative_to(root).parts or
                   module_paths[m].name.startswith("test_"))
    warnings = []
    if unknown:
        warnings.append("some changed paths could not be mapped to Python modules")
    if dynamic_modules:
        warnings.append("dynamic imports exist; static dependency graph may be incomplete")
    if parse_errors:
        warnings.append("some modules could not be parsed or mapped uniquely")
    if ambiguous_imports:
        warnings.append("ambiguous internal import basenames prevent complete dependency mapping")
    confidence = "LOW" if unknown or parse_errors or dynamic_modules or ambiguous_imports else "HIGH"
    incomplete = bool(unknown or parse_errors or dynamic_modules or ambiguous_imports)
    return {"status": "LIMIT" if incomplete else "PASS", "summary": "static Python impact map generated",
            "root": str(root), "changed_paths": changed, "changed_modules": sorted(targets),
            "affected_modules": sorted(affected), "affected_tests": tests,
            "dynamic_import_modules": sorted(dynamic_modules), "ambiguous_imports": sorted(ambiguous_imports)[:100],
            "unmapped_paths": unknown, "parse_errors": parse_errors[:100], "confidence": confidence,
            "warnings": warnings, "read_only": True,
            "limitation": "static imports do not prove runtime, plugin, reflection, or dynamic-import dependencies"}


def verify_plan(root: Path, base: str) -> dict[str, Any]:
    root = root.expanduser().resolve()
    changed, error = _git_changed(root, base)
    if error:
        return {"status": "UNAVAILABLE", "summary": "verification plan unavailable", "errors": [error]}
    commands: list[dict[str, Any]] = []
    py = [p for p in changed if p.endswith(".py")]
    sh = [p for p in changed if p.endswith((".sh", ".bash"))]
    for relative in changed:
        candidate = root / relative
        if relative in sh or candidate.suffix or candidate.is_symlink() or not candidate.is_file():
            continue
        try:
            with candidate.open("rb") as handle:
                first_line = handle.readline(256).decode("utf-8", errors="replace").lower()
        except OSError:
            continue
        if first_line.startswith("#!") and any(shell in first_line for shell in ("/sh", "bash")):
            sh.append(relative)
    js = [p for p in changed if p.endswith((".js", ".mjs", ".cjs"))]
    android = [p for p in changed if p.endswith(("build.gradle", "build.gradle.kts", "AndroidManifest.xml"))]
    dependency_files = [p for p in changed if Path(p).name == "pyproject.toml" or
                        (Path(p).name.startswith("requirements") and Path(p).suffix == ".txt")]
    documentation = [p for p in changed if Path(p).suffix.lower() in {".md", ".rst", ".adoc", ".txt"}
                     and p not in dependency_files]
    ledger_files = [p for p in changed if p == "LOGS/change-ledger.jsonl"]
    checked = set(py + sh + js + android + dependency_files + documentation + ledger_files)
    unclassified = sorted(set(changed) - checked)
    if py:
        commands.append({"purpose": "Python static checks", "argv": [sys.executable, "TOOLS/AgentKit/agentkit_work.py", "lint-python", "--root", str(root), "--json"]})
        commands.append({"purpose": "Changed-test selection (selection only)", "argv": [sys.executable, "TOOLS/AgentKit/agentkit_work.py", "test-select", "--root", str(root), "--base", base, "--json"]})
    if sh:
        commands.append({"purpose": "Shell static audit", "argv": [sys.executable, "TOOLS/AgentKit/agentkit_work.py", "audit-shell", "--root", str(root), "--json"]})
    if js:
        node = shutil.which("node")
        if node:
            commands.extend({"purpose": "JavaScript syntax check", "argv": [node, "--check", str(root / p)]} for p in js[:100])
        else:
            commands.append({"purpose": "JavaScript syntax check", "status": "UNAVAILABLE", "reason": "node not found"})
    if android:
        commands.append({"purpose": "Android static compatibility preflight", "argv": [sys.executable, "TOOLS/AgentKit/mobile_test.py", "--root", str(root)]})
    if dependency_files:
        commands.append({"purpose": "Python dependency inventory", "argv": [sys.executable, "TOOLS/AgentKit/agentkit_quality.py", "dependency-check", "--root", str(root)]})
    if ledger_files:
        commands.append({"purpose": "Append-only change provenance", "argv": [sys.executable, "scripts/check_change_ledger.py"]})
    if changed:
        commands.append({"purpose": "Git whitespace and repository state", "argv": [sys.executable, "TOOLS/AgentKit/agentkit_work.py", "repo-check", "--root", str(root), "--json"]})
    else:
        commands.append({"purpose": "No changed paths", "status": "PASS", "reason": "nothing to verify"})
    warnings = ["Review commands and run them separately; the plan is heuristic and may require project-specific checks"]
    if unclassified:
        warnings.append("some changed paths have no generic verification command and need project-specific review")
    incomplete = bool(unclassified or any(item.get("status") in {"UNAVAILABLE", "LIMIT"} for item in commands))
    return {"status": "LIMIT" if incomplete else "PASS",
            "summary": "verification plan generated; no command was executed",
            "root": str(root), "base": base, "changed_paths": changed,
            "unclassified_paths": unclassified, "commands": commands,
            "executed": False, "read_only": True, "warnings": warnings}


def _load_json(path: str) -> tuple[Any | None, str | None]:
    target = Path(path).expanduser()
    try:
        if target.stat().st_size > 5_000_000:
            return None, f"JSON input exceeds 5 MB: {target}"
        return json.loads(target.read_text(encoding="utf-8")), None
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        return None, f"cannot read JSON {target}: {type(exc).__name__}: {exc}"


def env_diff(left: str, right: str) -> dict[str, Any]:
    a, ea = _load_json(left)
    b, eb = _load_json(right)
    if ea or eb:
        return {"status": "UNAVAILABLE", "summary": "environment snapshots unavailable", "errors": [e for e in (ea, eb) if e]}
    if not isinstance(a, dict) or not isinstance(b, dict):
        return {"status": "FAIL", "summary": "environment snapshot roots must be JSON objects",
                "errors": ["both snapshots must contain JSON objects at the root"]}
    def commands(obj: dict[str, Any]) -> dict[str, str]:
        return {str(x.get("name")): str(x.get("path", "")) for x in obj.get("commands_found", []) if isinstance(x, dict)}
    ac, bc = commands(a), commands(b)
    af, bf = a.get("format_capabilities", {}), b.get("format_capabilities", {})
    names = sorted(set(ac) | set(bc))
    command_diff = [{"name": n, "left": ac.get(n), "right": bc.get(n),
                     "change": "added" if n not in ac else "removed" if n not in bc else "path_changed" if ac[n] != bc[n] else "same"}
                    for n in names if ac.get(n) != bc.get(n)]
    formats = sorted(set(af) | set(bf))
    format_diff = [{"format": n, "left": af.get(n), "right": bf.get(n)}
                   for n in formats if af.get(n) != bf.get(n)]
    return {"status": "PASS", "summary": "environment snapshots compared",
            "left_root": a.get("root"), "right_root": b.get("root"),
            "command_changes": command_diff, "format_capability_changes": format_diff,
            "read_only": True, "limitation": "compares recorded snapshots only; does not probe either environment"}


def _flatten_statuses(value: Any, prefix: str = "") -> dict[str, str]:
    out: dict[str, str] = {}
    if isinstance(value, dict):
        if isinstance(value.get("status"), str):
            out[prefix or "$"] = value["status"]
        for key, item in value.items():
            if isinstance(item, (dict, list)):
                out.update(_flatten_statuses(item, f"{prefix}.{key}" if prefix else str(key)))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            out.update(_flatten_statuses(item, f"{prefix}[{index}]"))
    return out


def report_diff(left: str, right: str) -> dict[str, Any]:
    a, ea = _load_json(left)
    b, eb = _load_json(right)
    if ea or eb:
        return {"status": "UNAVAILABLE", "summary": "reports unavailable", "errors": [e for e in (ea, eb) if e]}
    if not isinstance(a, dict) or not isinstance(b, dict):
        return {"status": "FAIL", "summary": "check report roots must be JSON objects",
                "errors": ["both reports must contain JSON objects at the root"]}
    sa, sb = _flatten_statuses(a), _flatten_statuses(b)
    keys = sorted(set(sa) | set(sb))
    changed = [{"path": k, "left": sa.get(k), "right": sb.get(k)} for k in keys if sa.get(k) != sb.get(k)]
    ea_set = {str(x) for x in a.get("errors", [])}
    eb_set = {str(x) for x in b.get("errors", [])}
    return {"status": "PASS", "summary": "reports compared",
            "status_changes": changed, "errors_added": sorted(eb_set - ea_set),
            "errors_removed": sorted(ea_set - eb_set), "read_only": True,
            "limitation": "compares report fields; it does not validate the truth of either report"}


def _hash_tree(root: Path) -> tuple[dict[str, str], bool, str | None]:
    if not root.is_dir():
        return {}, False, f"not a directory: {root}"
    files, limited, error = _walk(root)
    hashes: dict[str, str] = {}
    for path in files:
        try:
            digest = hashlib.sha256()
            with path.open("rb") as handle:
                for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                    digest.update(chunk)
            hashes[path.relative_to(root).as_posix()] = digest.hexdigest()
        except OSError as exc:
            return hashes, False, f"cannot hash {path}: {type(exc).__name__}"
    return hashes, limited, error


def skill_sync_check(source: str, destination: str) -> dict[str, Any]:
    src, dst = Path(source).expanduser().resolve(), Path(destination).expanduser().resolve()
    a, la, ea = _hash_tree(src)
    b, lb, eb = _hash_tree(dst)
    if ea or eb:
        return {"status": "UNAVAILABLE", "summary": "skill tree comparison incomplete", "errors": [e for e in (ea, eb) if e]}
    if la or lb:
        return {"status": "LIMIT", "summary": "skill tree comparison exceeded scan budget", "errors": ["scan incomplete"]}
    names = sorted(set(a) | set(b))
    missing = [n for n in names if n in a and n not in b]
    extra = [n for n in names if n in b and n not in a]
    changed = [n for n in names if n in a and n in b and a[n] != b[n]]
    return {"status": "PASS" if not (missing or extra or changed) else "FAIL",
            "summary": "skill trees match" if not (missing or extra or changed) else "skill trees differ",
            "missing_at_destination": missing, "extra_at_destination": extra,
            "content_mismatch": changed, "source_files": len(a), "destination_files": len(b),
            "read_only": True}


def _requirement_lines(paths: list[Path]) -> list[str]:
    result: list[str] = []
    for path in paths:
        try:
            if path.stat().st_size <= MAX_FILE_BYTES:
                result.extend(line.strip() for line in path.read_text(encoding="utf-8").splitlines()
                              if line.strip() and not line.lstrip().startswith("#") and not line.startswith(("-", "git+", "http:")))
        except (OSError, UnicodeError):
            continue
    return result


def dependency_check(root: Path) -> dict[str, Any]:
    root = root.expanduser().resolve()
    if not root.is_dir():
        return {"status": "UNAVAILABLE", "summary": "root is not a directory", "errors": [str(root)]}
    files, limited, error = _walk(root)
    if limited:
        return {"status": "LIMIT", "summary": "dependency manifest discovery incomplete",
                "errors": [error or "scan limit"]}
    requirement_paths = sorted(path for path in files
                               if path.name.startswith("requirements") and path.suffix == ".txt")
    pyproject_paths = sorted(path for path in files if path.name == "pyproject.toml")
    if not requirement_paths and not pyproject_paths:
        return {"status": "UNAVAILABLE", "summary": "no supported Python dependency manifest found",
                "errors": ["expected requirements*.txt or pyproject.toml under root"]}
    requirements = _requirement_lines(requirement_paths)
    declarations: dict[str, str] = {}
    for line in requirements:
        match = re.match(r"^([A-Za-z0-9_.-]+)(?:\[[^]]+\])?\s*(.*)$", line)
        if match:
            declarations[re.sub(r"[-_.]+", "-", match.group(1)).lower()] = match.group(2).strip()
    warnings: list[str] = []
    for pyproject in pyproject_paths:
        if tomllib is None:
            warnings.append(f"{pyproject.relative_to(root)} exists but tomllib is unavailable; use Python 3.11+ for TOML dependency parsing")
            continue
        try:
            data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
            deps = data.get("project", {}).get("dependencies", [])
            optional = data.get("project", {}).get("optional-dependencies", {})
            all_deps = list(deps) + [x for values in optional.values() for x in values]
            for line in all_deps:
                match = re.match(r"^([A-Za-z0-9_.-]+)(?:\[[^]]+\])?\s*(.*)$", line)
                if match:
                    declarations[re.sub(r"[-_.]+", "-", match.group(1)).lower()] = match.group(2).strip()
        except (OSError, UnicodeError, ValueError) as exc:
            return {"status": "FAIL", "summary": "pyproject dependency metadata is invalid",
                    "errors": [f"{pyproject.relative_to(root)}: {exc}"]}
    installed: dict[str, str] = {}
    for dist in importlib.metadata.distributions():
        name = dist.metadata.get("Name")
        if name:
            installed[re.sub(r"[-_.]+", "-", name).lower()] = dist.version
    missing = sorted(name for name in declarations if name not in installed)
    exact_mismatch = []
    unverified = []
    for name, spec in declarations.items():
        if name not in installed or not spec:
            continue
        if spec.startswith("==") and not spec.startswith("==="):
            expected = spec[2:].split(",")[0].strip()
            if expected and installed[name] != expected:
                exact_mismatch.append({"name": name, "required": expected, "installed": installed[name]})
        elif spec and not spec.startswith("@"):
            unverified.append({"name": name, "specifier": spec, "installed": installed[name]})
    dependency_status = "FAIL" if missing or exact_mismatch else "LIMIT" if unverified or warnings else "PASS"
    return {"status": dependency_status,
            "summary": "dependency inventory compared with current Python environment",
            "manifests": [str(path.relative_to(root)) for path in requirement_paths + pyproject_paths],
            "declared": declarations, "missing": missing, "exact_version_mismatch": exact_mismatch,
            "specifier_review_required": unverified, "installed_distribution_count": len(installed),
            "warnings": warnings + (["non-exact version specifiers are listed for review; no approximate version comparison is attempted"] if unverified else []),
            "read_only": True, "limitation": "checks Python distributions only; does not resolve extras, markers, VCS dependencies, OS packages, or transitive constraints"}


def mcp_audit(target: str) -> dict[str, Any]:
    path = Path(target).expanduser().resolve()
    if not path.is_file():
        return {"status": "UNAVAILABLE", "summary": "MCP source file unavailable", "errors": [str(path)]}
    try:
        if path.stat().st_size > MAX_FILE_BYTES:
            return {"status": "LIMIT", "summary": "MCP source exceeds scan budget", "errors": [str(path)]}
        tree = ast.parse(path.read_bytes(), filename=str(path))
    except (OSError, SyntaxError, UnicodeError) as exc:
        return {"status": "FAIL", "summary": "MCP source could not be parsed", "errors": [f"{type(exc).__name__}: {exc}"]}
    tools: list[str] = []
    findings: list[dict[str, Any]] = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        decorated = any(isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute)
                        and d.func.attr == "tool" for d in node.decorator_list)
        if not decorated:
            continue
        tools.append(node.name)
        for child in ast.walk(node):
            if not isinstance(child, ast.Call):
                continue
            func = child.func
            name = func.id if isinstance(func, ast.Name) else func.attr if isinstance(func, ast.Attribute) else ""
            if name in {"eval", "exec", "system", "popen"}:
                findings.append({"tool": node.name, "line": child.lineno, "call": name, "risk": "dynamic execution"})
            if isinstance(func, ast.Attribute) and func.attr in {"write_text", "write_bytes", "unlink", "rmdir", "rename", "replace"}:
                findings.append({"tool": node.name, "line": child.lineno, "call": func.attr, "risk": "filesystem mutation"})
            if isinstance(func, ast.Name) and func.id in {"open"} and len(child.args) > 1:
                mode = child.args[1]
                if isinstance(mode, ast.Constant) and isinstance(mode.value, str) and any(x in mode.value for x in "wax+"):
                    findings.append({"tool": node.name, "line": child.lineno, "call": "open(write-mode)", "risk": "filesystem mutation"})
    return {"status": "FAIL" if findings else "PASS", "summary": "MCP tool source static audit complete",
            "source": str(path), "tools_found": sorted(tools), "findings": findings,
            "read_only": True, "limitation": "AST heuristic only; helper calls, imported behavior, runtime configuration and transitive effects require manual review"}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="agentkit-quality", description=__doc__)
    parser.add_argument("--version", action="version", version=VERSION)
    sub = parser.add_subparsers(dest="action", required=True)
    p = sub.add_parser("impact-map", help="Map static Python reverse dependencies and affected tests.")
    p.add_argument("--root", default="."); p.add_argument("--base", default="HEAD"); p.add_argument("--changed", action="append", default=[])
    p = sub.add_parser("verify-plan", help="Generate a read-only verification command plan.")
    p.add_argument("--root", default="."); p.add_argument("--base", default="HEAD")
    p = sub.add_parser("env-diff", help="Compare two AgentKit probe JSON snapshots.")
    p.add_argument("--left", required=True); p.add_argument("--right", required=True)
    p = sub.add_parser("report-diff", help="Compare two JSON check reports.")
    p.add_argument("--left", required=True); p.add_argument("--right", required=True)
    p = sub.add_parser("skill-sync-check", help="Compare source and installed skill trees by SHA-256.")
    p.add_argument("--source", required=True); p.add_argument("--destination", required=True)
    p = sub.add_parser("dependency-check", help="Compare declared Python dependencies with installed distributions.")
    p.add_argument("--root", default=".")
    p = sub.add_parser("mcp-audit", help="Run a bounded AST audit of MCP tool functions.")
    p.add_argument("--target", default="TOOLS/AgentKit/agentkit_mcp.py")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.action == "impact-map":
            report = impact_map(Path(args.root), args.base, args.changed)
        elif args.action == "verify-plan":
            report = verify_plan(Path(args.root), args.base)
        elif args.action == "env-diff":
            report = env_diff(args.left, args.right)
        elif args.action == "report-diff":
            report = report_diff(args.left, args.right)
        elif args.action == "skill-sync-check":
            report = skill_sync_check(args.source, args.destination)
        elif args.action == "dependency-check":
            report = dependency_check(Path(args.root))
        else:
            target = Path(args.target)
            if not target.is_absolute():
                target = Path.cwd() / target
            report = mcp_audit(str(target))
    except (OSError, subprocess.TimeoutExpired, ValueError) as exc:
        report = {"status": "FAIL", "summary": "quality command failed safely", "errors": [f"{type(exc).__name__}: {exc}"]}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report.get("status") == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
