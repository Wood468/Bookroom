# Public-source reconciliation — 2026-12-18

Development-only recovery; **not a runnable release**.

The public repository now includes the reviewed gateway, authenticated relay, upstream worker, response boundary, model configuration, synthetic fixtures, startup-hold entrypoint, Dockerfile and the complete 50-test Python regression suite. All recovered source and test files were published individually without transferring private Git history. The original recovered history included a private infrastructure hostname and was deliberately not pushed.

The full 50-test suite passed locally against the recovered source; published Git blob hashes were independently compared with the local source and matched. CircleCI is configured to run `cd bookroom_local_ai && python -m unittest discover -v`. **A successful remote CircleCI run has not been independently verified.**

The Dockerfile now includes `relay_response.py`, which the relay imports. A real Docker build, disposable isolated network acceptance, trusted OCI digest validation, authenticated runtime relay acceptance, crash recovery, and live Ollama benchmarking remain unverified.

The entrypoint preserves the unconditional security acceptance hold. No automatic startup, production deployment, Lenovo changes, paid API fallback, public port exposure, or live Home Assistant access is authorised.
