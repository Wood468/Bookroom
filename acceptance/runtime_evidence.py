"""Independent read-only Docker runtime evidence collector.

Requires an independently authorised disposable daemon. Never starts containers.
Rejects any production daemon unless operator explicitly attests isolation.
"""
import json
import os
import subprocess
import sys

def docker(*args):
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
