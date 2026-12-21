import os,tempfile,time,unittest
from pathlib import Path
from unittest.mock import Mock,patch
from workload_manager.campaign import Campaign,retry_decision,source5_complete,RETRYABLE
from workload_manager.recovery import source4_state
from workload_manager.numerical import NumericalRecovery,Nonfinite
from workload_manager.state import save_checkpoint,verify_checkpoint,write
from workload_manager.adapter import Boundary
from workload_manager.runtime import clean_environment

class Tests(unittest.TestCase):
    def test_source4(self):
        m=["amdgpu 0000:34:00.0: Queue preemption failed","amdgpu 0000:34:00.0: Failed to evict process queues",
           "amdgpu: Failed to quiesce KFD","amdgpu 0000:34:00.0: GPU reset begin!. Source:  4",
           "amdgpu 0000:34:00.0: GPU reset succeeded, trying to resume",
           "amdgpu 0000:34:00.0: GPU reset(11) succeeded!","amdgpu 0000:34:00.0: [drm] device wedged, but recovered through reset"]
        self.assertEqual(source4_state(m[:-1]),"PENDING")
        self.assertEqual(source4_state(m),"COMPLETE")
        with self.assertRaises(RuntimeError):source4_state(m+["page fault"])
    def test_source5(self):
        bdf="0000:34:00.0";p="amdgpu "+bdf+": "
        m=[p+"GPU reset begin!. Source:  5",p+"GPU reset succeeded, trying to resume",p+"GPU reset(12) succeeded!",p+"[drm] device wedged, but recovered through reset"]
        self.assertFalse(source5_complete(m[:2],bdf));self.assertTrue(source5_complete(m,bdf))
        with self.assertRaises(RuntimeError):source5_complete(m+["fault"],bdf)
        with self.assertRaises(RuntimeError):source5_complete(m,"0000:33:00.0")
    def test_retry_limit(self):
        for x in RETRYABLE:
            self.assertEqual(retry_decision(x,4,False),"thermal")
            self.assertEqual(retry_decision(x,5,False),"exhausted")
        self.assertEqual(retry_decision("NUMERICAL_FAILURE",0,True),"exhausted")
        self.assertEqual(retry_decision("UNVERIFIED_WORK",0,False),"suspend")
    def test_campaign_continues_after_exhaustion(self):
        with tempfile.TemporaryDirectory() as d:
            camp=Campaign.__new__(Campaign);camp.root=Path(d)
            camp.planned_reset=Mock();camp.recover=Mock();camp.validate_gpu=Mock()
            camp.execute=Mock(side_effect=["COMPUTE_STALL"]*6+["COMPLETED"])
            rows=camp.run([dict(id="one"),dict(id="two")])
            self.assertEqual(rows,[dict(id="one",outcome="RETRY_LIMIT_EXCEEDED",attempts=6),dict(id="two",outcome="COMPLETED",attempts=1)])
            self.assertEqual(camp.planned_reset.call_count,8)
    def test_failed_validation_never_retries(self):
        with tempfile.TemporaryDirectory() as d:
            camp=Campaign.__new__(Campaign);camp.root=Path(d)
            camp.planned_reset=Mock(side_effect=RuntimeError("validation failed"));camp.execute=Mock()
            with self.assertRaises(RuntimeError):camp.run([dict(id="one")])
            camp.execute.assert_not_called()
    def test_independent_numerical_restart(self):
        with tempfile.TemporaryDirectory() as d:
            c=Campaign.__new__(Campaign);c.root=Path(d)
            c.planned_reset=Mock();c.recover=Mock();c.validate_gpu=Mock()
            c.execute=Mock(side_effect=["NUMERICAL_FAILURE","NUMERICAL_FAILURE","COMPLETED"])
            rows=c.run([dict(id="one"),dict(id="two")])
            self.assertEqual(rows[0]["outcome"],"NUMERICAL_FAILURE")
            self.assertEqual(rows[0]["attempts"],2);self.assertEqual(rows[1]["outcome"],"COMPLETED")
            self.assertEqual(c.validate_gpu.call_count,2)
    def test_checkpoint_integrity(self):
        with tempfile.TemporaryDirectory() as d:
            r=save_checkpoint(d,"one",2,lambda p:p.write_bytes(b"weights"),lambda p:p.read_bytes()==b"weights")
            self.assertTrue(verify_checkpoint(r).exists())
            Path(r["artifact"]).write_bytes(b"corrupt")
            with self.assertRaises(RuntimeError):verify_checkpoint(r)
            with self.assertRaises(RuntimeError):save_checkpoint(d,"one",3,lambda p:p.write_bytes(b"bad"),lambda p:False)
    def test_numerical_recheck_rollback_restart(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);b=Mock();b.root=p;b.call.side_effect=lambda fn,*a:fn(*a)
            r=save_checkpoint(p,"job",0,lambda p:p.write_bytes(b"x"),lambda p:True)
            recheck=Mock(return_value=False);restore=Mock();resume=Mock()
            n=NumericalRecovery(b,device="cuda:0",recheck=recheck,arithmetic=lambda:True,restore=restore,validate=lambda:True,resume=resume)
            i=Nonfinite("parameter",["weight"])
            self.assertEqual(n.recover(i,1,initial=r),"rollback")
            self.assertEqual(n.recover(i,2,initial=r),"reinitialize")
            with self.assertRaises(SystemExit) as e:n.recover(i,3,initial=r)
            self.assertEqual(e.exception.code,76);self.assertEqual(recheck.call_count,9)
            self.assertEqual(restore.call_count,2);resume.assert_not_called()
    def test_transient_requires_arithmetic(self):
        with tempfile.TemporaryDirectory() as d:
            b=Mock();b.root=Path(d);b.call.side_effect=lambda fn,*a:fn(*a)
            resume=Mock();n=NumericalRecovery(b,device="/GPU:0",recheck=lambda e:True,arithmetic=lambda:False,restore=Mock(),validate=lambda:True,resume=resume)
            with self.assertRaises(SystemExit):n.recover(Nonfinite("loss",["loss"]),1)
            resume.assert_not_called()
    def test_abort_ack_before_operation(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);now=time.monotonic();write(p/"lease.json",dict(run=True,issued=now,expires=now+1.5))
            write(p/"abort.json",dict(kind="CONTROLLED_EMERGENCY"))
            b=Boundary(p,lambda:None,lambda:None);fn=Mock()
            with self.assertRaises(SystemExit) as e:b.call(fn)
            self.assertEqual(e.exception.code,75);fn.assert_not_called()
            self.assertTrue((p/"controlled_abort.json").exists())
    def test_runtime_isolation(self):
        with patch.dict(os.environ,{"HSA_OVERRIDE_GFX_VERSION":"10.3.0","LD_LIBRARY_PATH":"/wrong","ROCM_PATH":"/wrong","PYTHONPATH":"/wrong"}):
            e=clean_environment()
            self.assertEqual(e["HSA_OVERRIDE_GFX_VERSION"],"10.3.0")
            for k in ("LD_LIBRARY_PATH","ROCM_PATH","PYTHONPATH"):self.assertNotIn(k,e)
if __name__=="__main__":unittest.main()
