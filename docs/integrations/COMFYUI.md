# ComfyUI integration (optional)

ComfyUI is one consumer of the GPU Load Manager Python package, not a prerequisite or the scope of the project.

Use an existing, working ROCm-enabled PyTorch ComfyUI test environment and a separate test checkout. Clone the repository into that checkout's `custom_nodes/gpu-load-manager` directory. The root custom-node entry point is loaded by ComfyUI; the standalone wheel deliberately does not install custom nodes into an application.

In the existing test environment, install the Python package and validate the local profile, with actual absolute paths substituted:

```bash
/path/to/venv/bin/python -m pip install --no-build-isolation --no-deps /path/to/test-comfyui/custom_nodes/gpu-load-manager
/path/to/venv/bin/python -m workload_manager discover
/path/to/venv/bin/python -m workload_manager example-config /path/to/private/local-config.json
/path/to/venv/bin/python -m workload_manager validate /path/to/private/local-config.json
/path/to/venv/bin/python -u -X faulthandler -m workload_manager run --config /path/to/private/local-config.json --cwd /path/to/test-comfyui --results /path/to/private/results --output-dir /path/to/test-comfyui/output -- /path/to/venv/bin/python -u -X faulthandler /path/to/test-comfyui/main.py --listen 127.0.0.1 --port 8189
```

If the environment is managed by uv, use the existing uv-managed Python to install with `uv pip install --python /path/to/venv/bin/python --no-deps /path/to/test-comfyui/custom_nodes/gpu-load-manager`. Build requirements may need to be available to the installer; the runtime package has no third-party dependency.

Open the test server, add **GPU Load Manager (ROCm)** after the model loader and other model patches, and connect its MODEL output to the sampler. Check that all relevant denoiser calls use this MODEL. Compare fixed-seed workflows under the supervisor with and without the node, holding model, prompt, steps, resolution and batch size constant.

Only denoiser calls passing through the node are paced. The supervisor still checks ceilings for the entire application process group. Model loading, text encoding, VAE, other custom nodes and unrelated applications are not paced. A normal pause preserves the model context; an emergency terminates the supervised process. A reset invalidates GPU contexts and may disrupt other services. Finite API workflow replay is available in campaign mode (below). No transparent interactive queue replay or production-service changes are made.

This integration has been mocked in local tests, but is not yet validated on actual ComfyUI/ROCm hardware.


## Finite workflow recovery (candidate)
Export a known-good workflow in API format with a fixed seed, the GLM MODEL
node connected to the sampler, and **GPU Load Manager - Validate Image**
between decoded IMAGE and SaveImage. Keep the same input file for all retries.
Use a campaign job whose command is
`["/home/user/venvs/py312_comfyui/bin/python","-m","workload_manager.comfy_job","--prompt","/absolute/workflow_api.json","--","--lowvram","--disable-pinned-memory","--cpu-vae"]`.
Set cwd to the test ComfyUI checkout, framework to torch, inputs to the
workflow path, and timeout_s to the bounded whole-job duration. This adapter
launches a private loopback test server for each attempt, submits the workflow
and verifies API success; it does not resume sampling mid-image. The normal
research 10-second operation progress deadline can be too short for long
denoiser calls. Do not increase thermal ceilings or ignore pause timeouts
to compensate; smaller bounded operations are required for reliable pacing.
No hardware validation of this finite adapter has yet been performed.
