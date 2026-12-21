"""Opt-in target-side Session 007-style 680M acceptance check.

This is a fixed short validation fixture, not a general package dependency on
DS001. Exercise the package against the user's unchanged dataset and ROCm venv.
"""
import argparse,hashlib,json,math,os,sys,time
from pathlib import Path
from .state import write,read,event,save_checkpoint

DS_HASHES={
 "X.npy":"8d38072b8768235657a7eb1abe94c1f42a1e56787155081db7fc7ee935f51033",
 "y.npy":"33ec5d99cb41f34094e9803ca1f2e92e2b9c0173ac4a8029dc67339f5b0a539c",
}

def verify_dataset(dataset):
    dataset=Path(dataset).resolve()
    for name,want in DS_HASHES.items():
        with (dataset/name).open("rb") as f:actual=hashlib.file_digest(f,"sha256").hexdigest()
        if actual!=want:raise RuntimeError("DS001 digest mismatch: "+name)
    return dataset

def validate_receipt(root, *, injection=False):
    """Acceptance requires real completed work, not only exit code or reset."""
    summary=read(root/"summary.json") or []
    if len(summary)!=1 or summary[0].get("outcome")!="COMPLETED":return False
    attempt=root/("DEEP-B-VALIDATION-A%02d"%summary[0]["attempts"])
    work=read(attempt/"work.json") or {}
    return (work.get("device")=="cuda:0" and work.get("steps",0)>0 and work.get("units",0)>0
            and isinstance(work.get("metric"),(int,float)) and math.isfinite(work["metric"])
            and (not injection or work.get("injected") is True and work.get("rollbacks")==1 and work.get("steps",0)>=10)
            and (attempt/"operations.jsonl").is_file())

