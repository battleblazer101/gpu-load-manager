import importlib.util,os,subprocess,sys,tempfile,time,unittest,types
from pathlib import Path
from unittest.mock import patch
from workload_manager.sensors import Sensors
from workload_manager.state import write
from workload_manager.supervisor import stop_group

class Runtime(unittest.TestCase):
    def test_watchdog_revokes_and_kills_group(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            worker=subprocess.Popen([sys.executable,"-c","import time; time.sleep(60)"],start_new_session=True)
            read_fd,write_fd=os.pipe()
            write(p/"heartbeat.json",dict(monotonic=time.monotonic()))
            guard=subprocess.Popen([sys.executable,"-m","workload_manager","_guardian",d,str(worker.pid),str(read_fd)],pass_fds=(read_fd,),start_new_session=True)
            os.close(read_fd);os.close(write_fd)
            try:
                self.assertEqual(guard.wait(10),0)
                self.assertIsNotNone(worker.wait(10))
                self.assertIn("watchdog_stop",(p/"events.jsonl").read_text())
            finally:
                if worker.poll() is None:stop_group(worker.pid);worker.wait()
                if guard.poll() is None:guard.kill();guard.wait()
    def test_sensor_mapping(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);dev=p/"devices/gpu";dev.mkdir(parents=True)
            hw=p/"class/hwmon";hw.mkdir(parents=True)
            card=p/"class/drm/card0";card.mkdir(parents=True)
            (card/"device").symlink_to(dev,target_is_directory=True)
            actual=dev/"hwmon";actual.mkdir()
            (hw/"hwmon1").symlink_to(actual,target_is_directory=True)
            for n,name,label,temp in [(0,"k10temp","Tctl",40000),(1,"amdgpu","edge",39000),(2,"spd5118",None,44000),(3,"nvme","Composite",40000)]:
                h=hw/f"hwmon{n}";h.mkdir(exist_ok=True)
                for key,val in {"name":name,"temp1_input":str(temp)}.items():(h/key).write_text(val)
                if label:(h/"temp1_label").write_text(label)
            for key,value in {"gpu_busy_percent":"0","mem_info_vram_used":"1","mem_info_gtt_used":"2"}.items():(dev/key).write_text(value)
            s=Sensors(p);t,r,c,_,_=s.read()
            self.assertEqual(t["ram"],44);self.assertFalse(c)
            (hw/"hwmon2/temp1_crit_alarm").write_text("1")
            self.assertTrue(s.read()[2])
    def test_comfy_wrapper_contract(self):
        root=Path(__file__).resolve().parents[1]
        spec=importlib.util.spec_from_file_location("fake_glm",root/"__init__.py",submodule_search_locations=[str(root)])
        mod=importlib.util.module_from_spec(spec);sys.modules["fake_glm"]=mod;spec.loader.exec_module(mod)
        class Model:
            load_device=types.SimpleNamespace(type="cuda")
            def __init__(self):self.model_options={}
            def clone(self):
                m=Model();m.model_options=self.model_options.copy();return m
            def set_model_unet_function_wrapper(self,w):self.model_options["model_function_wrapper"]=w
        calls=[]
        torch=types.SimpleNamespace(cuda=types.SimpleNamespace(is_available=lambda:True,synchronize=lambda d:calls.append("sync")),version=types.SimpleNamespace(hip="7.1"))
        mm=types.SimpleNamespace(throw_exception_if_processing_interrupted=lambda:None)
        comfy=types.ModuleType("comfy");comfy.model_management=mm
        with tempfile.TemporaryDirectory() as d,patch.dict(sys.modules,{"torch":torch,"comfy":comfy,"comfy.model_management":mm}),patch.dict(os.environ,{"GPU_LOAD_MANAGER_RUN":d}):
            now=time.monotonic();write(Path(d)/"lease.json",dict(run=True,issued=now,expires=now+1.5))
            original=Model()
            new,=mod.GPULoadManager().attach(original)
            self.assertNotIn("model_function_wrapper",original.model_options)
            w=new.model_options["model_function_wrapper"]
            self.assertEqual(w(lambda x,t,**c:x+t,dict(input=2,timestep=3,c={})),5)
            self.assertEqual(calls,["sync"])
            with self.assertRaises(RuntimeError):mod.GPULoadManager().attach(new)
if __name__=="__main__":unittest.main()
