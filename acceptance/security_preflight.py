"""Fail-closed offline checks for disposable Compose acceptance configuration.

Not a substitute for independent Docker daemon and network inspection.
"""
import os
import re
from pathlib import Path

DIGEST = re.compile(r'^[a-f0-9]{64}$')
TOKEN = re.compile(r'^[a-f0-9]{64}$')


def validate_env(env):
    digest = env.get('BOOKROOM_PYTHON_DIGEST', '')
    token = env.get('BOOKROOM_RELAY_TOKEN', '')
    if not DIGEST.fullmatch(digest):
        raise ValueError('verified OCI sha256 digest required')
    if not TOKEN.fullmatch(token):
        raise ValueError('independent disposable 32-byte relay token required')
    if env.get('BOOKROOM_DISPOSABLE_DAEMON_VERIFIED') != 'YES':
        raise ValueError('disposable Docker daemon verification required')
    return True


def validate_compose(source):
    if source.count('image: python@sha256:${BOOKROOM_PYTHON_DIGEST:') != 3:
        raise ValueError('all three images must be digest pinned')
    if source.count('internal: true') != 2:
        raise ValueError('two internal networks required')
    for forbidden in ('privileged: true', 'network_mode: host', 'pid: host',
                      'docker.sock', 'ports:', 'extra_hosts:', 'external: true'):
        if forbidden in source:
            raise ValueError('unsafe Compose directive: ' + forbidden)
    if (source.count('read_only: true') != 3 or source.count('cap_drop: [ALL]') != 3
            or source.count('security_opt: [no-new-privileges:true]') != 3):
        raise ValueError('container restrictions missing')
    return True


def main():
    validate_env(os.environ)
    validate_compose(Path(__file__).with_name('compose.yaml').read_text())
    print('Static preflight passed; independent daemon/network checks still required')


if __name__ == '__main__':
    main()
