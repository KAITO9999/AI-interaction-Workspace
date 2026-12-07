# AgentKit — plan

## P1 — Verify smartphone profiles on an Android test environment

- **Outcome:** validate profile gating against an actual Android emulator or physical device, separately from static preflight.
- **Prerequisite:** a representative Android project/APK, emulator or authorized device, and a repeatable test procedure.
- **Checks:** run low-end (4 GB / Android 11) and mid-end (8 GB / Android 15) cases where available; confirm rejection/skip behavior and record device OS, memory limits, logs and results.
- **Complete when:** runtime results are reproducible and static preflight results remain clearly separated from runtime evidence.
- **Current state:** not run; the current feature is a static test-plan/preflight only.

## P2 — Validate memory-budget realism with representative devices

- **Outcome:** decide whether additional CPU/GPU/core/thermal constraints are justified.
- **Prerequisite:** measured data from named device classes or a user-approved hardware matrix.
- **Complete when:** every added parameter has a source or measurement and an explicit rationale; do not invent values to fill gaps.
- **Current state:** RAM budgets are set to 4/8/12/16 GB; no other hardware parameters were found in the current AgentKit source to tune.

## P3 — Conservative changed-test selection

- **Outcome:** reduce unnecessary test execution for narrow Python changes without silently omitting tests when dependency mapping is uncertain.
- **Implementation:** `agentkit-work test-select` reads Git changed paths, includes untracked files, maps direct Python imports/conventional test names, and returns explicit unittest argv arrays without executing them.
- **Fallback:** ambiguous mappings, non-Python source/configuration changes, package export changes, deleted tests, parse errors, or missing test inventory require full-suite execution.
- **Complete when:** regression tests cover targeted mapping, full-suite fallback, docs-only changes, untracked tests and invalid base refs; CI passes; the non-executing nature and heuristic limits are documented.
- **Current state:** implementation and regression tests are on a review branch; hosted CI passed (106 tests, Python compilation, shell syntax, provenance and Markdown links). Termux/target virtual-Linux execution remains unverified.

## P4 — Bounded read-only quality workflows

- **Outcome:** add reusable inspection commands for impact mapping, verification planning, environment/report diffs, skill-tree synchronization, Python dependency checks, and MCP static audits.
- **Implementation:** `agentkit_quality.py` uses the existing shared process supervisor; the MCP connector exposes one allowlisted wrapper. Termux gets an independent installer that includes the shared process runner and enforces a combined 3 MiB payload ceiling.
- **Safety:** no package installation, file mutation, arbitrary shell execution, or automatic execution of generated verification commands. Static analysis must report uncertainty and scan limits.
- **Complete when:** full unit tests, Python/shell syntax, Ruff/ShellCheck, provenance, Markdown links, Termux install smoke test, and hosted CI pass.
- **Current state:** complete. 121 local tests, lint, syntax, provenance, Markdown links, Termux installation/smoke test, and hosted CI run [47733357320](https://github.com/KAITO9999/AI-interaction-Workspace/actions/runs/47733357320) pass. Termux installation is active; PR [#23](https://github.com/KAITO9999/AI-interaction-Workspace/pull/23) is open and unmerged. Optional MCP SDK runtime remains unverified.
