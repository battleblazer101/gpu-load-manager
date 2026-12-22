# GLM 0.3.0rc4 — candidate implementation and validation

This is a research release candidate, not a production or stable release.
Version 0.2.0 is the historical Session 007 baseline. The Radeon 680M reference
system is Kubuntu 26.04, Ubuntu-packaged ROCm 7.1, PyTorch's bundled HIP 7.1.52802
and private isolated TensorFlow ROCm 7.2.3. No production service, dataset,
runtime, BIOS, driver, hard ceiling or existing result archive is modified.

## Changes and invariants

- One filesystem admission authority per run directory synchronizes the
  supervisor's lease changes and worker admission. Each reserved operation is
  recorded before dispatch. Multiple threads/Boundary instances share the
  same registry, with **one** admitted operation at a time. Nested calls and
  foreign process owners fail closed. Synchronization is attempted exactly
  once; a failed synchronization latches uncertain state, not idle.
- Critical/hard limits and guardian take priority over any drain. Soft
  revocation closes admission but permits bounded admitted work to finish.
  Compute deadlines never renew based on a lease or heartbeat. Controlled
  emergency retains the two-second drain and independent stop escalation.
- A fresh RB004 history is reusable on consecutive logical phases. Sample
  gaps, resets and fault settling invalidate the window, not heat memory.
  All dispatches sample and check fresh readiness and resource release.
  Each unsatisfied recovery has a bounded configurable deadline (the legacy default is one hour). Long commands
  cannot manufacture continuity: a fresh window is required after a gap.
- One controller acquisition path produces timestamped status.json and
  telemetry; external monitoring commands are outside this authority.
- Startup reset still requires explicit exclusive reset authorization, PCI
  identity, root-visible KFD and mapped DRM ownership checks, journal Source 5 confirmation,
  rediscovery and a separate GPU validation probe. No automatic reboot or
  production-service stop/restart. Other GPU users must be stopped before
  starting; desktop graphics may be disrupted by a device reset.
- Finite ComfyUI jobs insert a validation node in a copied API prompt before
  each SaveImage, then validate the saved image, not just HTTP success.
  Nonfinite or degenerate output fails. A clean restart is bounded; repeated
  application numerical/output failure after verified recovery suspends the
  campaign for review. Generic numerical rollback retains Session 007.
- Interactive mode starts via the same reset and validation campaign. It
  does not reset or cool to RB004 after each successful request, and it
  does not replay a live external queue following failure. The optional
  ComfyUI wrapper observes queue phases; unwrapped model loading, decoding,
  and third-party nodes remain monitored but not cooperatively paced.
- Provenance includes package-source hashes, policy hash, runtime Python/OS,
  sensor paths, units and PCI identity. Analysis reports valid finite saved
  images, event-span elapsed time, recovery duration and reuse, sample-count
  temperature histograms and level/mode counts. Active-time estimates
  exclude sample gaps; these are not exact device power measurements.

## Candidate profiles

| Level | Name | Role |
|---:|---|---|
| +2 | Extreme | Candidate shorter discretionary pause |
| +1 | Aggressive | Candidate shorter discretionary pause |
| 0 | Normal | Default |
| -1 | Conservative | Earlier predictive intervention |
| -2 | Elevated caution | Automatic additional caution |
| -3 | Critical | Close admission |
| -4 | Emergency | Stop and recover |

Select conservative, normal, aggressive, extreme using configuration
`level`. Automatic demotion is immediate; relaxation is one level after
10 seconds of stable margin. Candidate margins are 4/2°C proximity and
1/2°C predictive guard adjustment; pause multipliers 1.5/2, 1, .75/.5,
with 2-second minimum discretionary pause. These are engineering defaults,
not measured optimal values. Sensor gap protection is independent.
No requested level overrides hard ceilings. All caps remain one.
`mode`: sustained, burst, adaptive. Adaptive uses the last eight verified
operation durations, classifying as burst when at least three are all ≤5 s.
No claim of optimal classification or throughput improvement.

Existing limits configuration is preserved: reference ceilings CPU 85,
GPU 85, RAM 80, NVMe 75°C; any lower site-specific value stays lower. RB004
RAM idle 48°C. The 88°C CPU experiment remains excluded. Unknown settings
and invalid values fail validation. No changes to the global HSA override.
Optional per-phase budgets are bounded to 1–600 seconds and overall job
deadlines to 86400 seconds. The ComfyUI adapter declares a candidate 120 s
compute budget; thermal limits, guardian and overall deadline still apply.

## Recovery

```mermaid
flowchart TD
 A[Exclusive reset authorization and idle check] --> B[Verified reset]
 B --> C[Fresh RB004 and independent GPU probe]
 C --> D{Fresh readiness still valid?}
 D -->|Yes| E[Admit bounded operation]
 D -->|No| C1[Reacquire RB004]
 C1 --> E
 E --> F{Verified completion?}
 F -->|Yes| G[Record useful output and continue]
 F -->|No| H[Revoke admission and bounded drain]
 H --> I{Confirmed process and GPU release?}
 I -->|Yes| J[Settle, reset, validate and bounded retry]
 I -->|No| K[Persistent interlock; operator review]
 J --> E
 J -->|Repeated application integrity fault| K
 G --> E
```

## Target-side testing (test installation only)

