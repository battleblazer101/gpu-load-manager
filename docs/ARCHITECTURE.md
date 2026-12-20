# Architecture and policy

```mermaid
flowchart TD
  A[Read sensors and GPU memory] --> B{Hard or emergency threshold?}
  B -- Yes --> C[Revoke lease and stop supervised group]
  C --> D[Record outcome; require reviewed recovery]
  B -- No --> E{Startup recovery gate passed?}
  E -- No --> A
  E -- Yes --> F{Thermal prediction and memory permit?}
  F -- No --> G[Wait at next GPU operation boundary]
  G --> A
  F -- Yes --> H[Issue short lease]
  H --> I[Execute GPU operation and synchronize]
  I --> J[Record completion and application data receipts]
  J --> A
  W[Independent watchdog] --> C
```

The external process is the only lease authority. A second process independently watches its heartbeat and ownership pipe. The adapter executes a GPU operation only with a fresh permit. It does not interrupt a GPU kernel to implement ordinary pauses; it waits at the next boundary. Synchronous completion distinguishes real progress from merely submitted GPU work.

## Research-derived profile

These parameters originated from the AMD Radeon 680M integrated GPU research system (8 GiB reserved VRAM). They are reference values for that configuration, not a universal GPU profile.

| Device | Idle recovery | Resume | Predictive soft guard | Hard ceiling |
|---|---:|---:|---:|---:|
| CPU Tctl | 45°C | 68°C | 77°C | 85°C |
| GPU edge | 42°C | 70°C | 77°C | 85°C |
| RAM hottest module | 48°C | 64°C | 70°C | 80°C |
| NVMe hottest composite | 45°C | 60°C | 67°C | 75°C |

These are experimental settings, not vendor ratings. Reduce limits for other equipment; the validator does not accept ceilings greater than the research profile. Critical sensor alarms override the profile, and the controlled emergency threshold is three degrees below each hard ceiling. RAM high alarms are logged but do not independently stop work. All sensor failures revoke permission. A transient sampling gap rebuilds contiguous history while preserving thermal memory; six seconds of fresh samples are required before normal pacing can resume, subject to configured minimum pauses and thermal guards. Startup still requires its complete idle window. A three-second loss of fresh telemetry or ten-second gap-recovery episode suspends the run. The independent three-second watchdog remains unchanged. Wi-Fi is not required.

Startup requires a complete 60-second idle window, stable VRAM/GTT use (128 MiB tolerance), <=5% GPU busy, CPU current/mean/max/EWMA below or equal to baseline and non-positive CPU trend. The controller tracks a 60-second EWMA, 8-second slope prediction and a fast one-second guard, with a minimum six-second pause. Lease validity is at most 1.5 seconds. The default stall timeout is provisionally 120 seconds (not the ten-second experimental training limit), because operation time and compilation may vary by workload. Validate it against the workload.

The adaptation retains research principles but is not the exact Session 007 runner. Model-specific batch pacing, numerical rollback, verified Source 4/5 reset handling, retry budgets and application checkpoint restoration are not yet generalized into this package. Data receipts are local and application-owned. There is no multi-GPU selection or workload sharding in this release.

## Telemetry and job records

A private run directory contains policy, lease, heartbeat, latest operation state, JSONL telemetry and operation events, final outcome, and optional output inventory. The latter inventories created/changed/removed files relative to the specified output directory at process exit; it is not a live, workflow-specific database. A generic checkpoint receipt contains a hash of an application-owned artifact. No automatic weight/model/dataset ownership or mutation. Retention/export is controlled locally by the user.

The watchdog and ceilings reduce risk but cannot guarantee thermal safety during kernel/driver hangs, hardware faults, or operations outside the supervised process group. The policy is not a substitute for firmware protection.
