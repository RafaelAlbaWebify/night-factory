# Night Factory — project instructions

Read `README.md` and `STATUS.md` before proposing work; inspect the actual tracked source and current commit. STATUS.md supersedes outdated plans but does not erase historical evidence. If a local installation differs from Git, report the discrepancy rather than silently overwriting it.

## Scope and method

- Deliver one agreed functional result at a time. Define acceptance and distinguish required defects from optional enhancements. Reuse existing code, tests, and evidence. Investigate official documentation and existing implementations before major new development or significant troubleshooting. Explain the chosen alternative and why.
- Inspect read-only first; diagnose, propose, obtain the owner's authorization when required, execute, and verify. Group operations and avoid unnecessary manual checks, repackaging, and repeated tests. Stop repeated unsuccessful patching and review the approach.
- Keep V8.6 frozen. Preserve exact archived engine hash `39fd119c78e87410a6e58542e1b8890916038f5bdf95158a0c354a01b75bc68b`, runtime contracts, authorization boundaries, isolated execution, and established protections. Never change service/timer configuration or deploy to a working installation implicitly.
- Do not use paid models, paid runners, new subscriptions, or paid fallback without explicit owner approval. Do not invoke real agents just to validate the UI. Do not treat a free model route as a guarantee of future availability.
- Every real job requires explicit authorization. Never automatically retry uncertain/failed execution. Preserve independent deterministic tests and review gates; distinguish model completion from acceptance. Do not falsely claim tests ran or an unrelated product was delivered.
- The GUI must distinguish demo, fixture, observed and unknown states. Read only bounded, validated metadata; do not expose raw prompts, instructions, secrets, logs, private paths or user files. Maintain loopback-only access and existing session, Host/Origin and path protections. Use the existing graphical renderer rather than adding dependencies.

## Git and public repository

- Keep Git as technical source of truth. Update `STATUS.md` with the actual accepted commit/release, evidence, remaining acceptance, and the single next objective when work is completed or the state changes. Use README.md for stable architecture/use; use this file for durable instructions. Do not create a parallel memory system.
- Keep all credentials, auth files, runtime state, raw user task inputs/results, personal paths, private repositories' content and confidential information out of public commits. `.gitignore` is not a security guarantee: inspect staged content before committing. Do not publish live operational state or copy the home directory. Do not add a license without the owner's decision.
- Prefer isolated offline tests and mock queues for UI changes; run relevant Chromium E2E and compare deployment against reviewed source. Do not run live job submissions in CI. Do not enable potentially billable CI features without authorization.
- Never label a candidate, untested change, or source-only consolidation as a deployed accepted release. State evidence provenance and any unverified claims. Stop when acceptance is achieved; use real operation and maintenance instead of indefinite enhancement.
