"""Bounded, fail-closed recovery from temporary sensor sampling gaps."""
import errno,time
from .policy import Controller,StaleHistory

class Sampling:
    """Maintain the distinction between stale history and an unavailable sensor.

    A valid late reading still enforces emergency thresholds. No permissions
    are granted across a gap; resume requires uninterrupted fresh history.
    """
    def __init__(self,config,sensors,clock=time.monotonic):
        self.c=config;self.sensors=sensors;self.clock=clock
        self.controller=Controller(config)
        self.last_valid=None;self.gap_started=None;self.last_gap=None

    def _gap(self,now,reason):
        self.controller.invalidate(now)
        if self.gap_started is None:self.gap_started=now
        self.last_gap=now
        if now-self.gap_started>=10:
            raise RuntimeError("Sensor gap recovery timeout: "+reason)

    def sample(self):
        started=self.clock()
        try:
            t,r,crit,raw,alarms=self.sensors.read()
        except OSError as e:
            if e.errno not in (errno.EBUSY,errno.EAGAIN,errno.EINTR):raise
            now=self.clock()
            if self.last_valid is None or now-self.last_valid>=3:
                raise RuntimeError("Sensor unavailable beyond safety window") from e
            self._gap(now,f"sensor errno {e.errno}")
            return dict(run=False,ready=False,hard=False,emergency=False,
                        gap=f"sensor errno {e.errno}",sample_started=started)
        now=self.clock()
        gap=None
        try:
            d=self.controller.sample(now,t,r["gpu_busy_percent"],crit,r)
        except StaleHistory:
            self._gap(now,"Stale sensor history")
            gap="Stale sensor history"
            d=self.controller.sample(now,t,r["gpu_busy_percent"],crit,r)
        if now-started>self.c["lease_s"]:
            # The returned reading may still indicate a ceiling: do not hide it.
            # But never count a slow read toward fresh history or issue a lease.
            self._gap(now,"Slow sensor read")
            gap="Slow sensor read"
            if self.last_valid is None or now-self.last_valid>=3:
                raise RuntimeError("Sensor read exceeded safety window")
        else:
            if self.last_valid is not None and now-self.last_valid>=3:
                raise RuntimeError("Sensor sampling exceeded safety window")
            self.last_valid=now
        if self.gap_started is not None:
            if now-self.last_gap>=6:
                self.gap_started=None;self.last_gap=None
            else:
                if now-self.gap_started>=10:
                    raise RuntimeError("Sensor gap recovery timeout")
                d["run"]=False;d["ready"]=False
        return dict(d,critical=crit,temperatures=t,resource=r,raw=raw,alarms=alarms,
                    gap=gap,sample_started=started)
