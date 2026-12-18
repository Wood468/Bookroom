# Disposable acceptance: mandatory provenance and daemon gates

The Compose file now requires `BOOKROOM_PYTHON_DIGEST` (a separately verified 64-character SHA-256 OCI manifest digest). **No digest has been supplied or verified by this project.** A digest-shaped string is not provenance evidence. Verify the digest against a trusted publisher and inspect the pulled image before use.

The static preflight is deliberately fail-closed:

```sh
python acceptance/security_preflight.py
```

It requires `BOOKROOM_PYTHON_DIGEST`, a freshly generated disposable `BOOKROOM_RELAY_TOKEN`, and explicit `BOOKROOM_DISPOSABLE_DAEMON_VERIFIED=YES` after an operator independently inspects the Docker daemon and its isolation. Never set the attestation merely to make a check pass. Do not run Compose against a Lenovo/Home Assistant production daemon.

The Docker networks are declared internal and no ports are published, but **real network isolation has not been measured**. Validate host and Internet egress, DNS, IPv4/IPv6, socket mounts, daemon reachability and service-to-service reachability independently. The test probe is synthetic-only.

## Runtime acceptance when independently authorised

```sh
# Obtain and independently verify a trusted Python OCI digest first.
export BOOKROOM_PYTHON_DIGEST='<verified 64-character digest>'
export BOOKROOM_RELAY_TOKEN="$(openssl rand -hex 32)"
# Only after independently verifying an isolated disposable Docker daemon:
export BOOKROOM_DISPOSABLE_DAEMON_VERIFIED=YES
python acceptance/security_preflight.py
docker compose -f acceptance/compose.yaml config --quiet
docker compose -f acceptance/compose.yaml up --abort-on-container-exit --exit-code-from probe
docker compose -f acceptance/compose.yaml down --remove-orphans
unset BOOKROOM_RELAY_TOKEN BOOKROOM_PYTHON_DIGEST BOOKROOM_DISPOSABLE_DAEMON_VERIFIED
```

Passing the probe does not approve production startup. The unconditional entrypoint hold remains. Runtime failure/restart, OCI provenance, actual isolation and crash recovery require independent acceptance evidence.

## Independent runtime evidence (not yet executed)

Set a unique Compose project name such as `bookroom-acceptance-disposable1` when running the synthetic acceptance. While its three containers exist, run:

```sh
python acceptance/runtime_evidence.py bookroom-acceptance-disposable1
```

The collector reads Docker daemon metadata and fails if container privileges, writable bind mounts, published ports or non-internal networks are detected. It cannot prove absence of Internet/host egress: perform separate active network probes, verify daemon provenance, and retain inspect output as acceptance evidence. The current development workspace has no Docker daemon; no runtime evidence has been collected.