def worker(dataset,seconds,inject):
    import numpy as np
    import torch as t
    from .adapter import Boundary
    from .numerical import NumericalRecovery,Nonfinite
    if str(t.__version__)!="2.13.0+rocm7.1" or not str(t.version.hip).startswith("7.1.") or not t.cuda.is_available():
        raise RuntimeError("Expected known Session 007 PyTorch ROCm 7.1 environment")
    if os.environ.get("HSA_OVERRIDE_GFX_VERSION")!="10.3.0":raise RuntimeError("Required global HSA override missing")
    if t.cuda.device_count()!=1:raise RuntimeError("Expected single GPU")
    t.set_num_threads(1);t.manual_seed(42);t.cuda.manual_seed_all(42)
    b=Boundary.from_environment(sync=t.cuda.synchronize);root=b.root;device=t.device("cuda:0")
    x=np.load(dataset/"X.npy",mmap_mode="r",allow_pickle=False)
    y=np.load(dataset/"y.npy",mmap_mode="r",allow_pickle=False)
    if x.shape!=(1000000,100) or y.shape not in ((1000000,),(1000000,1)) or x.dtype!=np.float32 or y.dtype!=np.float32:
        raise RuntimeError("Unexpected DS001 array format")
    # Use S subset to bound initialization. Training and preprocessing on GPU.
    def setup():
        tx=t.from_numpy(np.array(x[:100000],copy=True)).to(device)
        ty=t.from_numpy(np.array(y[:100000],copy=True)).reshape(-1,1).to(device)
        mask=t.arange(len(tx),device=device)%5!=0
        a,ya,q,z=tx[mask],ty[mask],tx[~mask],ty[~mask]
        mu=a.mean(0);sd=a.std(0,unbiased=False).clamp_min(1e-6)
        dims=[100,256,256,128,64,1];layers=[]
        for i,j in zip(dims,dims[1:]):
            layer=t.nn.Linear(i,j,device=device)
            t.nn.init.normal_(layer.weight,std=(2/i)**.5);t.nn.init.zeros_(layer.bias)
            layers.append(layer)
            if j!=1:layers.append(t.nn.ReLU())
        model=t.nn.Sequential(*layers)
        opt=t.optim.SGD(model.parameters(),lr=.0001)
        return (a-mu)/sd,ya,(q-mu)/sd,z,model,opt
    a,ya,q,z,model,opt=b.call(setup)
    libs=sorted({line.split()[-1] for line in Path("/proc/self/maps").read_text().splitlines() if "/" in line and "libamdhip64" in line})
    expected=(Path(t.__file__).resolve().parent/"lib").resolve()
    if not libs or any(not Path(p).resolve().is_relative_to(expected) for p in libs):raise RuntimeError("Unexpected loaded HIP library: "+str(libs))
    write(root/"runtime.json",dict(torch=str(t.__version__),hip=t.version.hip,libraries=libs,device=str(device)))
    step=0;units=0;epoch=0;cursor=0
    order=b.call(lambda:t.randperm(len(a),device=device,generator=t.Generator(device=device).manual_seed(42)))
    injected=False;rollbacks=0;discarded=0
    def finite(values):
        return all(v.device.type=="cuda" and bool(t.isfinite(v).all().item()) for v in values)
    def metric():
        with t.no_grad():
            loss=(model(q[:1024])-z[:1024]).square().mean()
            return float(loss.item()) if finite([loss]) else None
    def valid():return finite(list(model.parameters())) and metric() is not None
    def arithmetic():
        x=t.ones((32,32),device=device);r=x@x
        return r.device.type=="cuda" and bool((r==32).all().item())
    def save():
        def serializer(path):
            if not valid():raise Nonfinite("parameter",["checkpoint"])
            # This fixture has no momentum buffers. Preserve exact dataset order and RNG.
            t.save(dict(model=model.state_dict(),optimizer=opt.state_dict(),step=step,units=units,
                        epoch=epoch,cursor=cursor,order=order.cpu(),rng=t.get_rng_state(),
                        gpu_rng=t.cuda.get_rng_state()),path)
        def validator(path):
            data=t.load(path,map_location="cpu",weights_only=True)
            return data["step"]==step and data["units"]==units and set(data["model"])==set(model.state_dict())
        return save_checkpoint(root,"DEEP-B-VALIDATION",step,serializer,validator)
    def restore(receipt):
        nonlocal step,units,epoch,cursor,order,discarded
        data=t.load(receipt["artifact"],map_location="cpu",weights_only=True)
        discarded+=max(0,units-data["units"])
        model.load_state_dict(data["model"]);opt.load_state_dict(data["optimizer"]);opt.zero_grad(set_to_none=True)
        step,units,epoch,cursor=(data[k] for k in ("step","units","epoch","cursor"))
        order=data["order"].to(device);t.set_rng_state(data["rng"]);t.cuda.set_rng_state(data["gpu_rng"])
    initial=b.call(save);latest=initial
    recovery=NumericalRecovery(b,device=str(device),recheck=lambda incident: False,arithmetic=arithmetic,
        restore=restore,validate=valid,resume=lambda incident:None)
    def train():
        nonlocal step,units,epoch,cursor,order,injected
        if cursor>=len(a):
            epoch+=1;cursor=0;order=t.randperm(len(a),device=device,generator=t.Generator(device=device).manual_seed(42+epoch))
        idx=order[cursor:cursor+8192];xx,yy=a[idx],ya[idx]
        if not finite([xx,yy]):raise Nonfinite("input",["features","target"])
        opt.zero_grad(set_to_none=True);pred=model(xx)
        if not finite([pred]):raise Nonfinite("forward",["prediction"])
        loss=(pred-yy).square().mean()
        if not finite([loss]):raise Nonfinite("loss",["MSE"])
        loss.backward()
        grads=[v.grad for v in model.parameters()]
        if any(v is None for v in grads) or not finite(grads):raise Nonfinite("gradient",["gradient"])
        opt.step()
        # Explicit test injection only; no thermal/driver fault injection.
        if inject and step>=9 and not injected:
            injected=True
            with t.no_grad():next(model.parameters()).view(-1)[0]=float("nan")
            event(root/"events.jsonl","TEST_INJECTED_NONFINITE",step=step+1)
        if not finite(list(model.parameters())):raise Nonfinite("parameter",["weights"])
        cursor+=len(idx);units+=len(idx);step+=1
    # Recheck the actual tensors and conservatively replay ambiguous updates.
    def recheck(incident):
        if incident.stage=="parameter":return finite(list(model.parameters()))
        return False
    recovery.recheck=recheck
    start=time.monotonic();last=start;active=0.
    while time.monotonic()-start<seconds or step<1 or (inject and (not injected or step<10)):
        if time.monotonic()-start>seconds+60:raise RuntimeError("Validation observation deadline exceeded")
        try:
            now=time.monotonic();b.call(train);active+=time.monotonic()-now
        except Nonfinite as incident:
            action=recovery.recover(incident,step+1,latest=latest,initial=initial)
            if action=="rollback":rollbacks+=1
        if step==8 and latest["step"]!=8:latest=b.call(save)
        if time.monotonic()-last>=10:
            event(root/"productivity.jsonl","progress",steps=step,units=units);last=time.monotonic()
    value=b.call(metric)
    if value is None or step<=0 or (inject and (not injected or rollbacks!=1)):raise RuntimeError("Target validation failed")
    write(root/"work.json",dict(device=str(device),steps=step,units=units,metric=value,elapsed_s=time.monotonic()-start,
                                injected=injected,rollbacks=rollbacks,discarded_units=discarded))
    print("TARGET_WORKLOAD_PASS",step,units,value,"rollback",rollbacks,flush=True)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--dataset",required=True,type=Path);p.add_argument("--results",type=Path)
    p.add_argument("--seconds",type=int,default=60);p.add_argument("--inject-nonfinite",action="store_true")
    p.add_argument("--prepare-only",action="store_true");p.add_argument("--worker",action="store_true")
    p.add_argument("--confirm-exclusive-reset",action="store_true");p.add_argument("--confirm-reviewed-rearm",action="store_true")
    a=p.parse_args()
    if not 30<=a.seconds<=180:p.error("Validation window must be 30–180 seconds")
    if a.worker:return worker(a.dataset,a.seconds,a.inject_nonfinite)
    dataset=verify_dataset(a.dataset)
    if a.prepare_only:
        print("DS001 SHA256 PASS; no GPU or reset used");return 0
    if not a.results or not a.confirm_exclusive_reset:p.error("Results and exclusive reset confirmation required")
    from .campaign import run_campaign
    from .policy import example
    from .sensors import Sensors
    base=a.results.resolve();base.mkdir(parents=True,exist_ok=True)
    before=set(base.glob("campaign-*"))
    command=[sys.executable,"-m","workload_manager.target_validation","--worker","--dataset",str(dataset),"--seconds",str(a.seconds)]
    if a.inject_nonfinite:command.append("--inject-nonfinite")
    job=dict(id="DEEP-B-VALIDATION",framework="torch",command=command,cwd=str(Path.cwd()),timeout_s=a.seconds+360,
             inputs=[str(dataset/name) for name in DS_HASHES])
    rc=run_campaign(example(),Sensors(),[job],base,confirm=True,rearm=a.confirm_reviewed_rearm)
    created=set(base.glob("campaign-*"))-before
    if rc==0 and len(created)==1 and validate_receipt(created.pop(),injection=a.inject_nonfinite):
        print("TARGET_VALIDATION_PASS",flush=True);return 0
    print("TARGET_VALIDATION_NOT_PASSED",flush=True);return rc or 1
if __name__=="__main__":sys.exit(main())
