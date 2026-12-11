import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location('gate', Path(__file__).resolve().parents[2]/'scripts/check_ci_gate.py')
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)

class GateTests(unittest.TestCase):
    def test_success(self):
        self.assertEqual(gate.verify(['a','b'],{'a':{'result':'success'},'b':{'result':'success'}}),[])
    def test_non_success(self):
        for result in ('failure','skipped','cancelled','neutral',None,'unknown'):
            with self.subTest(result=result):
                self.assertTrue(gate.verify(['a'],{'a':{'result':result}}))
    def test_missing(self):
        self.assertTrue(gate.verify(['a'],{}))
    def test_empty_required(self):
        self.assertTrue(gate.verify([],{}))
    def test_duplicate(self):
        self.assertTrue(gate.verify(['a','a'],{'a':{'result':'success'}}))
    def test_invalid_shape(self):
        self.assertTrue(gate.verify(['a'],[]))
        self.assertTrue(gate.verify(['a'],{'a':'success'}))
    def test_unexpected_job(self):
        self.assertTrue(gate.verify(['a'],{'a':{'result':'success'},'b':{'result':'success'}}))
