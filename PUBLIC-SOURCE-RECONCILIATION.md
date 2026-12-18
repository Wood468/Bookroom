# Public-source reconciliation — 2026-12-18

Development-only recovery; **not a runnable release**.

The public repository now includes the reviewed gateway, authenticated relay, upstream worker, response boundary, model configuration, synthetic fixtures, startup-hold entrypoint, Dockerfile and the complete 50-test Python regression suite. All recovered source and test files were published individually without transferring private Git history. The original recovered history included a private infrastructure hostname and was deliberately not pushed.

The full 50-test suite passed locally against the recovered source; published Git blob hashes were independently compared with the local source and matched. CircleCI is configured to run `cd bookroom_local_ai && python -m unittest discover -v`. **A successful remote CircleCI run has not been independently verified.**

The Dockerfile now includes `relay_response.py`, which the relay imports. A real Docker build, disposable isolated network acceptance, trusted OCI digest validation, authenticated runtime relay acceptance, crash recovery, and live Ollama benchmarking remain unverified.

The entrypoint preserves the unconditional security acceptance hold. No automatic startup, production deployment, Lenovo changes, paid API fallback, public port exposure, or live Home Assistant access is authorised.

## 2026-12-18 public checkout reconciliation

Found a real public integration defect: `test_runtime_evidence_full.py` patched `runtime_evidence.docker_json` while the published collector only defined `docker`. This would fail during unittest setup. The public collector was updated to expose `docker_json` and to validate project/service labels and exact per-service network topology. CI now records `git rev-parse HEAD`, checks it equals `CIRCLE_SHA1`, and stores the complete regression log as an artifact.

The recovered local development tree passed 76 Python tests, but **it is not an exact public checkout**. An exact public checkout and remote CircleCI execution have not been independently run or verified. The current environment cannot resolve github.com for git clone and has no disposable Docker daemon. No production, Lenovo, paid API or live inference access is permitted. The entrypoint hold remains unconditional.

## Follow-up: corrupted public collector fixed

An independent read of the public `acceptance/runtime_evidence.py` at the preceding commit found a malformed `PROJECT` regex line, duplicated `inspect` definitions and an incomplete `docker_json` definition. These defects prevented the public module from importing. Replaced the entire file with a single reviewed implementation and re-fetched it from GitHub to confirm a single collector. CircleCI now executes `compileall` before unit tests and saves syntax-check output. Local recovered workspace tests are **not** proof that the public checkout passes; the current environment cannot clone GitHub and no CircleCI run result is available. Production startup remains prohibited.

## Source blob reconciliation at cfac240 and subsequent work

Compared public Git tree blob IDs against local `git hash-object` outputs for all Python, YAML and Dockerfile files under `acceptance/` and `bookroom_local_ai/`. The original comparison found seven nonidentical paths: `acceptance/compose.yaml`, `acceptance/runtime_evidence.py`, `acceptance/security_preflight.py`, `bookroom_local_ai/acceptance_probe.py`, `bookroom_local_ai/network_isolation_probe.py`, `bookroom_local_ai/test_runtime_evidence.py`, and `bookroom_local_ai/test_runtime_evidence_full.py`. The other compared paths matched. This is a source-level inventory, not a verified exact-public-checkout test run. Subsequent public commits changed the probe tests and CircleCI minimum; those changes were mirrored in the local probe tests for an 85-test run. Do not push the local Git history: it contains unreviewed historical objects.

The latest offline local suite completed **85 tests** and Python compileall passed. Two new synthetic tests verify that public DNS responses fail closed and that discovered host-gateway ports are actively probed. A verified CircleCI run and independent disposable Docker runtime are still unavailable. No production operations were performed.

## 2026-12-18 continued offline acceptance

The recovered workspace was rerun directly: 90/90 tests passed and Python compilation passed before changes. Added a fail-closed runtime inspection for `HostConfig.SecurityOpt` containing `no-new-privileges:true`, mirrored it in the local workspace and published a matching synthetic regression test. The updated recovered workspace passed **91/91 tests**. This does **not** establish an exact public-checkout pass, nor does it close the seven documented blob differences. GitHub's commit status endpoint returned zero statuses; repository webhook configuration cannot be inspected through the authorised GitHub connector and no CircleCI connector is present. An independently attested disposable Docker daemon and a verified OCI manifest digest remain prerequisites for real acceptance. No production, Lenovo, startup, deployment or paid API calls occurred.

## 94-test offline reconciliation checkpoint

A separate recovered workspace was updated to mirror the public network-ID inspection and synthetic test changes from commits f464d54 and 4a580fb. Python compileall and unittest discovery both passed: **94 tests** in 10.419 seconds. The local CircleCI config remains an older recovery version, not the authoritative public CircleCI configuration. The seven historically divergent source files remain unreconciled; passing a recovered suite does not constitute an exact public-checkout run. GitHub statuses and check runs for commit 00f664f were both zero. Do not treat absent status as a passed pipeline. No Docker runtime was started or inspected.

## Exact-blob reconciliation — five of seven resolved (offline recovered workspace)

Five recovered-workspace files now hash identically to the published Git tree at `ab28ab8`: `acceptance/compose.yaml` (`41cb12c`), `acceptance/security_preflight.py` (`cfd944d`), `bookroom_local_ai/acceptance_probe.py` (`f0907fd`), `bookroom_local_ai/network_isolation_probe.py` (`3f95ce1`), and `bookroom_local_ai/test_runtime_evidence.py` (`4a53c94`). Recovered source was aligned to the public versions without overwriting the public repository. `python -m compileall -q acceptance bookroom_local_ai` passed and `python -m unittest discover -q` passed 94 tests in 11.086 seconds; see local evidence `bookroom-reconcile-94.log`. Two differences remain: `acceptance/runtime_evidence.py` (local `9b9159a`, public `204f5dd`) and `bookroom_local_ai/test_runtime_evidence_full.py` (local `3fb1868`, public `5eb80b1`). They must be reviewed rather than force-synchronised. This is not an exact public checkout or Docker runtime acceptance. Public CircleCI previously reported success for `ab28ab8`, but its artifact contents have not been independently inspected.
