# Night Factory Control Center 0.9.6

## Cambio funcional

La simulación de Engine Lab permite abrir **sus resultados sintéticos** en Workflow Studio: dos nodos `prepare` y `review`, ambos con commits verificados, inspector de intentos y origen visible. No confundir con trabajos reales. El botón «Ver demo» retorna a la demo de cuatro nodos.

La simulación conserva el mismo endpoint local, sin nuevos permisos ni acceso a trabajos reales. No se añadieron comandos de ejecución.

## Autovalidación

`onepass.py --verify-only` ejecuta 16 baterías Python y una prueba Chromium E2E que ahora exige también visualizar los dos nodos, seleccionar el inspector, comprobar que el botón de reproducción está deshabilitado y regresar a la demo.

La prueba Chromium puede retornar BLOCKED por el entorno; nunca se presenta como PASS. No utiliza modelos.

## Límites

La prueba sólo recorre el motor con un adaptador simulado. No acredita ejecución de código generado por un agente, ni habilita acciones en la cola. V8.6 congelada.
