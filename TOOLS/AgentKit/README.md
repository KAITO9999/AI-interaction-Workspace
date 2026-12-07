# AgentKit — environment discovery and workflow helpers

Core CLI: version 0.1.0. Extension CLI: version 0.2.0. Python standard library only. Python 3.9+ is recommended.

## Core CLI

    python3 TOOLS/AgentKit/agentkit.py --help
    python3 TOOLS/AgentKit/agentkit.py probe --root . --json /tmp/agentkit-report.json
    python3 TOOLS/AgentKit/agentkit.py probe --root . --list-files
    python3 TOOLS/AgentKit/agentkit.py locate path/to/file.py --start 20 --end 50
    python3 TOOLS/AgentKit/agentkit.py versions --root . --output /tmp/agentkit-capabilities.md
    python3 TOOLS/AgentKit/agentkit.py fetch-probe https://github.com/OWNER/REPOSITORY.git --timeout 5

The core probe reports a curated set of known commands and format hints. This is heuristic: finding a command does not prove a target project builds or runs.

## Extension CLI

Run:

    python3 TOOLS/AgentKit/agentkit_ext.py --help

### 1. Enumerate actual PATH executables

    python3 TOOLS/AgentKit/agentkit_ext.py commands
    python3 TOOLS/AgentKit/agentkit_ext.py commands --filter rust
    python3 TOOLS/AgentKit/agentkit_ext.py commands --all-path-entries --format tsv
    python3 TOOLS/AgentKit/agentkit_ext.py commands --format json --output /tmp/path-command-inventory.json

The inventory scans executable files in PATH without running them. By default, it keeps the first command name in PATH order. The all-path-entries option also lists shadowed duplicates. Shell built-ins, aliases and functions are not included. Output paths may reveal local usernames or installation layouts; do not commit raw environment inventories without review and sanitization.

### 2. TypeScript to JavaScript compilation

    python3 TOOLS/AgentKit/agentkit_ext.py compile-ts --root path/to/project
    python3 TOOLS/AgentKit/agentkit_ext.py compile-ts --root path/to/project --check
    python3 TOOLS/AgentKit/agentkit_ext.py compile-ts --root path/to/project --file src/main.ts --out-dir dist

This helper uses an existing tsc executable and never installs packages automatically. If tsconfig.json exists, it compiles the project configuration; do not combine project mode with explicit file arguments. Without a config, .ts files use ES2022/ESNext defaults. .tsx requires tsconfig.json so JSX settings are not guessed. Default output directory is dist; confirm runtime/module expectations before running the generated JavaScript. The check option uses no-emit type checking.

### 3. Record who changed what, and which work mode was used

    python3 TOOLS/AgentKit/agentkit_ext.py record-change --root . --actor ai --mode mixed --summary "Add and test environment tooling" --path TOOLS/AgentKit/agentkit_ext.py --path TOOLS/AgentKit/tests/test_agentkit_ext.py

Required values:
- actor: ai or human, depending on who authored/materially edited the files. If both made distinct changes, add separate records.
- mode: online if remote services/network were used, offline if only local resources were used, mixed if both.
- summary and one or more changed paths, each passed as a repeated path argument.

By default, records append to LOGS/change-ledger.jsonl. Review before committing. The PR CI verifies append-only behavior and path coverage. This is a workflow label, not proof of identity and not a replacement for Git history.

Never record raw prompts, conversations, access tokens, private URLs or personal data.

### 4. Static Minecraft add-on audit

    python3 TOOLS/AgentKit/agentkit_ext.py audit-addon /path/to/ReForge_Visuals-3.24.1.mcaddon
    python3 TOOLS/AgentKit/agentkit_ext.py audit-addon /path/to/addon.mcaddon --json /tmp/addon-audit.json

The audit checks ZIP CRC and member paths, parses JSON, compares BP/RP manifest versions and dependencies, and uses Node --check on JavaScript when Node is present. It does not extract the archive, validate every Minecraft schema or prove runtime behavior. In-world and Content Log checks remain separate.

