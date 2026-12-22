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
    if any(Path(path).with_name(name).exists() for name in ("watchdog_stop.json","abort.json")):return False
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

def verify_checkpoint(receipt):
    artifact=Path(receipt["artifact"])
    if artifact.stat().st_size!=receipt["bytes"]:raise RuntimeError("Checkpoint size mismatch")
    with artifact.open("rb") as f:digest=hashlib.file_digest(f,"sha256").hexdigest()
    if digest!=receipt["sha256"]:raise RuntimeError("Checkpoint digest mismatch")
    return artifact

def save_checkpoint(root,job,step,serializer,validator):
    """Write a new immutable checkpoint; publish its receipt only after validation.
    Serializer/validator are application owned; no unsafe implicit deserialization.
    """
    root=Path(root); dest=root/"checkpoints";dest.mkdir(exist_ok=True,mode=0o700)
    path=dest/(str(uuid.uuid4())+".checkpoint");tmp=path.with_suffix(".tmp")
    try:
        serializer(tmp)
        if not tmp.is_file() or validator(tmp) is not True:raise RuntimeError("Checkpoint validation failed")
        with tmp.open("rb") as f:os.fsync(f.fileno())
        os.replace(tmp,path)
        receipt=checkpoint(root/"checkpoints.jsonl",job,step,path)
        write(root/"latest_checkpoint.json",receipt)
        return receipt
    finally:tmp.unlink(missing_ok=True)
