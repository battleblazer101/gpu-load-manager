"""Safe operation boundary for applications with synchronous GPU completion."""
import os,time,uuid
from pathlib import Path
from .state import write,permitted,event

class Boundary:
    @classmethod
    def from_environment(cls, *, sync, interrupt=None):
        """Bind an application to its supervisor; never import a GPU framework.

        sync must synchronously confirm completion of the caller's GPU operation.
        interrupt may raise the application's own cancellation exception.
        """
        root = os.environ.get("GPU_LOAD_MANAGER_RUN")
        if not root:
            raise RuntimeError("Launch application through GPU Load Manager")
        if not callable(sync) or (interrupt is not None and not callable(interrupt)):
            raise TypeError("sync and optional interrupt must be callable")
        return cls(root, interrupt if interrupt is not None else lambda: None, sync)

    def __init__(self,root,interrupt,sync):
        self.root=Path(root);self.interrupt=interrupt;self.sync=sync;self.last_completed=None
        if not self.root.is_dir() or not (self.root/"lease.json").exists():
            raise RuntimeError("Start application using GPU Load Manager")
    def abort(self):
        if (self.root/"abort.json").exists():
            write(self.root/"controlled_abort.json",dict(monotonic=time.monotonic(),last_completed_monotonic=self.last_completed))
            raise SystemExit(75)

    def call(self,fn,*args,**kwargs):
        self.abort()
        ident=uuid.uuid4().hex; start=time.monotonic()
        op=self.root/"operation.json"; lease=self.root/"lease.json"
        while True:
            write(op,dict(state="waiting",id=ident,monotonic=start,last_completed_monotonic=self.last_completed))
            while not permitted(lease):
                self.abort();self.interrupt()
                if not (self.root/"heartbeat.json").exists():raise RuntimeError("Supervisor unavailable")
                from .state import read
                h=read(self.root/"heartbeat.json")
                if not h or time.monotonic()-h["monotonic"]>3:raise RuntimeError("Supervisor heartbeat expired")
                time.sleep(.1)
            self.abort();self.interrupt()
            write(op,dict(state="running",id=ident,monotonic=time.monotonic(),last_completed_monotonic=self.last_completed))
            # A revocation racing dispatch is not a failed computation. Return
            # to waiting without calling the application or counting progress.
            if not permitted(lease):continue
            event(self.root/"operations.jsonl","start",operation=ident,wait_s=time.monotonic()-start)
            if permitted(lease):break
            event(self.root/"operations.jsonl","dispatch_revoked",operation=ident)
        released=False
        try:
            result=fn(*args,**kwargs)
            self.sync()
            released=True
            self.last_completed=time.monotonic()
            event(self.root/"operations.jsonl","completed",operation=ident,elapsed_s=time.monotonic()-start)
            return result
        except BaseException as e:
            event(self.root/"operations.jsonl","failed",operation=ident,error=type(e).__name__)
            self.sync()
            released=True
            raise
        finally:write(op,dict(state="idle" if released else "running",id=ident,monotonic=time.monotonic(),last_completed_monotonic=self.last_completed))
