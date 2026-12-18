# Bookroom Local AI

Development-only recovered local Ollama gateway and authenticated relay.

**STARTUP HOLD ACTIVE.** `bookroom_local_ai/entrypoint.py` deliberately terminates with `Security acceptance hold: outbound isolation not verified`. This repository is not approved for deployment or live Lenovo/Home Assistant access.

## Verified source recovery

The public source was reconstructed from individually reviewed files, **not** by pushing historical Git objects. The full 50-test Python regression suite passed locally against source files whose Git blob hashes match the published repository. The remote CircleCI outcome has not yet been verified.

```sh
cd bookroom_local_ai
python -m unittest discover -v
```

The Dockerfile now includes `relay_response.py` and executes the test suite during image build, but a disposable Docker build and isolated end-to-end acceptance have **not** been executed.

The gateway permits only bounded review/benchmark tasks, routes inference to a token-authenticated internal relay, and selects allowlisted local Ollama models. There is no paid API fallback. The relay is **not an egress firewall**.

Before any startup approval: verify independently isolated Docker networking, digest-pinned images, credentials and secret handling, relay authentication, deadlines, persistent state and crash recovery, and disposable runtime acceptance. No published ports, production changes, or automatic startup are authorised.
