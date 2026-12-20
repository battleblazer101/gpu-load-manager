"""Atomic lease, event and application checkpoint receipts."""
import hashlib,json,os,time,uuid
from pathlib import Path

def write(path,data):
    path=Path(path);tmp=path.with_name(path.name+"."+uuid.uuid4().hex)
    try:
        with tmp.open("x") as f:json.dump(data,f,allow_nan=False);f.flush()
        os.replace(tmp,path)
    finally:tmp.unlink(missing_ok=True)

def read(path):
    try:return json.loads(Path(path).read_text())
    except (OSError,ValueError):return None

def permitted(path,now=None):
    now=time.monotonic() if now is None else now
    if Path(path).with_name("watchdog_stop.json").exists():return False
    x=read(path)
    try:return x["run"] is True and x["issued"]<=now<x["expires"] and 0<x["expires"]-x["issued"]<=1.5
    except (TypeError,KeyError):return False

def event(path,kind,**kw):
    with Path(path).open("a") as f:
        f.write(json.dumps(dict(kind=kind,utc=time.time(),monotonic=time.monotonic(),**kw),allow_nan=False)+"\n")

def checkpoint(path,job,step,artifact):
    """Register an application-owned, already-written checkpoint; never change it."""
    artifact=Path(artifact)
    with artifact.open("rb") as f:digest=hashlib.file_digest(f,"sha256").hexdigest()
    receipt=dict(job=job,step=step,artifact=str(artifact.resolve()),sha256=digest,bytes=artifact.stat().st_size)
    event(path,"checkpoint",**receipt)
    return receipt
