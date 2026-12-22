# GPU Load Manager (GLM)

**An installable Python package for GPU workload management, adaptive load balancing and application data management.**

GPU Load Manager separates the management of GPU execution from the work being executed. Applications retain ownership of their algorithms, datasets, models, frameworks and results; GLM controls when bounded operations may execute, observes system state, and records progress and recovery information.

It originated in a series of controlled AMD GPU experiments spanning token generation, regression, nearest-neighbour methods, tree-based algorithms and neural-network training. Those experiments informed the control policy, thermal memory, recovery gates and safety mechanisms. No particular dataset or algorithm is required by the package. ComfyUI is an optional integration rather than the project's primary purpose.

**Version 0.3.0rc4 — development candidate, not a production release.** Built on the Session 007 recovery baseline. The candidate introduces a shared admission registry, continuous RB004 recovery, configurable adaptive recovery, candidate scheduling profiles, phase-aware deadlines and application output validation. See [candidate validation and migration](docs/V030_CANDIDATE.md). Real hardware and managed ComfyUI output/throughput validation of this candidate are outstanding.

The [21 December development validation report](docs/COMFYUI_VALIDATION_2026-12-21.md) describes the earlier v0.2.0 reference-hardware observations, including the successful native ComfyUI baseline after reboot.

## Reference hardware and software

The original experimental campaign used the following reference system:

| Component | Configuration |
| --- | --- |
| Operating system | Kubuntu 26.04 (Ubuntu 26.04 base) |
| Processor | AMD Ryzen 7 7735HS |
| GPU | AMD Radeon 680M integrated GPU; 8 GiB reserved VRAM |
| System ROCm | Ubuntu distribution-packaged ROCm 7.1.x, not a separately installed custom ROCm stack |
| PyTorch / AI environment | PyTorch 2.13.0+rocm7.1, HIP 7.1.52802; PyTorch ships its own ROCm libraries |
| TensorFlow / ML environment | TensorFlow 2.19.1 with a separate private ROCm 7.2.3 installation |
| Python | 3.12.14 |
| GPU compatibility setting | `HSA_OVERRIDE_GFX_VERSION=10.3.0` |

The PyTorch and TensorFlow workloads were executed in separate Python environments and processes to preserve runtime isolation. The Ubuntu-packaged ROCm 7.1 host stack must not be confused with the separate ROCm 7.2.3 runtime required by the TensorFlow environment. GLM does not install or replace either runtime.

Subsequent native gfx1035 experiments used PyTorch 2.13.0+rocm10.4.0a20261221 (reported HIP 7.19.26504) without the architecture override. Standalone image generation and numerical probe results motivated the new adaptive reference profile; managed rc4 acceptance is still outstanding. The nightly environment is separate from the historical reference configuration above.

The thermal policies and recovery procedures were derived from experiments on that hardware. The standalone package is intended to support other suitable GPU workloads and hardware configurations, but equivalent behavior on other devices and full application integration validation must be established separately. The reference thresholds are not universal device ratings.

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

Review sensor bindings and all profile temperatures before running workloads. The [Radeon 680M native reference profile](configurations/amd-radeon-680m-native.json) opts into adaptive recovery with a 90-second deadline. See [configurable recovery](docs/V030_CANDIDATE.md#configurable-adaptive-recovery-rc4) for defaults, allowed ranges and safety boundaries. Existing configurations default to fixed recovery. The example derives from an AMD iGPU research profile, not universal hardware recommendations. Workloads must have exclusive compute use of the chosen GPU for meaningful monitoring. No privileged installation or device reset is required for these commands.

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

There is no requirement to use DS001, a particular tensor shape, training algorithm, or learning framework. For ROCm PyTorch, a callback can use `torch.cuda.synchronize(device)` after confirming the workload's device. Other frameworks must provide their own verified GPU-completion boundary. GLM cannot infer GPU placement or stop a CPU fallback inside arbitrary user code, so application GPU assertions are still required. The current protocol supports one admitted GPU operation at a time per supervised execution domain, shared across Boundary objects and threads. Additional processes and nested operations are rejected; concurrent GPU kernel admission is not validated.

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
- PyTorch and TensorFlow independent GPU arithmetic probes and fresh venv activation are shipped. Applications supply the operation boundary, finite checks, checkpoint and restore callbacks.

## Implementation status

| Capability | Current state |
| --- | --- |
| Installable Python package, CLI, generic workload API | Implemented; installation and local execution tested |
| Research-derived controller and RB004-style recovery gate | Implemented; local tests |
| Thermal and resource telemetry, receipts, output inventory | Implemented; local tests |
| Independent watchdog and process-group termination | Implemented; local tests include a real dummy process |
| ComfyUI adapter | Implemented; initial reference-hardware campaign completed without a valid image; v0.3.0rc4 end-to-end validation pending |
| Verified reset-before-start and fault recovery, automatic bounded retries and numerical checkpoint rollback | Generic finite-job campaign and application-owned numerical recovery implemented; standalone DEEP-B injected-fault target passed on reference hardware |
| Real ROCm hardware verification of the packaged integration | Partial; standalone target passed, managed ComfyUI end-to-end validation pending |

For finite jobs, use the [campaign mode](docs/SESSION007_BASELINE.md). For an explicitly authorized test server, use the new interactive mode (see the [candidate guide](docs/V030_CANDIDATE.md)). It performs verified reset, RB004, GPU validation and bounded retry with a persistent interlock on unsafe failure. The legacy run command remains a monitor without automatic reset; interactive mode verifies startup reset and recovery. The monitor-only run path does not automatically reset at a recovery timeout; it suspends for review. No arbitrary prompt queue replay is promised. Restart never implies that arbitrary in-flight GPU state was preserved.

See [validation and promotion](docs/VALIDATION.md). The package does not guarantee thermal safety or universal algorithm/framework compatibility.

## License

MIT.
