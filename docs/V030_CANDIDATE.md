# GLM 0.3.0rc1 — candidate implementation and validation

This is a research candidate on a separate development branch, not the public
stable version. The v0.2.0 baseline remains on main. The Radeon 680M reference
system is Kubuntu 26.04, Ubuntu-packaged ROCm 7.1, PyTorch's bundled HIP 7.1.52802
and private isolated TensorFlow ROCm 7.2.3. No production service, dataset,
runtime, BIOS, driver, hard ceiling or existing result archive is modified.

## ComfyUI reference revision

The operator confirmed that the test and production ComfyUI checkouts both
use Git revision `b7ba504e` (abbreviated SHA). The test startup log reported
ComfyUI 0.27.0. Preserve this revision throughout candidate validation;
do not upgrade ComfyUI while comparing native and managed execution.
The successful native images after reboot were generated in production
with the desktop System Monitor still running. This observation does not
isolate monitoring overhead, nor does matching Git revision prove that
models, dependencies, startup flags and runtime state are identical.

Operator-reported target regression check: all 53 tests passed in 0.384 s
in the test environment. This is not GPU workload acceptance.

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
  Each unsatisfied recovery has a fixed one-hour deadline. Long commands
  cannot manufacture continuity: a fresh window is required after a gap.
- One controller acquisition path produces timestamped status.json and
  telemetry; external monitoring commands are outside this authority.
- Startup reset still requires explicit exclusive reset authorization, PCI
  identity, root-visible KFD ownership check, journal Source 5 confirmation,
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

53 automated tests passed locally with Python 3.12.16 (36 previous tests,
17 new). Tests cover actual competing threads, cross-process rejection,
nested calls, lease revocation, uncertain synchronization, registry stress,
fake-clock RB004 reuse and invalidation, profile ceilings, progress
deadlines, adaptive classification, and immutable prompt copying.
Existing watchdog, kernel journal, numerical recovery and dataset integrity
tests remain. No real GPU commands or resets were executed during local testing. The
[DEEP-B target validation](DEEP_B_VALIDATION_V030RC1.md) subsequently passed
on ai-server with the candidate code, including startup reset, numerical
rollback and RB004 readiness reuse. ComfyUI queue and valid-output acceptance,
KFD owner checks across applications, synchronized GPU drain under load,
TensorFlow and broader performance and runtime acceptance remain open. The legacy monitor-only run path lacks
verified reset/replay and must not be represented as the full campaign.
The phase reporting is cooperative, not automatic instrumentation of every
ComfyUI internal phase. Multi-process shared admission, multiple in-flight
GPU operations, arbitrary checkpoint restore, and interactive queue replay
are unsupported. The candidate is not yet a production release.
