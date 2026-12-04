# Night Factory

An autonomous software development and verification system for explicitly authorized jobs on Linux/Omarchy. The current operational slice supports prepared V4 tasks with a Developer followed by a Reviewer, independent deterministic acceptance, durable scheduling, desktop notifications, and a local graphical control center. It does not yet convert arbitrary free-text plans into executable jobs.

## Start here

- [STATUS.md](STATUS.md): authoritative current acceptance, limitations, decisions, and next objective.
- [AGENTS.md](AGENTS.md): standing implementation and safety rules.
- [Workflow Runtime 1.0](workflow-v1/README.md): CLI contract and isolated execution.
- [Control Center Cycle 1.5](control-center-cycle-v1/README.md): scheduling UI, acceptance harness, and installation contract.
- [Evidence](evidence/): previous acceptance data, not a fresh CI result.

The older README files shipped with the components describe historical releases. Where they differ, STATUS.md controls the current operational scope; their original bytes are preserved for provenance.

## Architecture

```text
Prepared V4 package + explicit authorization
        |
Control Center Cycle 1.5 -> autonomous queue -> Workflow Runtime 1.0
        |                       |                   |
        |                       |          Developer -> deterministic tests -> Reviewer
        |                       |                   |
        |                       +------- independent verify / accepted or needs_review
        |                                           |
        +---------------- read-only state / result --+   (accepted stage projection)
```

The runtime invokes the pinned free OpenCode model through the archived V8.6 engine. Agent execution is isolated; successful model output alone is not acceptance. The queue is single-worker and does not automatically retry uncertain executions. The accepted runtime supervises observable model progress with bounded inactivity and emergency limits; an explicit operator recovery can resume a known timed-out Reviewer without repeating a committed Developer. See STATUS.md for observed acceptance and limitations. The GUI is a loopback-only server with a per-session token and Host/Origin checks. Prepared V4 candidates, not V9 drafts, are the executable input contract.

## Source and deployment mapping

| Repository path | Existing installed location |
|---|---|
| `workflow-v1/` | `~/.local/share/night-factory/workflow-v1/` |
| `autonomous-queue-v1/` | `~/.local/share/night-factory/autonomous-queue-v1/` |
| `control-center-cycle-v1/app/` | `~/.local/share/night-factory/control-center-cycle-v1/` |
| `control-center-cycle-v1/` | Cycle 1.5 original installer and acceptance harness |

Operational state, job input/output, personal launchers, credentials, and machine-specific service settings are not part of this public repository. Existing CLI launchers are `~/.local/bin/night-factory-workflow` and `~/.local/bin/night-factory-queue`. The existing user systemd queue timer and service schedule execution. Their full deployment definitions (apart from the versioned timeout drop-in), plus the original runtime/queue installers and acceptance suites, are not captured in this initial source baseline. Do not claim a reproducible clean installation of the complete system yet.

The two archived V8.6 files are byte-identical copies required by the existing component import layout. Do not deduplicate or edit them in this baseline. Expected SHA-256: `39fd119c78e87410a6e58542e1b8890916038f5bdf95158a0c354a01b75bc68b`.

## Use the existing installation

Select a prepared V4 package under Downloads from Control Center > Trabajos > Programar trabajo real. Choose a new identifier and scheduled time, and explicitly authorize the execution. The queue prepares the job offline and the existing user timer executes it. Inspect the result after completion.

Read-only queue status: `night-factory-queue status`. Runtime status and independent verification of an existing task: `night-factory-workflow status --task TASK` and `night-factory-workflow verify --task TASK`. The latter verifies recorded commits/signatures without invoking models. Never submit or run a real task as part of routine documentation or UI regression work.

## Existing validation

From the repository, `python3 -B control-center-cycle-v1/onepass.py` uses the existing offline checks and isolated Chromium browser harness. It does not install or launch the GUI unless corresponding flags are provided. Do not use installation flags against a working deployment. The original full-system deployment remains separate.

Prerequisites for real operation include Linux, Python, Bubblewrap, the pinned OpenCode 2.2.6 installation and the free model route; the existing GUI browser acceptance uses Chromium. These external programs and credentials are not bundled. No paid fallback or billable automation is authorized.

Git is the technical source of truth; GitHub is the public continuity reference. The installed runtime is not itself a Git checkout. Synchronize reviewed changes and verify installed files before claiming deployment. No license grant is added by this consolidation; the owner has not selected a repository license.
