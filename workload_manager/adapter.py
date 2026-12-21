"""Application-owned operations with a shared, serialized admission registry."""
import os
import time
import uuid
from pathlib import Path
from .state import read
from .registry import Registry

class Boundary:
    @classmethod
    def from_environment(cls, *, sync, interrupt=None):
        root = os.environ.get("GPU_LOAD_MANAGER_RUN")
        if not root:
            raise RuntimeError("Launch application through GPU Load Manager")
        return cls(root, interrupt if interrupt is not None else lambda: None, sync)

    def __init__(self, root, interrupt, sync):
        self.root=Path(root).resolve()
        if not callable(sync) or not callable(interrupt):
            raise TypeError("sync and interrupt must be callable")
        self.interrupt=interrupt; self.sync=sync
        if not self.root.is_dir() or not (self.root/"lease.json").exists():
            raise RuntimeError("Start application using GPU Load Manager")
        self.registry=Registry(self.root)

    @property
    def last_completed(self):
        return (read(self.root/"operation.json") or {}).get("last_completed_monotonic")

    def abort(self):
        if (self.root/"abort.json").exists():
            self.registry.acknowledge_abort()
            raise SystemExit(75)

    def call(self, fn, *args, **kwargs):
        self.abort()
        ident=uuid.uuid4().hex
        self.registry.wait(ident,time.monotonic())
        admitted=False
        try:
            while True:
                self.abort();self.interrupt()
                if self.registry.try_admit(ident):
                    admitted=True
                    break
                h=read(self.root/"heartbeat.json")
                if not h or time.monotonic()-h["monotonic"]>3:
                    raise RuntimeError("Supervisor heartbeat unavailable or expired")
                time.sleep(.05)
        finally:
            if not admitted:
                self.registry.cancel_wait(ident)
        success=False; synchronized=False; error=None
        try:
            try:
                result=fn(*args,**kwargs)
                success=True
            except BaseException as e:
                error=type(e).__name__
                raise
            finally:
                # A failed function may already have submitted GPU work.
                # Exactly one synchronization attempt; failure is uncertain.
                try:
                    self.sync()
                    synchronized=True
                except BaseException as e:
                    error=type(e).__name__
                    raise
            return result
        finally:
            self.registry.finish(ident,synchronized=synchronized,success=success,error=error)
