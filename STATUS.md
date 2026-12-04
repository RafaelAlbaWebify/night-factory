# Night Factory — current state

**Reference date: 2026-12-04.** Workflow Studio integration accepted on the installed Cycle 1.5 baseline. Functional source reference: `7059d26476ab7043c88e7e3999ed105a5b8783bc`. No new full clean-install qualification.

## Accepted integration

Read-only V4 Developer/Reviewer projection from private runtime state, durable call claims and committed validation/review summaries. Recorded signature and displayed summary hashes are checked, not a fresh full artifact verification. Recorded start is not a live heartbeat; queue acceptance is distinct from model completion. Real job navigation and stage refresh preserve focus. No production runtime, queue, V8.6, agent or service changes; no new product dependencies.

## Acceptance evidence

- [GitHub Actions run 1](https://github.com/RafaelAlbaWebify/night-factory/actions/runs/47284240925): 28/28 Python checks PASS, JavaScript syntax PASS, both archived engine hashes PASS; browser startup failed.
- [GitHub Actions run 4](https://github.com/RafaelAlbaWebify/night-factory/actions/runs/47314976510): 26/26 isolated browser checks PASS, no JS errors, both archived hashes PASS. Explicit Google Chrome selection resolved the unusable sandbox startup error; no sandbox disabling or AppArmor changes in CI.
- Owner-supplied local terminal evidence, 2026-12-04: actual existing minimal workflow projection PASS, both predeployment files matched baseline, both installed updated files matched the accepted candidate. Installed GUI acceptance 12/12 PASS, no JS errors, temporary read-only server, no queue writes or model execution. Local evidence directory basename: NF_INSTALLED_ACCEPTANCE_20261204_115931. Raw local data and screenshots remain private. Backup creation and exact backup location not independently confirmed in the supplied output.
- Existing minimal workflow: both stages completed, 3 generated and 3 acceptance tests passed, review PASS with zero findings, recorded independent verification PASS. This is a greeting-function infrastructure qualification, not an actual anchor audit. No rerun required.
- [Prior Cycle 1.5 acceptance](evidence/control-center-cycle-150.json) and [minimal workflow summary](evidence/minimal-workflow-acceptance.json) remain historical evidence.

## Operational scope

| Component | Reference |
|---|---|
| Archived engine | V8.6 frozen |
| Model qualification / router / keyring | historical 0.3.3 / 0.3.5 / 0.3.8 |
| Workflow runtime | 1.0 |
| Queue acceptance / notifications | 1.1.1 / 1.2 |
| Control Center | Cycle 1.5 + accepted Workflow Studio integration |

Installed root and launchers documented in README.md. Only app.js and queue_read.py changed in the installed application. Predecessor LIVE 1.3 remains local. Runtime/queue installers and service/timer definitions are not yet versioned; no full clean-install qualification or license decision. Preserve all authorization and isolation boundaries.

## Next objective

Use the accepted product in real operation and maintenance. No optional feature expansion or repeated acceptance without a relevant change. Future CI should run offline and browser checks using standard free hosted runners, isolated fixtures, read-only permissions, explicit Google Chrome, and bounded execution. Keep Git as source of truth; recover this status before resuming. Never publish raw private runtime data or invoke agents to test the UI.
