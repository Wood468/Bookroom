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

## Guarded executable synthetic runner

The reviewed runner is available, but has only been tested against a synthetic
Docker CLI fixture. **Do not execute it on production, Home Assistant, Lenovo,
or the default Docker daemon.** Use an independently verified fresh dedicated
daemon on its own non-default Unix socket, a named context beginning
`bookroom-disposable-`, a publisher-verified locally preloaded image, and a
fresh clean clone at the full reviewed commit (including no ignored files).

After independently recording the context, daemon ID, socket, image digest, and
setting the existing three disposable preflight environment variables:

```sh
# Preflight only: no container creation.
python -B acceptance/disposable_runner.py \
  --commit "$REVIEWED_COMMIT" --context "$DISPOSABLE_CONTEXT" \
  --socket "$DISPOSABLE_SOCKET" --daemon-id "$DISPOSABLE_DAEMON_ID" \
  --project "$UNIQUE_DISPOSABLE_PROJECT"

# Only after the preflight and operator isolation gates pass:
python -B acceptance/disposable_runner.py \
  --commit "$REVIEWED_COMMIT" --context "$DISPOSABLE_CONTEXT" \
  --socket "$DISPOSABLE_SOCKET" --daemon-id "$DISPOSABLE_DAEMON_ID" \
  --project "$UNIQUE_DISPOSABLE_PROJECT" --execute-synthetic \
  --run-id "$INDEPENDENT_RUN_CHALLENGE" --evidence-key-file "$PRIVATE_EVIDENCE_KEY_FILE"
```

The runner rejects existing containers and unexpected networks, will not pull
images or build, and validates resolved Compose policy before startup. It
checks full container/network identities, exact runtime commands, image ID,
mounts, resources, network membership, successful probe exit and both probe
markers. The worker probe exercises the gateway's actual subprocess transport.
Before execution, independently generate and record a unique 32-byte hex run
challenge and provision a separate 32-byte evidence key (64 lowercase hex
characters, no newline, owner-only mode 0600, outside the checkout). Do not
reuse the relay token or approval key. Keep that evidence key private. The
runner requires both inputs before starting any containers. The result is
redacted, HMAC-authenticated JSON, not raw Docker inspect output. Store it
privately and verify against independently recorded parameters:

```sh
python -B acceptance/runtime_manifest.py --manifest "$PRIVATE_EVIDENCE_JSON" \
  --key-file "$PRIVATE_EVIDENCE_KEY_FILE" --commit "$REVIEWED_COMMIT" \
  --digest "$BOOKROOM_PYTHON_DIGEST" --project "$UNIQUE_DISPOSABLE_PROJECT" \
  --run-id "$INDEPENDENT_RUN_CHALLENGE"
```

A valid signature authenticates the manifest relative to the independent key
and expected run challenge; it is not a hardware attestation or proof of
absolute network isolation. It deliberately
leaves only its synthetic project running for independent inspection and
operator-controlled teardown using the same verified context and project.
If any command fails, do not retry blindly; independently re-check daemon
identity and inspect only the disposable project. The evidence does not prove
absolute network isolation and does not lift the production startup hold.


## Offline persistent approval lifecycle

`bookroom_local_ai/private_state.py` provisions a private SQLite state file
within a new or existing owner-only 0700 directory under a canonical
operator-owned private parent. Files must be 0600, single-link, regular
files; symlinks, unsafe sidecars, and unexpected files are rejected without
repairing permissions or overwriting data. Only use disposable paths.

`approved_delegation.py` accepts one-use, short-lived HMAC approvals that bind
the exact task ID, digest, worker identity, audience, validity window and
nonce. The independent signer must approve the exact task before issuing a
ticket. Approval verification and claim admission never authorize a shell
command, GitHub action or network operation. The evaluator is trusted local
test code, not a deployed agent. The nonce and fenced claim are written in
one SQLite transaction. Failed writes roll both back; accepted approvals cannot
be replayed, even after restart. A crashed worker needs a freshly signed
approval to reclaim its task after expiry, and an unsigned task cannot be
silently upgraded or an approved task downgraded. Unavailable claim attempts
do not consume their nonce; the short validity window still applies to
admission. The lease controls completion after admission.

The nonce ledger is retained indefinitely in this pilot; no pruning or
production migration has been authorized. Backups must preserve both claims
and approvals atomically. A rollback to an earlier database can remove replay
history: no production rollout, storage restore or key rotation is approved.
No defence against a compromised same-UID process or privileged host is
claimed. The entrypoint hold remains unconditional.
