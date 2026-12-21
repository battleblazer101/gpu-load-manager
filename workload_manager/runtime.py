"""Fresh per-job GPU runtime activation (no parent GPU imports)."""
import os
from pathlib import Path

def activated(command):
    python=Path(command[0])
    if not python.is_absolute() or not (python.parent/"activate").is_file():
        raise ValueError("Explicit virtual environment Python required")
    # Use exec to retain PID/process group; source the selected activation only.
    return ["/bin/bash","-c",'set -e; p="$1"; shift; source "${p%/*}/activate"; exec "$p" -u -X faulthandler "$@"',"glm",*command]

def clean_environment():
    env={k:os.environ[k] for k in ("HOME","USER","LOGNAME","LANG","LC_ALL","LC_CTYPE","TZ","TMPDIR","TERM","HSA_OVERRIDE_GFX_VERSION") if k in os.environ}
    env.update(PATH="/usr/local/bin:/usr/bin:/bin",PYTHONUNBUFFERED="1",PYTHONFAULTHANDLER="1")
    return env
