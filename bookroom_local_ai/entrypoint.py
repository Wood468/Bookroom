import os,json,pwd,ctypes
from pathlib import Path
from gateway import valid_token

def harden():
    libc=ctypes.CDLL(None,use_errno=True)
    if libc.prctl(38,1,0,0,0)!=0: raise OSError(ctypes.get_errno(),'no_new_privs')
    if libc.prctl(39,0,0,0,0)!=1: raise RuntimeError('no_new_privs not set')
    os.umask(0o077)

def main():
    token=os.environ.get('LOCAL_AI_TOKEN') or json.loads(Path('/data/options.json').read_text()).get('token','')
    if not valid_token(token): raise SystemExit('Invalid dedicated token')
    u=pwd.getpwnam('localai')
    if (u.pw_uid,u.pw_gid)!=(10001,10001): raise RuntimeError('unexpected identity')
    harden()
    os.setgroups([]); os.setresgid(10001,10001,10001); os.setresuid(10001,10001,10001)
    if os.getresuid()!=(10001,)*3 or os.getresgid()!=(10001,)*3 or os.getgroups(): raise RuntimeError('privilege drop failed')
    status=dict(line.split(':',1) for line in Path('/proc/self/status').read_text().splitlines() if ':' in line)
    if any(int(status[k].strip(),16) for k in ('CapEff','CapPrm','CapInh','CapAmb')): raise RuntimeError('unexpected capabilities')
    # Deliberate fail-closed release hold: no runtime until egress policy is implemented and verified.
    raise SystemExit('Security acceptance hold: outbound isolation not verified')

if __name__=='__main__': main()
