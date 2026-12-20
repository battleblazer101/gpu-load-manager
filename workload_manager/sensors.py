"""Read-only AMD Linux hwmon discovery. Ambiguity is an error, not a guess."""
from pathlib import Path
import math

class Sensors:
    def __init__(self,root="/sys"):
        self.root=Path(root);self.paths={k:[] for k in ("cpu","gpu","ram","nvme")}
        spec={"k10temp":("cpu","Tctl"),"amdgpu":("gpu","edge"),
              "spd5118":("ram",None),"nvme":("nvme","Composite")}
        for h in sorted((self.root/"class/hwmon").glob("hwmon*")):
            name=(h/"name").read_text().strip()
            if name not in spec:continue
            role,label=spec[name]
            for p in h.glob("temp[0-9]*_input"):
                lab=h/(p.name.replace("_input","_label"))
                if (label and (not lab.exists() or lab.read_text().strip()!=label)) or (not label and p.name!="temp1_input"):continue
                self.paths[role].append(p)
        if len(self.paths["cpu"])!=1 or len(self.paths["gpu"])!=1 or not self.paths["ram"] or not self.paths["nvme"]:
            raise RuntimeError("Need unique CPU/GPU and at least one RAM/NVMe sensor")
        cards=[p/"device" for p in (self.root/"class/drm").glob("card[0-9]*") if p.name[4:].isdigit() and (p/"device").exists()]
        if len(cards)!=1:raise RuntimeError("Only one physical DRM GPU is supported")
        self.gpu=cards[0].resolve()
        if self.gpu not in self.paths["gpu"][0].resolve().parents:raise RuntimeError("GPU sensor does not match DRM device")
    @staticmethod
    def num(p):
        v=float(p.read_text().strip())
        if not math.isfinite(v):raise ValueError("Nonfinite sensor")
        return v
    def read(self):
        raw={};alarms={};temps={}
        for role,paths in self.paths.items():
            values=[]
            for p in paths:
                v=self.num(p)/1000
                if not -20<=v<=150:raise ValueError(f"Implausible {role}")
                raw[str(p)]=v;values.append(v)
                for suffix in ("_crit_alarm","_emergency_alarm","_max_alarm"):
                    a=p.with_name(p.name.replace("_input",suffix))
                    if a.exists():
                        av=self.num(a)
                        if av not in (0,1):raise ValueError("Invalid alarm")
                        alarms[str(a)]=bool(av)
                crit=p.with_name(p.name.replace("_input","_crit"))
                if crit.exists() and v>=self.num(crit)/1000:alarms[str(crit)+"_exceeded"]=True
            temps[role]=max(values)
        busy=self.num(self.gpu/"gpu_busy_percent")
        resource={"gpu_busy_percent":busy}
        for key in ("mem_info_vram_used","mem_info_gtt_used"):
            resource[key]=self.num(self.gpu/key)
            if resource[key]<0:raise ValueError("Invalid resource")
        critical=any(v for k,v in alarms.items() if not k.endswith("_max_alarm"))
        return temps,resource,critical,raw,alarms
