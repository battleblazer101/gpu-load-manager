"""One serial GPU admission domain, shared across Boundary instances.

The short-lived filesystem lock also serializes supervisor lease changes with
admission. It is never held across application computation or synchronization.
"""
import contextlib
import fcntl
import os
import threading
import time
from pathlib import Path
from .state import event, permitted, read, write


@contextlib.contextmanager
def admission_lock(root, timeout=.5):
    root = Path(root)
    fd = os.open(root / "admission.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        until = time.monotonic() + timeout
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= until:
                    raise RuntimeError("Admission authority unavailable")
                time.sleep(.005)
        yield
    finally:
        os.close(fd)


class Registry:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.path = self.root / "operation.json"

    def _load(self):
        state = read(self.path)
        if state is None:
            if self.path.exists():
                raise RuntimeError("Corrupt operation registry")
            state = dict(schema=3, owner_pid=os.getpid(), active={}, waiting={},
                         last_completed_monotonic=None, completed_count=0, recent_durations=[])
        if state.get("schema") != 3 or state.get("owner_pid") != os.getpid():
            raise RuntimeError("Unsupported multi-process or legacy operation domain")
        return state

    def _save(self, state):
        active = state["active"]
        state["state"] = "uncertain" if any(o["state"] == "uncertain" for o in active.values()) else (
            "running" if active else "waiting" if state["waiting"] else "idle")
        state["monotonic"] = min((o["started"] for o in active.values()), default=time.monotonic())
        write(self.path, state)

    def wait(self, ident, started):
        with admission_lock(self.root):
            state = self._load()
            thread = threading.get_ident()
            if any(o["state"] == "uncertain" for o in state["active"].values()):
                raise RuntimeError("Uncertain GPU completion blocks admission")
            if any(o["thread"] == thread for o in state["active"].values()):
                raise RuntimeError("Nested GPU operations are unsupported")
            state["waiting"][ident] = dict(thread=thread, queued=started)
            self._save(state)

    def try_admit(self, ident):
        with admission_lock(self.root):
            state = self._load()
            if (self.root / "abort.json").exists():
                return False
            if any(o["state"] == "uncertain" for o in state["active"].values()):
                raise RuntimeError("Uncertain GPU completion blocks admission")
            if state["active"] or not permitted(self.root / "lease.json"):
                return False
            # Reserve before submission; a racing revocation observes in-flight
            # work and must drain it rather than allow a second dispatch.
            item = state["waiting"].pop(ident)
            item.update(state="running", started=time.monotonic())
            state["active"][ident] = item
            self._save(state)
            event(self.root / "operations.jsonl", "start", operation=ident,
                  owner_pid=os.getpid(), owner_thread=item["thread"],
                  wait_s=item["started"]-item["queued"])
            return True

    def cancel_wait(self, ident):
        with admission_lock(self.root):
            state = self._load()
            state["waiting"].pop(ident, None)
            self._save(state)

    def finish(self, ident, *, synchronized, success, error=None):
        with admission_lock(self.root):
            state = self._load()
            item = state["active"][ident]
            now = time.monotonic()
            if synchronized:
                del state["active"][ident]
                if success:
                    state["last_completed_monotonic"] = now
                    state["completed_count"] += 1
                    state["recent_durations"]=(state.get("recent_durations",[])+[now-item["started"]])[-8:]
            else:
                item["state"] = "uncertain"
            self._save(state)
            event(self.root / "operations.jsonl", "completed" if success and synchronized else "failed",
                  operation=ident, owner_pid=os.getpid(), owner_thread=item["thread"],
                  synchronized=synchronized, elapsed_s=now-item["started"], error=error)

    def acknowledge_abort(self):
        with admission_lock(self.root):
            state = self._load()
            if not state["active"]:
                write(self.root / "controlled_abort.json", dict(
                    monotonic=time.monotonic(), last_completed_monotonic=state["last_completed_monotonic"]))
