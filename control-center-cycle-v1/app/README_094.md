# Night Factory Control Center 0.9.4 — GUI ↔ motor original

## Resultado

El panel **Actividad → Engine Lab** permite pulsar **Ejecutar comprobación simulada**. Una API local protegida por token de URL y verificación de `Origin` crea **un fixture fijo** con dos etapas en un directorio temporal; materializa staging, ejecuta `execute_queue()` de la fuente archivada de V8.6 con un adaptador determinista y devuelve únicamente estado, número de etapas, commits e intentos. El panel dibuja el resultado de cada nodo. No usa los planes de usuario para este experimento.

## Límites

- **No ejecuta agentes, prompts ni modelos IA.** No inicia la cola instalada ni cambia V8.6, systemd o temporizadores.
- Reutiliza el código archivado `archived_v86.py` sujeto a un SHA-256 fijo. Funciones de ejecución externa son sustituidas por denegaciones antes de llamar a `execute_queue()`.
- Los archivos de prueba y sus resultados permanecen en directorios temporales; no se guardan en la biblioteca de planes.
- No implica que la ejecución real desde GUI esté lista ni valida visualmente el navegador de Omarchy.
- Los informes de `onepass.py` solo acreditan pruebas en el entorno donde se ejecutaron.

## Un único comando en Foot

Tras guardar `night-factory-control-center-094.zip` en `~/Downloads` y cerrar el servidor anterior con Ctrl+C:

```bash
python3 -c 'from pathlib import Path; import zipfile; p=Path.home()/"Downloads/night-factory-control-center-094.zip"; assert p.is_file(),f"No se encuentra {p}"; root=Path.home()/"Downloads"; z=zipfile.ZipFile(p); assert all((root/x.filename).resolve().is_relative_to(root.resolve()) and not x.is_symlink() if hasattr(x,"is_symlink") else (root/x.filename).resolve().is_relative_to(root.resolve()) for x in z.infolist()); z.extractall(root)' && python3 -B "$HOME/Downloads/night-factory-control-center-094/onepass.py"
```

En **Actividad**, usa el único botón **Ejecutar comprobación simulada** para visualizar los dos nodos y commits. No necesitas crear trabajos ni importar JSON.

## Pruebas

`python3 -B onepass.py --verify-only` ejecuta 16 baterías agrupadas, incluyendo pruebas anteriores de GUI/API/staging, 9 del ejecutor original, 9 de integración y 5 de GUI-motor. Un fallo no impide ejecutar las otras baterías; sí impide abrir la GUI.