## 6. Read-only quality workflows

Run the standalone quality CLI:

    python3 TOOLS/AgentKit/agentkit_quality.py --help
    python3 TOOLS/AgentKit/agentkit_quality.py impact-map --root . --base HEAD
    python3 TOOLS/AgentKit/agentkit_quality.py verify-plan --root . --base HEAD
    python3 TOOLS/AgentKit/agentkit_quality.py env-diff --left before-probe.json --right after-probe.json
    python3 TOOLS/AgentKit/agentkit_quality.py report-diff --left before-report.json --right after-report.json
    python3 TOOLS/AgentKit/agentkit_quality.py skill-sync-check --source source-skill --destination installed-skill
    python3 TOOLS/AgentKit/agentkit_quality.py dependency-check --root .
    python3 TOOLS/AgentKit/agentkit_quality.py mcp-audit --target TOOLS/AgentKit/agentkit_mcp.py

The seven commands are read-only: they do not edit project files, install packages, or execute a generated verification plan. `impact-map` is a static Python import graph, not a complete runtime dependency graph; dynamic imports and scan limits lower confidence. `verify-plan` returns argv commands for review and does not run them; unclassified configuration/source paths produce `LIMIT` rather than an optimistic PASS. `env-diff` and `report-diff` compare supplied JSON snapshots. `skill-sync-check` compares file hashes. `dependency-check` reads supported Python dependency manifests and the current interpreter's installed distributions; version ranges are flagged for review rather than guessed. `mcp-audit` uses bounded AST heuristics and is not a security proof.

All recursive scans skip symlinks and common generated/dependency directories and are bounded to 10,000 files, 1 MB per file and 50 MB total. A `LIMIT` result means the scan was incomplete. The CLI uses the existing `agentkit_process.py` supervisor.

For a separate lightweight Termux installation (combined Python payload under 3 MiB):

    sh TOOLS/AgentKit/install-quality.sh
    "$HOME/.local/bin/agentkit-quality" --help

The installer refuses to overwrite an existing destination and installs the quality CLI plus its shared process runner under `~/.local/share/agentkit-quality`. Add `~/.local/bin` to PATH if you want to invoke `agentkit-quality` without its full path. This standalone installation is independent of the AgentKit repository checkout.

## Install the Codex skill

From the repository root, run `sh TOOLS/AgentKit/install-skill.sh`. The helper copies the skill instructions, AgentKit scripts, references, and MCP connector into `~/.codex/skills/agentkit` (or `$CODEX_HOME/skills/agentkit` when set). It updates shipped files and leaves other files in the destination untouched.

## Optional standard MCP connector

A read-only MCP server for ChatGPT custom MCP apps and other MCP hosts is available separately. It exposes selected AgentKit inspection tools through Streamable HTTP or stdio, with explicit configured-root allowlisting. See [MCP_CONNECTOR.md](MCP_CONNECTOR.md) and [HYAI_INTEGRATION.md](HYAI_INTEGRATION.md). The connector does not expose arbitrary shell commands, package installation, file writes, or Android actions.

## Security and limitations

- No privilege escalation, restriction bypass or credential discovery. Package installation is opt-in only through the resolver's explicit `--install` flag.
- Discovered PATH executables are never invoked by the command inventory.
- fetch-probe performs one read-only git ls-remote attempt and stops on the first error/timeout; it does not clone.
- Core shell fallback is deliberately reduced and is not feature-equivalent to Python.
- File and command scans skip common dependency/build directories.
- Local outputs may contain environment paths; inspect them before publication.

## Tests

    python -m unittest discover -s TOOLS/AgentKit/tests -v
    python -m py_compile TOOLS/AgentKit/agentkit.py TOOLS/AgentKit/agentkit_ext.py TOOLS/AgentKit/agentkit_resolve.py

