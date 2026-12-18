"""Full evidence collector tests with synthetic Docker metadata."""
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'acceptance'))
import runtime_evidence

PROJECT='bookroom-acceptance-test'
def fixture(service):
    nets = {PROJECT+'_'+('upstream_net' if service=='ollama' else 'worker_net'):
            {'NetworkID':('upstream' if service=='ollama' else 'worker')}}
    if service=='relay':
        nets[PROJECT+'_upstream_net']={'NetworkID':'upstream'}
    return {'Id':service*16,'Image':'sha256:'+'a'*64,
            'State':{'Status':'exited' if service=='probe' else 'running','ExitCode':0},
            'Config':{'Labels':{'com.docker.compose.project':PROJECT,'com.docker.compose.service':service}},
            'HostConfig':{'Privileged':False,'NetworkMode':'bridge','PidMode':'','ReadonlyRootfs':True,'CapDrop':['ALL'],'SecurityOpt':['no-new-privileges:true'],'PortBindings':{}},
            'Mounts':[{'Source':'/tmp/disposable','Destination':'/app','RW':False}],
            'NetworkSettings':{'Networks':nets}}

class RuntimeEvidenceFullTests(unittest.TestCase):
    def setUp(self):
        self.containers=[fixture(s) for s in ('relay','ollama','probe')]
        self.env=patch.dict(os.environ,{'BOOKROOM_DISPOSABLE_DAEMON_VERIFIED':'YES'})
        self.env.start();self.addCleanup(self.env.stop)
        self.ps=patch.object(runtime_evidence.subprocess,'run')
        self.run=self.ps.start();self.addCleanup(self.ps.stop)
        self.run.return_value.stdout=''.join(c['Id']+'\n' for c in self.containers)
        self.dj=patch.object(runtime_evidence,'docker_json',side_effect=self.fake_docker)
        self.dj.start();self.addCleanup(self.dj.stop)
    def fake_docker(self,*args):
        if args[0]=='inspect': return self.containers
        if args[:2]==('network','inspect'):
            return [{'Id':args[2], 'Internal':True,'Driver':'bridge','Labels':{'com.docker.compose.project':PROJECT}}]
        raise AssertionError(args)
    def test_valid_metadata(self):
        self.assertEqual(len(runtime_evidence.inspect(PROJECT)['containers']),3)
    def test_reject_network_inspection_identity_mismatch(self):
        original=self.fake_docker
        def mismatch(*args):
            if args[:2]==('network','inspect'):
                return [{'Id':'wrong-network-id','Internal':True,'Driver':'bridge','Labels':{'com.docker.compose.project':PROJECT}}]
            return original(*args)
        self.dj.stop()
        with patch.object(runtime_evidence,'docker_json',side_effect=mismatch):
            with self.assertRaises(RuntimeError):runtime_evidence.inspect(PROJECT)
        self.dj.start()
    def test_reject_inspection_identity_mismatch(self):
        self.containers[0]['Id']='wrong-container-id'
        with self.assertRaises(RuntimeError):runtime_evidence.inspect(PROJECT)
    def test_reject_stopped_relay(self):
        self.containers[0]['State']['Status']='exited'
        with self.assertRaises(RuntimeError):runtime_evidence.inspect(PROJECT)
    def test_reject_incomplete_probe(self):
        self.containers[2]['State']={'Status':'running','ExitCode':0}
        with self.assertRaises(RuntimeError):runtime_evidence.inspect(PROJECT)
    def test_reject_failed_probe(self):
        self.containers[2]['State']={'Status':'exited','ExitCode':1}
        with self.assertRaises(RuntimeError):runtime_evidence.inspect(PROJECT)
    def test_accept_successful_completed_probe(self):
        self.containers[2]['State']={'Status':'exited','ExitCode':0}
        self.assertEqual(len(runtime_evidence.inspect(PROJECT)['containers']),3)
    def test_reject_uncreated_container(self):
        self.containers[1]['State']['Status']='created'
        with self.assertRaises(RuntimeError):runtime_evidence.inspect(PROJECT)
    def test_reject_missing_no_new_privileges(self):
        self.containers[0]['HostConfig']['SecurityOpt']=[]
        with self.assertRaises(RuntimeError):runtime_evidence.inspect(PROJECT)
    def test_reject_writable_mount(self):
        self.containers[0]['Mounts'][0]['RW']=True
        with self.assertRaises(RuntimeError):runtime_evidence.inspect(PROJECT)
    def test_reject_unexpected_service(self):
        self.containers[1]['Config']['Labels']['com.docker.compose.service']='production'
        with self.assertRaises(RuntimeError):runtime_evidence.inspect(PROJECT)
    def test_reject_extra_network(self):
        self.containers[2]['NetworkSettings']['Networks']['outside']={'NetworkID':'outside'}
        with self.assertRaises(RuntimeError):runtime_evidence.inspect(PROJECT)
    def test_reject_wrong_single_network(self):
        self.containers[1]['NetworkSettings']['Networks']={PROJECT+'_worker_net':{'NetworkID':'worker'}}
        with self.assertRaises(RuntimeError):runtime_evidence.inspect(PROJECT)
    def test_reject_bad_project(self):
        with self.assertRaises(ValueError):runtime_evidence.inspect('bookroom-acceptance-../../bad')
    def test_reject_published_network_port(self):
        self.containers[0]['NetworkSettings']['Ports']={'8766/tcp':[{'HostIp':'0.0.0.0','HostPort':'8766'}]}
        with self.assertRaises(RuntimeError): runtime_evidence.inspect(PROJECT)
    def test_reject_publish_all_ports(self):
        self.containers[0]['HostConfig']['PublishAllPorts']=True
        with self.assertRaises(RuntimeError): runtime_evidence.inspect(PROJECT)
    def test_reject_docker_socket_bind_metadata(self):
        self.containers[0]['HostConfig']['Binds']=['/var/run/docker.sock:/run/hidden:ro']
        with self.assertRaises(RuntimeError): runtime_evidence.inspect(PROJECT)
    def test_reject_duplicate_service(self):
        self.containers[2]['Config']['Labels']['com.docker.compose.service']='relay'
        with self.assertRaises(RuntimeError): runtime_evidence.inspect(PROJECT)
    def test_reject_socket_mount(self):
        self.containers[0]['Mounts'][0]['Source']='/var/run/docker.sock'
        with self.assertRaises(RuntimeError):runtime_evidence.inspect(PROJECT)
    def test_reject_network_without_project_label(self):
        original=self.fake_docker
        def missing_label(*args):
            if args[:2]==('network','inspect'):
                return [{'Id':args[2], 'Internal':True, 'Driver':'bridge', 'Labels':{}}]
            return original(*args)
        self.dj.stop()
        with patch.object(runtime_evidence,'docker_json',side_effect=missing_label):
            with self.assertRaises(RuntimeError):runtime_evidence.inspect(PROJECT)
        self.dj.start()
    def test_reject_external_network(self):
        original=self.fake_docker
        def external(*args):
            if args[:2]==('network','inspect'):
                return [{'Id':args[2], 'Internal':False, 'Driver':'bridge',
                         'Labels':{'com.docker.compose.project':PROJECT}}]
            return original(*args)
        self.dj.stop()
        with patch.object(runtime_evidence,'docker_json',side_effect=external):
            with self.assertRaises(RuntimeError):runtime_evidence.inspect(PROJECT)
        self.dj.start()
    def test_reject_wrong_network_driver(self):
        original=self.fake_docker
        def wrong_driver(*args):
            if args[:2]==('network','inspect'):
                return [{'Id':args[2], 'Internal':True, 'Driver':'macvlan',
                         'Labels':{'com.docker.compose.project':PROJECT}}]
            return original(*args)
        self.dj.stop()
        with patch.object(runtime_evidence,'docker_json',side_effect=wrong_driver):
            with self.assertRaises(RuntimeError):runtime_evidence.inspect(PROJECT)
        self.dj.start()
    def test_reject_privileged_container(self):
        self.containers[0]['HostConfig']['Privileged']=True
        with self.assertRaises(RuntimeError): runtime_evidence.inspect(PROJECT)
    def test_reject_host_network_namespace(self):
        self.containers[1]['HostConfig']['NetworkMode']='host'
        with self.assertRaises(RuntimeError): runtime_evidence.inspect(PROJECT)
    def test_reject_noninternal_network(self):
        original=self.fake_docker
        def exposed(*args):
            if args[:2]==('network','inspect'):
                return [{'Id':args[2], 'Internal':False,'Driver':'bridge','Labels':{'com.docker.compose.project':PROJECT}}]
            return original(*args)
        self.dj.stop()
        with patch.object(runtime_evidence,'docker_json',side_effect=exposed):
            with self.assertRaises(RuntimeError): runtime_evidence.inspect(PROJECT)
        self.dj.start()
    def test_reject_foreign_network_project(self):
        original=self.fake_docker
        def foreign(*args):
            if args[:2]==('network','inspect'):
                return [{'Id':args[2], 'Internal':True,'Driver':'bridge','Labels':{'com.docker.compose.project':'other-project'}}]
            return original(*args)
        self.dj.stop()
        with patch.object(runtime_evidence,'docker_json',side_effect=foreign):
            with self.assertRaises(RuntimeError): runtime_evidence.inspect(PROJECT)
        self.dj.start()
if __name__=='__main__':unittest.main()
