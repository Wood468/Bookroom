"""Consolidated acceptance phases and exact-ID cleanup against synthetic Docker metadata."""
import copy
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parent.parent/"acceptance"))
import consolidated_runtime as suite
import role_runtime
import runtime_manifest
from test_role_runtime import PLAN,AUTH,RECIP,RUN,COMMIT,KEY,FakeRoleRunner,ROOT
from test_disposable_runner import IMAGE,DIGEST,PROJECT,SOURCE,metadata,MARKERS


def reports():
    roles=role_runtime.execute(FakeRoleRunner(), ROOT, PLAN, AUTH, RECIP, run_id=RUN,commit=COMMIT,
                               root_check=lambda *_:ROOT)
    # Distinct phase identities in this synthetic transcript.
    containers, networks=metadata()
    relay={"project":PROJECT, "source_commit":COMMIT,"image_id":IMAGE,"publisher_digest":DIGEST,
           "containers":[{"service":c["Config"]["Labels"]["com.docker.compose.service"],"id":str(i+5)*64,
                          "image_id":IMAGE,"networks":sorted(c["NetworkSettings"]["Networks"]),
                          "status":c["State"]["Status"]} for i,c in enumerate(containers)],
           "networks":{n["Name"]:n["Id"] for n in networks},
           "probe_markers":list(MARKERS),
           "limitations":"Operator daemon and image attestation still required; sampled probes do not prove absolute isolation"}
    return roles,relay


class CleanupRunner:
    def __init__(self, report, phase):
        self.project=PROJECT
        self.digest=DIGEST
        self.calls=[]
        self.objects={}
        self.nets={}
        self.extra=False
        if phase=="roles":
            for r in report["role_reports"]:
                self.objects[r["container_id"]]={"Id":r["container_id"],"Image":IMAGE,
                    "State":{"Status":"exited"},"Config":{"Labels":{"bookroom.disposable.project":PROJECT,
                                                                   "bookroom.disposable.role":r["role"]}}}
        else:
            for r in report["containers"]:
                self.objects[r["id"]]={"Id":r["id"],"Image":IMAGE,"State":{"Status":r["status"]},
                    "Config":{"Labels":{"com.docker.compose.project":PROJECT,"com.docker.compose.service":r["service"]}}}
            for name,nid in report["networks"].items():
                self.nets[nid]={"Id":nid,"Name":name,"Internal":True,
                    "Labels":{"com.docker.compose.project":PROJECT},"Containers":{}}

    def identity(self):
        pass

    def call(self,*args,**kw):
        self.calls.append(args)
        if args==("ps","-aq","--no-trunc"):
            return "\n".join([*self.objects,*(["f"*64] if self.extra else [])])
        if args[:2]==("network","ls"):
            return "\n".join(["bridge","host","none",*[n["Name"] for n in self.nets.values()]])
        if args[0]=="inspect":
            return json.dumps([self.objects[i] for i in args[1:]])
        if args[:2]==("network","inspect"):
            return json.dumps([self.nets[i] for i in args[2:]])
        if args[0]=="stop":
            for i in args[3:]:
                self.objects[i]["State"]["Status"]="exited"
            return ""
        if args[0]=="rm":
            for i in args[1:]:
                del self.objects[i]
            return ""
        if args[:2]==("network","rm"):
            for i in args[2:]:
                del self.nets[i]
            return ""
        raise AssertionError(args)


class ConsolidatedRuntimeTests(unittest.TestCase):
    def check(self,envelope,**kwargs):
        params=dict(key=KEY,commit=COMMIT,run_id=RUN,project=PROJECT,digest=DIGEST,image_id=IMAGE,daemon_id="fixture-daemon",
                    plan=PLAN,authority_pin=AUTH,recipient_pin=RECIP)
        params.update(kwargs)
        return suite.verify(envelope,**params)

    def test_two_phase_verified_cleanup_and_evidence(self):
        roles,relay=reports()
        role_cleanup=suite.cleanup(CleanupRunner(roles,"roles"),roles,"roles")
        relay_cleanup=suite.cleanup(CleanupRunner(relay,"relay"),relay,"relay")
        body={"version":1,"daemon_id":"fixture-daemon","role_envelope":role_runtime.seal(roles,KEY),
              "relay_envelope":runtime_manifest.seal(relay,RUN,KEY),
              "cleanup":[role_cleanup,relay_cleanup],"production_startup_authorized":False,
              "independent_host_attestation_required":True,"real_model_benchmark_performed":False}
        evidence=suite.seal(body,KEY)
        self.assertEqual(self.check(evidence),body)
        for overrides in ({"image_id":"sha256:"+"f"*64},{"commit":"f"*40},{"run_id":"f"*64},{"key":b"x"*32},{"daemon_id":"wrong"}):
            with self.assertRaises(ValueError):
                self.check(evidence,**overrides)
        altered=copy.deepcopy(body)
        altered["cleanup"][0]["removed_containers"].pop()
        with self.assertRaises(ValueError):
            self.check(suite.seal(altered,KEY))

    def test_unknown_container_prevents_any_cleanup(self):
        roles,_=reports()
        runner=CleanupRunner(roles,"roles")
        runner.extra=True
        with self.assertRaises(ValueError):
            suite.cleanup(runner,roles,"roles")
        self.assertFalse(any(a[0] in {"rm","stop"} for a in runner.calls))

    def test_wrong_label_and_foreign_network_peer_refused_before_stop(self):
        _,relay=reports()
        for mutation in (lambda r:next(iter(r.objects.values()))["Config"]["Labels"].update({"com.docker.compose.project":"wrong"}),
                         lambda r:next(iter(r.nets.values()))["Containers"].update({"f"*64:{}})):
            runner=CleanupRunner(relay,"relay")
            mutation(runner)
            with self.assertRaises(ValueError):
                suite.cleanup(runner,relay,"relay")
            self.assertFalse(any(a[0] in {"rm","stop"} for a in runner.calls))

    def test_cleanup_uses_exact_full_ids_only(self):
        _,relay=reports()
        runner=CleanupRunner(relay,"relay")
        evidence=suite.cleanup(runner,relay,"relay")
        self.assertEqual(evidence["removed_containers"],sorted(r["id"] for r in relay["containers"]))
        self.assertFalse(runner.objects)
        self.assertFalse(runner.nets)
        self.assertFalse(any("--force" in a or "prune" in a for a in runner.calls))

    def test_role_cleanup_failure_never_starts_relay(self):
        roles,_=reports()
        class Runner:
            project=PROJECT
            digest=DIGEST
            def check(self): return IMAGE
            def run(self): raise AssertionError("relay must not start")
        with patch.object(role_runtime,"execute",return_value=roles),patch.object(suite,"cleanup",side_effect=ValueError("blocked")):
            with self.assertRaisesRegex(ValueError,"blocked"):
                suite.execute(Runner(),ROOT,PLAN,AUTH,RECIP,key=KEY,run_id=RUN,commit=COMMIT,image_id=IMAGE)
