# Night Factory Control Center 0.9.6.1 — Fix de regresión E2E

## Causa confirmada

`execute_queue()` de V8.6 informa `attempt=0` en el primer intento. La nueva proyección de Engine Lab a Workflow Studio de 0.9.6 rechazaba erróneamente valores menores que 1 (`item.attempt<1`). Ese rechazo era capturado por el botón, por lo que la aplicación permanecía en Actividad sin error JavaScript.

## Cambio acotado

En `app.js`, comprobar intentos negativos (`item.attempt<0`) en lugar de rechazar el valor cero. Se incorpora `test_zero_based_first_attempt_matches_real_engine` y se conserva la batería E2E de Chromium.

## Pruebas y seguridad

16 baterías Python PASS y prueba JavaScript dirigida PASS en el entorno de construcción. El recorrido Chromium E2E completo queda pendiente de ejecución en Omarchy; un SKIP/BLOCKED no significa PASS. Sin ejecuciones de agentes ni modificaciones de V8.6.

## Ejecutar

`python3 -B onepass.py --verify-only` para validar sin abrir la aplicación; `python3 -B onepass.py` para validar y abrirla.

Informe: `~/Downloads/NIGHT_FACTORY_GUI_ENGINE_0961_REPORT.json`.
