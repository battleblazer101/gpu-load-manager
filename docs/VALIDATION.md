# Validation and promotion

The experimental predecessor was exercised on an AMD Radeon 680M integrated GPU with 8 GiB reserved VRAM. The standalone GLM package is a separate implementation derived from that evidence: its local regression checks are not equivalent to hardware validation of the packaged release.

30 local tests exercise Session 007 source-4/source-5 evidence, retry limits, numerical rechecks, checkpoint rollback, runtime isolation, and predictive guard, thermal history, sensor discovery, critical alarms, stale readings, invalid policies, lease expiry, operation receipts, checkpoint hashing, a mocked ComfyUI wrapper, and real process-group shutdown on supervisor pipe loss.

Not validated locally: actual AMD GPU kernels, installed ComfyUI version, real sensor timing, workload pause latency, temperature/throughput advantage, long-term numerical behavior, recovery/reset on the shared display GPU. No claim of verified ROCm compatibility for this new integration.

## General Python workload target checklist

1. Install into a disposable or existing test environment; verify the installed import and CLI from outside the repository.
2. Confirm sensor bindings and configurable limits.
3. Supply an application-specific GPU assertion and synchronous operation completion callback. Run a bounded GPU workload through the manager.
4. Repeat with a different algorithm and dataset, retaining local environment and workload provenance. Measure completed operations, elapsed time, temperature distributions, pause time and output correctness with and without pacing.
5. Test shutdown and checkpoint receipts without intentionally overheating the device. The finite-job campaign implements device reset and callback-based checkpoint recovery; validate on the test host before production use.

## Optional ComfyUI target test checklist

1. Keep the production installation untouched. Check no other compute workload is active.
2. Run local regression tests using the test ComfyUI venv and verify sensor bindings.
3. Confirm the installed node appears; confirm startup recovery logs and supervisor heartbeat.
4. Run a fixed seed small image workflow with and without the manager node; save both workflow definitions and image outputs locally.
5. Compare complete image count, elapsed time, denoiser completions, CPU/GPU temperature distributions and paused time. Confirm the managed model is on the GPU and outputs are valid.
6. Repeat at a representative resolution, observe natural thermal pauses, and verify lease expiry prevents the next model call. Do not intentionally overheat hardware to test emergency behavior.
7. Demonstrate reviewed recovery after a simulated supervisor failure on a separate dummy process. Before any device-level recovery, confirm the real GPU is available and no unrelated work will be lost.

Promotion requires review of actual test results. No production service changes or actual device resets were performed during local validation.

## 0.2.0 candidate validation

- All 19 inherited regression tests and 11 new recovery tests pass (30 total).
- Python 3.12 source compilation and wheel build pass.
- Installation in an isolated temporary virtual environment, import from
  outside the source tree, version 0.2.0 and CLI discovery pass.
- Session 007 final continuation evidence: eight cells completed, including
  three recovered cells (T02-2, T03 and TF-REFERENCE); both framework
  transition pairs completed. That evidence validates the research harness,
  not this new implementation.
- No real ROCm kernels, reset, production service restart or live ComfyUI
  workflow was exercised during these candidate tests. Target acceptance
  remains blocked until successful finite-job and image-output validation.

## Short 680M acceptance fixture

Run `python -m workload_manager.target_validation --dataset /path/to/DS001
--prepare-only` in the research venv to verify both original SHA256 hashes
without importing a GPU framework or performing a reset. Then run the same
module with an isolated --results directory, --seconds 60 and
--confirm-exclusive-reset. The optional --inject-nonfinite deliberately writes
one NaN to a model parameter after ten attempted training steps; this is a
controlled numerical test, not a driver or thermal fault injection. It
requires successful checkpoint restore, further valid training and finite GPU
evaluation. This uses the 100k subset, Session 007 DEEP-B layer widths,
8192 batch, SGD 0.0001, and seed 42. A shortened acceptance fixture is not a
performance reproduction of Session 007. It performs GPU training, not a CPU
fallback. No arbitrary in-flight GPU job is restarted silently.
Two additional offline tests verify dataset digest rejection and acceptance
receipt checks (32 total); actual GPU execution remains target-side.

### Journal startup amendment

A target run suspended before reset because the five-second journal cursor
lookup timed out; a subsequent manual lookup succeeded in 0.480 seconds.
The initial cursor lookup now allows 30 seconds with one timeout-only retry
(maximum two calls). Errors and attempts are recorded in
`kernel_monitor_startup.jsonl`. Invalid cursors and access failures suspend
immediately. Active sampling, watchdog, thermal limits and reset verification
are unchanged. Four additional offline tests verify this path (36 total).
