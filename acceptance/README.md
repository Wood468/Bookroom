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

## Public-key approval and immutable GitHub task intake

The previous HMAC lifecycle remains an offline test primitive. The new
`approval_authority.py` / `github_delegation.py` path separates an offline
Ed25519 signing authority from workers that possess **only** a pinned public
key and fingerprint. OpenSSL with Ed25519 support is required; private
signing keys are 0600 owner-only files and are never supplied to the worker.
Human approval must precede issuance. No production signing key or token
was provisioned.

The reader in `github_intake.py` is explicitly called, read-only, no redirects
or proxies, fixed to Wood468/Bookroom and `bookroom_tasks/<id>.json` at a full
commit SHA. It requires a separately provisioned restricted read-only GitHub
token and independently approved blob SHA. It validates Git blob bytes,
JSON schema, path, ID and source-bound digest before admitting a task.
The approval ticket binds that same origin, worker, authority, validity
window and nonce. The task remains a bounded review, not a command or
repository change. The existing persistent admission fence consumes the
nonce atomically. There is no poller, publishing, GitHub write, live
integration or release-hold bypass. Transport tests use synthetic fixtures.

## Disposable state backup and rollback guard

`state_backup.py` creates a private, exclusive SQLite online backup from
provisioned disposable state. It includes claims, results, digest bindings
and the consumed approval ledger in one consistent snapshot. It verifies
SQLite integrity and foreign keys and produces a database SHA-256 and
canonical logical state digest. Retain the manifest hash **and latest
logical-state digest** independently of the database, in trusted storage.
Verification requires both independent pins and rejects an older state
even if its old manifest is valid. No automatic restore or overwrite is
implemented. Backups here are unencrypted disposable artifacts: never use
them for production or confidential data. A stale/replaced external pin
does not protect against rollback; independent current records are essential.

## Qwen3 4B benchmark preparation

`benchmark_qwen3.py` defines four bounded synthetic cases (benchmark,
author, series, development review) with one warmup and three measured
repetitions each. It validates output schemas, reports actual measured
wall time separately from model generation counters, and records median,
nearest-rank p95 and tokens/second when generation metadata exists.
It requires an explicit evaluator and disposable attestation; there is no
default network/model route. Label all fixture output as synthetic.
A real run must independently verify model identity and runtime isolation,
and a human must review semantic review-task quality. No real Qwen3
performance measurements have been collected.

## Encrypted disposable recovery and role-scoped credentials

`bookroom_local_ai/encrypted_state.py` uses OpenSSL authenticated CMS
(AES-256-GCM, RSA-OAEP with SHA-256) and a separately pinned recovery
recipient certificate. SQLite's online backup API snapshots into RAM;
the destination is normalized to a standalone rollback-format database
even when the source uses WAL. No plaintext backup is written during
encryption. The encrypted artifact is published exclusively with 0600
permissions, and the manifest contains ciphertext/database hashes and a
logical-state digest including consumed approvals. Independently retain
the recipient pin, manifest pin and **latest state pin**. Recovery checks
all three, authenticates the ciphertext, checks database integrity and
publishes only a new disposable candidate. It never overwrites an
existing database or starts a worker. Independently retained pins must
be up to date; this is not an authorization to restore production.
Snapshots are bounded to 64 MiB and the implementation requires Python
SQLite serialization support and OpenSSL CMS support.

`disposable_credentials.py` creates a fresh exclusive credential staging
directory with separate worker, approval-authority, recovery and evidence
roles. Worker material consists of independent gateway/relay tokens and
public verification/recipient material; the authority contains the
Ed25519 signing key, recovery contains the RSA recipient key, and evidence
contains a separate HMAC key. All files are 0600 and directories 0700.
Existing credentials are never replaced. Run only against an independently
verified disposable private parent with the explicit confirmation flag.
Do not distribute the whole staging tree to a worker: same-UID directory
separation is not a privilege boundary. Production credential generation,
installation and key rotation remain unapproved.

## One-shot disposable fixture worker

`restricted_worker.py` accepts a private signed ticket file, its exact
reviewed GitHub-format fixture bytes, a pinned public Ed25519 authority
key and a private disposable state parent. It verifies the signature
before state provisioning, validates the fixture bytes against the signed
origin, atomically claims the task, and passes only bounded input to a
fixed synthetic subprocess with a stripped environment and deadline.
It never contacts GitHub, Ollama, or another network service. The
command emits only synthetic status and generation, not task contents.
The CLI requires explicit disposable confirmation. Do not use it with
production state or confidential data. See `deployment/README.md` for the
non-runnable Lenovo Linux held deployment policy.

### Qwen3 and non-root disposable runtime acceptance

