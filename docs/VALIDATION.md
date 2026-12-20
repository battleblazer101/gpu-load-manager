# Validation and promotion

Local tests exercise predictive guard, thermal history, sensor discovery, critical alarms, stale readings, invalid policies, lease expiry, operation receipts, checkpoint hashing, a mocked ComfyUI wrapper, and real process-group shutdown on supervisor pipe loss.

Not validated locally: actual AMD GPU kernels, installed ComfyUI version, real sensor timing, workload pause latency, temperature/throughput advantage, long-term numerical behavior, recovery/reset on the shared display GPU. No claim of verified ROCm compatibility for this new integration.

## Target test checklist

1. Keep the production installation untouched. Check no other compute workload is active.
2. Run local regression tests using the test ComfyUI venv and verify sensor bindings.
3. Confirm the installed node appears; confirm startup recovery logs and supervisor heartbeat.
4. Run a fixed seed small image workflow with and without the manager node; save both workflow definitions and image outputs locally.
5. Compare complete image count, elapsed time, denoiser completions, CPU/GPU temperature distributions and paused time. Confirm the managed model is on the GPU and outputs are valid.
6. Repeat at a representative resolution, observe natural thermal pauses, and verify lease expiry prevents the next model call. Do not intentionally overheat hardware to test emergency behavior.
7. Demonstrate reviewed recovery after a simulated supervisor failure on a separate dummy process. Before any device-level recovery, confirm the real GPU is available and no unrelated work will be lost.

Promotion requires review of actual test results. No production service changes or automated device resets performed by this version.