### 5. Resolve a missing command or use a Python fallback

    python3 TOOLS/AgentKit/agentkit_resolve.py json-check path/to/data.json
    python3 TOOLS/AgentKit/agentkit_resolve.py search path/to/project --pattern TODO
    python3 TOOLS/AgentKit/agentkit_resolve.py find-files path/to/project --pattern config
    python3 TOOLS/AgentKit/agentkit_resolve.py archive-list path/to/archive.zip
    python3 TOOLS/AgentKit/agentkit_resolve.py sha256 path/to/file
    python3 TOOLS/AgentKit/agentkit_resolve.py json-check --json-report

The resolver's JSON inventory mode only detects commands; normal task mode executes a fixed, task-specific argument list for the selected command. Use `--prefer-fallback` to run the Python standard-library equivalent even if an external command exists. Current fallbacks support JSON validation, text search, file-name search, ZIP listing, and SHA-256 hashing. They are not claimed to be fully compatible with jq, ripgrep, fd, unzip, or platform-specific options.

Package installation is **off by default**. `--install` explicitly permits one bounded attempt to install the preferred command even if a less-preferred alternative exists. Only fixed package mappings are accepted. On Termux, the resolver uses `pkg`; elsewhere it supports detected package managers with known mappings. It does not invoke a shell or sudo, does not retry a failed install, and verifies the command appears on PATH afterward. Package-manager behavior and permissions vary by operating system; review the printed command before using this option. A successful installation is not proof that the original task worked; rerun and validate the intended operation.

### 6. Termux-derived tool candidates

See [TERMUX_TOOL_CANDIDATES.md](TERMUX_TOOL_CANDIDATES.md) for the observed Termux command inventory summary and non-duplicating feature proposals. The resolver also supports 7-Zip for archive listing and Termux's `pkg` package manager when running in a detected Termux environment.

### 7. Smartphone test profiles

Build a default smartphone profile matrix and check Android minimum-SDK compatibility:

```sh
python3 TOOLS/AgentKit/mobile_test.py --root path/to/android-project
python3 TOOLS/AgentKit/mobile_test.py --root path/to/android-project --profile low-end
python3 TOOLS/AgentKit/mobile_test.py --root path/to/android-project --android-version 11 --json /tmp/mobile-test-plan.json
```

When `--profile` is omitted, all profiles are assigned automatically: low-end 4 GB / Android 11 (API 30), mid-end 8 GB / Android 15 (API 35), mid-high 12 GB / no default Android target, and high-end 16 GB / no default Android target. A known minSdk higher than the selected target API rejects that profile; an unknown minSdk blocks version-gated checks for review. See [MOBILE_TESTING.md](MOBILE_TESTING.md) for details.

This is a static compatibility preflight and test-plan generator only. It does not launch an emulator, install an APK, or measure real-device performance.


## Python-first workflow tools (`agentkit_work.py`)

These tools are additive; they do not replace the core probe, command resolver, TypeScript compiler, provenance recorder, add-on audit, or mobile preflight.

```sh
python3 TOOLS/AgentKit/agentkit_work.py --help
python3 TOOLS/AgentKit/agentkit_work.py repo-check --root . --json
python3 TOOLS/AgentKit/agentkit_work.py lint-python --root . --json
python3 TOOLS/AgentKit/agentkit_work.py audit-shell --root . --dialect sh --json
python3 TOOLS/AgentKit/agentkit_work.py sqlite-inspect path/to/data.db --row-counts --integrity-check --json
python3 TOOLS/AgentKit/agentkit_work.py artifact-inspect path/to/file --json
python3 TOOLS/AgentKit/agentkit_work.py context --root . --target TOOLS/AgentKit/agentkit_work.py --start 1 --end 80 --json
python3 TOOLS/AgentKit/agentkit_work.py context --root . --target TOOLS/AgentKit --pattern "def context_inspect" --max-lines 20 --json
python3 TOOLS/AgentKit/agentkit_work.py test-select --root . --base origin/main --json
```

