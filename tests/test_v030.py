import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from workload_manager.adapter import Boundary
from workload_manager.state import read,write,permitted
from workload_manager.supervisor import lease
from workload_manager.policy import Controller,example,validate,LEVELS
from workload_manager.progress import Progress,report_phase
from workload_manager.campaign import Campaign
from workload_manager.comfy_job import validated_prompt


class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        lease(self.root,True,1.5)

    def test_two_boundaries_never_report_idle_during_other_work(self):
        running=threading.Event(); release=threading.Event(); second=threading.Event()
        errors=[]
        b1=Boundary(self.root,lambda:None,lambda:None)
        b2=Boundary(self.root,lambda:None,lambda:None)
        def first():
            running.set()
            if not release.wait(2):raise RuntimeError("test release timeout")
        def call(b,fn):
            try:b.call(fn)
            except BaseException as e:errors.append(e)
        t1=threading.Thread(target=call,args=(b1,first));t1.start()
        self.assertTrue(running.wait(1))
        t2=threading.Thread(target=call,args=(b2,second.set));t2.start()
        deadline=time.monotonic()+1
        while not read(self.root/"operation.json")["waiting"] and time.monotonic()<deadline:time.sleep(.005)
        snapshot=read(self.root/"operation.json")
        self.assertEqual(snapshot["state"],"running")
        self.assertEqual(len(snapshot["active"]),1)
        self.assertEqual(len(snapshot["waiting"]),1)
        self.assertFalse(second.is_set())
        lease(self.root,False,0)
        release.set();t1.join(1)
        self.assertFalse(second.is_set())
        self.assertEqual(read(self.root/"operation.json")["state"],"waiting")
        lease(self.root,True,1.5);t2.join(1)
        self.assertTrue(second.is_set());self.assertFalse(errors)
        state=read(self.root/"operation.json")
        self.assertEqual(state["state"],"idle");self.assertEqual(state["completed_count"],2)

    def test_uncertain_sync_is_latched(self):
        sync=Mock(side_effect=RuntimeError("GPU sync failed"))
        b=Boundary(self.root,lambda:None,sync)
        with self.assertRaises(RuntimeError):b.call(lambda:42)
        self.assertEqual(sync.call_count,1)
        self.assertEqual(read(self.root/"operation.json")["state"],"uncertain")
        with self.assertRaisesRegex(RuntimeError,"Uncertain"):
            Boundary(self.root,lambda:None,lambda:None).call(lambda:42)

    def test_nested_is_rejected(self):
        b=Boundary(self.root,lambda:None,lambda:None)
        with self.assertRaisesRegex(RuntimeError,"Nested"):
            b.call(lambda:b.call(lambda:42))
        self.assertEqual(read(self.root/"operation.json")["state"],"idle")

    def test_foreign_process_rejected(self):
        b=Boundary(self.root,lambda:None,lambda:None);b.call(lambda:42)
        p=subprocess.run([sys.executable,"-c","from workload_manager.adapter import Boundary; import sys; Boundary(sys.argv[1],lambda:None,lambda:None).call(lambda:9)",str(self.root)],capture_output=True,text=True)
        self.assertNotEqual(p.returncode,0)
        self.assertIn("Unsupported multi-process",p.stderr)

    def test_abort_revokes_lease(self):
        write(self.root/"abort.json",dict(kind="test"))
        lease(self.root,True,1.5)
        self.assertFalse(permitted(self.root/"lease.json"))
        b=Boundary(self.root,lambda:None,lambda:None)
        with self.assertRaises(SystemExit):b.call(lambda:42)
        self.assertTrue((self.root/"controlled_abort.json").exists())

    def test_registry_stress(self):
        b=Boundary(self.root,lambda:None,lambda:None)
        errors=[]
        def execute():
            try:
                for _ in range(10):b.call(lambda:1)
            except BaseException as e:errors.append(e)
        threads=[threading.Thread(target=execute) for _ in range(4)]
        for t in threads:t.start()
        until=time.monotonic()+5
        while any(t.is_alive() for t in threads) and time.monotonic()<until:
            lease(self.root,True,1.5);time.sleep(.02)
        for t in threads:t.join(.3)
        self.assertFalse(any(t.is_alive() for t in threads))
        self.assertFalse(errors)
        state=read(self.root/"operation.json")
        self.assertEqual(state["completed_count"],40)
        self.assertEqual(state["state"],"idle")


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.now=0
        self.t=dict(cpu=38,gpu=37,ram=40,nvme=38)
        self.resource=dict(gpu_busy_percent=0,mem_info_vram_used=1,mem_info_gtt_used=1)
        sensor=SimpleNamespace(gpu=Path("0000:34:00.0"),read=lambda:(dict(self.t),dict(self.resource),False,{},{}))
        self.camp=Campaign(example(),sensor,Path(self.temp.name),Mock(),clock=lambda:self.now,sleep=self.advance)
        self.camp.healthy=Mock();self.camp.refresh=Mock();self.camp.log=Mock()
    def advance(self,seconds):self.now+=seconds
    def test_continuous_ready_reuse_and_reset(self):
        self.camp.recover("after_reset")
        self.assertAlmostEqual(self.now,60)
        first=self.now;self.camp.recover("before_validation")
        self.assertLess(self.now-first,1)
        self.assertTrue(any(x.args[0]=="RB004_REUSED" for x in self.camp.log.call_args_list))
        self.camp.new_window("reset");first=self.now
        self.camp.recover("after_reset")
        self.assertGreaterEqual(self.now-first,60)
    def test_gap_requires_full_reacquisition(self):
        self.camp.recover("a");self.advance(5);start=self.now
        self.camp.recover("b")
        self.assertGreaterEqual(self.now-start,60)
    def test_over_limit_and_deadline(self):
        self.t["cpu"]=50
        with self.assertRaisesRegex(RuntimeError,"RECOVERY_TIMEOUT"):self.camp.recover("a",deadline=12)
        self.assertEqual(self.now,12)
    def test_resource_change_cannot_reuse(self):
        self.camp.recover("a")
        self.resource["mem_info_vram_used"]=256*1024*1024
        with self.assertRaisesRegex(RuntimeError,"RECOVERY_TIMEOUT"):self.camp.recover("b",deadline=self.now+5)


