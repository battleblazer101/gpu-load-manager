"""Session 007 recovery lifecycle for arbitrary finite, serial GPU jobs."""
import errno,fcntl,json,os,re,signal,subprocess,sys,time,uuid
from pathlib import Path
from .state import event,write,read
import hashlib
from .sampling import Sampling
from .supervisor import lease,stop_group
from .runtime import activated,clean_environment
from .kernel import KernelMonitor
from .recovery import source4_state

MAX_RETRIES=5
RETRYABLE={"HARD_CEILING","CONTROLLED_EMERGENCY","COMPUTE_STALL","PAUSE_ACK_TIMEOUT","WORKER_TIMEOUT","APPLICATION_ERROR"}
def boot_id():
    return Path("/proc/sys/kernel/random/boot_id").read_text().strip()

def validate_jobs(jobs):
    if not isinstance(jobs,list) or not jobs:raise ValueError("Nonempty jobs list required")
    ids=set()
    for j in jobs:
        if not re.fullmatch(r"[a-zA-Z0-9_-]+",j["id"]) or j["id"] in ids:raise ValueError("Invalid/duplicate job ID")
        ids.add(j["id"])
        if j["framework"] not in ("torch","tensorflow"):raise ValueError("Unknown framework")
        cmd=j["command"]
        if not isinstance(cmd,list) or not cmd or not all(isinstance(s,str) and s for s in cmd):raise ValueError("Invalid command")
        activated(cmd)
        if not Path(j["cwd"]).is_dir():raise ValueError("Invalid cwd")
        if type(j["timeout_s"]) not in (int,float) or not 1<=j["timeout_s"]<=86400:raise ValueError("Invalid job timeout")
        if not isinstance(j.get("inputs",[]),list) or any(not Path(p).is_file() or not Path(p).is_absolute() for p in j.get("inputs",[])):raise ValueError("Inputs must be existing absolute file paths")
        if j.get("cooperative",True) is not True:raise ValueError("Campaign requires cooperative operation receipts")
    return jobs

def source5_complete(messages,bdf):
    prefix="amdgpu "+bdf+": "
    begin=re.escape(prefix)+r"GPU reset begin!\. Source:\s*5\s*$"
    done=re.escape(prefix)+r"GPU reset\(\d+\) succeeded!\s*$"
    expected=[begin,re.escape(prefix+"GPU reset succeeded, trying to resume")+r"$",done]
    if len(messages)==4:expected.append(re.escape(prefix+"[drm] device wedged, but recovered through reset")+r"$")
    if len(messages)>4 or any(not re.fullmatch(p,m) for p,m in zip(expected,messages)):raise RuntimeError("Unexpected planned reset evidence: "+str(messages))
    return len(messages)>=3

def retry_decision(outcome,thermal_retries,numerical_restarted):
    if outcome=="COMPLETED":return "complete"
    if outcome=="NUMERICAL_FAILURE":return "exhausted" if numerical_restarted else "numerical"
    if outcome in RETRYABLE:return "exhausted" if thermal_retries>=MAX_RETRIES else "thermal"
    return "suspend"

