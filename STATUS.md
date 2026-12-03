# Night Factory — current state

**Reference date: 2026-12-03.** Initial source baseline assembled from the installed components and accepted Cycle 1.5 package. This is a source continuity reference, not a new product release or a full clean-install qualification.

## Workflow Studio integration candidate (not accepted)

The candidate branch implements a read-only V4 stage projection from the private runtime state, durable call claims and committed validation/review summaries. It verifies the recorded stage signature and hashes of the displayed summary files (not a fresh full artifact verification). It distinguishes a recorded start from a live process, and recorded queue acceptance from model completion. The existing GUI renderer now navigates real jobs and refreshes stage changes while preserving focus. No production runtime, queue, V8.6, agent or service changes. No new dependencies.

Offline acceptance in the isolated creation environment: 28/28 Python checks PASS (12 focused reader + 7 existing LIVE + 9 existing Cycle); JavaScript syntax PASS. Chromium cannot complete even a trivial headless smoke check in that environment. Extended isolated Chromium E2E is prepared but not yet passed; actual installed runtime projection and deployment are pending. The accepted reference remains the initial Cycle 1.5 baseline on main until the full gate passes. Do not claim delivery, run models, or rerun the previous real job.

## Accepted operational scope and location

| Component | Reference | Status |
|---|---|---|
| Archived engine | V8.6 | Frozen; source hash pinned |
| Model qualification | 0.3.3 | Historical 3-model PASS reported; original report not included |
| Router acceptance | 0.3.5 | Historical accepted reference; original report not included |
| Credential keyring | 0.3.8 | Historical reference; secrets excluded |
| Workflow Runtime | 1.0 | Installed; real minimal two-stage case accepted |
| Queue acceptance | 1.1.1 | Historical reference; original suite not included |
| Queue + notifications | 1.2 | Installed source captured; autonomous scheduling demonstrated |
| Control Center Cycle | 1.5 | Installed source matches all 47 files of original package; existing E2E PASS |

Installed root: `~/.local/share/night-factory/`. Component paths and launchers are documented in README.md. Predecessor Control Center LIVE 1.3 is preserved locally but not duplicated here. Source snapshot includes runtime and queue code plus original Cycle 1.5 package and tests. Original runtime/queue installation bundles and systemd service/timer definitions are not yet versioned. No new release or deployment is claimed.

## Evidence to reuse, not rerun without a reason

- [Cycle 1.5 browser acceptance](evidence/control-center-cycle-150.json): prior 12/12 checks PASS, isolated queue, no model execution. The 47 installed application files matched their original package byte for byte in the source snapshot.
- [Minimal real workflow summary](evidence/minimal-workflow-acceptance.json): one queued job accepted; Developer and Reviewer each completed in one real free-model attempt, 6/6 deterministic tests passed, Reviewer PASS, independent verification exit 0. Total elapsed time 52.14 s. This is a greeting-function infrastructure qualification, **not an effective audit of another application's anchors**; the local job identifier and raw private files are deliberately omitted. The Reviewer used the same model independently, not a different model. Stage commit hashes were recorded locally; they were not independently recomputed during the documentation block.
- Both archived engine copies in this source baseline match the expected SHA-256. The real installed runtime copy must also match before source publication/deployment is claimed.

## Current problem and decisions

The queue presents its real aggregate job state, but `control-center-cycle-v1/app/queue_read.py` currently provides no per-stage projection. `app.js` maps queue jobs to `stages:[]`, hides the stage-view button for these jobs, and clears focus on update. Existing graphical workflow rendering and the ten-second refresh are reusable. Preserve V8.6, the queue, authorization, read-only API protections, and the existing UI. No new graphical library or model calls are needed.

Multiple local Control Center launchers were observed. No functional conflict was established; do not stop processes unless needed for a controlled deployment or verification. The local runtime has demonstrated autonomous execution; an application-specific anchor audit has not been delivered and is outside this immediate change.

## Single next functional objective

Integrate real autonomous queue stages into Workflow Studio and deliver the tested GUI update. Reuse the existing stage renderer and API rather than reconstructing the interface.

### Acceptance criteria

1. Read the matching V4 definition and state v2 metadata for queue tasks. Use validated IDs, bounded private regular files, safe paths and allowlisted metadata; do not expose raw job instructions or sensitive fields. Handle missing/malformed/inconsistent records without inventing state.
2. Show real Developer/Reviewer identities, dependencies/order, observed stage status, attempts, model and duration when trustworthy, deterministic test result and review verdict, and separate overall acceptance from agent completion. Never infer PASS from model exit alone. Clearly label absent evidence and distinguish real, fixture and demo views.
3. Enable navigation from real jobs to Workflow Studio. Preserve selected job and stage across ten-second refreshes. Do not create new jobs or invoke models to test the display.
4. Exercise focused reader/API tests (queued/running/accepted/blocked/missing or unsafe inputs) and Chromium E2E using isolated fixtures and existing acceptance evidence. Verify relevant existing GUI behavior remains intact. Read back the installed update with a safe rollback path before declaring delivery.
5. Update STATUS.md with the actual validated commit, installed version, evidence and next objective. Stop at accepted delivery; no optional scope expansion.

## Local read-only sources for the next implementation

- `workflow-v1/data/factory-state.json`: version 2, `tasks[task].stages[stage]` contains status, model, attempts (status, seconds, model) and finished timestamp.
- `workflow-v1/data/inbox/<task>/workflow.json`: version 4, ordered stages with `id`, `role`, declared outputs and validation contract. Never project raw instructions.
- `workflow-v1/data/<task>-acceptance.json`: `nf-stable-workflow/1`, per-stage calls with exit code, seconds, tool/error counts and overall status.
- `workflow-v1/data/factory-results/<task>/<stage>/validation.json`: generated and acceptance test counts/status; `verdict.json`: Reviewer pass/fail and findings; `.commit.json`: signatures/hashes. Use summaries only, not raw outputs.
- `autonomous-queue-v1/state/jobs/<task>.json`: `nf-queue/1`, status, authorization, attempts_started, timing and return codes; aggregate acceptance is separate from stage completion.

All paths above are relative to the installed root, not public repository data. Use sanitized fixtures to test equivalent schemas. Do not import or commit real task files. Source-only consolidation and publication do not satisfy the GUI acceptance criteria.
