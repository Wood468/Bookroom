import os
import socket
import unittest
from unittest.mock import patch
import network_isolation_probe as probe

class IsolationProbeTests(unittest.TestCase):
    def test_attestation_required(self):
        with patch.dict(os.environ,{},clear=True),self.assertRaises(RuntimeError):probe.check()
    @patch('network_isolation_probe.socket.socket')
    def test_successful_egress_fails(self,make):
        make.return_value.connect.return_value=None
        with self.assertRaises(AssertionError):probe.must_not_connect('1.1.1.1',443)
        make.return_value.close.assert_called_once()
    @patch('network_isolation_probe.socket.socket')
    def test_refused_egress_passes(self,make):
        make.return_value.connect.side_effect=OSError('blocked')
        probe.must_not_connect('1.1.1.1',443)
    @patch('network_isolation_probe.default_gateways',return_value=[])
    @patch('network_isolation_probe.socket.getaddrinfo',side_effect=socket.gaierror())
    @patch('network_isolation_probe.must_not_connect')
    def test_blocked_dns_and_ip(self,connect,dns,gateways):
        with patch.dict(os.environ,{'BOOKROOM_DISPOSABLE_DAEMON_VERIFIED':'YES'}):probe.check()
        self.assertGreaterEqual(connect.call_count,3)
if __name__=='__main__':unittest.main()
