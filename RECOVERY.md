# Recovery checkpoint

Recovered the supplied v0.2.0 27-test review source through complete Library text reads; filenames normalised and deployment-specific Ollama hostname replaced with `ollama`. This is not recovery of the later reported 56-test implementation. Both startup holds remain. No deployment or automatic paid API fallback.

Added offline GitHub issue/commit-bound task envelopes with deterministic IDs and measured-only benchmark summaries. These helpers neither poll GitHub nor execute work. Keep private prompts and outputs out of this public repository. A trusted external coordinator must perform approval, claim/lease, deduplication and result review before execution.

Local Windows validation: 13 of 25 recovered portable tests passed; 12 wire tests could not connect to loopback (WinError 10013). Linux privilege tests not run locally. Existing CircleCI configuration runs full discovery on Linux; CI results still require verification. No model latency or RAM measurements collected.

Remaining gates: absolute request deadlines, authenticated restricted relay, independently enforced egress, immutable base-image provenance, disposable container acceptance and restart/crash recovery. No startup until these gates pass and approval is granted.
