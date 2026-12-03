#!/usr/bin/env python3
"""Onepass offline acceptance + isolated browser E2E + side by side deployment."""
from pathlib import Path
import argparse,os,shutil,subprocess,sys,tempfile
HERE=Path(__file__).resolve().parent
APP=HERE/'app'
TARGET=Path.home()/'.local/share/night-factory/control-center-cycle-v1'
SHORTCUT=Path.home()/'.local/share/applications/night-factory-cycle.desktop'

def check():
    for cmd in ([sys.executable,'-B',str(HERE/'test_cycle.py')],[sys.executable,'-B',str(HERE/'test_live.py')],[sys.executable,'-B',str(HERE/'test_workflow_projection.py')]):
        result=subprocess.run(cmd,cwd=APP if 'test_live' in cmd[-1] else HERE,check=False)
        if result.returncode:raise RuntimeError('OFFLINE_TEST_FAILURE')
    if shutil.which('node'):
        result=subprocess.run(['node','--check',str(APP/'app.js')],check=False)
        if result.returncode:raise RuntimeError('JAVASCRIPT_SYNTAX_FAILURE')
    print('OFFLINE_PASS_NO_MODELS',flush=True)

def gui():
    result=subprocess.run([sys.executable,'-B',str(HERE/'e2e_cycle.py')],cwd=HERE,check=False)
    if result.returncode:raise RuntimeError('GUI_E2E_NOT_PASSED_DO_NOT_INSTALL')
    print('GUI_E2E_PASS_ISOLATED_NO_MODELS',flush=True)

def install():
    if TARGET.exists() or TARGET.is_symlink() or SHORTCUT.exists() or SHORTCUT.is_symlink():
        raise RuntimeError('INSTALL_ALREADY_EXISTS_REFUSE_OVERWRITE')
    TARGET.parent.mkdir(parents=True,exist_ok=True)
    SHORTCUT.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.nf-cycle-',dir=TARGET.parent) as tmp:
        staged=Path(tmp)/'app'
        shutil.copytree(APP,staged,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
        os.rename(staged,TARGET)
    SHORTCUT.write_text('[Desktop Entry]\nType=Application\nName=Night Factory (Ciclo Operativo)\nComment=Programar, seguir y revisar trabajos reales\nExec=python3 -B '+str(TARGET/'launch.py')+'\nTerminal=false\nCategories=Development;Utility;\nStartupNotify=false\n',encoding='utf-8')
    print('INSTALLED',TARGET,flush=True)
    print('ORIGINAL_V86_RUNTIME_QUEUE_AND_LIVE_GUI_UNCHANGED',flush=True)

def launch():
    fd=os.open(TARGET/'gui-local.log',os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600)
    with os.fdopen(fd,'w') as stream:
        child=subprocess.Popen([sys.executable,'-B',str(TARGET/'launch.py')],cwd=TARGET,
            stdin=subprocess.DEVNULL,stdout=stream,stderr=subprocess.STDOUT,start_new_session=True)
    print('CONTROL_CENTER_LAUNCHED',child.pid,flush=True)

def main():
    p=argparse.ArgumentParser();p.add_argument('--install',action='store_true');p.add_argument('--launch',action='store_true');p.add_argument('--skip-e2e',action='store_true',help='Only for diagnosing Chromium availability')
    a=p.parse_args();check()
    if not a.skip_e2e:gui()
    if a.install:install()
    if a.launch:
        if not TARGET.exists():raise RuntimeError('NOT_INSTALLED')
        launch()

if __name__=='__main__':
 try:main()
 except (OSError,RuntimeError) as err:print('BLOCKED:',err,file=sys.stderr);sys.exit(2)
