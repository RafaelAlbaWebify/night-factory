# Night Factory Control Center 0.9.5 — GUI E2E ONEPASS

Extends 0.9.4 with automatic **real Chromium** validation of the synthetic engine fixture **without asking the user to click**.

## Automated acceptance

1. Run all 16 previous test suites independently (HTTP, staging, contract, engine, GUI API).
2. Start a temporary loopback HTTP server using the real application server handler.
3. Open an isolated Chromium profile in headless mode (if Chromium is present).
4. From browser JS, navigate to **Actividad**, click **Ejecutar comprobación simulada**, wait for the real fixed-fixture HTTP result, and assert two nodes and two verified commits. Capture JavaScript errors and the HTTP response status.
5. Report `PASS`, `FAIL`, or `BLOCKED`/`SKIP` separately. No false successful GUI claim if browser navigation is restricted or Chromium is missing.
6. Emit `~/Downloads/NIGHT_FACTORY_GUI_ENGINE_095_REPORT.json` and open the normal GUI only after core tests and any browser assertions pass. When browser is blocked by environment, the report is `PARTIAL` and the normal GUI may still open; the browser test is **not** counted as passed.

**Security boundaries:** no agent, no model, no network to external providers, no V8.6 queue access, no systemd changes. Test files and Chromium profile are temporary. Tests use a fixed synthetic two-stage plan, never the user's saved plans. The browser test only changes a copied UI test asset, not the installed code or application state. E2E uses the system Chromium binary, Python stdlib only. Chromium is not automatically installed.

## One command in Foot

Download the ZIP to `~/Downloads`, close the previous running Control Center with Ctrl+C, and run:

```bash
python3 -c 'from pathlib import Path; import zipfile; p=Path.home()/"Downloads/night-factory-control-center-095.zip"; assert p.is_file(),f"No se encuentra: {p}"; root=Path.home()/"Downloads"; z=zipfile.ZipFile(p); assert all((root/x.filename).resolve().is_relative_to(root.resolve()) for x in z.infolist()); z.extractall(root)' && python3 -B "$HOME/Downloads/night-factory-control-center-095/onepass.py"
```

When sharing results, send only `NIGHT_FACTORY_GUI_ENGINE_095_REPORT.json` after reviewing it. No manual mock job or clicking is needed for acceptance.

## Limitations

The browser E2E still tests a **synthetic two-stage fixture**, not production agent execution. Its completion establishes only that navigation, interaction and the fixture interface work in the installed browser. It does not show agent readiness. The Chrome sandbox stays enabled on regular unprivileged user accounts.
