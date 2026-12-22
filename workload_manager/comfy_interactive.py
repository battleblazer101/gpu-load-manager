"""Optional interactive test server with observed queue phase transitions.

The server owns its queue. No automatic replay, and arbitrary unwrapped nodes
remain uncooperative. The manager enforces its independent emergency limits.
"""
import argparse
import os
import subprocess
import sys
import time
from pathlib import Path
from .comfy_job import request
from .progress import report_phase
from .state import read

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--port",type=int,default=8189)
    p.add_argument("--listen",default="127.0.0.1")
    p.add_argument("flags",nargs=argparse.REMAINDER)
    a=p.parse_args()
    root=Path(os.environ["GPU_LOAD_MANAGER_RUN"])
    url=f"http://127.0.0.1:{a.port}"
    try:request(url+"/system_stats")
    except OSError:pass
    else:raise RuntimeError("Port already occupied")
    flags=a.flags[1:] if a.flags and a.flags[0]=="--" else a.flags
    if any(x=="--listen" or x.startswith("--listen=") or x=="--port" or x.startswith("--port=") for x in flags):
        p.error("Use adapter --listen and --port")
    report_phase(root,"startup")
    proc=subprocess.Popen([sys.executable,"-u","-X","faulthandler","main.py","--listen",a.listen,"--port",str(a.port),*flags])
    try:
        until=time.monotonic()+240
        while time.monotonic()<until:
            if proc.poll() is not None:raise RuntimeError("ComfyUI exited during startup")
            if (root/"abort.json").exists():raise SystemExit(75)
            try:request(url+"/system_stats");break
            except (OSError,ValueError):time.sleep(.5)
        else:raise RuntimeError("ComfyUI startup timeout")
        report_phase(root,"idle")
        busy=False
        while proc.poll() is None:
            if (root/"numerical_failure.json").exists():raise SystemExit(76)
            if (root/"invalid_output.json").exists():raise SystemExit(77)
            if (root/"abort.json").exists():
                # Do not terminate an executing kernel just because admission
                # is revoked; the supervisor controls bounded emergency drain.
                while proc.poll() is None and not (root/"controlled_abort.json").exists():
                    time.sleep(.05)
                raise SystemExit(75)
            q=request(url+"/queue")
            if not isinstance(q.get("queue_running"),list) or not isinstance(q.get("queue_pending"),list):
                raise RuntimeError("Unrecognized ComfyUI queue response")
            running=bool(q["queue_running"])
            if running and not busy:report_phase(root,"loading")
            elif not running and busy:report_phase(root,"idle")
            busy=running
            time.sleep(.5)
        return proc.returncode
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:proc.wait(timeout=2)
            except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=5)

if __name__=="__main__":sys.exit(main())
