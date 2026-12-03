#!/usr/bin/env python3
"""Install a user-level application entry; does not touch systemd or V8.6."""
from pathlib import Path
import os
root = Path(__file__).resolve().parent
home = Path.home()
xdg = Path(os.environ.get('XDG_DATA_HOME', str(home / '.local/share'))).expanduser()
out = xdg / 'applications' / 'night-factory-control-center.desktop'
out.parent.mkdir(parents=True, exist_ok=True)
path = str(root / 'launch.py').replace('\\', '\\\\').replace('"', '\\"')
out.write_text('[Desktop Entry]\nType=Application\nName=Night Factory Control Center\n'
               'Comment=Observador V8.6 y diseñador de planes V9 con staging aislado\n'
               f'Exec=python3 -B "{path}"\n'
               'Terminal=false\nCategories=Development;Utility;\nStartupNotify=false\n', encoding='utf-8')
print('Acceso directo:', out)
