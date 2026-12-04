# Night Factory — current state

**Reference date: 2026-12-04, 19:46 CET.** Runtime watchdog and explicit review recovery accepted for the existing Omarchy installation and observed V4 workload. Installed runtime source: `1f2b66da977251b0b97bac31008e7f4fb303764f`. Workflow Studio integration remains accepted on the installed Cycle 1.5 baseline. Functional source reference: `7059d26476ab7043c88e7e3999ed105a5b8783bc`. No new full clean-install qualification.

## Accepted integration

Read-only V4 Developer/Reviewer projection from private runtime state, durable call claims and committed validation/review summaries. Recorded signature and displayed summary hashes are checked, not a fresh full artifact verification. Recorded start is not a live heartbeat; queue acceptance is distinct from model completion. Real job navigation and stage refresh preserve focus. That GUI integration did not change production runtime, queue, V8.6, agent or service. The subsequent runtime acceptance below includes runtime, queue and systemd timeout changes; no new product dependencies.

## Acceptance evidence

- [GitHub Actions run 1](https://github.com/RafaelAlbaWebify/night-factory/actions/runs/47284240925): 28/28 Python checks PASS, JavaScript syntax PASS, both archived engine hashes PASS; browser startup failed.
- [GitHub Actions run 4](https://github.com/RafaelAlbaWebify/night-factory/actions/runs/47314976510): 26/26 isolated browser checks PASS, no JS errors, both archived hashes PASS. Explicit Google Chrome selection resolved the unusable sandbox startup error; no sandbox disabling or AppArmor changes in CI.
- Owner-supplied local terminal evidence, 2026-12-04: actual existing minimal workflow projection PASS, both predeployment files matched baseline, both installed updated files matched the accepted candidate. Installed GUI acceptance 12/12 PASS, no JS errors, temporary read-only server, no queue writes or model execution. Local evidence directory basename: NF_INSTALLED_ACCEPTANCE_20261204_115931. Raw local data and screenshots remain private. Backup creation and exact backup location not independently confirmed in the supplied output.
- Existing minimal workflow: both stages completed, 3 generated and 3 acceptance tests passed, review PASS with zero findings, recorded independent verification PASS. This is a greeting-function infrastructure qualification, not an actual anchor audit. No rerun required.
- [Prior Cycle 1.5 acceptance](evidence/control-center-cycle-150.json) and [minimal workflow summary](evidence/minimal-workflow-acceptance.json) remain historical evidence.

## Runtime watchdog and recovery acceptance

- [Offline CI run 47389408821](https://github.com/RafaelAlbaWebify/night-factory/actions/runs/47389408821): 14/14 PASS, archived engine SHA-256 intact. Includes real child-process supervision tests and V8.6/queue integration with simulated model I/O and sandbox-test execution. No live models in CI.
- Owner-supplied local terminal evidence, 2026-12-04: five deployed files byte-matched the accepted source, runtime imports and archived engine integrity passed, effective systemd start timeout 9h 5min verified, backup created, timer restored. No new dependencies.
- Owner-supplied local operational read-back, 19:46 CET: all three controlled V4 jobs accepted, all six stage commit hash sets verified; previous Developer completion records retained (58/58 original generated and independent tests). Two explicitly authorized recovered calls were Reviewer-only; both succeeded, in 57.54s and 96.31s, with 9 and 10 distinct progress events respectively, seven tool calls each, zero tool/error events and no watchdog stop. Original 105s timeout histories preserved. Third job reconciled offline without a model call; its original runtime report remains historical evidence and queue acceptance is authoritative. Timer healthy, service inactive after success, all five queue entries accepted.
- Observed success demonstrates real event collection and review recovery, not a real run exceeding the former 105s limit or actual idle/emergency termination. Those behaviors have offline tests only; silence is not proof of deadlock. No full clean-install qualification.
- Current policy: 2min silence warning, 15min observable inactivity limit, 4h emergency ceiling per stage, 9h queue subprocess ceiling, 9h 5min systemd start timeout. One explicitly authorized recovery for a known review timeout, with prior evidence archived; never automatic retries. Free pinned route only.
- Known limitations: recovery archives then removes the original call claim before publishing the queue transition; interruption in that window requires manual inspection, not automatic retry. Full process-tree termination across sessions and long-running live workload behavior remain unqualified. Raw operational evidence remains private.

## Operational scope

| Component | Reference |
|---|---|
| Archived engine | V8.6 frozen |
| Model qualification / router / keyring | historical 0.3.3 / 0.3.5 / 0.3.8 |
| Workflow runtime | 1.0 + accepted watchdog/recovery source 1f2b66da |
| Queue acceptance / notifications | 1.1.1 / 1.2 |
| Control Center | Cycle 1.5 + accepted Workflow Studio integration |

Installed root and launchers documented in README.md. Only app.js and queue_read.py changed in the installed application. Predecessor LIVE 1.3 remains local. Runtime/queue installers and complete service/timer definitions are not yet versioned (timeout drop-in is versioned); no full clean-install qualification or license decision. Preserve all authorization and isolation boundaries.

## Next objective

Use the accepted runtime in real operation and maintenance. Before any optional expansion, correct the previously observed essential GUI state representation defects (queued count, active-job priority, real-job default and activity timeline where required), reusing the accepted renderer and read-only projection. Skills remain deferred until the agreed functional scope is complete. Future CI uses free standard runners, isolated fixtures, read-only permissions and bounded execution. Do not repeat valid acceptance without a relevant change. No raw private operational data in Git.
