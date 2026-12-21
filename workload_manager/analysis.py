"""Reproducible descriptive summaries (no GPU or plotting dependency)."""
import json,math
from collections import Counter
from pathlib import Path

def records(path):
    with path.open() as f:
        for line in f:
            if line.strip():yield json.loads(line)

def summarize(root):
    root=Path(root)
    samples=list(records(root/"telemetry.jsonl"))
    operations=list(records(root/"operations.jsonl")) if (root/"operations.jsonl").exists() else []
    metrics={}
    for key in ("cpu","gpu","ram","nvme"):
        vals=[r["temperatures"][key] for r in samples]
        bins=Counter(f"{int(math.floor(x/2)*2)}–{int(math.floor(x/2)*2+2)}" for x in vals)
        metrics[key]=dict(mean_c=sum(vals)/len(vals),max_c=max(vals),histogram_sample_counts=dict(bins)) if vals else {}
    good=[r for r in operations if r["kind"]=="completed"]
    waits=[r["wait_s"] for r in operations if r["kind"]=="start"]
    decisions=[r.get("decision",r) for r in samples]
    elapsed=samples[-1]["monotonic"]-samples[0]["monotonic"] if len(samples)>1 else 0
    busy_s=sum(max(0,b["monotonic"]-a["monotonic"]) for a,b in zip(samples,samples[1:])
               if a.get("resource",{}).get("gpu_busy_percent",0)>5 and 0<b["monotonic"]-a["monotonic"]<=1.5)
    valid=0
    if (root/"valid_output.json").exists():
        receipt=json.loads((root/"valid_output.json").read_text())
        if receipt.get("valid") and receipt.get("validation")=="finite_tensor_and_nonuniform_saved_image":
            valid=receipt.get("images",0)
    modes=Counter(d.get("active_mode","unknown") for d in decisions)
    levels=Counter(d.get("effective_level","unknown") for d in decisions)
    return dict(samples=len(samples),temperatures=metrics,completed_operations=len(good),
                failed_operations=sum(r["kind"]=="failed" for r in operations),
                cumulative_boundary_wait_s=sum(waits),valid_saved_images=valid,
                completed_operations_per_hour=len(good)*3600/elapsed if elapsed else None,
                valid_images_per_hour=valid*3600/elapsed if elapsed else None,
                estimated_gpu_busy_s=busy_s, sample_counts_by_level=dict(levels),sample_counts_by_mode=dict(modes),
                sensor_gaps=sum(bool(d.get("gap")) for d in decisions),
                observation_s=samples[-1]["monotonic"]-samples[0]["monotonic"] if len(samples)>1 else 0,
                note="Sample-count histograms include startup recovery; operations are not image counts.")

def campaign_summary(root):
    root=Path(root);rows=[]
    for p in sorted(root.iterdir()):
        if not p.is_dir() or not (p/"outcome.json").exists():continue
        row=json.loads((p/"outcome.json").read_text())
        if (p/"telemetry.jsonl").exists():
            row["telemetry"]=summarize(p)
        row["attempt"]=p.name;rows.append(row)
    summary=root/"summary.json"
    events=list(records(root/"events.jsonl")) if (root/"events.jsonl").exists() else []
    seconds=events[-1]["monotonic"]-events[0]["monotonic"] if len(events)>1 else 0
    ready=[e for e in events if e["kind"]=="RB004_READY"]
    reuse=sum(e["kind"]=="RB004_REUSED" for e in events)
    images=sum(r.get("telemetry",{}).get("valid_saved_images",0) for r in rows if r.get("outcome")=="COMPLETED")
    return dict(attempts=rows,jobs=json.loads(summary.read_text()) if summary.exists() else [],
                elapsed_event_span_s=seconds,recovery_gate_s=sum(e.get("elapsed_s",0) for e in ready),
                recovery_reuses=reuse,valid_saved_images=images,valid_images_per_elapsed_hour=images*3600/seconds if seconds else None,
                note="Attempt overhead, retries and validation are separate from productive work. Do not compare unlike units.")
