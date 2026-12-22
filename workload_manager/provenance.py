"""Small reproducibility record; no private datasets, prompts or model contents."""
import hashlib
import json
import platform
import sys
from pathlib import Path
from .state import write
from . import __version__

def record(root,config,sensors):
    code=Path(__file__).parent
    hashes={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(code.glob("*.py"))}
    policy=hashlib.sha256(json.dumps(config,sort_keys=True,allow_nan=False).encode()).hexdigest()
    write(Path(root)/"provenance.json",dict(schema=3,version=__version__,python=sys.version,
          os=platform.platform(),config_sha256=policy,source_sha256=hashes,
          sensors={role:[dict(path=str(p.resolve()),unit="celsius",source="Linux hwmon") for p in paths]
                   for role,paths in getattr(sensors,"paths",{}).items()},
          gpu=str(getattr(sensors,"gpu","unavailable")),
          validation="reference policy; target hardware validation required"))
