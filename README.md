# Bookroom Local AI

Development-only recovered local Ollama gateway and authenticated relay.

**STARTUP HOLD ACTIVE.** `bookroom_local_ai/entrypoint.py` deliberately terminates with `Security acceptance hold: outbound isolation not verified`. This repository is not approved for deployment or live Lenovo/Home Assistant access.

## Verified source recovery

The public source was reconstructed from individually reviewed files, **not** by pushing historical Git objects. The latest recovered baseline (`26844595250d33a91008f8c633cbe61fe20d72f7`) was reconciled exactly: all 54 tracked blob hashes and the Git tree matched the public repository. Its failed CI regression was reproduced locally and corrected without weakening task identity binding. CI artifacts remain independently unverified.

```sh
cd bookroom_local_ai
python -m unittest discover -v
```

The Dockerfile includes `relay_response.py`, compiles runtime modules, and retains the unconditional startup hold. A disposable Docker build and isolated end-to-end acceptance have **not** been executed. The full unit suite runs independently of the image build.

The gateway permits only bounded review/benchmark tasks, routes inference to a token-authenticated internal relay, and selects allowlisted local Ollama models. There is no paid API fallback. The relay is **not an egress firewall**.

Before any startup approval: verify independently isolated Docker networking, digest-pinned images, credentials and secret handling, relay authentication, deadlines, persistent state and crash recovery, and disposable runtime acceptance. No published ports, production changes, or automatic startup are authorised.
