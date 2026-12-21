"""Independent GPU arithmetic validation; never a CPU fallback."""
import sys, json
from pathlib import Path

def main(framework):
    if framework=="torch":
        import torch as t
        assert t.version.hip and t.cuda.is_available()
        x=t.ones((1024,1024),device="cuda");y=x@x;t.cuda.synchronize()
        assert y.device.type=="cuda" and bool((y==1024).all().item())
        runtime=t.version.hip
    elif framework=="tensorflow":
        import tensorflow as t
        t.config.set_soft_device_placement(False)
        assert t.test.is_built_with_rocm() and t.config.list_physical_devices("GPU")
        for dev in t.config.list_physical_devices("GPU"):t.config.experimental.set_memory_growth(dev,True)
        with t.device("/GPU:0"):
            x=t.ones((1024,1024));y=t.matmul(x,x)
            assert "GPU:0" in y.device and bool(t.reduce_all(y==1024).numpy())
        runtime=str(t.sysconfig.get_build_info())
    else:raise ValueError(framework)
    print(json.dumps({"GPU_VALIDATION_PASS":True,"framework":framework,"runtime":runtime,
      "libraries":sorted({l.split()[-1] for l in Path("/proc/self/maps").read_text().splitlines() if "/" in l and "libamdhip64" in l})}),flush=True)
if __name__=="__main__":main(sys.argv[1])
