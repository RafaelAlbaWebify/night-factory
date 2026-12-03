# Night Factory Control Center 0.9.6.2 — Render correction

## Scope
Fix the Workflow Studio render following Engine Lab fixture navigation. The old renderer silently returned whenever the canvas width was reported as zero during a frame transition. The patch renders a safe provisional layout in the active Studio and schedules re-layout; the browser test waits for nodes to appear and records safe geometry diagnostics if missing.

## Safety
No changes to V8.6. Engine Lab uses a deterministic synthetic adapter only. No agent or model calls. No new dependencies.

## Verification
`python3 -B onepass.py --verify-only` runs independent suites and Chromium E2E where possible. Chromium may be BLOCKED in some hosts; only a genuine PASS proves the new visual path.
