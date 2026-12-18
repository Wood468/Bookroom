"""Bounded one-shot Ollama transport. Invoked only by the restricted gateway."""
import json
import os
import sys
import urllib.request
from gateway import NoRedirect, strict_json
from model_config import OLLAMA_URL

MAX_RESPONSE = 262144

def fetch(payload):
    relay_token = os.environ.get('BOOKROOM_RELAY_TOKEN', '')
    # No direct Ollama route when isolated relay mode is requested.
    if len(relay_token) != 64 or any(c not in '0123456789abcdef' for c in relay_token):
        raise ValueError('relay token required; direct Ollama access forbidden')
    endpoint = OLLAMA_URL  # fixed source constant; no environment override
    headers = {'Content-Type': 'application/json', 'Authorization': 'Bearer ' + relay_token}
    req = urllib.request.Request(endpoint, data=json.dumps(payload).encode('utf-8'), headers=headers)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    with opener.open(req, timeout=20) as response:
        raw = response.read(MAX_RESPONSE + 1)
        if len(raw) > MAX_RESPONSE:
            raise ValueError('oversized upstream response')
        return strict_json(raw)

def main():
    raw = sys.stdin.buffer.read(32769)
    if len(raw) > 32768:
        raise ValueError('oversized worker request')
    payload = strict_json(raw)
    if not isinstance(payload, dict) or payload.get('model') not in ('qwen2.5:3b', 'qwen3:4b'):
        raise ValueError('invalid payload')
    result = fetch(payload)
    encoded = json.dumps(result, allow_nan=False).encode('utf-8')
    if len(encoded) > MAX_RESPONSE:
        raise ValueError('oversized result')
    sys.stdout.buffer.write(encoded)

if __name__ == '__main__':
    main()
