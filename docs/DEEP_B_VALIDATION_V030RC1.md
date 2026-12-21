# DEEP-B target validation — GLM 0.3.0rc1

**Date:** 21 December 2026  
**Status:** Passed on reference hardware for this specific workload; ComfyUI and broader runtime acceptance remain open.

## Evidence and scope

Two completed DEEP-B campaigns in the operator-supplied validation archive were compared: the v0.2.0 baseline and v0.3.0rc1 (code commit `34622301535855fed7f2827edb143908383b4892`). The archive also contains an earlier interrupted journal-startup attempt, excluded from the completed-run comparison. ZIP integrity passed and all 22 recorded candidate package-source SHA-256 digests matched the tested source files. The archive itself remains private.

Reference system: Radeon 680M, Kubuntu 26.04, Linux 7.0.0-48-generic (candidate runtime record), Python 3.12.14, PyTorch 2.13.0+rocm7.1, HIP 7.1.52802. Both runs reported GPU device `cuda:0` and the PyTorch-bundled HIP library, and identical DS001 input hashes. Both used the same thermal limits and a 60-second observation, with Normal/sustained settings for the candidate. A single injected nonfinite parameter incident was introduced in each.

## Results

| Measure | v0.2.0 | v0.3.0rc1 |
| --- | ---: | ---: |
| Campaign event span, first recovery start to final readiness/end | 617.806 s | 399.712 s |
| Sum of RB004 gate durations | 531.655 s | 303.184 s |
| Training observation | 60.012 s | 60.003 s |
| Completed steps | 1,848 | 1,833 |
| Useful work units | 14,785,536 | 14,664,576 |
| Useful work per elapsed campaign hour (extrapolated) | 86.16 million | 132.08 million |
| Injected nonfinite incidents | 1 | 1 |
| Successful rollback | 1 | 1 |
| Discarded units | 8,192 | 8,192 |
| Peak CPU during workload | 66.50°C | 69.50°C |
| Peak GPU during workload | 55.0°C | 59.0°C |
| Peak RAM during workload | 41.75°C | 45.0°C |
| Peak NVMe during workload | 35.85°C | 37.85°C |
| Hard or emergency thermal trips | 0 | 0 |
| Recorded sensor gaps | 0 | 0 |
| Outcome | Completed | Completed |

Candidate campaign event span decreased by **35.3%** (218.094 s), gate time by **43.0%** (228.472 s), and useful work per elapsed campaign hour increased by **53.3%**. The useful work completed within the observation itself was 0.82% lower; the improvement was primarily in avoided recovery overhead, not accelerated GPU arithmetic. The measured gate duration includes checking and waiting, and the event span excludes any setup preceding the first recovery event. These are single-run descriptive comparisons, not a statistical estimate or a measurement of instrumentation overhead.

Five explicit RB004 reuse events were recorded. Four substantive waits remained (initial, post-reset, post-probe and final release), with an additional brief readiness recheck. The verified reset invalidated history as designed. Both arithmetic probes passed, both campaigns recorded only the expected planned reset evidence, and both workers ended with verified process release and an idle operation receipt.

Each injected incident was detected at step 10. Three finite rechecks failed, independent in-context GPU arithmetic passed, and verified rollback restored step 8. Both workloads completed without a restart; the final metrics were finite. The candidate's higher observed peak temperatures remained within the unchanged policy; identical thermal performance is not claimed.

## Acceptance boundary

This validates the candidate's specific DEEP-B numerical-recovery path, startup/reset checks and RB004 readiness reuse on the reference system. The candidate has also passed 53 local and operator-reported target regression tests. It does not validate TensorFlow for this candidate, broader GPU compatibility, extreme profiles, concurrent GPU operations or ComfyUI end-to-end output. The next acceptance step is a matched native and managed ComfyUI reference workflow using the retained ComfyUI revision `b7ba504e`, with valid output and full elapsed time measured.

No raw system logs, private prompts, datasets, or images are included in this report.
