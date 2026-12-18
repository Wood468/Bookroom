"""Executable role Docker orchestration against fake CLI; no real daemon."""
import copy
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent/"acceptance"))
from role_runtime import execute, inspect_role, seal, verify, ROLES, probe_report, validate_plan, command
from test_disposable_runner import IMAGE, DIGEST, PROJECT, SOURCE

PLAN = {"authority":10011,"worker":10012,"recovery":10013,"evidence":10014}
AUTH, RECIP, RUN, COMMIT = "a"*64, "b"*64, "c"*64, "d"*40
ROOT = Path("/tmp/bookroom-disposable-credentials")
KEY = b"k"*32


class FakeRoleRunner:
    def __init__(self):
        self.source = SOURCE
        self.digest = DIGEST
        self.image = "python@sha256:"+DIGEST
        self.image_env = {"PATH":"/usr/bin:/bin"}
        self.project = PROJECT
        self.containers = {}
        self.started = []
        self.mutation = None
        self.report_mutation = None

    def check(self):
        return IMAGE

    def identity(self):
        pass

    def call(self, *args, **kw):
        if args[0] == "create":
            # Exact no-network/no-pull/readonly create parameters required.
            for arg in ("--read-only","--cap-drop","ALL","--pull","never","--network","none"):
                assert arg in args
            role = next(r for r in PLAN if "bookroom.disposable.role="+r in args)
            cid = str(len(self.containers)+1)*64
            c = {"Id":cid,"Image":IMAGE,
                 "Config":{"Image":self.image,"User":f"{PLAN[role]}:{PLAN[role]}",
                           "Cmd":command(role,PLAN,AUTH,RECIP),"WorkingDir":"/app",
                           "Env":["PATH=/usr/bin:/bin"],
                           "Labels":{"bookroom.disposable.role":role,"bookroom.disposable.project":PROJECT}},
                 "HostConfig":{"NetworkMode":"none","Privileged":False,"ReadonlyRootfs":True,
                               "CapDrop":["ALL"],"SecurityOpt":["no-new-privileges:true"],"Memory":134217728,"PidsLimit":64},
                 "State":{"Status":"created"},
                 "Mounts":[{"Type":"bind","Source":str(SOURCE),"Destination":"/app","RW":False},
                           {"Type":"bind","Source":str(ROOT/role),"Destination":"/run/bookroom-role","RW":False}],
                 "NetworkSettings":{"Networks":{"none":{}}}}
            if self.mutation:
                self.mutation(c)
            self.containers[cid] = c
            return cid+"\n"
        if args[0] == "inspect":
            return json.dumps([self.containers[args[1]]])
        if args[0] == "start":
            self.started.append(args[1])
            self.containers[args[1]]["State"] = {"Status":"running"}
            return args[1]
        if args[0] == "wait":
            self.containers[args[1]]["State"] = {"Status":"exited","ExitCode":0}
            return "0\n"
        if args[0] == "logs":
            role = self.containers[args[1]]["Config"]["Labels"]["bookroom.disposable.role"]
            report = {"role":role,"uid":PLAN[role],"credential_files":ROLES[role],
                      "operator_mount_inspection_required":True,"production_startup_authorized":False,
                      "container_isolation_checks":True}
            if self.report_mutation:
                self.report_mutation(report)
            return json.dumps(report)
        if args == ("ps","-aq","--no-trunc"):
            return "\n".join(self.containers)
        raise AssertionError(args)


class RoleRuntimeTests(unittest.TestCase):
    def run_fixture(self, runner=None):
        return execute(runner or FakeRoleRunner(), ROOT, PLAN, AUTH, RECIP, run_id=RUN, commit=COMMIT,
                       root_check=lambda *_:ROOT)

    def check(self, envelope, **kwargs):
        options = dict(key=KEY, commit=COMMIT, run_id=RUN, project=PROJECT, digest=DIGEST, image_id=IMAGE,
                       plan=PLAN, authority_pin=AUTH, recipient_pin=RECIP)
        options.update(kwargs)
        return verify(envelope, **options)

    def test_full_four_role_orchestration_and_independent_verification(self):
        runner = FakeRoleRunner()
        result = self.run_fixture(runner)
        self.assertEqual(len(runner.started),4)
        self.assertEqual(self.check(seal(result,KEY)),result)
        self.assertEqual({r["uid"] for r in result["role_reports"]},set(PLAN.values()))
        self.assertFalse(result["production_startup_authorized"])

    def test_wrong_mount_uid_env_and_network_refused_before_start(self):
        for mutation in (
            lambda c:c["Mounts"][1].update(Source="/tmp/other"),
            lambda c:c["Config"].update(User="0:0"),
            lambda c:c["Config"]["Env"].append("SECRET=synthetic"),
            lambda c:c["HostConfig"].update(NetworkMode="host"),
            lambda c:c["HostConfig"].update(ReadonlyRootfs=False),
            lambda c:c["HostConfig"].update(Privileged=True),
            lambda c:c["Mounts"].append({"Type":"bind","Source":"/tmp/extra","Destination":"/extra","RW":False}),
        ):
            runner=FakeRoleRunner()
            runner.mutation=mutation
            with self.assertRaises(ValueError):
                self.run_fixture(runner)
            self.assertEqual(runner.started,[])

    def test_report_secret_or_wrong_uid_rejected(self):
        for mutation in (lambda r:r.update(secret="synthetic"),lambda r:r.update(uid=0)):
            runner=FakeRoleRunner()
            runner.report_mutation=mutation
            with self.assertRaises(ValueError):
                self.run_fixture(runner)

    def test_independent_run_commit_digest_role_and_recipient_mismatch(self):
        envelope=seal(self.run_fixture(),KEY)
        for overrides in ({"run_id":"e"*64},{"commit":"e"*40},{"digest":"e"*64},
                          {"plan":{**PLAN,"worker":12345}},{"image_id":"sha256:"+"f"*64},{"recipient_pin":"e"*64},{"key":b"x"*32}):
            with self.assertRaises(ValueError):
                self.check(envelope,**overrides)

    def test_tampered_report_and_resealed_duplicate_are_refused(self):
        envelope=seal(self.run_fixture(),KEY)
        envelope["report"]["role_reports"][0]["uid"]=5
        with self.assertRaises(ValueError):
            self.check(envelope)
        report=self.run_fixture()
        report["role_reports"][1]=copy.deepcopy(report["role_reports"][0])
        with self.assertRaises(ValueError):
            self.check(seal(report,KEY))

    def test_invalid_uid_plan_rejected(self):
        with self.assertRaises(ValueError):
            validate_plan({**PLAN,"worker":PLAN["authority"]})
        with self.assertRaises(ValueError):
            validate_plan({**PLAN,"worker":True})
