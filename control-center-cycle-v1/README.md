# Night Factory — Ciclo Operativo 1.5

Entrega lateral del Control Center LIVE ya validado. Cierra el ciclo **seleccionar encargo preparado → autorizar → programar → seguir → abrir resultado**, sin tocar V8.6, Workflow Runtime 1.0, Cola Autónoma 1.0 ni Control Center LIVE 1.3.

## Instalación onepass (Omarchy)

`python3 -B onepass.py --install --launch`

La orden ejecuta **9 pruebas offline nuevas**, **7 pruebas existentes del puente LIVE**, verifica JavaScript y realiza **un E2E con Chromium** de la pantalla Trabajos, selección del paquete, confirmación y tarea en cola. El E2E usa un backend aislado simulado; **NO publica trabajos reales ni llama a modelos**. Si Chromium no termina con `PASS`, aborta antes de instalar.

Instalación lateral en `~/.local/share/night-factory/control-center-cycle-v1/`, acceso directo «Night Factory (Ciclo Operativo)». No sustituye el Control Center anterior ni sus accesos.

## Uso

1. Descarga y extrae en `~/Downloads` un encargo preparado con contrato V8.6 (`workflow.json`, inputs y pruebas de aceptación independientes). Puedes reutilizar un paquete previamente generado en ChatGPT, siempre que sea compatible.
2. Abre «Night Factory (Ciclo Operativo)» → **Trabajos** → **+ Programar trabajo real**.
3. Selecciona un encargo detectado, da un ID nuevo, indica fecha y hora locales y confirma explícitamente la autorización de hasta dos solicitudes gratuitas de modelo.
4. **Autorizar y programar** ejecuta solamente `night-factory-queue submit` (preparación offline). La cola persistente y `systemd --user` ejecutarán las etapas más tarde.
5. En la misma vista se actualiza estado cada 10 segundos mientras esté visible; cuando termina, abre su `RESULTADO.md`.

**IMPORTANTE**: Los borradores V9 de «Preparar trabajo» continúan siendo planes, **no candidatos ejecutables**. Esta versión selecciona paquetes V8.6 preparados, no convierte una descripción libre en código validado. El paquete de ejemplo `night-factory-queue-acceptance-111/task` ya cumple el contrato pero su ejecución bajo un ID nuevo generaría otra llamada real autorizada; no se ejecuta por instalar la GUI.

## Seguridad

Servidor solo `127.0.0.1`, token de sesión, validación Host y Origin, JSON y sin CORS. El backend lista únicamente carpetas candidatas de `~/Downloads` a profundidad acotada, comprueba symlinks y forma básica del contrato, y manda argumentos explícitos al ejecutor de cola ya instalado (nunca shell). El runtime valida después el contrato completo, archivos, sandbox y aceptación. Cada trabajo exige marca de autorización y un identificador nuevo. No hay reintentos automáticos. No se instalan dependencias.

## Criterios de aceptación

- 9 pruebas de publicación, seguridad y API; 7 pruebas del puente LIVE sin regresiones.
- E2E Chromium sobre una copia aislada de la cola: botón, candidatos, formulario, confirmación, registro y fila «En cola».
- Cero llamadas a modelos durante pruebas/instalación; no nuevos trabajos reales sin consentimiento explícito.
- Tras instalación, la GUI se abre con las tareas ya aceptadas (por ejemplo `nf-queue-digest-001`).

Validaciones ejecutadas en el entorno de creación: 9/9 + 7/7 pruebas offline PASS; JavaScript `node --check` PASS. El navegador headless quedó bloqueado en el entorno de creación, como ocurrió en pruebas anteriores; la validación real de GUI está pendiente de Omarchy. No se declara E2E PASS hasta comprobarlo allí.

## Desinstalación

Cerrar «Night Factory (Ciclo Operativo)» y retirar `~/.local/share/night-factory/control-center-cycle-v1` y `~/.local/share/applications/night-factory-cycle.desktop`. No borra tareas de la cola ni resultados y conserva las versiones anteriores.
