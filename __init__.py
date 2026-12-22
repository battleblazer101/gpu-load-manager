"""ComfyUI custom node entrypoint: opt-in denoiser pacing."""
import os
from workload_manager.adapter import Boundary
from workload_manager.progress import report_phase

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
        report_phase(root,"loading")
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
            report_phase(root,"computing")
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

def _invalid_image(root,reason):
    if root:
        from pathlib import Path
        from workload_manager.state import write
        write(Path(root)/"invalid_output.json",dict(valid=False,reason=reason))
    raise RuntimeError(reason)


class GLMValidateImage:
    @classmethod
    def INPUT_TYPES(cls):return {"required":{"image":("IMAGE",)}}
    RETURN_TYPES=("IMAGE",)
    FUNCTION="validate"
    CATEGORY="gpu/load manager"
    def validate(self,image):
        import torch
        root=os.environ.get("GPU_LOAD_MANAGER_RUN")
        if root:report_phase(root,"output_validation")
        if not bool(torch.isfinite(image).all().item()):
            # CPU VAE failures are not proof of GPU numerical failure.
            _invalid_image(root,"Nonfinite decoded image; output rejected")
        # A completely black or uniform generated image is not accepted by
        # this opt-in reference validation node. Not a semantic quality test.
        if image.ndim!=4 or image.shape[0]<1 or image.numel()==0:
            _invalid_image(root,"Invalid image tensor shape")
        for frame in image:
            if float(frame.max().item()-frame.min().item())<=1/255:
                _invalid_image(root,"Degenerate image output; rejected")
        if root:
            from pathlib import Path
            from workload_manager.state import write
            write(Path(root)/"valid_output.json",dict(valid=True,images=int(image.shape[0]),validation="finite_nonuniform"))

        return (image,)

NODE_CLASS_MAPPINGS={"GPULoadManager":GPULoadManager,"GLMValidateImage":GLMValidateImage}
NODE_DISPLAY_NAME_MAPPINGS={"GPULoadManager":"GPU Load Manager (ROCm)","GLMValidateImage":"GPU Load Manager - Validate Image"}
