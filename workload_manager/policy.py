"""Sample-clock driven predictive thermal controller (no framework imports)."""
import math
from collections import deque
import copy

LEVELS = {-4:'emergency',-3:'critical',-2:'elevated_caution',-1:'conservative',0:'normal',1:'aggressive',2:'extreme'}
MODES = ('sustained','burst','adaptive')

PROFILE = {
    "cpu": [45, 68, 77, 85],
    "gpu": [42, 70, 77, 85],
    "ram": [48, 64, 70, 80],
    "nvme": [45, 60, 67, 75],
}
# Each row: idle, resume, soft guard, hard ceiling in Celsius.
def validate(c):
    if not isinstance(c,dict):raise ValueError("Configuration must be an object")
    allowed={"limits","sample_s","lease_s","window_s","minimum_pause_s","stall_s","recovery_timeout_s","ignored_alarm","level","mode","phase_budgets"}
    if set(c)-allowed:raise ValueError("Unknown configuration keys: "+str(sorted(set(c)-allowed)))
    if c.get("ignored_alarm","high_only")!="high_only":raise ValueError("Critical alarms cannot be ignored")
    if c.get("level","normal") not in ("conservative","normal","aggressive","extreme"):raise ValueError("Invalid requested scheduling level")
    if c.get("mode","sustained") not in MODES:raise ValueError("Invalid workload mode")
    from .progress import PHASE_BUDGETS
    budgets=c.get("phase_budgets",{})
    if not isinstance(budgets,dict) or any(k not in PHASE_BUDGETS or type(v) not in (int,float) or not math.isfinite(v) or not 1<=v<=600 for k,v in budgets.items()):
        raise ValueError("Invalid bounded phase budget")
    if set(c["limits"]) != set(PROFILE):
        raise ValueError("Require CPU, GPU, RAM and NVMe limits")
    for role, vals in c["limits"].items():
        if len(vals) != 4 or not all(type(v) in (int,float) and math.isfinite(v) for v in vals):
            raise ValueError(f"Invalid limits: {role}")
        if not 0 < vals[0] < vals[1] < vals[2] < vals[3] <= PROFILE[role][3]:
            raise ValueError(f"Limits not ordered or exceed research ceiling: {role}")
    for key, lo, hi in (("sample_s",.1, .5),("lease_s",1,1.5),("window_s",60,600),
                        ("minimum_pause_s",6,600),("stall_s",10,600),("recovery_timeout_s",60,3600)):
        v=c[key]
        if type(v) not in (int,float) or not math.isfinite(v) or not lo<=v<=hi:
            raise ValueError(f"Invalid {key}")
    if c["lease_s"] < 2*c["sample_s"]:
        raise ValueError("Lease must accommodate two samples")
    return c

def example():
    return dict(limits={k:list(v) for k,v in PROFILE.items()}, sample_s=.5,
                lease_s=1.5, window_s=60, minimum_pause_s=6, stall_s=10,
                recovery_timeout_s=3600, ignored_alarm="high_only", level="normal", mode="sustained", phase_budgets={})

class StaleHistory(RuntimeError):
    """A sample interval exceeded the permitted freshness window."""