class PolicyProgressTests(unittest.TestCase):
    def test_all_requested_levels_protect_hard_limits(self):
        for level in ("conservative","normal","aggressive","extreme"):
            for mode in ("sustained","burst","adaptive"):
                c=example();c.update(level=level,mode=mode)
                ctl=Controller(c);d=ctl.sample(0,dict(cpu=85,gpu=39,ram=43,nvme=39),0)
                self.assertTrue(d["hard"]);self.assertFalse(d["run"])
                self.assertEqual(d["effective_level"],"emergency")
                self.assertEqual(d["concurrency_cap"],1)
        self.assertEqual(len(LEVELS),7)
        c=example();c["level"]="emergency"
        with self.assertRaises(ValueError):validate(c)
        c=example();c["unknown"]=True
        with self.assertRaises(ValueError):validate(c)
    def test_mutation_does_not_change_limits(self):
        c=example();ctl=Controller(c);c["limits"]["cpu"][3]=100
        self.assertTrue(ctl.sample(0,dict(cpu=85,gpu=39,ram=43,nvme=39),0)["hard"])
    def test_bounded_operation_drain(self):
        c=example();c["phase_budgets"]["computing"]=120
        p=Progress(c,0,500)
        op=dict(state="running",active={"x":{"started":1}})
        phase=dict(phase="computing",monotonic=1)
        self.assertIsNone(p.check(100,op,phase,False))
        self.assertEqual(p.check(121,op,phase,False),"COMPUTE_STALL")
        self.assertEqual(p.check(500,op,phase,False),"WORKER_TIMEOUT")
    def test_wait_for_permit_not_compute_stall(self):
        p=Progress(example(),0,300)
        self.assertIsNone(p.check(200,dict(state="waiting"),None,False))
        self.assertEqual(p.check(300,dict(state="waiting"),None,False),"WORKER_TIMEOUT")
    def test_phase_not_refreshed_by_heartbeat(self):
        p=Progress(example(),0,500)
        phase=dict(phase="loading",monotonic=0)
        self.assertIsNone(p.check(179,{},phase,True))
        self.assertEqual(p.check(180,{},phase,True),"COMPUTE_STALL")
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);report_phase(root,"loading")
            before=read(root/"phase.json");report_phase(root,"loading")
            self.assertEqual(before,read(root/"phase.json"))
    def test_prompt_validation_preserves_original(self):
        original={"1":{"class_type":"VAEDecode","inputs":{}},"2":{"class_type":"SaveImage","inputs":{"images":["1",0]}}}
        changed=validated_prompt(original)
        self.assertEqual(original["2"]["inputs"]["images"],["1",0])
        ident=changed["2"]["inputs"]["images"][0]
        self.assertEqual(changed[ident]["class_type"],"GLMValidateImage")
        self.assertEqual(changed[ident]["inputs"]["image"],["1",0])
    def test_adaptive_observation(self):
        c=example();c["mode"]="adaptive";ctl=Controller(c)
        ctl.observe_work([1,2,3]);self.assertEqual(ctl.active_mode,"burst")
        ctl.observe_work([1,2,10]);self.assertEqual(ctl.active_mode,"sustained")
