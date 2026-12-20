# Validation and promotion

The experimental predecessor was exercised on an AMD Radeon 680M integrated GPU with 8 GiB reserved VRAM. The standalone GLM package is a separate implementation derived from that evidence: its local regression checks are not equivalent to hardware validation of the packaged release.

Local tests exercise predictive guard, thermal history, sensor discovery, critical alarms, stale readings, invalid policies, lease expiry, operation receipts, checkpoint hashing, transient sampling gaps, slow sensor reads, retained heat memory, bounded EBUSY recovery, watchdog latching, a mocked ComfyUI wrapper, and real process-group shutdown on supervisor pipe loss.

Not validated locally: actual AMD GPU kernels, installed ComfyUI version, real sensor timing, workload pause latency, temperature/throughput advantage, long-term numerical behavior, recovery/reset on the shared display GPU. No claim of verified ROCm compatibility for this new integration.

## General Python workload target checklist

1. Install into a disposable or existing test environment; verify the installed import and CLI from outside the repository.
2. Confirm sensor bindings and configurable limits.
3. Supply an application-specific GPU assertion and synchronous operation completion callback. Run a bounded GPU workload through the manager.
4. Repeat with a different algorithm and dataset, retaining local environment and workload provenance. Measure completed operations, elapsed time, temperature distributions, pause time and output correctness with and without pacing.
5. Test shutdown and checkpoint receipts without intentionally overheating the device. Device resets and automatic checkpoint recovery are not implemented in this package.

## Optional ComfyUI target test checklist

1. Keep the production installation untouched. Check no other compute workload is active.
2. Run local regression tests using the test ComfyUI venv and verify sensor bindings.
3. Confirm the installed node appears; confirm startup recovery logs and supervisor heartbeat.
4. Run a fixed seed small image workflow with and without the manager node; save both workflow definitions and image outputs locally.
5. Compare complete image count, elapsed time, denoiser completions, CPU/GPU temperature distributions and paused time. Confirm the managed model is on the GPU and outputs are valid.
6. Repeat at a representative resolution, observe natural thermal pauses, and verify lease expiry prevents the next model call. Do not intentionally overheat hardware to test emergency behavior.
7. Demonstrate reviewed recovery after a simulated supervisor failure on a separate dummy process. Before any device-level recovery, confirm the real GPU is available and no unrelated work will be lost.

Promotion requires review of actual test results. No production service changes or automated device resets performed by this version.
