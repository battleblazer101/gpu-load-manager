"""ComfyUI custom node entrypoint: opt-in denoiser pacing."""
import os
from workload_manager.adapter import Boundary

class GPULoadManager:
    @classmethod
    def INPUT_TYPES(cls):return {"required":{"model":("MODEL",)}}
    RETURN_TYPES=("MODEL",)
    FUNCTION="attach"
    CATEGORY="gpu/load manager"
    def attach(self,model):
        import torch
        import comfy.model_management as mm
        if not torch.cuda.is_available() or not torch.version.hip:
            raise RuntimeError("GPU Load Manager requires AMD ROCm PyTorch")
        root=os.environ.get("GPU_LOAD_MANAGER_RUN")
        if not root:raise RuntimeError("Launch ComfyUI through GPU Load Manager")
        device=getattr(model,"load_device",None)
        if getattr(device,"type",None)!="cuda":raise RuntimeError("MODEL must target ROCm GPU")
        clone=model.clone()
        previous=clone.model_options.get("model_function_wrapper")
        if getattr(previous,"_glm_wrapper",False):raise RuntimeError("MODEL already managed")
        b=Boundary(root,mm.throw_exception_if_processing_interrupted,lambda:torch.cuda.synchronize(device))
        def checked(fn,*args,**kwargs):
            result=fn(*args,**kwargs)
            if hasattr(torch,"is_tensor") and torch.is_tensor(result) and not bool(torch.isfinite(result).all().item()):
                _nonfinite(root,"forward","denoiser_output")
            return result
        def wrapped(fn,args):
            if previous is not None:return b.call(checked,previous,fn,args)
            return b.call(checked,fn,args["input"],args["timestep"],**args["c"])
        wrapped._glm_wrapper=True
        clone.set_model_unet_function_wrapper(wrapped)
        return (clone,)

def _nonfinite(root,stage,name):
    import time
    from pathlib import Path
    from workload_manager.state import write
    write(Path(root)/"numerical_failure.json",dict(kind="NONFINITE",device="cuda:0",step=1,stage=stage,invalid=[name],monotonic=time.monotonic()))
    raise RuntimeError("Nonfinite "+name)

class GLMValidateImage:
    @classmethod
    def INPUT_TYPES(cls):return {"required":{"image":("IMAGE",)}}
    RETURN_TYPES=("IMAGE",)
    FUNCTION="validate"
    CATEGORY="gpu/load manager"
    def validate(self,image):
        import torch
        if not bool(torch.isfinite(image).all().item()):
            # CPU VAE failures are not proof of GPU numerical failure.
            raise RuntimeError("Nonfinite decoded image; output rejected")
        return (image,)

NODE_CLASS_MAPPINGS={"GPULoadManager":GPULoadManager,"GLMValidateImage":GLMValidateImage}
NODE_DISPLAY_NAME_MAPPINGS={"GPULoadManager":"GPU Load Manager (ROCm)","GLMValidateImage":"GPU Load Manager - Validate Image"}
