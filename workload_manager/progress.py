"""Bounded phase and operation progress; heartbeat is not work progress."""
import math
import time
from pathlib import Path
from .state import write, read, event
from .registry import admission_lock

PHASE_BUDGETS = dict(startup=300, loading=180, offloading=180,
                     computing=120, synchronization=120, decoding=180,
                     output_validation=60, teardown=30, waiting=300,
                     idle=600)

def report_phase(root, phase):
    """Report a real phase transition. Repeated reports never renew a budget."""
    if phase not in PHASE_BUDGETS:
        raise ValueError("Unknown workload phase")
    root=Path(root)
    with admission_lock(root):
        previous=read(root/"phase.json") or {}
        if previous.get("phase")==phase:return
        stamp=time.monotonic()
        write(root/"phase.json",dict(schema=3,phase=phase,monotonic=stamp))
        event(root/"phases.jsonl","phase",phase=phase)


class Progress:
    def __init__(self,c,started,timeout):
        self.c=c;self.started=started;self.timeout=timeout
        self.last_phase=None;self.phase_since=started
        self.last_progress=started;self.last_count=0;self.blocked_since=None

    def check(self,now,op,phase,permit,*,probe=False):
        if now-self.started>=self.timeout:return "WORKER_TIMEOUT"
        if probe:return None
        if op.get("state")=="uncertain":return "UNCERTAIN_COMPLETION"
        active=op.get("active",{})
        if active:
            # Already-admitted work may drain after soft revocation. Never
            # renew its deadline with lease, phase or heartbeat changes.
            budget=self.c["stall_s"]
            if phase and phase.get("phase") in ("computing","synchronization"):
                budget=self.c.get("phase_budgets",{}).get("computing",budget)
            if any(now-o["started"]>=budget for o in active.values()):return "COMPUTE_STALL"
            return None
        if op.get("state")=="running": # legacy receipts, for migration only
            if now-op["monotonic"]>=self.c["stall_s"]:return "COMPUTE_STALL"
            return None
        if not permit or op.get("state")=="waiting":
            self.blocked_since=now
            return None  # overall deadline still applies
        if self.blocked_since is not None:
            self.phase_since=max(self.phase_since,self.blocked_since)
            self.last_progress=max(self.last_progress,self.blocked_since)
            self.blocked_since=None
        count=op.get("completed_count",0)
        if count>self.last_count:
            self.last_count=count;self.last_progress=now
        if phase:
            name=phase.get("phase");stamp=phase.get("monotonic")
            if name not in PHASE_BUDGETS or type(stamp) not in (int,float) or not math.isfinite(stamp) or not self.started<=stamp<=now:
                return "UNVERIFIED_PHASE"
            if self.last_phase!=name:
                self.last_phase=name;self.phase_since=stamp
            budget=self.c.get("phase_budgets",{}).get(name,PHASE_BUDGETS[name])
            if now-max(self.phase_since,self.last_progress)>=budget:return "COMPUTE_STALL"
        elif not op and now-self.started>=PHASE_BUDGETS["startup"]:
            return "COMPUTE_STALL"
        elif op and now-self.last_progress>=self.c["stall_s"]:
            return "COMPUTE_STALL"
        return None
