"""Single-route authenticated Ollama relay for isolated disposable acceptance.

Network isolation is an independent container-runtime requirement; this module
is not an egress firewall and must never be exposed on a published port.
"""
import hmac
import json
import os
import re
import urllib.request
from http.server import BaseHTTPRequestHandler
from gateway import BoundedServer, NoRedirect, strict_json, TASKS, valid_token
from model_config import ALLOWED_MODELS, system_instruction
from relay_response import validate_response

MAX_BODY = 32768
MAX_RESPONSE = 262144
UPSTREAM = 'http://ollama:11434/api/chat'  # DNS only on isolated upstream network


def relay_payload(value):
    if not isinstance(value, dict):
        raise ValueError('invalid payload shape')
    fields = {'model', 'stream', 'format', 'options', 'messages'}
    if value.get('model') == 'qwen3:4b':
        fields.add('think')
        if value.get('think') is not False:
            raise ValueError('Qwen3 thinking output disabled')
    if set(value) != fields:
        raise ValueError('invalid payload shape')
    if value['model'] not in ALLOWED_MODELS or value['stream'] is not False or value['format'] != 'json':
        raise ValueError('unsupported inference')
    options = value['options']
    if (not isinstance(options, dict) or options != {'num_ctx': 4096, 'num_predict': 512, 'temperature': 0}
            or any(type(v) is not int for v in options.values())):
        raise ValueError('unsupported options')
    messages = value['messages']
    if not isinstance(messages, list) or len(messages) != 2:
        raise ValueError('invalid messages')
    if [m.get('role') for m in messages if isinstance(m, dict)] != ['system', 'user']:
        raise ValueError('invalid roles')
    if any(not isinstance(m, dict) or set(m) != {'role', 'content'} or not isinstance(m['content'], str)
           for m in messages):
        raise ValueError('invalid message')
    if messages[0]['content'] not in {
        system_instruction(t, TASKS) for t in TASKS
    }:
        raise ValueError('unsupported system instruction')
    if len(messages[1]['content']) > 6000 or len(messages[1]['content'].encode('utf-8')) > 12000:
        raise ValueError('oversized user input')
    return value


class RelayHandler(BaseHTTPRequestHandler):
    server_version = 'BookroomRelay'
    sys_version = ''

    def setup(self):
        super().setup()
        self.connection.settimeout(10)

    def respond(self, status, payload):
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Connection', 'close')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        self.close_connection = True

    def do_POST(self):
        auth = self.headers.get_all('Authorization', [])
        token = getattr(self.server, 'relay_token', None)
        # HTTP header strings may contain arbitrary Latin-1 bytes; never pass
        # non-ASCII strings to compare_digest. Invalid configuration fails closed.
        if (not valid_token(token) or len(auth) != 1 or not auth[0].isascii()
                or not hmac.compare_digest(auth[0].encode('ascii'), ('Bearer ' + token).encode('ascii'))):
            return self.respond(401, {'error': 'unauthorized'})
        if self.path != '/api/chat':
            return self.respond(404, {'error': 'not found'})
        try:
            if self.headers.get_all('Transfer-Encoding') or len(self.headers.get_all('Content-Length', [])) != 1:
                raise ValueError('ambiguous framing')
            length = self.headers['Content-Length']
            if re.fullmatch(r'[0-9]{1,5}', length) is None:
                raise ValueError('invalid length syntax')
            n = int(length)
            if n <= 0 or n > MAX_BODY:
                raise ValueError('invalid length')
            raw = self.rfile.read(n)
            if len(raw) != n:
                raise ValueError('short body')
            payload = relay_payload(strict_json(raw))
            req = urllib.request.Request(UPSTREAM, data=json.dumps(payload).encode(),
                                         headers={'Content-Type': 'application/json'}, method='POST')
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
            with opener.open(req, timeout=20) as response:
                if response.status != 200:
                    raise ValueError('upstream status')
                upstream = response.read(MAX_RESPONSE + 1)
            if len(upstream) > MAX_RESPONSE:
                raise ValueError('oversized upstream')
            result = strict_json(upstream)
            result = validate_response(result, expected_model=payload['model'])
        except (ValueError, KeyError, TypeError, OSError, UnicodeError, RecursionError):
            return self.respond(502, {'error': 'inference failed'})
        return self.respond(200, result)

    def log_message(self, *args):
        pass


def main():
    token = os.environ.get('BOOKROOM_RELAY_TOKEN', '')
    if re.fullmatch(r'[0-9a-f]{64}', token) is None:
        raise SystemExit('Relay token must be independently provisioned')
    server = BoundedServer(('0.0.0.0', 8766), RelayHandler)
    server.relay_token = token
    server.serve_forever()


if __name__ == '__main__':
    main()
