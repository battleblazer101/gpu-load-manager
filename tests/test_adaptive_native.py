import unittest
from workload_manager.policy import Controller,example,StaleHistory

class AdaptiveRecovery(unittest.TestCase):
    def config(self):
        c=example();c.update(recovery_mode="adaptive",mode="adaptive")
        c["limits"]={"cpu":[45,60,70,78],"gpu":[42,60,70,77],"ram":[48,49,51,55],"nvme":[45,55,60,67]}
        return c
    def series(self,c,t,n=3,r=None):
        ctl=Controller(c);r=r or {"mem_info_vram_used":25829376,"mem_info_gtt_used":14135296}
        results=[ctl.sample(i*.5,t,0,resource=r) for i in range(n)]
        return ctl,results
    def test_early_ready_only_with_margin(self):
        ctl,d=self.series(self.config(),{"cpu":38,"gpu":37,"ram":42,"nvme":39})
        self.assertFalse(any(x["ready"] for x in d[:-1]))
        self.assertTrue(d[-1]["ready"]);self.assertEqual(d[-1]["recovery_path"],"adaptive")
    def test_near_limit_is_not_a_fixed_window(self):
        ctl,d=self.series(self.config(),{"cpu":44,"gpu":41,"ram":47,"nvme":44},3)
        self.assertFalse(d[1]["ready"]);self.assertTrue(d[-1]["ready"])
    def test_rising_and_resource_changes_block_early_gate(self):
        ctl=Controller(self.config())
        for i in range(31):
            d=ctl.sample(i*.5,{"cpu":37+i*.03,"gpu":37,"ram":42,"nvme":39},0,resource={"mem_info_vram_used":i*1024*1024,"mem_info_gtt_used":0})
        self.assertFalse(d["ready"])
    def test_missing_resource_cannot_fast_ready(self):
        ctl=Controller(self.config())
        for i in range(31):d=ctl.sample(i*.5,{"cpu":38,"gpu":37,"ram":42,"nvme":39},0)
        self.assertFalse(d["ready"])
    def test_critical_revokes_even_after_ready(self):
        ctl,d=self.series(self.config(),{"cpu":38,"gpu":37,"ram":42,"nvme":39})
        self.assertTrue(d[-1]["ready"])
        x=ctl.sample(1.5,{"cpu":38,"gpu":37,"ram":42,"nvme":39},0,critical=True)
        self.assertTrue(x["hard"]);self.assertFalse(x["ready"]);self.assertFalse(x["run"])
    def test_stale_reacquisition(self):
        ctl,d=self.series(self.config(),{"cpu":38,"gpu":37,"ram":42,"nvme":39})
        with self.assertRaises(StaleHistory):ctl.sample(19,{"cpu":38,"gpu":37,"ram":42,"nvme":39},0)
        ctl.invalidate(19)
        self.assertFalse(ctl.sample(19,{"cpu":38,"gpu":37,"ram":42,"nvme":39},0)["ready"])

class ConfigurableRecovery(unittest.TestCase):
    def config(self):
        c=example();c.update(recovery_mode="adaptive",recovery_samples=5,recovery_timeout_s=90)
        return c
    def test_configured_count(self):
        c=self.config();ctl=Controller(c)
        r={"mem_info_vram_used":1,"mem_info_gtt_used":1}
        t={"cpu":38,"gpu":37,"ram":42,"nvme":39}
        for i in range(4):self.assertFalse(ctl.sample(i*.5,t,0,resource=r)["ready"])
        self.assertTrue(ctl.sample(2,t,0,resource=r)["ready"])
    def test_idle_limit_resets_confirmation(self):
        c=self.config();c["idle_busy_percent"]=0;ctl=Controller(c)
        r={"mem_info_vram_used":1,"mem_info_gtt_used":1};t={"cpu":38,"gpu":37,"ram":42,"nvme":39}
        for i in range(4):ctl.sample(i*.5,t,0,resource=r)
        self.assertFalse(ctl.sample(2,t,1,resource=r)["ready"])
        for i in range(5,9):self.assertFalse(ctl.sample(i*.5,t,0,resource=r)["ready"])
        self.assertTrue(ctl.sample(4.5,t,0,resource=r)["ready"])
    def test_configured_memory_tolerance(self):
        c=self.config();c["recovery_memory_stability_bytes"]=0;ctl=Controller(c)
        t={"cpu":38,"gpu":37,"ram":42,"nvme":39}
        for i in range(8):
            self.assertFalse(ctl.sample(i*.5,t,0,resource={"mem_info_vram_used":i,"mem_info_gtt_used":1})["ready"])
    def test_unsafe_values_rejected(self):
        from workload_manager.policy import validate
        for key,value in (("recovery_samples",1),("recovery_samples",True),("idle_busy_percent",99),
                          ("recovery_memory_stability_bytes",4194305),("recovery_resource_delta_bytes",134217729),
                          ("recovery_rise_tolerance_c_per_s",1),("ewma_tau_s",0),("adaptive_pause_s",0)):
            c=self.config();c[key]=value
            with self.subTest(key=key),self.assertRaises(ValueError):validate(c)

if __name__=="__main__":unittest.main()
