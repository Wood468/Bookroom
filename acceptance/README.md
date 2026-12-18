# Disposable acceptance: mandatory provenance and daemon gates

The Compose file now requires `BOOKROOM_PYTHON_DIGEST` (a separately verified 64-character SHA-256 OCI manifest digest). **No digest has been supplied or verified by this project.** A digest-shaped string is not provenance evidence. Verify the digest against a trusted publisher and inspect the pulled image before use.

The static preflight is deliberately fail-closed:

```sh
python acceptance/security_preflight.py
```

It requires `BOOKROOM_PYTHON_DIGEST`, a freshly generated disposable `BOOKROOM_RELAY_TOKEN`, and explicit `BOOKROOM_DISPOSABLE_DAEMON_VERIFIED=YES` after an operator independently inspects the Docker daemon and its isolation. Never set the attestation merely to make a check pass. Do not run Compose against a Lenovo/Home Assistant production daemon.

The Docker networks are declared internal and no ports are published, but **real network isolation has not been measured**. Validate host and Internet egress, DNS, IPv4/IPv6, socket mounts, daemon reachability and service-to-service reachability independently. The test probe is synthetic-only.

## Runtime acceptance when independently authorised

Only use an independently inspected, isolated disposable Docker daemon and a publisher-verified image digest. This procedure is documentation, **not** an instruction to run on production or the Lenovo.

```sh
export BOOKROOM_PYTHON_DIGEST='<independently verified manifest digest>'
export BOOKROOM_RELAY_TOKEN="$(openssl rand -hex 32)"
# Set this only after independently verifying the disposable daemon:
export BOOKROOM_DISPOSABLE_DAEMON_VERIFIED=YES
PROJECT=bookroom-acceptance-disposable1
python acceptance/security_preflight.py
docker compose -p "$PROJECT" -f acceptance/compose.yaml config --format json | python acceptance/validate_effective_compose.py -
# Detached mode retains running relay/upstream after probe exits.
docker compose -p "$PROJECT" -f acceptance/compose.yaml up -d
docker compose -p "$PROJECT" -f acceptance/compose.yaml ps -a
docker compose -p "$PROJECT" -f acceptance/compose.yaml logs probe
# Run only after the probe has exited; collector requires exit code 0.
python acceptance/runtime_evidence.py "$PROJECT"
# Explicitly inspect evidence before teardown; no automatic production approval.
docker compose -p "$PROJECT" -f acceptance/compose.yaml down --remove-orphans
unset BOOKROOM_RELAY_TOKEN BOOKROOM_PYTHON_DIGEST BOOKROOM_DISPOSABLE_DAEMON_VERIFIED
```

Use a shell with `set -o pipefail` for the resolved configuration check. Do not archive raw Compose JSON: it contains the disposable relay token. The validator reads the expected credentials from the environment, not command-line arguments.

Do not run `down` before collecting evidence. Do not use `up --abort-on-container-exit` for this procedure: it stops the relay and upstream when the probe finishes, defeating lifecycle verification. A failed command requires deliberate, safe cleanup on the **disposable daemon only**.

Passing the probe does not approve production startup. The unconditional entrypoint hold remains. Runtime failure/restart, OCI provenance, actual isolation and crash recovery require independent acceptance evidence.

## Independent runtime evidence (not yet executed)

Set a unique Compose project name such as `bookroom-acceptance-disposable1` when running the synthetic acceptance. While its three containers exist, run:

```sh
python acceptance/runtime_evidence.py bookroom-acceptance-disposable1
```

The collector reads Docker daemon metadata and fails if container privileges, writable bind mounts, published ports or non-internal networks are detected. It cannot prove absence of Internet/host egress: perform separate active network probes, verify daemon provenance, and retain inspect output as acceptance evidence. The current development workspace has no Docker daemon; no runtime evidence has been collected.
