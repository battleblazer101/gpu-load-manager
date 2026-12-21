# ComfyUI integration — development validation update

**Date:** 21 December 2026  
**Status:** Research preview; reference-hardware validation in progress  
**Candidate:** GLM v0.2.0, Session 007 recovery development branch

GPU Load Manager (GLM) is a general-purpose Python workload and data manager. ComfyUI provides a useful additional application-level test because it combines model loading, memory movement, long-running inference and output generation. It is not the package's sole target.

## Reference system

- AMD Ryzen 7 7735HS / Radeon 680M integrated GPU, Kubuntu 26.04 (Ubuntu 26.04 base)
- Ubuntu distribution-packaged ROCm 7.1.x host stack, not a custom ROCm installation
- PyTorch 2.13.0+rocm7.1 (with its bundled ROCm libraries), HIP 7.1.52802, local gfx1030 compatibility override
- The separate TensorFlow ROCm 7.2.3 environment was not used for this ComfyUI campaign
- Separate test and production ComfyUI installations; production configuration was not changed by the test campaign
- DreamShaper 8 / GSL Starter 1.1 workflow, 512 × 512 pixels, 20 sampling steps

These observations are specific to this research system, not a general ROCm or ComfyUI compatibility guarantee.

## What was observed

| Check | Result |
| --- | --- |
| Standalone DEEP-B target validation | Passed: 1,848 steps, 14,785,536 useful units in a 60.012-second observation. An intentionally injected nonfinite parameter at step 10 was detected, rechecked and rolled back to step 8; execution completed. |
| Managed ComfyUI campaign | Three attempts: two detected nonfinite denoiser outputs and one compute stall; no valid image produced. |
| Recovery controls in the managed campaign | Five arithmetic probes passed, three planned GPU resets were verified and all three workload process groups were released. |
| Production ComfyUI before reboot | A previously working workflow produced a black image outside the managed test. |
| Production ComfyUI after reboot | Two previously working workflows generated visibly valid images; GSL Starter 1.1 completed in under one minute (operator-reported timing). |

The managed candidate detected and contained failures rather than accepting invalid output as successful work. It did not yet demonstrate reliable image generation. None of the three managed attempts reached a hard thermal ceiling or triggered a thermal emergency; peak CPU and GPU temperatures across these attempts were approximately 62.5°C and 51°C, respectively.

The successful post-reboot production runs are evidence that useful GPU inference remained available. They are consistent with a transient degraded runtime, driver or wider system state, but do not identify its cause or constitute exhaustive hardware testing. They also show that a successful GPU reset and arithmetic check alone are not sufficient to establish application-level numerical correctness.

The reported production timing is a practical reference, not a controlled performance comparison: the test and production installations, runtime flags, seeds and system state have not been independently matched.

## Recovery overhead

The managed campaign occupied approximately 26 minutes 12 seconds. Of that elapsed time:

| Activity | Approximate duration | Share |
| --- | ---: | ---: |
| 21 recovery gates | 22 min 30 s | 85.9% |
| Three application worker lifetimes (including startup) | 2 min 39 s | 10.1% |
| Other campaign activity | 1 min 3 s | 4.0% |

These measurements describe this unsuccessful campaign, not normal inference throughput. They identify redundant recovery waits as an optimization opportunity. Safety gates should remain in effect, while valid continuous sensor history should be reused where appropriate instead of automatically restarting an already satisfied cooldown.

## Development priorities for v0.3.0

- Preserve Session 007 recovery, bounded cancellation, watchdog protection, hard ceilings and numerical validation.
- Make admission and operation tracking thread-safe; prevent an idle report from one operation from masking another active operation.
- Retain continuous RB004 recovery history across compatible phases, and invalidate it after a genuine gap or state change.
- Introduce phase-aware progress and stall detection for model loading, inference and output writing.
- Provide configurable scheduling profiles and workload modes within independently enforced safety limits.
- Validate both device-level arithmetic and representative application output during recovery. Suspend and request operator review when repeated faults survive verified recovery; consider a controlled reboot as an operator decision, not an automatic action.
- Compare native and managed runs under matched workflow, seed, model, precision and runtime settings. Report valid output per elapsed time, recovery overhead and instrumentation cost.

These are planned changes, not claims about the current release. The objective is to protect both computation and useful output without unnecessarily restricting throughput.

## Validation boundary

The standalone target check demonstrates a specific numerical-recovery path on the reference GPU. The production baseline demonstrates successful image generation after a reboot. The managed ComfyUI integration still requires an end-to-end valid-output and performance comparison. No production-readiness claim, generalized hardware compatibility claim or v0.3.0 release is made here.

Only summarized experimental observations are published in this update; raw system logs, private prompts, local identifiers and generated images are not included.
