"""Disposable relay probe. No production startup and no real inference."""
import json
import os
import time
import urllib.error
import urllib.request
from model_config import inference_payload
from gateway import TASKS
from upstream_worker import fetch

url = 'http://relay:8766/api/chat'
body = json.dumps(inference_payload('benchmark', 'synthetic', TASKS)).encode()

def send(token):
    request = urllib.request.Request(url, data=body, headers={
        'Content-Type': 'application/json', 'Authorization': 'Bearer ' + token})
    return urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=5)

for attempt in range(20):
    try:
        with send('invalid') as _:
            raise AssertionError('unauthenticated request accepted')
    except urllib.error.HTTPError as e:
        if e.code == 401: break
    except urllib.error.URLError:
        time.sleep(.25)
else:
    raise RuntimeError('relay unavailable or authentication failed')

with send(os.environ['BOOKROOM_RELAY_TOKEN']) as response:
    assert response.status == 200
    result = json.load(response)
    assert result['done'] is True
    assert json.loads(result['message']['content']) == {'status': 'ok'}
# Exercise the real worker transport as well as the independent wire probe.
# The worker must authenticate to the isolated relay, not contact Ollama directly.
result = fetch(inference_payload('benchmark', 'synthetic', TASKS))
assert result['done'] is True
assert json.loads(result['message']['content']) == {'status': 'ok'}
print('Synthetic authenticated relay acceptance passed')
