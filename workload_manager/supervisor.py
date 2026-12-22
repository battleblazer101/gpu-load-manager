"""External lease authority and bounded process-group supervision."""
import os,signal,subprocess,sys,time,uuid,fcntl
from pathlib import Path
from .sampling import Sampling
from .state import write,read,event
from .data import inventory,record_outputs
from .registry import admission_lock

def group_alive(pgid):
    try:os.killpg(pgid,0);return True
    except ProcessLookupError:return False

def stop_group(pgid,grace=3):
    for sig,wait in ((signal.SIGTERM,grace),(signal.SIGKILL,10)):
        try:os.killpg(pgid,sig)
        except ProcessLookupError:return
        end=time.monotonic()+wait
        while time.monotonic()<end:
            # Zombies are no longer executing; the parent will reap them.
            live=False
            for p in Path("/proc").glob("[0-9]*/stat"):
                try:
                    fields=p.read_text().rsplit(")",1)[1].split()
                    if int(fields[2])==pgid and fields[0]!="Z":live=True;break
                except (OSError,ValueError,IndexError):continue
            if not live:return
            time.sleep(.1)
    raise RuntimeError("Process group did not release")

def lease(root,run,seconds,sample_started=None):
    with admission_lock(root):
        now=time.monotonic()
        expires=min(now+seconds,sample_started+seconds) if sample_started is not None else now+seconds
        run=bool(run and expires>now and not (root/"watchdog_stop.json").exists() and not (root/"abort.json").exists())
        write(root/"lease.json",dict(run=run,issued=now,expires=max(now,expires)))
        write(root/"heartbeat.json",dict(monotonic=now))

def guardian(root,pgid,fd):
    """Pipe ownership plus a bounded heartbeat; no GPU/runtime import."""
    import select
    while True:
        if select.select([fd],[],[],.25)[0]:
            msg=os.read(fd,1)
            if msg==b"X":return 0
            break
        h=read(root/"heartbeat.json")
        if not h or time.monotonic()-h["monotonic"]>3:break
    write(root/"watchdog_stop.json",dict(monotonic=time.monotonic()))
    try:
        lease(root,False,0)
        event(root/"events.jsonl","watchdog_stop")
    finally:
        stop_group(pgid)
    return 0

def run(config,sensors,command,cwd,base,output_dir=None):
    base=Path(base).resolve();base.mkdir(mode=0o700,parents=True,exist_ok=True)
    lock_path=Path("/tmp")/f"gpu-load-manager-{os.getuid()}.lock"
    fd=os.open(lock_path,os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"w") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if (base/".interlock.json").exists():raise RuntimeError("Persistent campaign interlock; reviewed recovery required")
        return _run(config,sensors,command,cwd,base,output_dir)

