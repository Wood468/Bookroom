"""Synthetic upstream exclusively for disposable Docker acceptance; no real books."""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        if self.path != '/api/chat':
            self.send_error(404); return
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= 32768: raise ValueError()
            request = json.loads(self.rfile.read(size))
            if request.get('model') not in ('qwen2.5:3b', 'qwen3:4b'): raise ValueError()
        except (ValueError, TypeError):
            self.send_error(400); return
        result = json.dumps({'message': {'role': 'assistant', 'content': '{"status":"ok"}'}, 'done': True}).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(result)))
        self.end_headers()
        self.wfile.write(result)
    def log_message(self, *args): pass

if __name__ == '__main__':
    ThreadingHTTPServer(('0.0.0.0', 11434), Handler).serve_forever()
