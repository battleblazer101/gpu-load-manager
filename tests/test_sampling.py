import errno,tempfile,unittest
from pathlib import Path
from workload_manager.policy import example
from workload_manager.sampling import Sampling
from workload_manager.state import permitted,write
from workload_manager.supervisor import lease

class Clock:
    now=0
    def __call__(self):return self.now

class Sensor:
    def __init__(self,clock):
        self.clock=clock;self.cpu=40;self.delay=0;self.err=None
    def read(self):
        self.clock.now+=self.delay
        if self.err:raise OSError(self.err,"test")
        return (dict(cpu=self.cpu,gpu=39,ram=43,nvme=40),
                dict(gpu_busy_percent=0,mem_info_vram_used=1,mem_info_gtt_used=1),
                False,{},{})

class Tests(unittest.TestCase):
    def setup_monitor(self):
        clock=Clock();sensors=Sensor(clock);m=Sampling(example(),sensors,clock)
        return clock,sensors,m
    def test_gap_revokes_and_retains_heat_memory(self):
        clock,s,m=self.setup_monitor()
        s.cpu=65;m.sample()
        clock.now=2;s.cpu=40
        d=m.sample()
        self.assertEqual(d["gap"],"Stale sensor history")
        self.assertFalse(d["run"]);self.assertFalse(d["ready"])
        self.assertEqual(d["ewma"]["cpu"],65)
        for i in range(1,13):
            clock.now=2+i*.5;d=m.sample()
            if i<12:self.assertFalse(d["run"])
        self.assertTrue(d["run"])
        self.assertFalse(d["ready"])
    def test_late_hard_ceiling_is_not_hidden(self):
        clock,s,m=self.setup_monitor();m.sample()
        clock.now=2;s.cpu=85
        d=m.sample()
        self.assertTrue(d["hard"]);self.assertFalse(d["run"])
    def test_slow_reads_do_not_allow_execution(self):
        clock,s,m=self.setup_monitor();m.sample()
        clock.now=.5;s.delay=1.6
        d=m.sample()
        self.assertEqual(d["gap"],"Slow sensor read")
        self.assertFalse(d["run"]);self.assertFalse(d["ready"])
        self.assertFalse(m.controller.history)
    def test_temporary_busy_bounded(self):
        clock,s,m=self.setup_monitor();m.sample()
        s.err=errno.EBUSY;clock.now=1
        self.assertFalse(m.sample()["run"])
        clock.now=3
        with self.assertRaisesRegex(RuntimeError,"unavailable"):m.sample()
    def test_persistent_gaps_stop(self):
        clock,s,m=self.setup_monitor();m.sample()
        for i in range(1,6):
            clock.now=i*2
            self.assertFalse(m.sample()["run"])
        clock.now=12
        with self.assertRaisesRegex(RuntimeError,"recovery timeout"):m.sample()
    def test_long_gap_fails_closed(self):
        clock,s,m=self.setup_monitor();m.sample();clock.now=3.1
        with self.assertRaisesRegex(RuntimeError,"safety window"):m.sample()
    def test_watchdog_latch_and_expired_sample(self):
        import time
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            lease(root,True,1.5,time.monotonic()-2)
            self.assertFalse(permitted(root/"lease.json"))
            lease(root,True,1.5)
            self.assertTrue(permitted(root/"lease.json"))
            write(root/"watchdog_stop.json",{"monotonic":time.monotonic()})
            self.assertFalse(permitted(root/"lease.json"))
            lease(root,True,1.5)
            self.assertFalse(permitted(root/"lease.json"))

if __name__=="__main__":unittest.main()
