import json,os,tempfile,time,unittest
from unittest.mock import patch
from pathlib import Path
from workload_manager.policy import Controller,example,validate
from workload_manager.state import write,permitted,checkpoint
from workload_manager.adapter import Boundary

class Core(unittest.TestCase):
    def setUp(self):
        self.c=example()
        self.t=dict(cpu=40,gpu=39,ram=43,nvme=40)
    def test_idle_and_memory(self):
        ctl=Controller(self.c)
        for n in range(121):d=ctl.sample(n*.5,self.t,0)
        self.assertTrue(d["ready"])
        self.assertTrue(d["run"])
        d=ctl.sample(60.5,dict(self.t,cpu=70),0)
        self.assertFalse(d["run"])
        self.assertFalse(d["ready"])
        self.assertTrue(ctl.sample(61,dict(self.t,cpu=82),0)["emergency"])
        self.assertTrue(ctl.sample(61.5,dict(self.t,cpu=85),0)["hard"])
    def test_critical(self):
        self.assertTrue(Controller(self.c).sample(0,self.t,0,True)["hard"])
    def test_stale(self):
        ctl=Controller(self.c);ctl.sample(0,self.t,0)
        with self.assertRaises(RuntimeError):ctl.sample(2,self.t,0)
    def test_validation(self):
        self.c["limits"]["cpu"][3]=99
        with self.assertRaises(ValueError):validate(self.c)
    def test_lease(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"lease.json"
            self.assertFalse(permitted(p,10))
            write(p,dict(run=True,issued=10,expires=11.5))
            self.assertTrue(permitted(p,10.5));self.assertFalse(permitted(p,11.5))
            write(p,dict(run=True,issued=10,expires=99))
            self.assertFalse(permitted(p,10.5))
    def test_operation_checkpoint(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);now=time.monotonic()
            write(p/"lease.json",dict(run=True,issued=now,expires=now+1.5))
            called=[]
            b=Boundary(p,lambda:None,lambda:called.append("sync"))
            self.assertEqual(b.call(lambda:42),42);self.assertEqual(called,["sync"])
            self.assertEqual(json.loads((p/"operation.json").read_text())["state"],"idle")
            data=p/"weights";data.write_bytes(b"test")
            r=checkpoint(p/"events.jsonl","job",2,data)
            self.assertEqual(r["bytes"],4)
    def test_output_inventory_and_analysis(self):
        from workload_manager.data import inventory,record_outputs
        from workload_manager.analysis import summarize
        from workload_manager.state import event
        with tempfile.TemporaryDirectory() as d:
            p=Path(d); output=p/"output";output.mkdir()
            old=inventory(output)
            (output/"image.png").write_bytes(b"image")
            record_outputs(p/"outputs.json",old,inventory(output))
            self.assertIn("image.png",json.loads((p/"outputs.json").read_text())["created_or_modified"])
            event(p/"telemetry.jsonl","sample",temperatures=self.t)
            event(p/"operations.jsonl","completed",operation="one")
            result=summarize(p)
            self.assertEqual(result["completed_operations"],1)
            self.assertEqual(result["temperatures"]["cpu"]["max_c"],40)
    def test_public_api_independent_of_inputs(self):
        from workload_manager import Boundary as PublicBoundary
        with patch.dict(os.environ,{},clear=True):
            with self.assertRaises(RuntimeError):
                PublicBoundary.from_environment(sync=lambda:None)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);calls=[];now=time.monotonic()
            write(p/"lease.json",dict(run=True,issued=now,expires=now+1.5))
            with patch.dict(os.environ,{"GPU_LOAD_MANAGER_RUN":d}):
                b=PublicBoundary.from_environment(sync=lambda:calls.append("completed"))
                self.assertEqual(b.call(sum,[1,2,3]),6)
                self.assertEqual(b.call(lambda item: item.upper(),"example"),"EXAMPLE")
                with self.assertRaises(TypeError):
                    PublicBoundary.from_environment(sync=None)
            self.assertEqual(calls,["completed","completed"])
    def test_boundary_failure(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);now=time.monotonic()
            write(p/"lease.json",dict(run=True,issued=now,expires=now+1.5))
            b=Boundary(p,lambda:None,lambda:None)
            with self.assertRaises(ZeroDivisionError):b.call(lambda:1/0)
            self.assertEqual(json.loads((p/"operation.json").read_text())["state"],"idle")

if __name__=="__main__":unittest.main()
