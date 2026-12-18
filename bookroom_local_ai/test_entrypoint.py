import unittest, subprocess, sys
class StartupTests(unittest.TestCase):
    def test_no_new_privs(self):
        p=subprocess.run([sys.executable,'-c','from entrypoint import harden; harden(); print("ok")'],capture_output=True,text=True)
        self.assertEqual(p.returncode,0,p.stderr); self.assertEqual(p.stdout.strip(),'ok')
    def test_release_hold(self):
        from pathlib import Path
        s=Path('entrypoint.py').read_text()
        self.assertIn('Security acceptance hold',s)
        self.assertNotIn('os.exec',s)
