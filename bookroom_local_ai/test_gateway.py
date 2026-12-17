import unittest,threading,json,urllib.request,urllib.error
from unittest.mock import patch
from gateway import Handler,ThreadingHTTPServer,LOCK
class Tests(unittest.TestCase):
 def setUp(self):
  self.s=ThreadingHTTPServer(('127.0.0.1',0),Handler); self.s.token='x'*32; self.t=threading.Thread(target=self.s.serve_forever,daemon=True); self.t.start()
 def tearDown(self):
  self.s.shutdown(); self.s.server_close(); self.t.join()
 def call(self,task='benchmark',token='x'*32,data='test'):
  req=urllib.request.Request('http://127.0.0.1:%s/infer'%self.s.server_port,data=json.dumps({'task':task,'data':data}).encode(),headers={'Authorization':'Bearer '+token})
  try:
   with urllib.request.urlopen(req) as r:return r.status
  except urllib.error.HTTPError as e:return e.code
 def test_auth(self):self.assertEqual(self.call(token='wrong'),401)
 def test_allowlist(self):self.assertEqual(self.call(task='shell'),400)
 def test_size(self):self.assertEqual(self.call(data='a'*6001),400)
 def test_busy(self):
  with LOCK:self.assertEqual(self.call(),429)
 @patch('gateway.infer',return_value={'output':{'status':'ok'}})
 def test_success(self,m):self.assertEqual(self.call(),200)
 @patch('gateway.infer',side_effect=RuntimeError())
 def test_failure(self,m):self.assertEqual(self.call(),502)
if __name__=='__main__':unittest.main()
