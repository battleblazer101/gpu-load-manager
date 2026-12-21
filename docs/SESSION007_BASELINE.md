# Session 007 baseline — GLM 0.2.0 development candidate

The source is research Session 007 v1.2.0, specifically its campaign, recovery,
training and worker modules and final continuation results. No DS001 data,
model parameters, environment paths, logs or private workflow content are
included in this public package.

| Research mechanism | Generalized implementation |
|---|---|
| RB004, heat memory and predictive guards | policy.py, sampling.py; hottest RAM/NVMe aggregate, individual sensor values logged |
| 0.5 s sample, <=1.5 s permit, minimum 6 s pause | campaign.py, policy.py, adapter.py |
| 2 s pause acknowledgement, 2 s controlled abort drain | campaign.py; actual kernel cannot be interrupted cooperatively |
| 10 s compute stall default | campaign.py; explicit operation-duration configuration needed for long denoiser calls |
| Hard ceiling and process-group release | campaign.py, supervisor.py; independent guardian |
| Source 4 settle and Source 5 verified planned reset | recovery.py, kernel.py, campaign.py |
| reset before job, recovery, independent validation, recovery again | campaign.py, probe.py |
| five thermal retries, one numerical restart, continue after exhaustion | campaign.py (five retries = six attempts; numerical restart is a separate budget) |
| three rechecks, independent GPU arithmetic, rollback, initial restore, incident limit three | numerical.py; application supplies checked synchronization and exact state restore |
| checkpoint integrity and atomic publish | state.py; serializer owns optimizer, RNG, data cursor and parameters |
| runtime isolation | runtime.py; independently activated venvs; global HSA override preserved |
| interlocks | campaign.py; boot ID recorded, not required to change |
| attempt telemetry, output and checkpoint metadata | analysis.py, state.py, data.py |
| ComfyUI replay | comfy_job.py; finite API workflow with fixed seed/model/settings, explicit model adapter and image validator |

Differences from the research harness:
- Generic workload boundaries replace hard-coded training operations, dataset
  selection and algorithm-dependent state. Exact replay requires a caller-owned
  serializer/restore implementation. No automatic arbitrary Python memory restore.
- The package does not automatically restart external systemd services or
  reset a shared desktop while other compute jobs run. Exclusive reset must
  be authorized; stop unrelated GPU compute services before starting and
  restore them afterwards. Automatic service restart is not generalized.
- The 007 research used specific ROCm environments and checked mapped library
  locations. The generic probe verifies ROCm/GPU arithmetic and records mapped
  HIP paths, but does not assert a universal library directory or version.
- No workload-specific heating prior is automatically assigned to unrelated
  models. Heat-burden and slope guards remain active; throughput optimization
  requires workload-specific measurement.
- Legacy interactive run mode retains monitoring and bounded termination only.
  Finite campaign jobs provide replay. ComfyUI server queue persistence and
  transparent mid-denoise checkpointing are not implemented.
- No deliberate hardware fault injection or real hardware reset has been
  performed in this development environment. The package is a candidate until
  target validation passes. The source research demonstrated recovery only for
  its own workloads, not general ComfyUI or arbitrary ROCm workloads.

## Campaign

Use example-config to create a fresh profile (10 s stall default). Review it
against the hardware, use test environments, ensure exclusive GPU compute use,
and confirm reset availability and journal read permission. The reset command
is restricted to the single sysfs-verified PCI GPU; unknown faults fail closed.

A jobs JSON array defines ordered finite jobs, e.g.:

```json
[
  {
    "id": "test1",
    "framework": "torch",
    "command": ["/home/user/venvs/py312_thermal/bin/python", "/absolute/workload.py"],
    "cwd": "/absolute/project",
    "timeout_s": 1800,
    "inputs": ["/absolute/input_manifest.json"],
    "output_dir": "/absolute/project/output"
  }
]
```

The Python application must use Boundary around bounded GPU operations and
exit zero only after validating output. All jobs use separate activated
processes. Configure numerical callbacks with NumericalRecovery and save
validated checkpoints with save_checkpoint. A typed exhausted numerical
failure exits 76, triggering independent validation and at most one clean
process restart. Application owns initial state and deterministic replay.

```bash
/path/to/venv/bin/python -u -X faulthandler -m workload_manager campaign --config /absolute/config.json --jobs /absolute/jobs.json --results /absolute/results --confirm-exclusive-reset
```

If suspended, inspect the run logs and kernel journal and ensure all old
compute processes have exited before adding --confirm-reviewed-rearm to a
new campaign command. This does not bypass reset or validation. It archives
the previous marker; no automatic deletion based on boot ID.

```mermaid
flowchart TD
 A[RB004] --> B[Verified reset]
 B --> C[RB004 and GPU validation]
 C --> D[RB004 and isolated worker]
 D --> E{Outcome}
 E -->|Success| F[Release and next job]
 E -->|Thermal or worker failure| G[Revoke drain and verify release]
 G --> H[Bounded settle and recovery]
 H --> B
 E -->|Numerical failure| I[Three rechecks and GPU arithmetic in worker]
 I -->|Valid after rollback| D
 I -->|Exhausted| J[Independent validation and one clean restart]
 J --> B
 E -->|Unknown fault or failed safety gate| K[Persistent interlock]
 H -->|Retry budget exhausted after recovery| F
```
