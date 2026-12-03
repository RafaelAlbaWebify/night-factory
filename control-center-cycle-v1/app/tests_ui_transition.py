#!/usr/bin/env python3
import unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parent
class StudioTransition(unittest.TestCase):
 def test_no_silent_zero_width_exit(self):
  js=(ROOT/'app.js').read_text()
  self.assertNotIn("if(!canvas.offsetWidth)return",js)
  self.assertIn("canvas.clientWidth||canvas.getBoundingClientRect().width||800",js)
 def test_fixture_attempt_zero_still_valid(self):
  js=(ROOT/'app.js').read_text()
  self.assertIn('item.attempt<0',js)
  self.assertIn('layoutNodes();requestAnimationFrame(layoutNodes);',js)
 def test_e2e_waits_for_nodes(self):
  test=(ROOT/'test_browser_e2e.py').read_text()
  self.assertIn("document.querySelectorAll('#flowNodes .flow-node').length!==2",test)
if __name__=='__main__':unittest.main(verbosity=2)
