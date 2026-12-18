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
    @patch('network_isolation_probe.default_gateways',return_value=[])
    @patch('network_isolation_probe.socket.getaddrinfo',side_effect=[socket.gaierror(), [(socket.AF_INET,socket.SOCK_STREAM,6,'',('93.184.215.14',443))]])
    @patch('network_isolation_probe.must_not_connect')
    def test_public_dns_resolution_fails_closed(self,connect,dns,gateways):
        with patch.dict(os.environ,{'BOOKROOM_DISPOSABLE_DAEMON_VERIFIED':'YES'}):
            with self.assertRaises(AssertionError):probe.check()
    @patch('network_isolation_probe.socket.getaddrinfo',return_value=[(socket.AF_INET,socket.SOCK_STREAM,6,'',('172.19.0.2',11434))])
    def test_direct_upstream_dns_rejected(self,dns):
        with patch.dict(os.environ,{'BOOKROOM_DISPOSABLE_DAEMON_VERIFIED':'YES'}):
            with self.assertRaisesRegex(AssertionError,'isolated upstream'):probe.check()
    @patch('network_isolation_probe.default_gateways',return_value=['172.19.0.1'])
    @patch('network_isolation_probe.socket.getaddrinfo',side_effect=socket.gaierror())
    @patch('network_isolation_probe.must_not_connect')
    def test_gateway_ports_probed(self,connect,dns,gateways):
        with patch.dict(os.environ,{'BOOKROOM_DISPOSABLE_DAEMON_VERIFIED':'YES'}):probe.check()
        connect.assert_any_call('172.19.0.1',80)
        connect.assert_any_call('172.19.0.1',2375)
if __name__=='__main__':unittest.main()
