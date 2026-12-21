# GPU Load Manager (GLM)

**An installable Python package for GPU workload management, adaptive load balancing and application data management.**

GPU Load Manager separates the management of GPU execution from the work being executed. Applications retain ownership of their algorithms, datasets, models, frameworks and results; GLM controls when bounded operations may execute, observes system state, and records progress and recovery information.

It originated in a series of controlled experiments on an **AMD Radeon 680M integrated GPU (iGPU)** spanning token generation, regression, nearest-neighbour methods, tree-based algorithms and neural-network training. Those experiments informed the control policy, thermal memory, recovery gates and safety mechanisms. No particular dataset or algorithm is required by the package. ComfyUI is an optional integration rather than the project's primary purpose.

**Version 0.1.2 — package preview.** The installable control core is implemented and locally tested. The experimental Session 007 recovery runner has not yet been completely generalized; see [implementation status](#implementation-status).

**Development update (21 December 2026):** The Session 007 recovery candidate (v0.2.0) has passed a standalone numerical-recovery target on the reference GPU. A successful native ComfyUI baseline has also been re-established after a system reboot. Managed application validation remains in progress. See the [development validation update](https://github.com/battleblazer101/gpu-load-manager/blob/session007-recovery/docs/COMFYUI_VALIDATION_2026-12-21.md) for observations and planned v0.3.0 improvements. This preview is not a production-ready ComfyUI integration.

## Reference hardware

The AMD Radeon 680M, configured with 8 GiB of reserved VRAM on the research system, was the reference GPU for the original experimental campaign. The Linux research environments used PyTorch with ROCm 7.1 and TensorFlow with a separate ROCm 7.2.3 runtime, using the local `HSA_OVERRIDE_GFX_VERSION=10.3.0` compatibility setting.

The thermal policies and recovery procedures were derived from experiments on that hardware. The standalone package is intended to support other suitable GPU workloads and hardware configurations, but equivalent behavior on other devices and real-hardware validation of this packaged release must be established separately. The reference thresholds are not universal device ratings.

## Design

| Layer | Responsibility |
| --- | --- |
| Workload manager | Execution permits, cooperative operation boundaries, pacing and progress receipts |
| Thermal controller | Predictive thermal guards, rolling history, EWMA, hysteresis and idle recovery |
| Safety supervisor | Independent watchdog, hard limits, process-group shutdown and stall detection |
| Data manager | Local run metadata, operation receipts, checkpoint hashes, output inventory and telemetry summaries |
| Application integration | Supplies its GPU operation, synchronization, cancellation, checkpoint and recovery logic |

GLM balances GPU activity and cooling over time. It does not distribute work across multiple GPUs, split arbitrary algorithms into batches, replace a device driver, or silently execute GPU work on the CPU.

See [architecture and thermal policy](docs/ARCHITECTURE.md).

## Installation

Requires Python 3.12 or later. The core package has no third-party runtime dependency. Linux AMD GPU sensor discovery currently requires one physical AMD DRM GPU with CPU, GPU, RAM and NVMe hwmon sensors. An application supplies its own working GPU runtime (such as ROCm PyTorch or TensorFlow); GLM does not install or alter it.

Install into the existing Python environment for a workload:

```bash
uv pip install --python /path/to/venv/bin/python git+https://github.com/battleblazer101/gpu-load-manager.git
```

Or, using pip in that environment:

```bash
/path/to/venv/bin/python -m pip install git+https://github.com/battleblazer101/gpu-load-manager.git
```

For a reproducible deployment, pin the Git commit, record the environment inventory and retain the local configuration. The project is not published to PyPI. Do not install into a production environment before testing.

Both `gpu-load-manager` (installed console command) and `python -m workload_manager` expose the CLI. The Python import name is `workload_manager`.

## Configure the local machine

```bash
gpu-load-manager discover
gpu-load-manager example-config local-config.json
gpu-load-manager validate local-config.json
```

Review sensor bindings and all profile temperatures before running workloads. The example derives from the Radeon 680M research profile, not universal hardware recommendations. Workloads must have exclusive compute use of the chosen GPU for meaningful monitoring. No privileged installation or device reset is required for these commands.

## Use from a Python application

The supervisor owns execution leases, thermal monitoring and process-group safety. An application cooperates by wrapping repeated, bounded GPU operations in a `Boundary`. The wrapped function and its arguments can use any dataset or algorithm supported by the application's own GPU runtime. The synchronization callback must confirm completion of the submitted GPU work; it is framework-specific.

The following is an integration pattern, not a standalone training script:

```python
from workload_manager import Boundary, checkpoint

# Supplied by the application:
# synchronize_gpu: waits for actual GPU completion
# check_cancelled: optional cancellation callback (can raise)
# workload_step: performs one bounded GPU operation
# batches: application-owned iterator over work items

boundary = Boundary.from_environment(
    sync=synchronize_gpu,
    interrupt=check_cancelled,
)

for item in batches:
    result = boundary.call(workload_step, item)
    # Application owns result validation, persistence and checkpoint decisions.
```

There is no requirement to use DS001, a particular tensor shape, training algorithm, or learning framework. For ROCm PyTorch, a callback can use `torch.cuda.synchronize(device)` after confirming the workload's device. Other frameworks must provide their own verified GPU-completion boundary. GLM cannot infer GPU placement or stop a CPU fallback inside arbitrary user code, so application GPU assertions are still required. The current protocol supports one serial operation stream per supervised process group.

Launch that application with the manager, using absolute paths to the interpreter and script:

```bash
gpu-load-manager run --config local-config.json --cwd /path/to/project --results /path/to/private/results --output-dir /path/to/project/output -- /path/to/venv/bin/python -u -X faulthandler /path/to/project/workload.py
```

The application receives the run-directory location through the supervisor's environment. The startup recovery gate must pass before execution begins. The supervisor monitors the child process even if it does not use `Boundary`; however, only explicitly wrapped operations receive cooperative pacing. Operations must be bounded; a GPU kernel already running cannot be safely paused by the Python wrapper.

## Checkpoint and data management

Register a checkpoint after the application has fully written and committed it:

```python
from workload_manager import checkpoint

receipt = checkpoint(
    "private-run/events.jsonl",
    "job-id",
    1000,
    "weights.bin",
)
```

The receipt records the file's size and SHA-256. The application owns checkpoint creation, validation and restoration. GLM does not copy, modify or replace the model or dataset.

Each supervised run creates local policy, status, per-operation records, thermal and resource telemetry, and an optional changed-output-file inventory. Analyze the completed run:

```bash
gpu-load-manager analyze /path/to/private/run
```

Temperature histograms use 2°C bins and report sample counts, not time-weighted durations. Private datasets, trained weights, prompts, images, inventories and research archives are not bundled in the public repository.

## Application integrations

- [ComfyUI](docs/integrations/COMFYUI.md): an optional MODEL node for denoiser-operation pacing in a supervised test installation.
- Custom Python workloads: the public `Boundary` and checkpoint API are framework-neutral; integrate at the appropriate operation or batch boundary.
- Dedicated PyTorch/TensorFlow batch and recovery adapters: not yet shipped. Applications may supply synchronization and GPU validation themselves; actual compatibility of each workload/runtime combination requires testing.

## Implementation status

| Capability | Current state |
| --- | --- |
| Installable Python package, CLI, generic workload API | Implemented; installation and local execution tested |
| Research-derived controller and RB004-style recovery gate | Implemented; local tests |
| Thermal and resource telemetry, receipts, output inventory | Implemented; local tests |
| Independent watchdog and process-group termination | Implemented; local tests include a real dummy process |
| ComfyUI adapter | Implemented; mocked tests only |
| Verified reset-before-start and fault recovery, automatic bounded retries and numerical checkpoint rollback | Validated in the separate research harness; not yet ported to the generic package |
| Real ROCm hardware verification of the packaged integration | Pending |

An emergency terminates the supervised process group and revokes its permit. Review the outcome, release status and GPU health before restarting; a fresh startup must pass recovery again. Do not assume a GPU reset or automatic restart preserves application state.

See [validation and promotion](docs/VALIDATION.md). The package does not guarantee thermal safety or universal algorithm/framework compatibility.

## License

MIT.
