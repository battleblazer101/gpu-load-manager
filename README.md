# GPU Load Manager

A Linux AMD GPU workload control and data-management toolkit. It derives its first policy from controlled GPU experiments with predictive pacing, thermal memory, and bounded process recovery. It is not a driver, kernel scheduler, multi-GPU distributor or a replacement for application-specific training/checkpoint code.

**Version 0.1.0 — integration preview.** The core and mocked adapter have passed local tests; real ComfyUI/ROCm validation is still required. Use a separate test installation first.

## Components

- Application-independent controller: short-lived execution permits, rolling CPU history, thermal prediction and hysteresis.
- External supervisor: startup recovery, hard/controlled emergency thresholds, process-group shutdown, independent heartbeat watchdog.
- Data management: run outcome, per-operation receipts, thermal and memory telemetry, changed output-file inventory, and a generic application checkpoint receipt API.
- ComfyUI adapter: opt-in MODEL node, permitting one completed denoiser forward at a time. No modification to weights, sampler, prompts, steps or batch size.

See [architecture and policy](docs/ARCHITECTURE.md) and [validation](docs/VALIDATION.md).

## Installation (test ComfyUI)

Requires Linux, Python 3.12+, an existing working ROCm PyTorch environment, one AMD DRM GPU and CPU/GPU/RAM/NVMe sensors. No system Python, root installation, pip dependency changes or runtime reconfiguration required.

Clone into the test ComfyUI checkout's `custom_nodes/gpu-load-manager` folder. Run the following commands from that folder using the **existing ComfyUI venv**. Substitute actual absolute paths for the examples.

```bash
/path/to/venv/bin/python -m unittest discover -s tests -v
/path/to/venv/bin/python -m workload_manager discover
/path/to/venv/bin/python -m workload_manager example-config local-config.json
/path/to/venv/bin/python -m workload_manager validate local-config.json
/path/to/venv/bin/python -u -X faulthandler -m workload_manager run --config local-config.json --cwd /path/to/test-comfyui --results /path/to/private/results --output-dir /path/to/test-comfyui/output -- /path/to/venv/bin/python -u -X faulthandler /path/to/test-comfyui/main.py --listen 127.0.0.1 --port 8189
```

Review the generated limits and discovered sensors **before** launching. The profile reproduces a particular AMD iGPU experiment; it is not a universal thermal recommendation. The application must have sole compute use of the GPU. Keep graphical performance monitors closed and use a terminal log or tmux.

Open the test server, add **GPU Load Manager (ROCm)** after the model loader (and other model patches) and connect its MODEL output to the sampler. Check all paths that invoke a denoiser use the managed MODEL. Run a small unchanged workflow first. Then compare against the same workflow without the node (under the supervisor), keeping seed, model, prompt, steps and resolution identical.

The supervisor checks ceilings for the entire child process, but only calls passing through the node are paced. Model loading, text encoding, VAE, other custom nodes and unrelated applications are not paced. A normal thermal pause holds model state in memory; an emergency stops the whole supervised process. ComfyUI queue and output ownership remain with ComfyUI. No automatic GPU reset or replay in this preview: a device reset can invalidate all contexts and disrupt desktop or production services.

After the run, summarize local telemetry with `/path/to/venv/bin/python -m workload_manager analyze /path/to/private/run`. Histograms use 2°C bins and count samples, not time-weighted durations.

## Data API

The adapter writes operation start/completion/failure receipts. Other applications can use `workload_manager.adapter.Boundary` with a framework-specific synchronization function. After a checkpoint has been written and committed by the application, register it through:

```python
from workload_manager.state import checkpoint
receipt = checkpoint("private-run/events.jsonl", "job-id", 1000, "weights.bin")
```

The receipt records the file's size and SHA-256. The caller owns checkpoint verification and restoration. No prompts, image contents, model weights, dataset, host inventories or raw private research logs are included in this repository.

## Recovery and production

After emergency shutdown, inspect the outcome and system GPU logs, verify the process group is released, and run a fresh GPU validation before starting another supervised run. Use device resets only with exclusive ownership and an independently reviewed reset/revalidation procedure. A fresh startup must pass the full recovery gate again. Never restart an interrupted generation automatically: a partial image or cached state is not a committed checkpoint.

The production service is outside this release's installation scope. See [validation](docs/VALIDATION.md) for the promotion gate.
