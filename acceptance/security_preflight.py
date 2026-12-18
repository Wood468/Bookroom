"""Offline allowlist for the reviewed synthetic Compose template.

This checks source identity, not effective Compose configuration or daemon identity.
Any template change requires independent review and a new pinned digest.
"""
import hashlib
import os
import re
from pathlib import Path

DIGEST = re.compile(r'^[a-f0-9]{64}$')
TOKEN = re.compile(r'^[a-f0-9]{64}$')
COMPOSE_SHA256 = 'dc94964c788db5048e06f48f714f642290765fea292f190a7e586ed1bd47113d'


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
    if hashlib.sha256(source.encode('utf-8')).hexdigest() != COMPOSE_SHA256:
        raise ValueError('Compose template differs from reviewed synthetic policy')
    return True


def main():
    validate_env(os.environ)
    validate_compose(Path(__file__).with_name('compose.yaml').read_bytes().decode('utf-8'))
    print('Static preflight passed; independent daemon/network checks still required')


if __name__ == '__main__':
    main()
