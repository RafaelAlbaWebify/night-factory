# Night Factory — Control Center 0.9.0

Entrega consolidada basada en 0.8.1. **No ejecuta agentes, no escribe en la cola V8.6 y no modifica systemd.**

## Novedades
- Entradas controladas UTF-8 definidas en la GUI. Cada entrada tiene nombre seguro, finalidad (`context` o `acceptance`), contenido y SHA-256; máximo ocho entradas, 24 KiB por entrada y aproximadamente 128 KiB por plan almacenado.
- Contrato V9 `/3` cuando hay entradas o validaciones; planes antiguos `/1` y `/2` siguen siendo legibles, y los `/2` se siguen creando cuando no hay datos nuevos.
- Etapas `developer`: referencias explícitas a dos archivos **distintos**, el test generado esperado (`test_file`, salida del agente) y el test aportado (`acceptance_file`, entrada de usuario). El validador de V8.6 exige ambos.
- La suite de aceptación se analiza como sintaxis Python y debe contener al menos una función `test_`; **NO se ejecuta** y no se puede certificar su autoría independiente ni su calidad funcional. Nunca generamos un test de aceptación ficticio como sustituto.
- Materialización aislada con manifiesto, SHA-256, límites de tamaño y `execution_authorized=false`.
- 13 baterías ONEPASS que incluyen aceptación HTTP end-to-end con una tarea developer temporal, tests de alteración de hashes, entradas no válidas y validación real del contrato archivado de V8.6.
- Cierre correcto de HTTPError en las pruebas para evitar ResourceWarning.

## Instalación / ejecución
1. Detén el Foot de una versión anterior con `Ctrl+C`.
2. Descarga `night-factory-control-center-09.zip` en `~/Downloads`.
3. Un único comando:

```bash
python3 -c 'from pathlib import Path;import zipfile;p=Path.home()/"Downloads/night-factory-control-center-09.zip";assert p.is_file(),f"No existe: {p}";zipfile.ZipFile(p).extractall(Path.home()/"Downloads")' && python3 -B "$HOME/Downloads/night-factory-control-center-09/onepass.py"
```

Primero ejecuta **todas** las baterías. Solo si pasan actualiza el acceso directo de usuario y abre la interfaz. No es necesario crear ningún trabajo manual de prueba.

Informe: `~/Downloads/NIGHT_FACTORY_CONTROL_CENTER_090_VALIDATION.json`.

### Pruebas sin abrir interfaz
`python3 -B ~/Downloads/night-factory-control-center-09/onepass.py --verify-only`

## Uso normal (opcional, no forma parte de las comprobaciones)
En **Preparar trabajo**, especifica el contexto y, para etapas `developer`, agrega un test `test_*.py` real como archivo de entrada con propósito aceptación. Define en la etapa `test_file` (salida prevista) y `acceptance_file` (entrada aportada), además de un archivo Python de salida. Guarda el plan y usa **Prevalidar staging**. Un plan materializable sigue siendo no ejecutable.

## Limitaciones
- El test de aceptación requiere revisión humana para acreditar su independencia y relevancia; el sistema solo verifica sintaxis, presencia de tests y separación estructural.
- No se ejecutan suites de aceptación; el paso actual es un empaquetado estático.
- La validación no autoriza el acceso a repositorios, modelos o cola V8.6.
- El navegador Chromium de nuestro entorno de pruebas tiene bloqueado el acceso HTTP a localhost. Se validó la lógica de la interfaz de forma offline en Chromium y el backend por HTTP real en pruebas separadas. Integración visual completa con servidor en Omarchy pendiente.
- Un archivo de contenido de usuario puede contener datos privados. No pegues secretos en entradas de staging.
