"""Output inventory and application-owned checkpoint metadata; no file mutation."""
from pathlib import Path
from .state import write

def inventory(root):
    root=Path(root).resolve()
    result={}
    for p in root.rglob("*"):
        if p.is_symlink() or not p.is_file():continue
        try:
            st=p.stat()
            result[str(p.relative_to(root))]={"bytes":st.st_size,"mtime_ns":st.st_mtime_ns}
        except FileNotFoundError:continue
    return result

def record_outputs(path,before,after):
    # Metadata only: no image contents, prompt contents or model files copied.
    changed={k:v for k,v in after.items() if before.get(k)!=v}
    write(path,{"created_or_modified":changed,"removed":sorted(set(before)-set(after))})
