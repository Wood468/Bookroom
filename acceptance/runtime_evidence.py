"""Read-only Docker evidence, strictly limited to an attested disposable daemon."""
import json
import os
import re
import subprocess
import sys

PROJECT = re.compile(r'^bookroom-acceptance-[a-z0-9-]{1,40}$')


def docker_json(*args):
    p = subprocess.run(['docker', *args], capture_output=True, text=True, timeout=15, check=True)
    return json.loads(p.stdout)


def inspect(project):
    if not PROJECT.fullmatch(project):
        raise ValueError('dedicated disposable project required')
    if os.environ.get('BOOKROOM_DISPOSABLE_DAEMON_VERIFIED') != 'YES':
        raise ValueError('isolated disposable daemon attestation required')
    result = subprocess.run(
        ['docker', 'ps', '--no-trunc', '-aq', '--filter', 'label=com.docker.compose.project=' + project],
        capture_output=True, text=True, timeout=15, check=True)
    ids = result.stdout.split()
    if len(ids) != 3 or len(set(ids)) != 3:
        raise RuntimeError('expected exactly three unique acceptance containers')
    containers = docker_json('inspect', *ids)
    if len(containers) != 3:
        raise RuntimeError('container inspection count mismatch')
    if {c.get('Id') for c in containers} != set(ids):
        raise RuntimeError('inspected container identities differ from Compose project query')
    image_ids = {c.get('Image') for c in containers}
    if len(image_ids) != 1 or not all(re.fullmatch(r'sha256:[a-f0-9]{64}', str(i)) for i in image_ids):
        raise RuntimeError('synthetic containers must share one immutable image identity')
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
        state = c.get('State') or {}
        if state.get('Status') not in ('running', 'exited'):
            raise RuntimeError('container has unexpected lifecycle state')
        if service in ('relay', 'ollama') and state.get('Status') != 'running':
            raise RuntimeError('relay or synthetic upstream not running')
        if service == 'probe' and (state.get('Status') != 'exited' or state.get('ExitCode') != 0):
            raise RuntimeError('disposable probe has not completed successfully')
        host = c['HostConfig']
        if host.get('Privileged') or host.get('NetworkMode') == 'host' or host.get('PidMode') == 'host':
            raise RuntimeError('unsafe host privilege or namespace')
        if not host.get('ReadonlyRootfs') or 'ALL' not in (host.get('CapDrop') or []):
            raise RuntimeError('missing rootfs or capability restrictions')
        if 'no-new-privileges:true' not in (host.get('SecurityOpt') or []):
            raise RuntimeError('no-new-privileges not enforced')
        if host.get('PortBindings') or any(v for v in (c.get('NetworkSettings', {}).get('Ports') or {}).values()):
            raise RuntimeError('published port bindings')
        if host.get('PublishAllPorts'):
            raise RuntimeError('publish-all-ports enabled')
        if host.get('Binds') and any('docker.sock' in str(b) for b in host['Binds']):
            raise RuntimeError('Docker socket bind')
        if any(m.get('RW') or 'docker.sock' in m.get('Source', '') or
               'docker.sock' in m.get('Destination', '') for m in c.get('Mounts', [])):
            raise RuntimeError('unsafe writable mount or Docker socket')
        networks = c.get('NetworkSettings', {}).get('Networks') or {}
        expected_names = {'relay': {'worker_net', 'upstream_net'},
                          'ollama': {'upstream_net'}, 'probe': {'worker_net'}}[service]
        if {name.removeprefix(project + '_') for name in networks} != expected_names:
            raise RuntimeError('unexpected network topology')
        if any(not net.get('NetworkID') for net in networks.values()):
            raise RuntimeError('missing Docker network identity')
        if len({net['NetworkID'] for net in networks.values()}) != len(networks):
            raise RuntimeError('distinct Compose network names share one network identity')
        for net in networks.values():
            network_id = net.get('NetworkID')
            if not network_id:
                raise RuntimeError('missing Docker network identity')
            inspected_networks = docker_json('network', 'inspect', network_id)
            if len(inspected_networks) != 1:
                raise RuntimeError('expected exactly one inspected Docker network')
            n = inspected_networks[0]
            if n.get('Id') != net['NetworkID']:
                raise RuntimeError('network inspection identity mismatch')
            if not n.get('Internal') or n.get('Driver') != 'bridge':
                raise RuntimeError('non-internal or non-bridge network')
            if n.get('Labels', {}).get('com.docker.compose.project') != project:
                raise RuntimeError('network project label mismatch')
        evidence.append({'service': service, 'id': c['Id'][:12], 'image_id': c['Image'],
                         'networks': sorted(networks)})
    if seen_services != {'relay', 'ollama', 'probe'}:
        raise RuntimeError('missing service')
    return {'project': project, 'containers': sorted(evidence, key=lambda x: x['service']),
            'limitations': 'Read-only metadata only; active egress and DNS isolation not proven'}


if __name__ == '__main__':
    print(json.dumps(inspect(sys.argv[1]), indent=2))
