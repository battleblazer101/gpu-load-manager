"""ComfyUI custom node entrypoint: opt-in denoiser pacing."""
import os
from .workload_manager.adapter import Boundary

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
        def wrapped(fn,args):
            if previous is not None:return b.call(previous,fn,args)
            return b.call(fn,args["input"],args["timestep"],**args["c"])
        wrapped._glm_wrapper=True
        clone.set_model_unet_function_wrapper(wrapped)
        return (clone,)

NODE_CLASS_MAPPINGS={"GPULoadManager":GPULoadManager}
NODE_DISPLAY_NAME_MAPPINGS={"GPULoadManager":"GPU Load Manager (ROCm)"}
