import importlib.util
from pathlib import Path
import tempfile
import shutil
import json
import unittest

root=Path(__file__).resolve().parents[2]
spec=importlib.util.spec_from_file_location('starter',root/'scripts/check_starter.py')
starter=importlib.util.module_from_spec(spec)
spec.loader.exec_module(starter)

class StructureTests(unittest.TestCase):
    def test_pack(self):
        self.assertEqual(starter.check(root),[])
    def test_missing(self):
        with tempfile.TemporaryDirectory() as t:
            self.assertTrue(starter.check(Path(t)))
    def test_removed_hook_and_unsafe_mode(self):
        with tempfile.TemporaryDirectory() as t:
            temp=Path(t)/'kit'
            shutil.copytree(root,temp,ignore=shutil.ignore_patterns('.git','__pycache__','.local'))
            settings=temp/'.claude/settings.json'
            cfg=json.loads(settings.read_text())
            cfg['hooks']={}
            cfg['permissions']['defaultMode']='bypassPermissions'
            settings.write_text(json.dumps(cfg))
            errors=starter.check(temp)
            self.assertTrue(any('hook config' in e for e in errors))
            self.assertTrue(any('Unsafe permission' in e for e in errors))

    def test_profile_mismatch(self):
        with tempfile.TemporaryDirectory() as d:
            tmp=Path(d)/'project'
            shutil.copytree(root,tmp,ignore=shutil.ignore_patterns('.git','__pycache__','.local'))
            f=tmp/'starter.project.json'
            config=json.loads(f.read_text())
            config['profile']='light' if config['profile']!='light' else 'enterprise'
            f.write_text(json.dumps(config))
            self.assertIn('Profile mismatch',starter.check(tmp))

    def test_preflight_has_no_uncaught_error(self):
        import subprocess,sys
        for agent in ('codex','claude'):
            result=subprocess.run([sys.executable,str(root/'scripts/preflight.py'),'--agent',agent],capture_output=True,text=True,timeout=60)
            self.assertIn(result.returncode,(0,1),result.stderr)
            self.assertNotIn('Traceback',result.stderr)
            self.assertIn('diagnostic',result.stdout)
