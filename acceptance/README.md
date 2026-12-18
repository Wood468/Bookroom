# Disposable synthetic Ollama acceptance — NOT a deployment

This harness contains no real books, production credentials or paid AI providers.

## Preconditions

Use a **separate authorised Docker daemon** (never Home Assistant/Lenovo production). Confirm the daemon is isolated from production storage, sockets, networks and credentials. Review the image provenance before pulling; images are currently tag-based and **not digest-pinned**.

```sh
export BOOKROOM_RELAY_TOKEN="$(openssl rand -hex 32)"
docker compose -f acceptance/compose.yaml config --quiet
docker compose -f acceptance/compose.yaml up --abort-on-container-exit --exit-code-from probe
docker compose -f acceptance/compose.yaml down --remove-orphans
unset BOOKROOM_RELAY_TOKEN
```

The probe tests rejection of an invalid bearer token and a valid synthetic Ollama response. A separate local loopback regression (`test_relay_integration.py`) tests the same response boundary and rejection of tool-call request fields without Docker.

## Independent release gates

- Inspect both Docker networks and verify `internal: true` with real IPv4/IPv6 egress, DNS and host socket denial probes.
- Validate no published ports, Docker daemon access, host network, privileged mode or production bind mounts.
- Replace mutable `python:3.12-slim` tags with verified OCI digest pins.
- Test relay failure/restart, timeout and worker cancellation, credential persistence, and crash recovery.
- Capture independent evidence from the Docker daemon and container runtime.
- Keep `entrypoint.py` unconditional startup hold until a separate explicit release approval.

**A passing synthetic probe is not evidence of network isolation or production readiness.**