- `repo-check` invokes Git itself for status, staged/unstaged whitespace checks and summaries. If Git or a Git worktree is absent, it fails explicitly; it does not simulate Git.
- `lint-python` uses `ruff check` when available; otherwise it runs `agentkit_lint.py`'s Python-AST fallback: syntax validation, unused-import checks (F401-like), bare-except checks (E722-like), and mutable literal default checks. This limited rule set is **not Ruff-equivalent** and can miss issues or report scope-related false positives.
- `audit-shell` uses ShellCheck when available; otherwise it combines the explicitly selected `sh -n` or `bash -n` syntax checker with `agentkit_lint.py` heuristics for unquoted expansions (SC2086-like), unquoted command substitutions (SC2046-like), exported command substitutions (SC2155-like), legacy backticks (SC2006-like), and delayed exit-status checks (SC2181-like). This small line-based rule set is **not ShellCheck-equivalent**; review findings manually.
- `sqlite-inspect` uses Python's standard-library SQLite binding in read-only mode; arbitrary SQL is not accepted. Row counts and integrity checks are opt-in.
- `artifact-inspect` computes SHA-256 and checks a small magic-byte allowlist within a byte budget; when the official `file` utility is available, it also records that utility's description. The Python magic list is only a fallback hint, not a full replacement for `file`. It never executes files; unknown file types remain unknown.
- `context` reads bounded line ranges or matching lines and emits machine-readable JSON when requested. It excludes dependency/build directories, rejects root escapes and skips symlinks during recursive scans. Default limits are 250 output lines and 1 MB of scanned file content.

All external commands use argument arrays (no shell expansion), bounded timeouts, and bounded report excerpts. A fallback only provides the explicitly named subset; it is not a general reimplementation of the upstream command. Run the test suite with `python3 -m unittest discover -s TOOLS/AgentKit/tests -v`.

## Keep verification running during edits

`agentkit_watch.py` reruns an explicit verification command when watched files change. Run it in a separate terminal while editing:

```sh
python3 TOOLS/AgentKit/agentkit_watch.py --root . --watch TOOLS/AgentKit --max-runs 25 -- python3 -m unittest discover -s TOOLS/AgentKit/tests -v
```

The watcher performs one initial run unless `--no-initial-run` is supplied, then polls file content hashes and reruns after a quiet/debounce period. It uses an argument vector without shell evaluation, bounds polling interval, command timeout, number of runs, watched file count, total scanned bytes, and captured output. Default limit is 25 runs. Stop it with Ctrl-C. Its exit status reflects the verification runs and scan warnings; a clean watcher exit does not prove runtime behavior beyond the supplied command.

## Upstream behavior references

The wrappers intentionally invoke the upstream command rather than reimplementing its full behavior. Recheck these references when changing arguments or fallback claims:

