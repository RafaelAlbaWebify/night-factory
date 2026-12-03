# Night Factory V9 0.6 — V8.6 static contract comparison

Source inspected: `evidence/source/night_factory_v8_6.py`, in uploaded `NIGHT_FACTORY_V86_TARGETED_EVIDENCE.zip` (captured Nov 16, 2026), function `read_workflow()` lines 113–187. Source is **not imported or executed**.

## Confirmed execution contract V8.6
- Folder must have a safe ID and exactly `workflow.json` plus 1–12 nonempty, safe input files.
- `workflow.json` has exactly `version`, `description`, `inputs`, `stages` with version 2, 3 or 4.
- 1–8 stages. Each requires unique safe ID, explicit role (`planner`, `developer`, `reviewer`, `writer`, `auditor`), 20–10,000 character instructions, and 1–8 distinct typed outputs (`json`, `markdown`, `text`, `python`) with safe file names.
- V4 developer stage requires independent acceptance tests in an immutable input file, plus validation contract; V3 can optionally declare unittest validation.
- Order is sequential; V9 generic dependency graphs and text-only outputs are not equivalent to this contract.

## V9 0.6 behavior
- **No conversion, no workflow generation, no staging inputs, no calls to V8.6.**
- API `GET /api/plans/{id}/compatibility` returns an advisory, code-based report for a saved plan, omitting plan contents from the report.
- Reports deliberately return `status=NOT_EXECUTABLE`, even when the number of stages fits. This is a safe admission of missing execution semantics, not an endorsement of readiness.
- Browser action «Comprobar compatibilidad» shows a diagnostic and concrete next steps; creates no files.
- V8.6 frozen, scheduler off, no new agent runs.

## Next architectural milestone
Add an explicit role, typed outputs and immutable input artifacts to a future V9 plan/2 schema, separately verify permissions and independent test contracts. Only then consider a *dry-run* conversion to V8.6 schema in a disposable directory and validate via an extracted pure schema validator, never by importing the running coordinator. Actual execution requires separate approval.

## Nuevo en Control Center 0.8
- `GET /api/plans/{id}/staging-preview` devuelve errores de contrato sin generar archivos.
- `POST /api/plans/{id}/stage` requiere origen local correcto y cuerpo de confirmación exacto. Solo genera un paquete aislado V9 cuando las comprobaciones pasan.
- Las etapas `developer` no pueden materializarse sin un contrato futuro de pruebas de aceptación independientes; tampoco se aceptan DAG con ramas, más de ocho etapas o salidas superpuestas.
- `candidate-task/workflow.json` se comprueba en pruebas frente a una extracción de `read_workflow()` de V8.6. Se crea fuera de la cola y NO autoriza ejecución.
- La instantánea `brief.md` es derivada del plan: no es documentación externa verificada ni input inmutable en sentido estricto. Manifest y hashes ayudan a detectar cambios.
