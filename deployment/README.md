# Lenovo Linux Docker migration — held planning configuration

This is **not** an executable production Compose or service configuration.
The existing startup hold remains unconditional. Do not start, restart,
deploy, migrate data, change network settings, or contact the Lenovo as
part of this plan until explicitly approved.

For the planned M710q (Linux amd64), reserve the worker/gateway's provisional
512 MiB budget separately from Ollama model memory and BookOrbit. The
provisional pids cap is 64 and inference concurrency is one. Actual memory,
CPU and latency requirements must be measured using Qwen3:4b in an
independently approved disposable runtime before choosing production limits.

Validate the non-runnable held policy offline:

```sh
python -B deployment/validate_held_plan.py
```

The reviewed plan uses no network by default, no published ports, no host
mounts, no automatic restart or paid API fallback, and no GitHub writes.
A future approved design must attach only independently verified private
networks and provision only explicit owner-approved storage and credentials.
It must not inherit Docker sockets, capabilities, production credentials,
or the authority/recovery private keys. The worker receives a pinned public
approval key only, and a separate read-only GitHub credential if later
approved. Keep the independent evidence and latest-state pins off the
worker. Preserve the original Bookroom and BookOrbit data and existing
startup gates throughout the Lenovo migration.

Do not convert this plan into a runnable production configuration until
all eight `required_before_start` gates have been independently reviewed.