- [Git `status`](https://git-scm.com/docs/git-status) and [Git `diff`](https://git-scm.com/docs/git-diff): repository state, staged/unstaged differences, whitespace checks and stable porcelain output.
- [Ruff `check`](https://docs.astral.sh/ruff/configuration/): actual linting behavior and supported output formats. The Python `compile()` fallback only checks syntax.
- [ShellCheck](https://github.com/koalaman/shellcheck): shell static analysis. `sh -n`/`bash -n` only check syntax.
- [Python `sqlite3`](https://docs.python.org/3/library/sqlite3.html) and [SQLite URI filenames](https://www.sqlite.org/uri.html): read-only `mode=ro` behavior.
- [`file(1)` manual](https://man7.org/linux/man-pages/man1/file.1.html): upstream file-type description. The Python magic-byte allowlist is deliberately incomplete.


### Dependency-free static-analysis fallback

Run the limited native checks directly when investigating the fallback itself:

```sh
python3 TOOLS/AgentKit/agentkit_lint.py python TOOLS/AgentKit/agentkit_work.py
python3 TOOLS/AgentKit/agentkit_lint.py shell --dialect sh TOOLS/AgentKit/agentkit
```

The fallback intentionally has no third-party dependencies and does not download/install anything. Its Python rules use `ast`; its shell rules are conservative line heuristics and do not parse full shell grammar. Upstream Ruff/ShellCheck remain preferred whenever present. Native fallback findings cause `lint-python` / `audit-shell` to fail so they cannot silently pass CI; distinguish warnings from syntax errors in the JSON report. Tests cover both rule behavior and false-positive boundaries.


### Shared process supervision and result consistency

The workflow tools now share a standard-library process supervisor. It invokes argv arrays without a shell, disables stdin, drains stdout and stderr concurrently, retains a bounded tail of each stream, closes both pipe objects, and reports timeout, launch failure, output-capture failure, and truncation explicitly. On POSIX, a timed-out command is started in its own session and its process group receives TERM followed by KILL. A deliberately detached descendant that creates a new session is outside that guarantee.

Machine-readable status values have consistent meanings: PASS means the check completed with no detected issue; FAIL means an issue or command failure was observed; TIMEOUT means the overall deadline was reached; UNAVAILABLE means the required executable or a valid target set was unavailable; LIMIT means a scan, input, finding, or diagnostic-output budget prevented a complete report. A partial report must not be interpreted as a clean pass. Context search on an existing but empty/excluded-only directory is a valid zero-hit search; automatic lint scans with no eligible source files are unavailable instead.

Discovery prunes common dependency/build directories, skips symlinks, and fails closed above 10,000 files. Static-analysis input is capped at 5 MB per file and 50 MB total; the fallback reports at most 500 findings. Ruff and ShellCheck calls are split into batches of up to 100 paths under one overall deadline. Watch snapshots have their own 10,000-file and 100 MB limits. These bounds are intentional; narrow a target instead of assuming a partial scan was complete.

The process runner follows Python's subprocess API and cleanup cautions: [Python 3.12 subprocess documentation](https://docs.python.org/3.12/library/subprocess.html). Ruff's supported check options are documented in [Ruff configuration and CLI documentation](https://docs.astral.sh/ruff/configuration/). ShellCheck remains the preferred shell analyzer; see the [ShellCheck upstream project](https://github.com/koalaman/shellcheck#readme). None of these native fallbacks claim feature parity with the upstream analyzers.


### Runtime command integration

All AgentKit runtime subprocess launches are routed through agentkit_process.py. This includes repository reachability checks and version probes (agentkit.py), TypeScript and addon JavaScript checks (agentkit_ext.py), Git metadata lookup, resolver commands (agentkit_resolve.py), static analysis (agentkit_work.py), and watcher verification (agentkit_watch.py). Unit-test harnesses naturally continue to use subprocess APIs to launch the tools under test.

The runner supports live stdout/stderr forwarding while retaining only bounded diagnostic tails, a progress callback for long-running operations, byte/line accounting, a shared deadline, and POSIX process-group cleanup. This allows user-facing commands to remain responsive without keeping unlimited captured output in memory. If a diagnostic report is truncated, the relevant checker returns or emits a LIMIT / truncation indication rather than silently claiming a complete inspection.

Latest hosted validation: [GitHub Actions run 40156135136](https://github.com/KAITO9999/AI-interaction-Workspace/actions/runs/40156135136) passed all **98 unit tests**, Python compilation, POSIX shell syntax, change-ledger provenance, and local Markdown-link validation. This is hosted Ubuntu evidence; Termux/device runtime testing remains unverified.


### 8. Select relevant tests from Git changes

```sh
python3 TOOLS/AgentKit/agentkit_work.py test-select --root . --base origin/main --json
```

`test-select` compares tracked changes against the supplied commit/ref and also includes untracked, non-ignored files. It identifies unittest files by direct Python imports and conventional `test_<module>.py` names, then returns explicit argument arrays for the selected test commands. It does **not** execute tests; review the JSON and run the returned argv arrays.

The selector is intentionally conservative: ambiguous module names, package `__init__.py` changes, non-Python source/configuration changes, deleted tests, or unparseable test files select the full suite instead. Documentation-only changes select no tests. The mapping is static and cannot prove transitive runtime dependencies; use full CI for release, broad refactors, or whenever the selected set is uncertain. Use `--base HEAD` (the default) to select against the current working tree, including staged and untracked files.
