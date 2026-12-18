# Public-source reconciliation — 2026-12-18

Development-only recovery, **not a runnable release**.

The public repository initially held a manual-start Home Assistant configuration, a fail-closed entrypoint, and a CircleCI job referring to absent gateway modules. The recovered local checkpoint `1e8c0a1` contains a fuller gateway, authenticated relay, model selection, synthetic Docker acceptance and tests. **Do not push the recovered Git history:** an older commit contains a private HAOS hostname. Sanitising the current working tree does not remove that hostname from prior commits.

Only the independently reviewed response-boundary module and its six standalone tests have been imported into public GitHub. CircleCI now runs those six tests rather than attempting to import missing modules. This smoke suite is not a replacement for the 46-test recovered local suite. The complete gateway and relay remain unpublished pending a history-free, file-by-file audit.

Startup remains blocked in `entrypoint.py`. No paid API fallback, production access, container runtime acceptance, live Ollama benchmark, or deployment is authorised.

Outstanding gates: audited complete source import, complete regression CI, digest-pinned OCI images, independently verified disposable network isolation, authenticated relay, absolute deadlines, restart/recovery, and explicit release approval.

## Incremental recovery checkpoint

Audited `model_config.py` and four independent tests have now been imported without Git history. The public CircleCI job runs ten standalone tests: six response-boundary tests and four local-model selection tests. The recovered full local suite contains 50 tests (including these four new standalone tests) and passed locally when executed from `bookroom_local_ai/`. It is **not yet** a public CI regression suite: the gateway, upstream worker, relay, Docker harness and their dependent tests remain unpublished pending individual security review. The public source cannot be deployed. No CI success is asserted until the remote job finishes.
