#!/usr/bin/env python3
"""Dependency-free static smoke checks; not a substitute for browser E2E."""
from pathlib import Path
import unittest
ROOT=Path(__file__).resolve().parent
class UIContract(unittest.TestCase):
    def test_assets_exist(self):
        for name in ('index.html','styles.css','app.js','README.md','launch.py'):
            with self.subTest(name=name): self.assertTrue((ROOT/name).is_file())
    def test_no_external_assets(self):
        src=(ROOT/'index.html').read_text()
        self.assertNotIn('https://',src)
        self.assertNotIn('http://',src)
        self.assertIn('src="app.js"',src)
    def test_navigable_views(self):
        src=(ROOT/'index.html').read_text()
        for view in ('overview','workflows','jobs','reviews','activity','settings'):
            with self.subTest(view=view):self.assertIn(f'id="view-{view}"',src)
    def test_read_only_surface(self):
        js=(ROOT/'app.js').read_text()
        self.assertIn("fetch('api/state'",js)
        self.assertNotIn('localStorage',js)
        self.assertNotIn('XMLHttpRequest',js)
        self.assertIn('night-factory-v9-projection/1',js)
    def test_reduce_motion(self):
        css=(ROOT/'styles.css').read_text()
        self.assertIn('prefers-reduced-motion',css)
    def test_import_bounded(self):
        js=(ROOT/'app.js').read_text()
        self.assertIn('2*1024*1024',js)
        self.assertIn('raw.tasks.length>1000',js)

# Additional v0.2 contracts (standalone runner invokes discovery below).
class ObservedWorkflowContract(unittest.TestCase):
    def test_real_workflow_binding(self):
        js=(ROOT/'app.js').read_text()
        for part in ('function openJobFlow(id)', 'focusedJob=job', 'function activeNodes()', 'nodes=activeNodes()', "n.observed?'Etapa observada"):
            self.assertIn(part,js)
    def test_no_live_actions(self):
        js=(ROOT/'app.js').read_text()
        for bad in ('XMLHttpRequest', 'localStorage', 'WebSocket', 'child_process'):
            self.assertNotIn(bad,js)
    def test_stages_duplicate_guard(self):
        js=(ROOT/'app.js').read_text()
        self.assertIn('stageSeen.has(st.id)',js)
        self.assertIn('if(playing||focusedJob||fixtureFlow)return;',js)

if __name__=="__main__": unittest.main(verbosity=2)
