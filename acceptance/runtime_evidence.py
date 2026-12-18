"""Independent read-only Docker runtime evidence collector.

Requires an independently authorised disposable daemon. Never starts containers.
Rejects any production daemon unless operator explicitly attests isolation.
"""
import json
import os
import re
import subprocess
import sys

PROJECT = re.compile(r'^bookroom-acceptance-[a-z0-9-]{1,40}
    p = subprocess.run(['docker', *args], capture_output=True, text=True, timeout=15, check=False)
    if p.returncode:
        raise RuntimeError('Docker inspection failed')
    return json.loads(p.stdout)

def inspect(project):
    if not PROJECT.fullmatch(project):
        raise ValueError('dedicated disposable project required')
    if os.environ.get('BOOKROOM_DISPOSABLE_DAEMON_VERIFIED') != 'YES':
        raise ValueError('isolated daemon not attested')
    ids = subprocess.run(['docker', 'ps', '-aq', '--filter', 'label=com.docker.compose.project=' + project],
                         capture_output=True, text=True, timeout=15, check=True).stdout.split()
    if len(ids) != 3 or len(set(ids)) != 3:
        raise RuntimeError('expected exactly three acceptance containers')
    containers = docker_json('inspect', *ids)
    if len(containers) != 3:
        raise RuntimeError('container inspection count mismatch')
    seen_services = set()
    evidence = []
    for c in containers:
        labels = c.get('Config', {}).get('Labels') or {}
        if labels.get('com.docker.compose.project') != project:
            raise RuntimeError('project label mismatch')
        service = labels.get('com.docker.compose.service')
        if service not in ('relay', 'ollama', 'probe') or service in seen_services:
            raise RuntimeError('unexpected or duplicate service')
        seen_services.add(service)
        host = c['HostConfig']
        mounts = c.get('Mounts', [])
        if host.get('Privileged') or host.get('NetworkMode') == 'host' or host.get('PidMode') == 'host':
            raise RuntimeError('unsafe container host privileges')
        if not host.get('ReadonlyRootfs') or 'ALL' not in (host.get('CapDrop') or []):
            raise RuntimeError('missing container restrictions')
        if host.get('PortBindings') or c.get('NetworkSettings', {}).get('Ports') and any(
                value for value in c['NetworkSettings']['Ports'].values()):
            raise RuntimeError('published ports')
        if any('/var/run/docker.sock' in str(m) or m.get('RW') for m in mounts):
            raise RuntimeError('unsafe mount')
        networks = c.get('NetworkSettings', {}).get('Networks', {})
        required = {'relay': {'worker_net','upstream_net'}, 'ollama': {'upstream_net'}, 'probe': {'worker_net'}}[service]
        if {name.removeprefix(project + '_') for name in networks} != required:
            raise RuntimeError('unexpected network topology')
        for name, network in networks.items():
            inspected = docker_json('network', 'inspect', network['NetworkID'])[0]
            if not inspected.get('Internal') or inspected.get('Driver') != 'bridge':
                raise RuntimeError('non-internal or non-bridge network')
            if inspected.get('Labels', {}).get('com.docker.compose.project') != project:
                raise RuntimeError('network project label mismatch')
        evidence.append({'service': service, 'id': c['Id'][:12], 'image_id': c['Image'],
                         'networks': sorted(networks), 'readonly': True})
    if seen_services != {'relay', 'ollama', 'probe'}:
        raise RuntimeError('missing service')
    return {'project': project, 'containers': evidence,
            'note': 'Static daemon inspection only: egress and DNS probes remain required'}

if __name__ == '__main__':
    print(json.dumps(inspect(sys.argv[1]), indent=2))
)

def docker_json(*args):
    p = subprocess.run(['docker', *args], capture_output=True, text=True, timeout=15, check=False)
    if p.returncode:
        raise RuntimeError('Docker inspection failed')
    return json.loads(p.stdout)

def inspect(project):
    if not project.startswith('bookroom-acceptance-') or not project.replace('-', '').isalnum():
        raise ValueError('dedicated disposable project required')
    if os.environ.get('BOOKROOM_DISPOSABLE_DAEMON_VERIFIED') != 'YES':
        raise ValueError('isolated daemon not attested')
    ids = subprocess.run(['docker', 'ps', '-aq', '--filter', 'label=com.docker.compose.project=' + project],
                         capture_output=True, text=True, timeout=15, check=True).stdout.split()
    if len(ids) != 3:
        raise RuntimeError('expected exactly three acceptance containers')
    containers = docker('inspect', *ids)
    evidence = []
    for c in containers:
        host = c['HostConfig']
        mounts = c.get('Mounts', [])
        if host.get('Privileged') or host.get('NetworkMode') == 'host' or host.get('PidMode') == 'host':
            raise RuntimeError('unsafe container host privileges')
        if not host.get('ReadonlyRootfs') or host.get('CapDrop') != ['ALL']:
            raise RuntimeError('missing container restrictions')
        if host.get('PortBindings') or c.get('NetworkSettings', {}).get('Ports') and any(
                value for value in c['NetworkSettings']['Ports'].values()):
            raise RuntimeError('published ports')
        if any('/var/run/docker.sock' in str(m) or m.get('RW') for m in mounts):
            raise RuntimeError('unsafe mount')
        networks = c.get('NetworkSettings', {}).get('Networks', {})
        if not networks:
            raise RuntimeError('container without inspected network')
        for name, network in networks.items():
            inspected = docker('network', 'inspect', network['NetworkID'])[0]
            if not inspected.get('Internal') or inspected.get('Driver') != 'bridge':
                raise RuntimeError('non-internal or non-bridge network')
        evidence.append({'id': c['Id'][:12], 'image_id': c['Image'],
                         'networks': sorted(networks), 'readonly': True})
    return {'project': project, 'containers': evidence,
            'note': 'Static daemon inspection only: egress and DNS probes remain required'}

if __name__ == '__main__':
    print(json.dumps(inspect(sys.argv[1]), indent=2))