class Controller:
    def __init__(self,c):
        self.c=validate(copy.deepcopy(c)); self.history=deque(); self.ewma={}
        self.requested=next(k for k,v in LEVELS.items() if v==self.c.get("level","normal"))
        self.effective=self.requested;self.relax_since=None
        self.mode=self.c.get("mode","sustained");self.active_mode="sustained" if self.mode=="adaptive" else self.mode
        self.running=False; self.changed=None; self.idle_since=None; self.resources=deque()
    def invalidate(self,now):
        """Discard incomplete history, without forgetting previously measured heat."""
        self.history.clear();self.resources.clear();self.idle_since=None
        self.running=False;self.changed=now
        self.effective=self.requested;self.relax_since=None
    def observe_work(self,durations):
        if self.mode=="adaptive" and durations:
            recent=durations[-8:]
            # Only measured completed operation durations; candidate rule.
            self.active_mode="burst" if len(recent)>=3 and max(recent)<=5 else "sustained"
    def sample(self,now,t,busy,critical=False,resource=None):
        keys=set(self.c["limits"])
        if set(t)!=keys or any(not math.isfinite(v) or not -20<=v<=150 for v in t.values()) or not 0<=busy<=100:
            raise ValueError("Invalid telemetry")
        prev=self.history[-1] if self.history else None
        if prev and not 0<now-prev[0]<=self.c["lease_s"]:
            raise StaleHistory("Stale sensor history")
        dt=now-prev[0] if prev else 0
        self.ewma={k:(self.ewma[k]+(-math.expm1(-dt/60))*(v-self.ewma[k]) if prev else max(v,self.ewma.get(k,v))) for k,v in t.items()}
        self.history.append((now,dict(t)))
        window=self.c["window_s"]
        while len(self.history)>1 and self.history[1][0]<=now-window:self.history.popleft()
        complete=now-self.history[0][0]>=window
        cpu_max=max(x["cpu"] for _,x in self.history)
        cpu_mean=(sum((b[0]-max(a[0],now-window))*a[1]["cpu"] for a,b in zip(self.history,list(self.history)[1:]))/window if complete else None)
        trend=(t["cpu"]-self.history[0][1]["cpu"])/(now-self.history[0][0]) if len(self.history)>1 else None
        recent=next(((s,v) for s,v in self.history if s>=now-10),self.history[0])
        predict={k:max(v, v+8*max(0,(v-recent[1][k])/(now-recent[0]))+.35*max(0,self.ewma[k]-self.c["limits"][k][1]) if now>recent[0] else v,
                       v+max(0,(v-prev[1][k])/dt) if prev else max(v,self.ewma.get(k,v))) for k,v in t.items()}
        limits=self.c["limits"]
        hard=critical or any(t[k]>=limits[k][3] for k in keys)
        emergency=any(t[k]>=limits[k][3]-3 for k in keys)
        proximity=min(limits[k][2]-predict[k] for k in keys)
        # Candidate pacing margins, not measured hardware limits.
        target=-4 if hard or emergency else -3 if proximity<=0 else min(self.requested,-2 if proximity<=2 else -1 if proximity<=4 else self.requested)
        previous=self.effective
        if target<self.effective:
            self.effective=target;self.relax_since=None
        elif target>self.effective:
            if self.relax_since is None:self.relax_since=now
            elif now-self.relax_since>=10:
                self.effective+=1;self.relax_since=now
        else:self.relax_since=None
        # Default algorithm and limits are unchanged for normal mode.
        # Critical automatically drains; conservative levels add earlier guards.
        margin={-2:2,-1:1}.get(self.effective,0)
        guard=any(predict[k]>=limits[k][2]-margin for k in keys)
        pause_factor={-2:2,-1:1.5,0:1,1:.75,2:.5}.get(self.effective,1)
        pause=max(2,self.c["minimum_pause_s"]*pause_factor)
        # Natural idle may satisfy a discretionary pause; it never waives freshness.
        if self.active_mode=="burst" and busy<=5:pause=min(pause,self.c["minimum_pause_s"])

        cool=all(t[k]<=limits[k][1] and self.ewma[k]<=limits[k][2]-2 for k in keys)
        idle=all(t[k]<=limits[k][0] for k in keys) and busy<=5
        self.idle_since=(now if self.idle_since is None else self.idle_since) if idle else None
        stable=True
        if resource is not None:
            values=tuple(resource[k] for k in ("mem_info_vram_used","mem_info_gtt_used"))
            if not all(math.isfinite(v) and v>=0 for v in values):raise ValueError("Invalid GPU memory")
            self.resources.append((now,values))
            while len(self.resources)>1 and self.resources[1][0]<=now-window:self.resources.popleft()
            stable=all(max(v[i] for _,v in self.resources)-min(v[i] for _,v in self.resources)<=134217728 for i in range(2))
        ready=(stable and complete and idle and self.idle_since is not None and now-self.idle_since>=window and
               cpu_max<=limits["cpu"][0] and cpu_mean<=limits["cpu"][0] and
               self.ewma["cpu"]<=limits["cpu"][0] and trend<=0)
        if self.changed is None:self.changed=now
        if hard or emergency or guard:
            if self.running:self.changed=now
            self.running=False
        elif not self.running and cool and self.effective>-3 and now-self.changed>=pause:
            self.running=True;self.changed=now
        return dict(run=self.running and not hard and not emergency and self.effective>-3,hard=hard,emergency=emergency,
                    requested_level=LEVELS[self.requested],effective_level=LEVELS[self.effective],
                    level_transition=LEVELS[previous]+"->"+LEVELS[self.effective] if previous!=self.effective else None,
                    workload_mode=self.mode,active_mode=self.active_mode,concurrency_cap=1,
                    ready=ready,predicted=predict,ewma=self.ewma,cpu_max=cpu_max,cpu_mean=cpu_mean,trend=trend)