class Campaign:
    def __init__(self,c,sensors,root,monitor, *, clock=time.monotonic,sleep=time.sleep):
        self.c=c;self.sensors=sensors;self.root=Path(root);self.monitor=monitor
        self.clock=clock;self.sleep=sleep;self.seen=0;self.base=None
        self.sampler=Sampling(c,sensors,clock);self.last_sudo=-float("inf")
        self.bdf=sensors.gpu.name
        if not re.fullmatch(r"[0-9a-f]{4}:[0-9a-f]{2}:[0-9a-f]{2}\.[0-7]",self.bdf):raise RuntimeError("Unverified GPU PCI identity")
    def log(self,kind,**kw):
        event(self.root/"events.jsonl",kind,**kw);print(kind,kw,flush=True)
    def faults(self):
        return [r["MESSAGE"] for r in self.monitor.poll()[self.seen:]]
    def healthy(self):
        messages=self.faults()
        if messages:raise RuntimeError("Unexpected GPU driver event: "+str(messages))
    def refresh(self):
        if self.clock()-self.last_sudo>=30:
            subprocess.run(["/usr/bin/sudo","-n","-v"],check=True,timeout=5)
            self.last_sudo=self.clock()
    def sample(self,root,phase):
        d=self.sampler.sample()
        if "temperatures" in d:event(root/"telemetry.jsonl","sample",phase=phase,**d)
        if d["gap"]:self.log("SENSOR_GAP",phase=phase,reason=d["gap"])
        return d
    def new_window(self):
        # Preserve peak EWMA across release, reset and process replacement.
        self.sampler.controller.invalidate(self.clock())
        self.sampler.last_valid=None;self.sampler.gap_started=None;self.sampler.last_gap=None
    def released(self,r):
        return bool(r and r["gpu_busy_percent"]<=5 and (self.base is None or all(
            r[k]<=self.base[k]+134217728 for k in ("mem_info_vram_used","mem_info_gtt_used"))))
    def recover(self,label,allow_hot=False,deadline=None):
        self.new_window();deadline=deadline if deadline is not None else self.clock()+self.c["recovery_timeout_s"];report=0
        self.log("RB004_RECOVERY_START",phase=label)
        while self.clock()<deadline:
            self.healthy();self.refresh();d=self.sample(self.root,label)
            if d.get("critical") or (d["hard"] and not allow_hot):raise RuntimeError("Ceiling during recovery")
            if d["ready"] and self.released(d.get("resource")):
                if self.base is None:self.base=dict(d["resource"])
                self.log("RB004_READY",phase=label,temperatures=d["temperatures"],resource=d["resource"])
                return
            if self.clock()>=report:
                self.log("RB004_WAIT",phase=label,temperatures=d.get("temperatures"),ewma=d.get("ewma"))
                report=self.clock()+30
            self.sleep(self.c["sample_s"])
        raise RuntimeError("RECOVERY_TIMEOUT")
    def gate(self):
        deadline=self.clock()+self.c["recovery_timeout_s"]
        while self.clock()<deadline:
            self.healthy()
            if self.sampler.last_valid is None or self.clock()-self.sampler.last_valid>self.c["lease_s"]:
                self.recover("prelaunch_regate",deadline=deadline)
            d=self.sample(self.root,"prelaunch")
            if d["ready"] and self.released(d.get("resource")):return
            self.recover("prelaunch_regate",deadline=deadline)
        raise RuntimeError("Recovery envelope changed before launch")
    def settle(self,busy=False):
        start=self.clock();quiet=start;prev=[]
        while self.clock()-start<30:
            messages=self.faults();state=source4_state(messages)
            # Do not accept faults for a different GPU.
            if any(re.search(r"amdgpu [0-9a-f]{4}:",m) and self.bdf not in m for m in messages):raise RuntimeError("Wrong GPU fault")
            if messages!=prev:prev=messages;quiet=self.clock()
            try:
                t,r,critical,_,_=self.sensors.read()
                if critical:raise RuntimeError("CRITICAL_ALARM")
                ok=self.released(r)
            except OSError as e:
                if e.errno!=errno.EBUSY:raise
                busy=True;quiet=self.clock();ok=False
            if ok and self.clock()-quiet>=3 and (state=="COMPLETE" or state=="NONE" and not busy):
                self.seen+=len(messages);self.log("STOP_SETTLE_PASS",source4=state=="COMPLETE",messages=messages);return
            self.sleep(.5)
        raise RuntimeError("STOP_SETTLE_TIMEOUT")
    def reset(self):
        self.recover("before_reset",allow_hot=True);self.refresh();self.gate()
        # Verify the actual runtime index against sysfs PCI identity.
        bus=subprocess.run(["/usr/bin/rocm-smi","--showbus"],capture_output=True,text=True,check=True,timeout=10)
        matches=re.findall(r"GPU\[(\d+)\]\s*:\s*PCI Bus:\s*([0-9a-fA-F:.]+)",bus.stdout)
        if len(matches)!=1 or matches[0][1].lower()!=self.bdf:raise RuntimeError("GPU index/PCI binding mismatch")
        self.gate()
        self.log("GPU_RESET_START",bdf=self.bdf)
        p=subprocess.run(["/usr/bin/sudo","-n","/usr/bin/rocm-smi","-d",matches[0][0],"--gpureset"],capture_output=True,text=True,timeout=30)
        (self.root/("reset-"+uuid.uuid4().hex+".log")).write_text(p.stdout+p.stderr)
        if p.returncode or "Successfully reset GPU" not in p.stdout:raise RuntimeError("GPU reset command failed")
        deadline=self.clock()+15;quiet=None;prev=[]
        while self.clock()<deadline:
            msgs=self.faults();complete=source5_complete(msgs,self.bdf)
            if msgs!=prev:quiet=self.clock();prev=msgs
            if complete and quiet is not None and self.clock()-quiet>=3:
                self.seen+=len(msgs);self.log("GPU_RESET_PASS",messages=msgs);break
            self.sleep(.5)
        else:raise RuntimeError("Incomplete planned reset evidence")
        # No GPU dispatch before re-discovery, fresh RB004 and validation.
        self.sensors=type(self.sensors)();self.sampler.sensors=self.sensors
        if self.sensors.gpu.name!=self.bdf:raise RuntimeError("GPU binding changed")
        self.recover("after_reset")
    def execute(self,job,d,probe=False):
        for path,digest in job.get("input_hashes",{}).items():
            with Path(path).open("rb") as f:
                if hashlib.file_digest(f,"sha256").hexdigest()!=digest:raise RuntimeError("Job input changed: "+path)
        d.mkdir(mode=0o700);self.gate();self.log("WORKER_START",job=job["id"],probe=probe)
        command=[job["command"][0],"-m","workload_manager.probe",job["framework"]] if probe else job["command"]
        env=clean_environment();env.update(GPU_LOAD_MANAGER_RUN=str(d),GPU_LOAD_MANAGER_JOB=job["id"])
        child=guard=None;writer=None;reason=None;outcome="SUSPENDED";trigger=None;drain=None;released=False
        from .data import inventory,record_outputs
        output=job.get("output_dir");before=inventory(output) if output else None
        started=self.clock();last_progress=started;pause=None;seen_receipt=False;last_permit=False;cleanup_busy=False
        try:
            lease(d,False,0)
            with (d/"worker.log").open("w",buffering=1) as log:
                child=subprocess.Popen(activated(command),cwd=job["cwd"],env=env,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
                r,writer=os.pipe()
                try:guard=subprocess.Popen([sys.executable,"-m","workload_manager","_guardian",str(d),str(child.pid),str(r)],pass_fds=(r,),start_new_session=True)
                finally:os.close(r)
                while child.poll() is None:
                    if guard.poll() is not None or (d/"watchdog_stop.json").exists():raise RuntimeError("WATCHDOG_TRIP")
                    now=self.clock()
                    self.refresh()
                    faults=self.faults()
                    if faults:
                        if drain is None:raise RuntimeError("Unexpected GPU driver event: "+str(faults))
                        source4_state(faults)
                        break
                    try:s=self.sample(d,"probe" if probe else "workload")
                    except (OSError,RuntimeError) as ex:
                        if drain is None or not (isinstance(ex,OSError) and ex.errno==errno.EBUSY or isinstance(ex,RuntimeError) and str(ex).startswith(("Sensor unavailable","Sensor gap recovery","Sensor sampling exceeded","Sensor read exceeded"))):raise
                        cleanup_busy=True;self.log("RECOVERY_OBSERVATION_DEFERRED",reason=str(ex))
                        break
                    now=self.clock();op=read(d/"operation.json") or {}
                    if op.get("state") in ("waiting","running","idle"):
                        seen_receipt=True
                        stamp=op.get("last_completed_monotonic")
                        if type(stamp) in (float,int) and started<=stamp<=now:last_progress=max(last_progress,stamp)
                    permit=s["run"] and drain is None
                    if permit and not last_permit:last_progress=max(last_progress,now)
                    if s.get("critical"):raise RuntimeError("CRITICAL_ALARM")
                    if s["hard"]:
                        trigger="HARD_CEILING";break
                    if drain is None:
                        if s["emergency"]:trigger="CONTROLLED_EMERGENCY"
                        elif now-started>=(60 if probe else job["timeout_s"]):trigger="WORKER_TIMEOUT"
                        elif not probe and not seen_receipt and now-started>=300:trigger="COMPUTE_STALL"
                        elif not probe and seen_receipt and permit and now-last_progress>=self.c["stall_s"]:trigger="COMPUTE_STALL"
                        if not permit and op.get("state")=="running":
                            if pause is None:pause=now
                            if not probe and now-pause>=2:trigger=trigger or "PAUSE_ACK_TIMEOUT"
                        else:pause=None
                        if trigger:
                            drain=now;write(d/"abort.json",dict(kind=trigger,monotonic=now));self.log("CONTROLLED_ABORT_REQUEST",reason=trigger)
                    lease(d,permit and not trigger,self.c["lease_s"],s["sample_started"])
                    if drain is not None and now-drain>=2:break
                    last_permit=permit
                    self.sleep(self.c["sample_s"])
                if trigger:outcome=trigger
                elif child.returncode==0 and (probe or seen_receipt or (read(d/"operation.json") or {}).get("last_completed_monotonic")):
                    final=read(d/"operation.json") or {}
                    if not probe and not final.get("last_completed_monotonic"):outcome="UNVERIFIED_WORK"
                    else:outcome="COMPLETED"
                elif child.returncode==76:
                    n=read(d/"numerical_failure.json") or {}
                    stamp=n.get("monotonic")
                    if n.get("kind")=="NONFINITE" and n.get("device")==("cuda:0" if job["framework"]=="torch" else "/GPU:0") and type(stamp) in (int,float) and started<=stamp<=self.clock() and type(n.get("step")) is int and n["step"]>0 and isinstance(n.get("invalid"),list) and n["invalid"] and all(isinstance(x,str) for x in n["invalid"]) and isinstance(n.get("stage"),str):
                        outcome="NUMERICAL_FAILURE"
                    else:outcome="UNVERIFIED_NUMERICAL"
                elif child.returncode==0:outcome="UNVERIFIED_WORK"
                else:outcome="APPLICATION_ERROR"
        finally:
            lease(d,False,0)
            if child is not None:
                try:stop_group(child.pid,grace=.5);child.wait(timeout=15);released=True
                finally:
                    if writer is not None:
                        try:
                            if released:os.write(writer,b"X")
                        except BrokenPipeError:pass
                        finally:os.close(writer)
                    if guard is not None:guard.wait(timeout=20)
            write(d/"outcome.json",dict(outcome=outcome,trigger=trigger,released=released,returncode=child.poll() if child else None,elapsed_s=self.clock()-started))
        if output:record_outputs(d/"outputs.json",before,inventory(output))
        if not released or (d/"watchdog_stop.json").exists():raise RuntimeError("UNVERIFIED_WORKER_RELEASE")
        if outcome in RETRYABLE:self.settle(cleanup_busy)
        else:self.healthy()
        if probe:
            if outcome!="COMPLETED" or '"GPU_VALIDATION_PASS": true' not in (d/"worker.log").read_text():raise RuntimeError("GPU_VALIDATION_FAILED")
        return outcome
    def validate_gpu(self,job):
        self.recover("before_validation")
        self.execute(job,self.root/("probe-"+uuid.uuid4().hex),True)
        self.recover("after_validation")
    def planned_reset(self,job):
        self.reset();self.validate_gpu(job)
    def run(self,jobs):
        summary=[]
        for job in jobs:
            self.planned_reset(job)
            thermal=0;numerical=False;attempt=0
            while True:
                attempt+=1;self.recover("before_workload")
                outcome=self.execute(job,self.root/(job["id"]+f"-A{attempt:02d}"))
                action=retry_decision(outcome,thermal,numerical)
                if action=="suspend":raise RuntimeError("Unapproved outcome: "+outcome)
                if action=="complete":
                    self.recover("final_release");break
                if outcome=="NUMERICAL_FAILURE":
                    self.validate_gpu(job)
                    if action=="numerical":
                        self.planned_reset(job);numerical=True;continue
                else:
                    self.planned_reset(job)
                    if action=="thermal":thermal+=1;continue
                if action=="exhausted":outcome="NUMERICAL_FAILURE" if outcome=="NUMERICAL_FAILURE" else "RETRY_LIMIT_EXCEEDED";break
            summary.append(dict(id=job["id"],outcome=outcome,attempts=attempt))
            write(self.root/"summary.json",summary)
        return summary

def run_campaign(config,sensors,jobs,base, *, confirm=False,rearm=False):
    if not confirm:raise RuntimeError("Explicit exclusive GPU reset confirmation is required")
    base=Path(base).resolve();base.mkdir(mode=0o700,parents=True,exist_ok=True)
    fd=os.open(Path("/tmp")/f"gpu-load-manager-{os.getuid()}.lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"w") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        marker=base/".interlock.json"
        if marker.exists() and not rearm:raise RuntimeError("Persistent interlock; review evidence and explicitly rearm")
        jobs=validate_jobs(jobs)
        for job in jobs:
            hashes={}
            for path in job.get("inputs",[]):
                with Path(path).open("rb") as f:hashes[path]=hashlib.file_digest(f,"sha256").hexdigest()
            job["input_hashes"]=hashes
        subprocess.run(["/usr/bin/sudo","-v"],check=True)
        root=base/("campaign-"+uuid.uuid4().hex);root.mkdir(mode=0o700)
        print("Campaign directory:",root,flush=True)
        write(root/"policy.json",config);write(root/"jobs.json",jobs)
        # Set before the first reset, including process crashes. Boot ID is evidence only.
        if marker.exists():write(root/"prior_interlock.json",read(marker))
        write(marker,dict(reason="CAMPAIGN_IN_PROGRESS",run=str(root),boot_id=boot_id()))
        mon=None;handlers={}
        def interrupted(sig,frame):raise KeyboardInterrupt(f"signal {sig}")
        for sig in (signal.SIGINT,signal.SIGTERM):handlers[sig]=signal.signal(sig,interrupted)
        try:
            mon=KernelMonitor(root);camp=Campaign(config,sensors,root,mon)
            rows=camp.run(jobs)
            camp.healthy()
            write(root/"outcome.json",dict(status="COMPLETED" if all(r["outcome"]=="COMPLETED" for r in rows) else "COMPLETED_WITH_FAILURES"))
            marker.unlink()
            return 0 if all(r["outcome"]=="COMPLETED" for r in rows) else 2
        except BaseException as e:
            write(marker,dict(reason=str(e),run=str(root),boot_id=boot_id()))
            write(root/"outcome.json",dict(status="SUSPENDED",reason=str(e)))
            print("Campaign suspended:",e,flush=True);return 1
        finally:
            if mon:mon.close()
            for sig,h in handlers.items():signal.signal(sig,h)
