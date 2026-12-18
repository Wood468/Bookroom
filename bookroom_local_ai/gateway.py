"""Local-only synchronous pilot; no tools, file access or cloud fallback."""
import os,json,hmac,threading,time,urllib.request,socket,re,subprocess,sys
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from model_config import OLLAMA_URL, inference_payload

class BoundedServer(ThreadingHTTPServer):
    slots=threading.BoundedSemaphore(8)
    def process_request(self, request, address):
        if not self.slots.acquire(False):
            self.shutdown_request(request); return
        try: super().process_request(request,address)
        except BaseException:
            self.slots.release(); raise
    def process_request_thread(self, request,address):
        try: super().process_request_thread(request,address)
        finally: self.slots.release()

def strict_json(raw):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result: raise ValueError("duplicate JSON key")
            result[key] = value
        return result
    def reject(value): raise ValueError("nonfinite JSON")
    return json.loads(raw, object_pairs_hook=pairs, parse_constant=reject)

def valid_token(token):
    return isinstance(token,str) and re.fullmatch(r"[0-9a-f]{64}",token) is not None

URL=OLLAMA_URL
TASKS={'author_review':'Identify candidate equivalent author names; never assert identity without evidence.', 'series_review':'Preserve fractional numbering and identify combined editions; do not invent metadata.', 'development_review':'Review supplied text and suggest tests; do not execute commands.', 'benchmark':'Return a short JSON object with status ok.'}
LOCK=threading.Lock()
def validate_output(task, output):
    if not isinstance(output,dict): raise ValueError('invalid output')
    if task=='benchmark':
        if output != {'status':'ok'}: raise ValueError('invalid benchmark')
    else:
        if set(output)!={'suggestions'} or not isinstance(output['suggestions'],list) or len(output['suggestions'])>20: raise ValueError('invalid suggestions')
        for item in output['suggestions']:
            if not isinstance(item,dict) or set(item)!={'candidate','evidence','decision'}: raise ValueError('invalid suggestion')
            if item['decision'] not in ('review','no_change'): raise ValueError('invalid decision')
            if any(not isinstance(item[k],str) or not 0<len(item[k])<=1000 for k in ('candidate','evidence')): raise ValueError('invalid text')
    return output
def infer(task,data,*,relay_token=None):
    if task not in TASKS: raise ValueError('unsupported task')
    if not isinstance(data,str) or len(data)>6000 or len(data.encode("utf-8"))>12000: raise ValueError('invalid input')
    if relay_token is not None and not valid_token(relay_token): raise ValueError('invalid explicit relay credential')
    body=inference_payload(task,data,TASKS)
    # A separate process enforces an absolute wall-clock deadline even if the
    # upstream trickles bytes indefinitely. Timeout kills the entire transport.
    start=time.monotonic()
    completed=subprocess.run(
        [sys.executable, '-E', '-s', '-B', str(Path(__file__).with_name('upstream_worker.py'))],
        input=json.dumps(body).encode('utf-8'), capture_output=True,
        timeout=45, check=False,
        env={'LANG': 'C.UTF-8', 'BOOKROOM_RELAY_TOKEN': os.environ.get('BOOKROOM_RELAY_TOKEN', '') if relay_token is None else relay_token},
    )
    if completed.returncode != 0 or len(completed.stdout)>262144:
        raise ValueError('upstream transport failed')
    result=strict_json(completed.stdout)
    output=strict_json(result['message']['content'])
    validate_output(task,output)
    return {'output':output,'seconds':round(time.monotonic()-start,3),'eval_count':result.get('eval_count'),'eval_duration':result.get('eval_duration')}
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None
class Handler(BaseHTTPRequestHandler):
    server_version="Bookroom"
    sys_version=""
    def setup(self):
        super().setup(); self.connection.settimeout(10)
    def reply(self,status,data):
        b=json.dumps(data).encode(); self.send_response(status); self.send_header('Content-Type','application/json'); self.send_header('Cache-Control','no-store'); self.send_header('Connection','close'); self.close_connection=True; self.send_header('Content-Length',str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_POST(self):
        if len(self.headers.get_all('Authorization',[]))!=1 or not hmac.compare_digest(self.headers.get('Authorization','').encode('utf-8'),('Bearer '+self.server.token).encode('ascii')): return self.reply(401,{'error':'unauthorized'})
        if self.path!='/infer': return self.reply(404,{'error':'not found'})
        try:
            if self.headers.get('Transfer-Encoding') or len(self.headers.get_all('Content-Length',[]))!=1: raise ValueError()
            n=int(self.headers.get('Content-Length','0'))
            if not 0<n<=32768: raise ValueError()
            raw=self.rfile.read(n)
            if len(raw)!=n: raise ValueError()
            obj=strict_json(raw);
            if not isinstance(obj,dict) or set(obj)!={'task','data'}: raise ValueError()
            task=obj['task']; data=obj['data']
            if not isinstance(task,str) or task not in TASKS or not isinstance(data,str) or len(data)>6000 or len(data.encode("utf-8"))>12000: raise ValueError()
        except (ValueError,KeyError,TypeError,OSError,RecursionError): return self.reply(400,{'error':'invalid request'})
        if not LOCK.acquire(False): return self.reply(429,{'error':'busy'})
        try: self.reply(200,infer(task,data))
        except Exception: self.reply(502,{'error':'inference failed'})
        finally: LOCK.release()
    def log_message(self,*args): pass
if __name__=='__main__':
    raise SystemExit('Use reviewed entrypoint; release hold active')