def _run(c,sensors,command,cwd,base,output_dir=None):
    root=base/(time.strftime("%Y%m%dT%H%M%SZ",time.gmtime())+"-"+uuid.uuid4().hex[:8])
    root.mkdir(mode=0o700)
    print("Run directory:",root,flush=True)
    write(root/"policy.json",c)
    from .provenance import record
    record(root,c,sensors)
    ledger=root/"events.jsonl"; sampler=Sampling(c,sensors); child=None; guard=None; writer=None
    status="FAILED";reason=None;monitor=None
    before=inventory(output_dir) if output_dir is not None else None
    previous_handlers={}
    def interrupted(sig,frame):raise KeyboardInterrupt(f"signal {sig}")
    for sig in (signal.SIGTERM,signal.SIGINT):
        previous_handlers[sig]=signal.signal(sig,interrupted)
    def sample():
        if monitor is not None and monitor.poll():raise RuntimeError("GPU_KERNEL_FAULT")
        d=sampler.sample()
        if d["gap"]:
            lease(root,False,0)
            event(ledger,"sensor_gap",reason=d["gap"])
            print("SENSOR_GAP",d["gap"],"- permit revoked; rebuilding fresh history",flush=True)
        if "temperatures" in d:
            telemetry={k:v for k,v in d.items() if k in ("temperatures","resource","raw","alarms")}
            decision={k:v for k,v in d.items() if k not in telemetry}
            event(root/"telemetry.jsonl","sample",**telemetry,decision=decision)
        write(root/"status.json",dict(schema=3,monotonic=time.monotonic(),decision=d))
        return d
    from .progress import Progress
    progress=None
    try:
        if c.get("kernel_monitor",False):
            from .kernel import KernelMonitor
            monitor=KernelMonitor(root)
        end=time.monotonic()+c["recovery_timeout_s"]
        event(ledger,"recovery_start")
        print("RB004_RECOVERY_START",flush=True)
        next_report=0
        while True:
            d=sample();lease(root,False,c["lease_s"])
            if d["hard"] or d["emergency"]:raise RuntimeError("Ceiling during startup")
            if d["ready"]:break
            if time.monotonic()>=next_report:
                print("RB004_WAIT",d.get("temperatures",{}),"CPU EWMA",d.get("ewma",{}).get("cpu"),flush=True)
                next_report=time.monotonic()+30
            if time.monotonic()>=end:
                t=d.get("temperatures",{})
                thermal=not t or any(t[k]>c["limits"][k][0] for k in c["limits"])
                event(ledger,"recovery_timeout",reason="thermal" if thermal else "readiness_or_resource",automatic_reset=False)
                raise RuntimeError("THERMAL_RECOVERY_TIMEOUT" if thermal else "READINESS_RECOVERY_TIMEOUT")
            time.sleep(c["sample_s"])
        event(ledger,"recovery_ready")
        print("RB004_READY",flush=True)
        env=dict(os.environ,GPU_LOAD_MANAGER_RUN=str(root),PYTHONUNBUFFERED="1",PYTHONFAULTHANDLER="1")
        # Preserve HSA override and the caller's chosen venv. Never mix runtime libraries.
        lease(root,False,c["lease_s"])
        child=subprocess.Popen(command,cwd=cwd,env=env,start_new_session=True)
        r,writer=os.pipe()
        try:
            guard=subprocess.Popen([sys.executable,"-m","workload_manager","_guardian",str(root),str(child.pid),str(r)],pass_fds=(r,),start_new_session=True)
        finally:os.close(r)
        event(ledger,"application_start",pid=child.pid)
        progress=Progress(c,time.monotonic(),86400)
        while child.poll() is None:
            d=sample()
            if guard.poll() is not None or (root/"watchdog_stop.json").exists():raise RuntimeError("Independent watchdog stopped application")
            if d["hard"]:raise RuntimeError("HARD_CEILING")
            if d["emergency"]:
                write(root/"abort.json",dict(kind="CONTROLLED_EMERGENCY",monotonic=time.monotonic()))
                end=time.monotonic()+2
                while child.poll() is None and time.monotonic()<end:
                    lease(root,False,0)
                    d=sample()
                    if d["hard"]:break
                    time.sleep(c["sample_s"])
                raise RuntimeError("CONTROLLED_EMERGENCY")
            if (root/"numerical_failure.json").exists() or (root/"invalid_output.json").exists():raise RuntimeError("APPLICATION_INTEGRITY_FAILURE")
            op=read(root/"operation.json")
            if op is None and (root/"operation.json").exists():raise RuntimeError("Corrupt operation registry")
            if op:
                sampler.controller.observe_work(op.get("recent_durations",[]))
                # Idle interactive servers may await requests indefinitely;
                # active operations still have bounded compute time.
                if op.get("active") or op.get("state") in ("running","uncertain"):
                    reason=progress.check(time.monotonic(),op,read(root/"phase.json"),d["run"])
                    if reason:raise RuntimeError(reason)
            lease(root,d["run"],c["lease_s"],d["sample_started"])
            time.sleep(c["sample_s"])
        status="COMPLETED" if child.returncode==0 else "APPLICATION_ERROR"
        reason=None if child.returncode==0 else f"exit {child.returncode}"
    except (Exception,KeyboardInterrupt) as e:
        reason=str(e);status="SUSPENDED"
        print("Suspended:",reason,flush=True)
    finally:
        try:lease(root,False,0)
        except Exception:
            write(root/"watchdog_stop.json",dict(reason="lease cleanup failure"))
            status="SUSPENDED"
        released=True
        if child is not None:
            try:stop_group(child.pid);child.wait(timeout=10)
            except Exception as e:released=False;status="SUSPENDED";reason=f"{reason}; cleanup: {e}"
        if writer is not None:
            try:
                if released:os.write(writer,b"X")
            except BrokenPipeError:pass
            finally:os.close(writer)
        if guard is not None:
            try:guard.wait(timeout=15)
            except subprocess.TimeoutExpired:status="SUSPENDED";reason=f"{reason}; watchdog still running"
        if monitor is not None:monitor.close()
        if before is not None:
            try:record_outputs(root/"outputs.json",before,inventory(output_dir))
            except OSError as e:event(ledger,"output_inventory_error",error=str(e))
        event(ledger,"application_end",status=status,reason=reason,released=released)
        write(root/"outcome.json",dict(status=status,reason=reason,released=released))
        for sig,handler in previous_handlers.items():signal.signal(sig,handler)
    return 0 if status=="COMPLETED" else 1
