import unittest, http.client
from gateway import valid_token,NoRedirect,BoundedServer
import test_gateway
class Security(unittest.TestCase):
 def test_token_format(self):
  self.assertTrue(valid_token('ab'*32))
  for t in ('','x'*64,'a'*63,None,'A'*64): self.assertFalse(valid_token(t))
 def test_redirect(self): self.assertIsNone(NoRedirect().redirect_request(None,None,302,None,None,'http://example.org'))
 def test_bound(self): self.assertEqual(BoundedServer.slots._value,8)
class Wire(unittest.TestCase):
 setUp=test_gateway.Tests.setUp
 tearDown=test_gateway.Tests.tearDown
 def test_duplicate_length(self):
  c=http.client.HTTPConnection('127.0.0.1',self.s.server_port); c.putrequest('POST','/infer'); c.putheader('Authorization','Bearer '+'x'*32); c.putheader('Content-Length','2'); c.putheader('Content-Length','2'); c.endheaders(b'{}'); self.assertEqual(c.getresponse().status,400); c.close()
 def test_transfer_encoding(self):
  c=http.client.HTTPConnection('127.0.0.1',self.s.server_port); c.request('POST','/infer',body='{}',headers={'Authorization':'Bearer '+'x'*32,'Transfer-Encoding':'chunked','Content-Length':'2'}); self.assertEqual(c.getresponse().status,400); c.close()
