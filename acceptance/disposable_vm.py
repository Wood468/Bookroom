"""Explicit fresh-VM Docker daemon bootstrap for synthetic acceptance only.

Requires an independently attested, disposable Linux amd64 VM with Docker
binaries installed but NO running Docker/containerd daemon. Never stops or
uses a default daemon. Only the child launched here is terminated. The
operator supplies a pre-reviewed publisher digest and image ID; acquisition
is explicit and takes place before synthetic acceptance, not during it.
"""
import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import stat
import subprocess
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True
from disposable_runner import Runner, verify_checkout, verified_image, HERE, IMAGE_ID
from runtime_manifest import HEX, read_key, strict_loads
from role_runtime import validate_plan, check_root, command
from consolidated_runtime import execute

DEFAULT_SOCKETS = ("/run/docker.sock", "/var/run/docker.sock", "/run/containerd/containerd.sock")


def guard(*, confirm, machine_pin, parent, run_id):
    if confirm is not True or os.geteuid() != 0 or platform.system() != "Linux" or platform.machine() not in ("x86_64","amd64"):
        raise ValueError("explicit independently approved root-operated disposable Linux amd64 VM required")
    if not HEX.fullmatch(machine_pin) or not HEX.fullmatch(run_id):
        raise ValueError("independent VM identity and run challenge required")
    machine_id = Path("/etc/machine-id").read_bytes().strip()
    if not re.fullmatch(rb"[a-f0-9]{32}", machine_id) or hashlib.sha256(machine_id).hexdigest() != machine_pin:
        raise ValueError("VM machine identity mismatch")
    if any(os.path.lexists(p) for p in DEFAULT_SOCKETS):
        raise ValueError("existing default Docker/containerd socket; no service will be stopped")
    for p in Path("/proc").iterdir():
        if p.name.isdigit():
            try:
                name = (p/"comm").read_text().strip()
            except (FileNotFoundError, ProcessLookupError, PermissionError):
                continue
            if name in {"dockerd", "containerd"}:
                raise ValueError("existing daemon process; no service will be stopped")
    if any(os.environ.get(k) for k in ("DOCKER_HOST","DOCKER_CONTEXT","DOCKER_TLS_VERIFY","DOCKER_CERT_PATH")):
        raise ValueError("inherited Docker endpoint override forbidden")
    parent = Path(parent)
    if (not parent.is_absolute() or parent.resolve(strict=True) != parent or parent.is_relative_to(HERE.parent)
            or HERE.parent.is_relative_to(parent) or any(c in str(parent) for c in ",\r\n")):
        raise ValueError("canonical disposable parent outside reviewed checkout required")
    st = parent.stat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != 0 or stat.S_IMODE(st.st_mode) != 0o700:
        raise ValueError("root-only private disposable parent required")
    if not shutil.which("docker") or not shutil.which("dockerd"):
        raise ValueError("Docker CLI and daemon must be installed on the disposable VM")
    return parent


def launch_args(root, dockerd):
    """Fresh empty config and separate socket, data, exec and PID roots."""
    return [dockerd,"--config-file",str(root/"daemon.json"),"--host","unix://"+str(root/"docker.sock"),
            "--data-root",str(root/"data"),"--exec-root",str(root/"exec"),"--pidfile",str(root/"dockerd.pid")]


def call(*args, env, timeout=30):
    p = subprocess.run(list(args), env=env, capture_output=True, text=True, timeout=timeout, check=False)
    if p.returncode:
        raise RuntimeError("disposable VM command failed; inspect private daemon log")
    return p.stdout


