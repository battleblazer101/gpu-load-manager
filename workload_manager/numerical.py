"""Session 007 numerical recovery, with application-owned state and GPU checks."""
import math, os, time
from pathlib import Path
from .state import event, write, read, checkpoint

class Nonfinite(Exception):
    def __init__(self, stage, invalid):
        if not isinstance(stage,str) or not stage or not invalid or not all(isinstance(x,str) for x in invalid):
            raise ValueError("A named numerical incident is required")
        self.stage, self.invalid = stage, list(invalid)
        super().__init__(stage)

class NumericalRecovery:
    """All callbacks run through the cooperative boundary. Restore must include
    optimizer, RNG, cursor and any application state needed for exact replay.
    Never commit an invalid or ambiguous update.
    """
    def __init__(self,boundary, *, device, recheck, arithmetic, restore, validate, resume):
        if device not in ("cuda:0","/GPU:0"):raise ValueError("GPU device required")
        self.b=boundary;self.root=boundary.root;self.device=device
        self.recheck=recheck;self.arithmetic=arithmetic;self.restore=restore
        self.validate=validate;self.resume=resume
        self.incidents=0;self.rolled=False;self.initialized=False
    def log(self,kind,**kw):event(self.root/"numerical_recovery.jsonl",kind,**kw)
    def recover(self,incident,step,latest=None,initial=None):
        from .state import verify_checkpoint
        self.incidents+=1
        self.log("NONFINITE",stage=incident.stage,invalid=incident.invalid,step=step)
        def fail(reason):
            self.log("NUMERICAL_EXHAUSTED",reason=reason)
            write(self.root/"numerical_failure.json",dict(kind="NONFINITE",device=self.device,
                  step=max(1,step),stage=incident.stage,invalid=incident.invalid,monotonic=time.monotonic()))
            raise SystemExit(76)
        if self.incidents>3:fail("incident_budget")
        try:
            checks=[]
            for _ in range(3):
                checks.append(self.b.call(self.recheck,incident) is True)
                self.log("RECHECK",finite=checks[-1])
            ok=self.b.call(self.arithmetic) is True
            self.log("IN_CONTEXT_GPU_VALIDATION",passed=ok)
            if not ok:fail("arithmetic_validation_failed")
            if all(checks):
                # The application decides whether the interrupted operation committed.
                self.b.call(self.resume,incident)
                if self.b.call(self.validate) is not True:fail("resume_invalid")
                self.log("TRANSIENT_RESUME");return "transient"
            if not self.rolled and (latest or initial):
                receipt=latest or initial;self.rolled=True;kind="rollback"
            elif not self.initialized and initial:
                receipt=initial;self.initialized=True;kind="reinitialize"
            else:fail("recovery_budget")
            verify_checkpoint(receipt)
            self.b.call(self.restore,receipt)
            if self.b.call(self.validate) is not True:fail("restore_invalid")
            self.log("RESTORED",action=kind,step=receipt["step"])
            return kind
        except Nonfinite:fail("invalid_state_during_recovery")
