"""Process-side runtime sampling; no claim of actual Docker execution."""
import io
import unittest
from unittest.mock import patch
from role_boundary import verify_container_isolation

UID=10012
STATUS="""NoNewPrivs: 1
CapEff: 0000000000000000
CapPrm: 0000000000000000
CapBnd: 0000000000000000
"""
MOUNTS="""1 0 8:1 / / ro - overlay overlay ro
2 1 8:1 /source /app ro - ext4 /dev/test rw
3 1 8:1 /role /run/bookroom-role ro - ext4 /dev/test rw
"""


class ProcessIsolationTests(unittest.TestCase):
    def check(self,status=STATUS,mounts=MOUNTS,interfaces=[(1,"lo")],groups=[UID]):
        def read(path, **kwargs):
            return io.StringIO(status if path.endswith("status") else mounts)
        with patch("role_boundary.open",side_effect=read),patch("role_boundary.os.geteuid",return_value=UID), \
             patch("role_boundary.os.getegid",return_value=UID),patch("role_boundary.os.getgroups",return_value=groups), \
             patch("role_boundary.socket.if_nameindex",return_value=interfaces):
            return verify_container_isolation(UID)

    def test_valid_readonly_no_capability_loopback_only_sample(self):
        self.assertTrue(self.check())

    def test_capability_and_privilege_failure(self):
        for status in (STATUS.replace("NoNewPrivs: 1","NoNewPrivs: 0"),
                       STATUS.replace("CapBnd: 0000000000000000","CapBnd: 0000000000000001")):
            with self.assertRaises(ValueError):
                self.check(status=status)

    def test_writable_role_or_nonloopback_and_extra_group_fail(self):
        for options in ({"mounts":MOUNTS.replace("/run/bookroom-role ro","/run/bookroom-role rw")},
                        {"interfaces":[(1,"lo"),(2,"eth0")]},{"groups":[UID,1]}):
            with self.assertRaises(ValueError):
                self.check(**options)
