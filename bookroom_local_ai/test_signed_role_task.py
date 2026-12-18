"""Actual Ed25519 independent-role handoff; tests ordinary same-UID staging only."""
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from disposable_credentials import provision
from role_boundary import verify_role
from signed_role_task import authority,worker,TASK,origin,WORKER
from approval_authority import issue


@unittest.skipIf(os.geteuid()==0,"requires ordinary development UID")
class SignedRoleTaskTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        cls.root=Path(cls.tmp.name)
        cls.info=provision(cls.root,disposable_verified=True)
        cls.roles=cls.root/"bookroom-disposable-credentials"

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def plan(self, role):
        uid=os.geteuid()
        others=iter(n for n in range(10011,10020) if n!=uid)
        return {r:uid if r==role else next(others) for r in ("authority","worker","recovery","evidence")}

    def args(self,role):
        return (self.roles/role,self.plan(role),self.info["authority_sha256"],self.info["recipient_sha256"],"a"*40)

    def test_real_signed_handoff_and_persistent_replay_rejection(self):
        now=int(time.time()*1000)
        ticket=authority(*self.args("authority"),disposable_verified=True,now_ms=now)
        with tempfile.TemporaryDirectory() as tmp:
            state=Path(tmp)/"bookroom-disposable-worker-state"
            state.mkdir(mode=0o700)
            raw=json.dumps(ticket).encode()
            result=worker(*self.args("worker"),state,raw,disposable_verified=True,now_ms=now)
            self.assertEqual(result["state"],"completed")
            self.assertFalse(result["production_startup_authorized"])
            with self.assertRaisesRegex(ValueError,"replay"):
                worker(*self.args("worker"),state,raw,disposable_verified=True,now_ms=now+1)

    def test_wrong_source_commit_rejected_before_state_created(self):
        now=int(time.time()*1000)
        ticket=authority(*self.args("authority"),disposable_verified=True,now_ms=now)
        with tempfile.TemporaryDirectory() as tmp:
            state=Path(tmp)/"bookroom-disposable-worker-state"
            state.mkdir(mode=0o700)
            args=list(self.args("worker"))
            args[-1]="b"*40
            with self.assertRaises(ValueError):
                worker(*args,state,json.dumps(ticket).encode(),disposable_verified=True,now_ms=now)
            self.assertEqual(list(state.iterdir()),[])

    def test_actual_authority_and_recovery_private_keys_match_pins(self):
        for role in ("authority","recovery"):
            result=verify_role(self.roles/role,role,self.plan(role),
                               authority_pin=self.info["authority_sha256"],recipient_pin=self.info["recipient_sha256"])
            self.assertEqual(result["role"],role)
        with self.assertRaises(ValueError):
            verify_role(self.roles/"authority","authority",self.plan("authority"),authority_pin="0"*64)

    def test_nonroot_cannot_transfer_distinct_uid_ownership(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError,"root operator"):
                provision(Path(tmp),disposable_verified=True,isolated_uids=self.plan("worker"))
            self.assertEqual(list(Path(tmp).iterdir()),[])

    def test_even_valid_signature_cannot_bind_changed_fixture(self):
        now=int(time.time()*1000)
        ticket=issue({**TASK,"input":"changed fixture"},origin("a"*40),WORKER,
                     self.roles/"authority"/"approval.pem",now,now+120000)
        with tempfile.TemporaryDirectory() as tmp:
            state=Path(tmp)/"bookroom-disposable-worker-state"
            state.mkdir(mode=0o700)
            with self.assertRaises(ValueError):
                worker(*self.args("worker"),state,json.dumps(ticket).encode(),disposable_verified=True,now_ms=now)
            self.assertEqual(list(state.iterdir()),[])

    def test_signed_relay_requires_disposable_model_attestation_before_state(self):
        now=int(time.time()*1000)
        ticket=authority(*self.args("authority"),disposable_verified=True,now_ms=now)
        with tempfile.TemporaryDirectory() as tmp:
            state=Path(tmp)/"bookroom-disposable-worker-state"
            state.mkdir(mode=0o700)
            with patch.dict(os.environ,{"BOOKROOM_DISPOSABLE_DAEMON_VERIFIED":"NO","BOOKROOM_LOCAL_MODEL":"qwen3:4b"}):
                with self.assertRaises(ValueError):
                    worker(*self.args("worker"),state,json.dumps(ticket).encode(),disposable_verified=True,
                           now_ms=now,synthetic_relay=True)
            self.assertEqual(list(state.iterdir()),[])

    def test_signed_relay_uses_role_specific_token_only_and_persists_result(self):
        now=int(time.time()*1000)
        ticket=authority(*self.args("authority"),disposable_verified=True,now_ms=now)
        with tempfile.TemporaryDirectory() as tmp:
            state=Path(tmp)/"bookroom-disposable-worker-state"
            state.mkdir(mode=0o700)
            role_token=(self.roles/"worker"/"relay.token").read_text()
            with patch.dict(os.environ,{"BOOKROOM_DISPOSABLE_DAEMON_VERIFIED":"YES","BOOKROOM_LOCAL_MODEL":"qwen3:4b",
                                         "BOOKROOM_RELAY_TOKEN":"f"*64}),patch("signed_role_task.infer",return_value={"output":{"status":"ok"}}) as infer:
                result=worker(*self.args("worker"),state,json.dumps(ticket).encode(),disposable_verified=True,
                              now_ms=now,synthetic_relay=True)
                self.assertEqual(result["state"],"completed")
                infer.assert_called_once_with(TASK["type"],TASK["input"],relay_token=role_token)
                self.assertEqual(os.environ["BOOKROOM_RELAY_TOKEN"],"f"*64)