def bootstrap(a):
    verify_checkout(HERE.parent, a.commit)
    if not HEX.fullmatch(a.digest) or not IMAGE_ID.fullmatch(a.image_id):
        raise ValueError("independently verified publisher digest and platform image ID required")
    plan = validate_plan(strict_loads(a.uid_plan_json))
    for role in plan:
        command(role, plan, a.authority_pin, a.recipient_pin)
    key = read_key(a.evidence_key_file)
    token = os.environ.get("BOOKROOM_RELAY_TOKEN", "")
    if not HEX.fullmatch(token) or token == key.hex():
        raise ValueError("independent disposable relay token required")
    parent = guard(confirm=a.confirm_disposable_vm, machine_pin=a.machine_pin, parent=a.private_parent, run_id=a.run_id)
    check_root(a.credential_root, plan, HERE.parent/"bookroom_local_ai")
    if a.acquire_publisher_image is not True:
        raise ValueError("fresh daemon requires explicit publisher image acquisition approval")
    if not a.execute_synthetic:
        print("Disposable VM bootstrap preflight passed; no daemon or containers started")
        return
    root = parent/("bookroom-disposable-daemon-"+a.run_id[:20])
    root.mkdir(mode=0o700)
    if len(str(root/"docker.sock").encode()) > 100:
        raise ValueError("Unix socket pathname too long")
    (root/"daemon.json").write_text("{}\n")
    (root/"daemon.json").chmod(0o600)
    cli_config = root/"cli"
    cli_config.mkdir(mode=0o700)
    context = "bookroom-disposable-"+a.run_id[:20]
    project = "bookroom-acceptance-"+a.run_id[:20]
    endpoint = "unix://"+str(root/"docker.sock")
    # Do not forward CI/GitHub, cloud, approval, or recovery environment to Docker.
    env = {"PATH":os.environ.get("PATH","/usr/bin:/bin"),"HOME":str(root),
           "DOCKER_CONFIG":str(cli_config),"LANG":"C.UTF-8","BOOKROOM_PYTHON_DIGEST":a.digest,
           "BOOKROOM_RELAY_TOKEN":token,"BOOKROOM_DISPOSABLE_DAEMON_VERIFIED":"YES"}
    daemon_env = {k:v for k,v in env.items() if not k.startswith("BOOKROOM_")}
    docker, dockerd = shutil.which("docker"), shutil.which("dockerd")
    with (root/"daemon.log").open("xb") as log:
        os.fchmod(log.fileno(),0o600)
        process = subprocess.Popen(launch_args(root,dockerd),env=daemon_env,stdout=log,stderr=subprocess.STDOUT)
        try:
            call(docker,"context","create",context,"--docker","host="+endpoint,env=env)
            deadline=time.monotonic()+60
            daemon=None
            while time.monotonic()<deadline and process.poll() is None:
                try:
                    daemon=call(docker,"--context",context,"info","--format","{{.ID}}",env=env,timeout=5).strip()
                    if daemon:
                        break
                except (RuntimeError,subprocess.TimeoutExpired):
                    time.sleep(.5)
            else:
                raise RuntimeError("fresh disposable daemon did not become ready")
            runner=Runner(context,endpoint,daemon,project,env)
            runner.identity()
            if runner.call("ps","-aq").strip():
                raise ValueError("fresh daemon unexpectedly contains containers")
            # Explicit acquisition of the one independently pinned publisher image.
            runner.call("pull","--platform","linux/amd64",runner.image,timeout=600)
            image=json.loads(runner.call("image","inspect",runner.image))
            if len(image)!=1 or verified_image(image[0],a.digest)!=a.image_id:
                raise ValueError("acquired image ID differs from independent pin")
            verify_checkout(HERE.parent,a.commit)
            envelope=execute(runner,a.credential_root,plan,a.authority_pin,a.recipient_pin,
                             key=key,run_id=a.run_id,commit=a.commit,image_id=a.image_id)
            verify_checkout(HERE.parent,a.commit)
            # Daemon ID is public in this disposable context, not an attestation.
            record = root/"daemon-summary.json"
            fd = os.open(record, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w") as f:
                json.dump({"daemon_id":daemon,"project":project,"source_commit":a.commit,
                           "machine_pin":a.machine_pin,"publisher_digest":a.digest,"image_id":a.image_id},f,sort_keys=True)
            print(json.dumps(envelope,sort_keys=True))
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=10)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("commit","machine-pin","private-parent","run-id","digest","image-id",
                 "credential-root","uid-plan-json","authority-pin","recipient-pin","evidence-key-file"):
        p.add_argument("--"+name,required=True)
    p.add_argument("--confirm-disposable-vm",action="store_true")
    p.add_argument("--acquire-publisher-image",action="store_true")
    p.add_argument("--execute-synthetic",action="store_true")
    bootstrap(p.parse_args())


if __name__=="__main__":
    main()
