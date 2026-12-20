"""Safe operation boundary for applications with synchronous GPU completion."""
import os,time,uuid
from pathlib import Path
from .state import write,permitted,event

class Boundary:
    def __init__(self,root,interrupt,sync):
        self.root=Path(root);self.interrupt=interrupt;self.sync=sync
        if not self.root.is_dir() or not (self.root/"lease.json").exists():
            raise RuntimeError("Start application using GPU Load Manager")
    def call(self,fn,*args,**kwargs):
        ident=uuid.uuid4().hex; start=time.monotonic()
        op=self.root/"operation.json"; lease=self.root/"lease.json"
        write(op,dict(state="waiting",id=ident,monotonic=start))
        while not permitted(lease):
            self.interrupt()
            if not (self.root/"heartbeat.json").exists():raise RuntimeError("Supervisor unavailable")
            from .state import read
            h=read(self.root/"heartbeat.json")
            if not h or time.monotonic()-h["monotonic"]>3:raise RuntimeError("Supervisor heartbeat expired")
            time.sleep(.1)
        self.interrupt()
        write(op,dict(state="running",id=ident,monotonic=time.monotonic()))
        event(self.root/"operations.jsonl","start",operation=ident,wait_s=time.monotonic()-start)
        try:
            if not permitted(lease):raise RuntimeError("Permit revoked before dispatch")
            result=fn(*args,**kwargs)
            self.sync()
            event(self.root/"operations.jsonl","completed",operation=ident,elapsed_s=time.monotonic()-start)
            return result
        except BaseException as e:
            event(self.root/"operations.jsonl","failed",operation=ident,error=type(e).__name__)
            raise
        finally:write(op,dict(state="idle",id=ident,monotonic=time.monotonic()))
