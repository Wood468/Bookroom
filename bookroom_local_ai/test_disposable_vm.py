"""Bootstrap safety policy; never starts a daemon in the development environment."""
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/"acceptance"))
from disposable_vm import guard,launch_args


class DisposableVMTests(unittest.TestCase):
    def test_unattested_and_nonroot_refused(self):
        for confirmed,uid in ((False,0),(True,1000)):
            with patch("disposable_vm.os.geteuid",return_value=uid):
                with self.assertRaises(ValueError):
                    guard(confirm=confirmed,machine_pin="a"*64,parent="/tmp/test",run_id="b"*64)

    def test_wrong_machine_pin_refused_before_daemon_probe(self):
        with patch("disposable_vm.os.geteuid",return_value=0),patch("disposable_vm.platform.system",return_value="Linux"), \
             patch("disposable_vm.platform.machine",return_value="x86_64"),patch("disposable_vm.Path.read_bytes",return_value=b"0"*32), \
             patch("disposable_vm.os.path.lexists") as existing:
            with self.assertRaisesRegex(ValueError,"identity mismatch"):
                guard(confirm=True,machine_pin="a"*64,parent="/tmp/test",run_id="b"*64)
            existing.assert_not_called()

    def test_existing_daemon_socket_refused_without_stopping_anything(self):
        import hashlib
        raw=b"0"*32
        with patch("disposable_vm.os.geteuid",return_value=0),patch("disposable_vm.platform.system",return_value="Linux"), \
             patch("disposable_vm.platform.machine",return_value="x86_64"),patch("disposable_vm.Path.read_bytes",return_value=raw), \
             patch("disposable_vm.os.path.lexists",return_value=True),patch("disposable_vm.subprocess.Popen") as popen:
            with self.assertRaisesRegex(ValueError,"existing default"):
                guard(confirm=True,machine_pin=hashlib.sha256(raw).hexdigest(),parent="/tmp/test",run_id="b"*64)
            popen.assert_not_called()

    def test_daemon_args_use_only_fresh_private_root(self):
        root=Path("/tmp/bookroom-disposable-daemon-synthetic")
        args=launch_args(root,"/usr/bin/dockerd")
        for name in ("daemon.json","docker.sock","data","exec","dockerd.pid"):
            self.assertTrue(any(str(root/name) in item for item in args))
        self.assertNotIn("/var/run/docker.sock"," ".join(args))
        self.assertNotIn("/var/lib/docker"," ".join(args))
