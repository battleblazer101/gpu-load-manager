"""Read-only kernel monitor and bounded emergency termination. No GPU resets issued."""
import json, os, re, signal, subprocess, time
from pathlib import Path

FAULT=re.compile(r'(queue preemption failed|failed to evict process queues|failed to quiesce kfd|gpu reset|device wedged|ring .*timeout|amdgpu.*(?:gpu fault|page fault))',re.I)
def is_fault(message):
    return bool(FAULT.search(message) and re.search(r'amdgpu|kfd|gpu reset|device wedged',message,re.I))

class KernelMonitor:
    def __init__(self,out):
        self.out=Path(out); self.buffer=b''; self.faults=[]
        # Establish an explicit cursor before following; do not silently accept permission failures.
        r=subprocess.run(['journalctl','-k','-b','-n','1','-o','json','--no-pager'],capture_output=True,timeout=5,check=True)
        last=json.loads(r.stdout.splitlines()[-1])
        cursor=last['__CURSOR']
        self.err=(self.out/'kernel_monitor.stderr').open('wb')
        self.p=subprocess.Popen(['journalctl','-k','-b','-f','--after-cursor='+cursor,'-o','json','--no-pager'],stdout=subprocess.PIPE,stderr=self.err)
        os.set_blocking(self.p.stdout.fileno(),False)
        (self.out/'kernel_monitor_start.json').write_text(json.dumps({'cursor':cursor,'monotonic':time.monotonic()}))
    def poll(self):
        for _ in range(32):
            try: chunk=os.read(self.p.stdout.fileno(),65536)
            except BlockingIOError: break
            if not chunk: break
            self.buffer+=chunk
            while b'\n' in self.buffer:
                line,self.buffer=self.buffer.split(b'\n',1)
                entry=json.loads(line)
                msg=entry.get('MESSAGE','')
                if not isinstance(msg,str): continue
                if is_fault(msg):
                    self.faults.append(entry)
                    with (self.out/'kernel_faults.jsonl').open('a') as f: f.write(json.dumps(entry)+'\n')
            if len(self.buffer)>1048576: raise RuntimeError('KERNEL_MONITOR_OVERSIZE')
        if self.p.poll() is not None: raise RuntimeError('KERNEL_MONITOR_EXITED')
        return self.faults
    def close(self):
        if self.p.poll() is None: self.p.terminate()
        try: self.p.wait(timeout=2)
        except subprocess.TimeoutExpired: self.p.kill();self.p.wait()
        self.p.stdout.close();self.err.close()

