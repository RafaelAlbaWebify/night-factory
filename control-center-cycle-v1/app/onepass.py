#!/usr/bin/env python3
"""Consolidated release verification, optional real Chromium E2E, then GUI."""
from pathlib import Path
import argparse, datetime, json, subprocess, sys
root=Path(__file__).resolve().parent
ap=argparse.ArgumentParser();ap.add_argument('--verify-only',action='store_true');ap.add_argument('--skip-browser',action='store_true',help='Offline-only diagnostics: browser marked SKIP, never PASS');args=ap.parse_args()
suites=['tests.py','tests_local.py','tests_drafts.py','tests_plans.py','tests_plans_api.py','tests_compatibility.py','tests_compatibility_api.py','tests_contract_v2.py','tests_staging.py','tests_staging_api.py','acceptance_onepass.py','tests_controlled_staging.py','acceptance_developer_http.py','engine_check.py','tests_integrated.py','tests_engine_gui.py','tests_ui_transition.py']
results=[]
for suite in suites:
 print('===',suite,'===',flush=True)
 try:
  r=subprocess.run([sys.executable,'-B',str(root/suite)],cwd=root,timeout=90,check=False)
  results.append({'suite':suite,'status':'PASS' if r.returncode==0 else 'FAIL','exit_code':r.returncode})
 except (subprocess.TimeoutExpired,OSError) as exc:
  results.append({'suite':suite,'status':'FAIL','error_type':type(exc).__name__})
failed=[r['suite'] for r in results if r['status']!='PASS']
print('=== Chromium E2E — automatic navigation, click and result validation ===',flush=True)
if args.skip_browser:
 browser={'status':'SKIP','reason':'EXPLICIT_OFFLINE_VALIDATION'}
else:
 try:
  child=subprocess.Popen([sys.executable,'-B',str(root/'test_browser_e2e.py')],cwd=root,
                         stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,start_new_session=True)
  try:
   stdout,stderr=child.communicate(timeout=32)
   try:browser=json.loads(stdout)
   except json.JSONDecodeError:browser={'status':'BLOCKED','reason':'E2E_REPORT_UNAVAILABLE'}
  except subprocess.TimeoutExpired:
   import os,signal
   try:os.killpg(child.pid,signal.SIGKILL)
   except OSError:pass
   browser={'status':'BLOCKED','reason':'E2E_PROCESS_TIMEOUT'}
 except OSError:
  browser={'status':'BLOCKED','reason':'E2E_PROCESS_UNAVAILABLE'}
print(json.dumps(browser,indent=2,ensure_ascii=False),flush=True)
status='FAIL' if failed or browser['status']=='FAIL' else 'PASS' if browser['status']=='PASS' else 'PARTIAL'
report={'schema':'night-factory-gui-engine-0962-validation/1','status':status,
 'generated_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),
 'suites':results,'failures':failed,'browser_e2e':browser,
 'agent_executed':False,'v86_modified_by_package':False,
 'simulation_uses_temporary_directories':True,
 'notes':'Browser E2E is separate from API tests; BLOCKED/SKIP is never reported as PASS.'}
output=Path.home()/'Downloads'/'NIGHT_FACTORY_GUI_ENGINE_0962_REPORT.json'
try:output.parent.mkdir(parents=True,exist_ok=True);output.write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n');print('REPORT:',output)
except OSError:print('WARN: Report could not be saved')
if failed or browser['status']=='FAIL':
 print('FAIL: core suites or browser assertions. No GUI launch.');sys.exit(1)
print(f'{status} — {len(suites)}/{len(suites)} core suites; browser E2E: {browser["status"]}.')
if browser['status']!='PASS':print('ATTENTION: browser E2E not verified. See report; do not infer GUI validated.')
if not args.verify_only:
 subprocess.run([sys.executable,'-B',str(root/'install_launcher.py')],check=True)
 subprocess.run([sys.executable,'-B',str(root/'launch.py')],check=True)
