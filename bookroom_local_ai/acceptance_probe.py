"""Disposable relay and real gateway worker probe; no production or real inference."""
import json
import os
import time
import urllib.error
import urllib.request
from model_config import inference_payload, OLLAMA_URL
from gateway import TASKS, NoRedirect, infer, valid_token


def send(token, body):
    request = urllib.request.Request(OLLAMA_URL, data=body, headers={
        'Content-Type': 'application/json', 'Authorization': 'Bearer ' + token})
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect()).open(request, timeout=5)


def check():
    if os.environ.get('BOOKROOM_DISPOSABLE_DAEMON_VERIFIED') != 'YES':
        raise RuntimeError('disposable daemon attestation required')
    token = os.environ.get('BOOKROOM_RELAY_TOKEN')
    if not valid_token(token):
        raise RuntimeError('disposable relay token required')
    body = json.dumps(inference_payload('benchmark', 'synthetic', TASKS)).encode()
    for attempt in range(20):
        try:
            with send('invalid', body):
                raise RuntimeError('unauthenticated request accepted')
        except urllib.error.HTTPError as exc:
            if exc.code == 401:
                break
            raise
        except urllib.error.URLError:
            time.sleep(.25)
    else:
        raise RuntimeError('relay unavailable or authentication failed')

    # Direct wire check followed by the real gateway -> subprocess worker -> relay
    # -> synthetic Ollama route. This never invokes the production entrypoint.
    with send(token, body) as response:
        result = json.load(response)
        if (response.status != 200 or result.get('done') is not True
                or json.loads(result['message']['content']) != {'status': 'ok'}):
            raise RuntimeError('wire benchmark failed')
    if infer('benchmark', 'synthetic')['output'] != {'status': 'ok'}:
        raise RuntimeError('gateway worker benchmark failed')
    # Exercise the exact Qwen3 request and response contract on the synthetic route.
    # This does not load Qwen3 or measure real hardware performance.
    from benchmark_qwen3 import run, MODEL
    if os.environ.get('BOOKROOM_LOCAL_MODEL') != MODEL:
        raise RuntimeError('explicit Qwen3 synthetic model selection required')
    report = run(infer, model=MODEL, disposable_verified=True, evidence_kind='synthetic_fixture')
    if any(s['eval_count'] != 8 or s['eval_duration_ns'] != 1000000000 for s in report['samples']):
        raise RuntimeError('synthetic metric transport failed')
    print('Synthetic authenticated relay acceptance passed')


if __name__ == '__main__':
    check()
