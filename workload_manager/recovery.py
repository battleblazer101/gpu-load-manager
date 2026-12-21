"""Bounded progress and reset evidence helpers for Session 007."""
import math,re

STALL_S=10.0
SETTLE_S=30.0
QUIET_S=3.0
SOURCE4_PATTERNS=(
    r'Queue preemption failed',r'Failed to evict process queues',r'Failed to quiesce KFD',
    r'GPU reset begin!\. Source:\s*4$',r'GPU reset succeeded, trying to resume',
    r'GPU reset\(\d+\) succeeded!',r'device wedged, but recovered through reset',
)

def source4_state(messages):
    """Only the documented ordered fault sequence is recoverable; no arbitrary fault masking."""
    if len(messages)>len(SOURCE4_PATTERNS) or any(
        not re.search(pattern,message,re.I)
        for pattern,message in zip(SOURCE4_PATTERNS,messages)):
        raise RuntimeError('Unreviewed GPU fault sequence: '+str(messages))
    if not messages:return 'NONE'
    return 'COMPLETE' if len(messages)==len(SOURCE4_PATTERNS) else 'PENDING'

def progress_stalled(now,ready,run,changed,op,limit=STALL_S):
    """Completion receipts only; new permit intervals get a fresh bounded deadline."""
    if not run:return False
    last=max(ready,changed if changed is not None else ready)
    if isinstance(op,dict):
        stamp=op.get('monotonic') if op.get('phase')=='end' else op.get('last_completed_monotonic')
        observed=op.get('monotonic')
        if (isinstance(stamp,(int,float)) and math.isfinite(stamp)
                and isinstance(observed,(int,float)) and ready<=stamp<=observed<=now):
            last=max(last,stamp)
    return now-last>=limit

def recoverable_cleanup(ex):
    return ((isinstance(ex,OSError) and ex.errno==16)
            or (isinstance(ex,RuntimeError) and str(ex).startswith('Unexpected GPU driver event: ')))
