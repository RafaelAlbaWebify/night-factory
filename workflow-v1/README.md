# Night Factory — Workflow Runtime 1.0 (candidate)

## What is actually reusable

A persistent, isolated **V8.6-compatible two-stage Developer → Reviewer workflow executor**, using the archived engine from the accepted 0.4.4 pilot (SHA-256 pinned). It is **not** a copy of the one-off 0.4.4 retry sequence. It supports new V4 workflows with independently supplied unit acceptance tests and exact `review.md`/`verdict.json` outputs.

This first stable-capability candidate offers **CLI use**. It does **not** modify the frozen V8.6 installation or Control Center 0.9.6.2. GUI integration is deliberately deferred until Omarchy's clean acceptance passes. The previously accepted pilot remains untouched; it is not automatically migrated.

## One-time installation

Extract ZIP to `~/Downloads`, then run:

```bash
python3 -B ~/Downloads/night-factory-workflow-stable-100/onepass.py --install
```

This runs focused offline regression tests before installing the side-by-side runtime at `~/.local/share/night-factory/workflow-v1`, with launcher `~/.local/bin/night-factory-workflow`. It refuses to overwrite an existing installation or command. No model calls during install.

## Real use

Use an existing isolated **Control Center staged V4 task** (directory containing `workflow.json`, inputs and optional parent `MANIFEST.json`), or another V8.6 V4 task with exactly one Developer and one Reviewer stage.

```bash
night-factory-workflow prepare --source /path/to/candidate-task --task task-example
night-factory-workflow status --task task-example
night-factory-workflow run --task task-example --authorize-real
night-factory-workflow verify --task task-example
```

`prepare` copies the input to a PRIVATE persistent workspace separate from live V8.6; after preparation, original staging files are not changed. `run` performs at most **one real free OpenCode DeepSeek V4.1 Flash request per unfinished stage**, after explicit authorization. Stage commits and failure claims persist. Developer and Reviewer each run via the original V8.6 Bubblewrap sandbox and network allowlist, with independent sandboxed unittest validation and a strict review gate. No paid fallback, no unattended scheduling, no model retry after an uncertain interruption.

**Important limitation:** this is a two-stage software-workflow slice, not all V8.6/V9 workflow types. It is not production-accepted until an Omarchy environment installation, read-back and one controlled fresh-task run (with explicit user authorization) pass. This uses a proven pilot mechanism but generality has only offline fixture evidence until then.

## Completion and safety

`verify` checks commits and their input signatures without running models. Output is available inside `~/.local/share/night-factory/workflow-v1/data/factory-results/<task>/`. A model finding blockers leads to a blocked review, **not an approval**. An unsuccessful / interrupted real request is not retried automatically: diagnose before any new authorized attempt. Never copy credentials into tasks. This module deliberately uses OpenCode's existing credentials and does not require OpenRouter keyring access.