Use a fresh checkout of this repository in the test ComfyUI
custom_nodes directory; install the package into the existing test Python
virtual environment, not system Python. Preserve the existing config and make
a copy for candidate settings. Keep the same results root on retry so the
persistent interlock is not bypassed.

1. Run `python -m unittest discover -s tests -v` using the selected venv
   interpreter. Run example-config and validate against the actual sensors.
2. Before any authorized reset, stop unrelated GPU compute jobs/services
   yourself; confirm no live workload and retain SSH access. The KFD ownership
   check is an additional guard, not a universal detector of all GPU APIs.
3. Re-run the existing `workload_manager.target_validation` 60-second
   DS001 injected-nonfinite fixture. Do not modify the DS001 arrays or use
   another ROCm environment. Independently validate the TensorFlow runtime.
4. Restore the native fixed-seed DreamShaper 8 reference test under matching
   test environment and independent safety monitoring. Record actual valid
   output and timings. Use the same model, seed, sampler, steps, size and
   flags for the managed finite campaign (`workload_manager.comfy_job`).
   The API prompt must contain the wired GPULoadManager MODEL node and a
   SaveImage node. The wrapper validates a private copy without editing the
   original file. Record startup and recovery separately from image time.
5. For interactive ComfyUI use `gpu-load-manager interactive --framework torch
   --confirm-exclusive-reset --config CONFIG --cwd TEST_COMFYUI
   --results RESULTS --output-dir TEST_OUTPUT -- VENV_PYTHON -m
   workload_manager.comfy_interactive --listen 0.0.0.0 --port 8189 --
   --lowvram --disable-pinned-memory --cpu-vae` (single shell line).
   The port and LAN firewall remain operator managed. Never expose a
   sensitive ComfyUI endpoint to the public internet. Use the managed MODEL
   and image validator nodes. Successful requests should not trigger resets.
   Faulted queue contents are not automatically replayed.
6. Only after serial Normal validation, compare other levels and modes.
   No hardware concurrency or aggressive/Extreme release claims yet.
   Measure instrumentation overhead with matched baseline, aim for <5%
   only as a proposed target. Preserve all logs and attach summarized
   results to the versioned release after acceptance.

## Validation boundary

63 package regression tests passed locally. The separate deployment bundle
also passed four migration-integrity tests, which are not part of this package. Tests cover actual competing threads, cross-process rejection,
nested calls, lease revocation, uncertain synchronization, registry stress,
fake-clock RB004 reuse and invalidation, profile ceilings, progress
deadlines, adaptive classification, and immutable prompt copying.
Existing watchdog, kernel journal, numerical recovery and dataset integrity
tests remain. No real GPU commands or resets were executed here. The real
ComfyUI queue adapter, KFD owner check, nonblack output gate, synchronized GPU
drain, runtime performance, TensorFlow and PyTorch target recovery all
require ai-server acceptance. The legacy monitor-only run path lacks
verified reset/replay and must not be represented as the full campaign.
The phase reporting is cooperative, not automatic instrumentation of every
ComfyUI internal phase. Multi-process shared admission, multiple in-flight
GPU operations, arbitrary checkpoint restore, and interactive queue replay
are unsupported. The candidate is not yet a production release.


## Configurable adaptive recovery (rc4)

The supplied `configurations/amd-radeon-680m-native.json` is a Radeon 680M research profile, not a universal
hardware recommendation. Existing configs remain compatible by using defaults
for new keys. Configuration is validated before runtime; unrecognized keys,
invalid types, non-finite/out-of-range values are rejected.

| Setting | Native default | Allowed |
| --- | ---: | --- |
| sample_s | 0.5 | 0.1–0.5 s |
| recovery_timeout_s | 90 | 60–3600 s |
| recovery_samples | 3 | 3–40, must fit history/freshness limits |
| idle_busy_percent | 5 | 0–5% |
| recovery_memory_stability_bytes | 4194304 | 0–4194304 |
| recovery_resource_delta_bytes | 134217728 | 0–134217728; baseline gate in finite campaign |
| recovery_rise_tolerance_c_per_s | 0 | 0–0.05 °C/s |
| ewma_tau_s | 60 | 10–180 s |
| adaptive_pause_s | 2 | 2–6 s; discretionary in-workload pause, not recovery |
| recovery_mode | adaptive | adaptive or fixed (legacy comparison) |

The per-sensor readiness, resume, soft and hard limits are configurable within
the package's existing research ceiling bounds. Critical alarm handling,
the independent watchdog, reset authorization/ownership checks and bounded
leases are not switchable off by choosing an aggressive scheduling profile.
Kernel monitoring is explicitly enabled in the native reference profile.
The adaptive gate samples continuously until the qualifying run is satisfied or the deadline expires; the sample count is not a limit on total measurements. The reference profile has no fixed-duration recovery minimum. The monitor-only run path suspends on timeout; no unattended reset is triggered by thermal conditions.

The current sensor discovery implementation is still specific to Linux AMD
hardware with the required hwmon sensors. Supporting other hardware requires
a verified sensor adapter and a device-specific profile. The package does not
automatically infer safe temperatures for arbitrary hardware.

Automatic reset-on-timeout in the interactive production supervisor is not
implemented; timeouts suspend for review, classified by observed conditions.
