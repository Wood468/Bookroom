import unittest, subprocess, sys, http.client
from gateway import strict_json, infer
import test_gateway
class Regression(unittest.TestCase):
    def test_duplicate_json(self):
        with self.assertRaises(ValueError): strict_json('{"a":1,"a":2}')
    def test_nonfinite(self):
        with self.assertRaises(ValueError): strict_json('{"a":NaN}')
    def test_utf8_limit(self):
        with self.assertRaises(ValueError): infer('benchmark','😀'*4000)
    def test_direct_gateway_blocked(self):
        p=subprocess.run([sys.executable,'gateway.py'],capture_output=True,text=True,timeout=5)
        self.assertNotEqual(p.returncode,0)
        self.assertIn('release hold',p.stderr)
class WireRegression(unittest.TestCase):
    setUp=test_gateway.Tests.setUp
    tearDown=test_gateway.Tests.tearDown
    def request(self,body,auth=True):
        c=http.client.HTTPConnection('127.0.0.1',self.s.server_port,timeout=5)
        try:
            c.request('POST','/infer',body=body,headers={'Authorization':'Bearer '+'x'*32} if auth else {})
            r=c.getresponse(); return r.status,r.getheader('Cache-Control')
        finally: c.close()
    def test_missing_auth(self): self.assertEqual(self.request('{}',False),(401,'no-store'))
    def test_duplicate_task(self): self.assertEqual(self.request('{"task":"benchmark","task":"benchmark","data":"x"}')[0],400)
    def test_nonfinite_request(self): self.assertEqual(self.request('{"task":"benchmark","data":NaN}')[0],400)
    def test_unicode_limit(self):
        import json
        self.assertEqual(self.request(json.dumps({'task':'benchmark','data':'😀'*4000},ensure_ascii=False).encode())[0],400)