The reviewed synthetic Compose topology now runs every container with UID:GID
10001:10001, with the probe explicitly selecting Qwen3:4b. The runner compares
the inspected Linux amd64 base image, actual user, runtime environment and
restart policy against the resolved configuration. Base images with application
credentials or an unexpected entrypoint are refused. The probe executes the
12 measured fixture cases plus warmup through the gateway and authenticated
relay. Fixed fixture token metrics check the wire contract only; do not report
them as Lenovo throughput. No real Ollama model is started by this harness.

Qwen3 requests explicitly disable thinking output (Ollama thinking API:
https://docs.ollama.com/capabilities/thinking). The response boundary rejects
additional message fields, mismatched declared model identity, incomplete or
invalid generation metrics, but allows a legacy response with no metrics.
The transport subprocess receives only its relay token, not the complete
gateway environment.

### Independent credential role verification (operator-run, disposable only)

The separate `bookroom_local_ai/role_boundary.py` executable requires a
reviewed UID JSON mapping with four distinct non-root IDs. It checks the
effective UID, canonical private role directory, exact file allowlist,
owner-only permissions and, where applicable, independently pinned approval
and recipient public material. It prints only redacted role information.

Example mapping (illustrative, not provisioned):
`{"authority":10011,"worker":10012,"recovery":10013,"evidence":10014}`.

Invoke from each separately administered role, in a disposable runtime where
only that role directory is mounted:
```sh
python -B bookroom_local_ai/role_boundary.py --confirm-disposable \
  --role worker --role-dir /run/bookroom-role --uid-plan /review/uid-plan.json \
  --authority-pin APPROVED_PUBLIC_KEY_SHA256 --recipient-pin APPROVED_CERT_SHA256
```

Do not bind the common staging directory into a worker. Independently inspect
mount namespaces and verify negative access to the other role directories,
including the signing/recovery private keys and evidence key. This executable
does not create users, chown credentials, attest the host, or make same-UID
staging a privilege boundary. Tests exercise validation as an ordinary UID;
actual distinct-UID Docker execution remains an acceptance gate.

The asymmetric recovery regression signs an immutable synthetic task with
Ed25519, executes the bounded fixture worker, encrypts state, recovers a new
candidate and verifies that the consumed signed approval cannot be replayed.
No production restoration or startup is authorized.

## Independent four-role disposable runtime acceptance (held, executable)

`role_runtime.py` is a second acceptance path, separate from the three-service
synthetic Ollama Compose project. It requires a fresh independently verified
Linux/amd64 Docker daemon with no existing containers and only default Docker
networks. It uses the same explicit non-default context, socket, daemon ID
and preloaded publisher digest checks as the relay acceptance runner. Do not
use it on Lenovo/HAOS, production, or an unrelated daemon.

1. In an independently approved disposable VM, use an operator-owned canonical
   0700 parent outside the reviewed checkout. **Only on that VM**, a root
   operator can generate disposable role credentials with
   `python -B bookroom_local_ai/disposable_credentials.py --private-parent PATH --confirm-disposable --isolated-uids-json UID_JSON`.
   Supply four distinct non-root numeric UID/GID values; the provisioner does
   not create users and never changes an existing role tree. The operator-only
   parent stays private. Each newly created role directory and its files are
   assigned exclusively to its role. Rootless Docker UID remapping must be
   separately validated; do not loosen modes or reuse production credentials.
2. Retain the reported public fingerprints, reviewed UID plan, source commit,
   publisher digest, daemon identity and a fresh operator run challenge
   independently. Supply an existing independently held 0600 evidence key
   file to the runner (not a worker or relay token). Do not archive keys.
3. With the existing disposable preflight environment variables set, run
   `python -B acceptance/role_runtime.py --help` for exact arguments. Supply
   `--credential-root` pointing to the fresh `bookroom-disposable-credentials`
   directory. Without `--execute-synthetic` it performs preflight only.
4. Explicit `--execute-synthetic` creates four role containers in sequence,
   without pulls, networking, writable root or extra capabilities. Before
   starting each container it inspects the actual UID/GID, command, image,
   environment, read-only source and one role-only mount, privileges and
   resource limits. After exit it verifies the same metadata and exact
   redacted role report. Inside the role probe, sample current effective
   UID/GID, supplementary groups, capability sets, no-new-privileges,
   read-only mounts and loopback-only interfaces. Authority/recovery roles
   verify their private keys correspond to the independently pinned public
   material; worker receives no authority/recovery private key.
5. Independently verify the resulting JSON envelope with
   `python -B acceptance/verify_role_evidence.py --help`; supply the trusted
   run, commit, digest, independently recorded image ID, project, UID plan and both public pins. The envelope
   is HMAC authenticated, not a third-party attestation. Review host and
   daemon identity, mount namespaces, UID mapping and negative cross-role
   access separately. The runner intentionally leaves only its four
   containers for inspection; manual cleanup is restricted to the disposable
   daemon and exact inspected identities. Do not use the role runner on the
   relay runner's already-populated daemon.

### Split-role signed task acceptance

`bookroom_local_ai/signed_role_task.py` provides an executable separation of
the approval and worker entrypoints. Run each under its reviewed distinct UID
in a separately isolated disposable environment with only its own credential
directory. Both accept the same `--uid-plan-json`, `--authority-pin`,
`--recipient-pin` and `--commit`. Scope is intentionally limited to an
immutable synthetic fixture; the named GitHub-format origin is a fixture,
not a claim that that file was fetched from GitHub.

- Authority: `--role authority --role-dir ROLE_DIR --confirm-disposable`.
  Transfer the signed JSON ticket over an approved bounded handoff; never
  transfer the private key or worker state to authority.
- Worker: `--role worker --role-dir ROLE_DIR --state-parent STATE_DIR --confirm-disposable`.
  Supply the ticket on stdin. Create an owner-only existing state parent
  named `bookroom-disposable-worker-state`, separate from credentials. The
  worker verifies exact origin and role before state provisioning and uses
  the fixed subprocess fixture evaluator. Replaying the consumed ticket is
  rejected by persistent state.

This local regression exercises real cryptographic operations and same-UID
staging only; fake Docker CLI tests are not real daemon acceptance. Real
Qwen3 benchmark reports now reject missing/zero generation metrics for every
sample. Actual model execution and semantic review remain held.

## Consolidated disposable acceptance and fresh-VM bootstrap

The consolidated runner combines the four independent credential-role probes
and three-service synthetic authenticated relay acceptance on the same
**empty, independently verified disposable daemon**, sequentially. The
first phase must authenticate and clean up successfully before the relay
phase starts. Cleanup checks the entire daemon's container/network inventory,
full IDs, project/service ownership, image, state and network peer membership.
It stops only the two inspected running relay services and removes only
verified full IDs (no force, prune or broad deletion). Unexpected resources
or a failed phase halt the sequence and preserve resources for inspection.

- Already provisioned daemon: `python -B acceptance/consolidated_runtime.py --help`.
  Supply the same source, context, socket, daemon identity, credential root,
  UID plan, public pins, operator-only evidence key, run challenge and
  independently reviewed local image ID as the earlier runners.
  Without `--execute-synthetic`, it performs preflight only.
- Fresh VM with Docker CLI and daemon installed, **no running Docker or
  containerd and no existing default sockets**:
  `python -B acceptance/disposable_vm.py --help`.
  This root-only bootstrap checks the independently recorded SHA-256 of
  the stripped `/etc/machine-id`, fresh unrelated-daemon absence, explicit
  full source commit, independent publisher digest and local image ID,
  root-only private parent outside the checkout, and separately provisioned
  UID credential directories. It requires explicit `--confirm-disposable-vm`,
  `--acquire-publisher-image` and `--execute-synthetic` to do anything beyond
  checks. It launches its own child daemon with an empty config, private
  socket/data/exec/PID roots and private CLI config, and only then acquires
  the one pinned Python publisher image. It never stops a pre-existing
  daemon, uses the default Docker context, or mounts production files.
  The reviewed checkout must be accessible and trusted by the root operator;
  use a clean root-owned checkout on the disposable VM, not a shared or
  production checkout. Review host firewall and Docker prerequisites first.
  Owner/operator independently verifies host identity and image provenance;
  machine-ID match does not establish VM isolation.
  For the run challenge's first 20 hex characters, the fresh project is
  `bookroom-acceptance-<challenge-prefix>`. Output is the consolidated JSON
  envelope only, and the private daemon directory records daemon metadata.
  On termination only the launched child is terminated; private daemon
  data/logs remain for operator inspection. No automatic directory removal.
- Independently check the envelope with
  `python -B acceptance/verify_consolidated_evidence.py --help`. Provide the
  independently pinned daemon ID, source commit, run challenge, project,
  publisher digest, image ID, four-role UID plan, authority/recipient public
  pins and operator-held key. Both nested authenticated manifests must agree
  on the same independent identities, with distinct phase container IDs and
  exact cleanup evidence. This is not a third-party attestation; host review
  and actual model benchmark remain mandatory.

Docker CLI/daemon and root namespace privileges are unavailable in the
development environment. These new execution and cleanup paths are
fixture-tested, not yet executed on a real VM. No real image was pulled,
no service was started, no operational credentials were provisioned, and
production startup remains prohibited. Do not enable a billable machine job
without operator approval or inject production secrets into an acceptance job.

For the split signed-task worker, an additional explicit `--synthetic-relay`
option accepts only the fixed reviewed task, an independently verified
disposable daemon attestation and Qwen3 selection. It passes the worker role's
own relay token directly to the bounded gateway transport, without inheriting
another process's relay key. This route is for the separately inspected
synthetic topology only; the default role fixture worker remains offline.
The resulting approval nonce remains durably consumed even if inference fails.
