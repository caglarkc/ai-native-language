"""Non-launching EGT-17 fixed-token observation kernel; not a readiness gate."""
import math
import time

PROMPT_IDS = (1, 1082, 1616)
MAX_NEW = 384


def observe(model, torch, clock=time.monotonic):
    """Caller must independently prove model, lease, hardware and isolation first."""
    if not torch.cuda.is_available() or torch.cuda.device_count() != 1:
        raise ValueError("one GPU required")
    if not torch.cuda.is_bf16_supported(including_emulation=False):
        raise ValueError("native BF16 required")
    parameters = list(model.parameters())
    if not parameters or any(p.requires_grad for p in parameters):
        raise ValueError("model must be frozen")
    if any(p.is_floating_point() and p.dtype != torch.bfloat16 for p in parameters):
        raise ValueError("non-BF16 parameter")
    if any(p.device.type != "cuda" or p.device.index not in (None, 0) for p in parameters):
        raise ValueError("unexpected device")
    ids = torch.tensor([list(PROMPT_IDS)], dtype=torch.long, device="cuda:0")
    model.eval()
    torch.cuda.reset_peak_memory_stats()
    torch.cuda.synchronize()
    start = clock()
    with torch.inference_mode():
        output = model.generate(input_ids=ids, do_sample=False, num_beams=1,
                                max_new_tokens=MAX_NEW, use_cache=True)
    torch.cuda.synchronize()
    elapsed = clock() - start
    if type(elapsed) not in (int, float) or not math.isfinite(elapsed) or elapsed <= 0:
        raise ValueError("invalid generation time")
    if len(output.shape) != 2 or output.shape[0] != 1:
        raise ValueError("output shape")
    count = int(output.shape[1]) - len(PROMPT_IDS)
    if not 1 <= count <= MAX_NEW or not bool(torch.equal(output[0, :len(PROMPT_IDS)], ids[0])):
        raise ValueError("invalid generated sequence")
    peak = torch.cuda.max_memory_allocated()
    if type(peak) is not int or peak <= 0:
        raise ValueError("invalid peak")
    return {"prompt_tokens": len(PROMPT_IDS), "generated_tokens": count,
            "generation_seconds": elapsed, "peak_cuda_bytes": peak,
            "max_new_tokens": MAX_NEW}
