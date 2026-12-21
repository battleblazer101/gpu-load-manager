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
    return dict(samples=len(samples),temperatures=metrics,completed_operations=len(good),
                failed_operations=sum(r["kind"]=="failed" for r in operations),
                cumulative_boundary_wait_s=sum(waits),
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
    return dict(attempts=rows,jobs=json.loads(summary.read_text()) if summary.exists() else [],
                note="Attempt overhead, retries and validation are separate from productive work. Do not compare unlike units.")
