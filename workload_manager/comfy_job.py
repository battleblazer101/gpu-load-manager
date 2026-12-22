"""Finite local ComfyUI API job, preserving an immutable prompt for retries.
Run with the test environment only; never attaches to a production server.
"""
import argparse,json,os,subprocess,sys,time,urllib.request,urllib.error
from pathlib import Path
from .state import write,read,event
from .progress import report_phase

def request(url,body=None):
    data=None if body is None else json.dumps(body).encode()
    req=urllib.request.Request(url,data=data,headers={"Content-Type":"application/json"})
    with urllib.request.urlopen(req,timeout=3) as r:return json.load(r)

def validated_prompt(prompt):
    """Return a copied API prompt with opt-in validation ahead of each SaveImage."""
    import copy
    prompt=copy.deepcopy(prompt)
    saves=[v for v in prompt.values() if isinstance(v,dict) and v.get("class_type")=="SaveImage"]
    if not saves:raise ValueError("Reference job needs at least one SaveImage node")
    for n,node in enumerate(saves):
        link=node.get("inputs",{}).get("images")
        if not isinstance(link,list) or len(link)!=2 or str(link[0]) not in prompt:
            raise ValueError("SaveImage input is not a valid node link")
        ident=str(max([int(k) for k in prompt if str(k).isdigit()]+[0])+1)
        if ident in prompt:raise ValueError("Validation node ID collision")
        prompt[ident]={"class_type":"GLMValidateImage","inputs":{"image":link}}
        node["inputs"]["images"]=[ident,0]
    return prompt

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--prompt",required=True,type=Path);p.add_argument("--port",type=int,default=8189)
    p.add_argument("flags",nargs=argparse.REMAINDER);a=p.parse_args()
    root=Path(os.environ["GPU_LOAD_MANAGER_RUN"])
    prompt=json.loads(a.prompt.read_text())
    if not isinstance(prompt,dict) or not any(isinstance(v,dict) and v.get("class_type")=="GPULoadManager" for v in prompt.values()):
        p.error("Export API-format prompt with GPULoadManager wired into model path")
    prompt=validated_prompt(prompt)
    report_phase(root,"startup")
    url=f"http://127.0.0.1:{a.port}"
    try:request(url+"/system_stats")
    except (OSError,ValueError):pass
    else:raise RuntimeError("Port already occupied; not an exclusive test server")
    flags=a.flags[1:] if a.flags and a.flags[0]=="--" else a.flags
    if any(x=="--listen" or x.startswith("--listen=") or x=="--port" or x.startswith("--port=") for x in flags):
        p.error("The finite job adapter owns listen address and port")
    write(root/"prompt.json",prompt)
    proc=subprocess.Popen([sys.executable,"-u","-X","faulthandler","main.py","--listen","127.0.0.1","--port",str(a.port),*flags])
    try:
        until=time.monotonic()+240
        while time.monotonic()<until:
            if proc.poll() is not None:raise RuntimeError("ComfyUI exited during startup")
            if (root/"abort.json").exists():raise SystemExit(75)
            try:request(url+"/system_stats");break
            except (OSError,ValueError):time.sleep(.5)
        else:raise RuntimeError("ComfyUI startup timeout")
        # No queue submission until a valid supervisor permit.
        from .state import permitted
        while not permitted(root/"lease.json"):
            if (root/"abort.json").exists():raise SystemExit(75)
            if proc.poll() is not None:raise RuntimeError("ComfyUI exited")
            time.sleep(.1)
        report_phase(root,"loading")
        ident=request(url+"/prompt",{"prompt":prompt})["prompt_id"]
        event(root/"events.jsonl","prompt_submitted",prompt_id=ident)
        while True:
            if (root/"numerical_failure.json").exists():raise SystemExit(76)
            if (root/"invalid_output.json").exists():raise SystemExit(77)
            if (root/"abort.json").exists():
                # Supervisor owns escalation; do not terminate a running kernel
                # merely because a pause/abort request was posted.
                while proc.poll() is None and not (root/"controlled_abort.json").exists():
                    time.sleep(.05)
                raise SystemExit(75)
            if proc.poll() is not None:raise RuntimeError("ComfyUI exited during prompt")
            history=request(url+"/history/"+ident)
            if ident in history:
                result=history[ident];write(root/"prompt_result.json",result)
                if result.get("status",{}).get("status_str")!="success":raise RuntimeError("Prompt execution failed")
                images=[img for output in result.get("outputs",{}).values() for img in output.get("images",[]) if img.get("type")=="output"]
                if not images or not (read(root/"valid_output.json") or {}).get("valid"):
                    raise RuntimeError("No validated image output")
                # Verify the actual saved bytes, not just a successful API status.
                import io
                from urllib.parse import urlencode
                from PIL import Image
                report_phase(root,"output_validation")
                for img in images:
                    with urllib.request.urlopen(url+"/view?"+urlencode({k:img[k] for k in ("filename","subfolder","type")}),timeout=10) as response:
                        payload=response.read(32*1024*1024+1)
                    if len(payload)>32*1024*1024:raise RuntimeError("Output exceeds validation size budget")
                    with Image.open(io.BytesIO(payload)) as saved:
                        extrema=saved.convert("RGB").getextrema()
                        if max(hi-lo for lo,hi in extrema)<=1:
                            write(root/"invalid_output.json",dict(valid=False,reason="Degenerate saved image"));raise SystemExit(77)
                write(root/"valid_output.json",dict(valid=True,images=len(images),validation="finite_tensor_and_nonuniform_saved_image"))
                report_phase(root,"teardown")
                return 0
            time.sleep(.5)
    finally:
        # Keep child inside the worker group; supervisor verifies complete release.
        proc.terminate()
        try:proc.wait(timeout=2)
        except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=5)
if __name__=="__main__":sys.exit(main())
