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
