# Night Factory — contrato de planificación V9/2 (no ejecutable)

La interfaz conserva los planes V9/1 y guarda los nuevos planes como `night-factory-v9-plan/2`. Campos adicionales por etapa: `role` (rol compatible o vacío), `instructions` (texto, máximo 10.000 caracteres) y `typed_outputs` (lista de objetos `{name, kind}`, máximo ocho).

Este contrato es **solo planificación**, no un `workflow.json` de V8.6. Se rechazan rutas, nombres reservados y extensiones incompatibles. Los planes se guardan bajo `~/.local/share/night-factory-v9/plans/`, sin tocar las colas V8.6.

La compatibilidad es un informe orientativo. Incluso un plan con campos completos seguirá marcado `NOT_EXECUTABLE`: faltan las entradas materiales inmutables, pruebas de aceptación independientes y un adaptador de staging validado.

No se ejecuta ni importa V8.6. La fuente de referencia fue `NIGHT_FACTORY_V86_TARGETED_EVIDENCE.zip` y sus líneas 113–179 de `read_workflow()`.
