# rdx-harness

The Harness Contract (blueprint §3.4). It is installed as a wheel in every experiment image. An
experiment is a class with a pydantic `Config` and a `run(cfg, ctx)` method. The sandbox runs:

    python -m rdx_harness.run --bundle /code --config /work/run.json

Telemetry goes to stdout as `@@rdx {json}` lines, with kinds start, metric, health, artifact,
checkpoint, end and error. The control plane parses these lines as untrusted input.

`make harness-check` runs lint, types and tests.
