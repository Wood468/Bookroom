# Disposable acceptance gates (no production access)

This is an operator-reviewed plan, **not** permission to execute. Bookroom's unconditional startup hold remains in force. Do not run against Lenovo, Home Assistant, production Ollama, or a daemon containing unrelated containers. No paid API fallback.

## Gate A — source and CI provenance

1. Use a fresh checkout of the public repository at an explicit full commit SHA. Compare `git rev-parse HEAD` to `CIRCLE_SHA1` and archive `git ls-tree -r HEAD`.
2. Inspect CircleCI's **offline-regression** artifacts (`commit.txt`, `tracked-tree.txt`, `compile.txt`, `regression.txt`). A green GitHub status alone does not establish artifact retention or content.
3. Verify the public test count and all successful test cases from the artifact. Do not use the recovered workspace as a substitute for a public checkout.
4. Verify the original startup hold in `bookroom_local_ai/entrypoint.py` and confirm the Compose project is synthetic-only.

## Gate B — independently disposable Docker daemon

1. Provision a fresh, dedicated Docker daemon or disposable VM with no production credentials, files, networks, or containers. Record host/daemon identity, Docker and Compose versions, daemon context, and existing containers/networks *before* any operation.
2. Never use the default Docker context without confirming it points to the disposable daemon. Treat `BOOKROOM_DISPOSABLE_DAEMON_VERIFIED=YES` as a human attestation, not a security boundary.
3. Obtain and independently verify a platform-compatible OCI image digest from its trusted publisher. Do not invent a digest or assume a local image tag proves provenance.
4. Generate a disposable 32-byte relay token, never commit it, never include it in logs or archived evidence.
5. Run `acceptance/security_preflight.py` and pipe `docker compose config --format json` into `python acceptance/validate_effective_compose.py -` on the isolated daemon with pipefail enabled. Do not write the unredacted configuration to an artifact. Confirm exactly three synthetic services, internal-only networks, no published ports, read-only roots and mounts, dropped capabilities, and no-new-privileges.

## Gate C — runtime and evidence

1. Only after Gates A and B are satisfied, start the **synthetic acceptance Compose project**, never the production entrypoint.
2. Collect synthetic probe exit status and logs, run `acceptance/runtime_evidence.py` while relay and synthetic upstream are still running, and archive the metadata and active network-isolation probe results.
3. Verify the collector matches full container IDs and network IDs to the dedicated Compose project. Confirm the expected image IDs, image digest provenance, read-only mounts, absence of Docker socket, exact network topology, no host port publication, and no host namespace sharing.
4. Active egress probes and metadata are complementary, not proof of absolute network isolation. Independently examine daemon firewall/forwarding rules and confirm the test cannot reach the host or public network.
5. Stop and remove **only** the disposable project and inspect for remaining resources. Preserve evidence and document failures. Do not touch any other Docker resources.

## Unresolved blockers

- Exact source reconciliation was completed against public commit `26844595250d33a91008f8c633cbe61fe20d72f7`: all 54 blob hashes and the reconstructed Git tree matched.
- CircleCI reported a failed regression for that commit; local reproduction identified a stale test missing the bound task digest. Artifact bytes require an authenticated CircleCI session and remain unverified.
- No disposable Docker daemon has been independently verified or used.

## Subsequent development checkpoints

The 281-test baseline at `525b6b27942e92b1cdfb79508ce06c2a8ed2761c` had
green GitHub-reported CircleCI regression. Subsequent independent role
acceptance tooling supplements, and does not replace, Gates A–C. A green
offline suite and fake Docker transcript do not satisfy the real daemon,
artifact retrieval, UID separation, or actual Qwen3 inference gates.
