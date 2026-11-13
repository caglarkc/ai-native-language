"""MLX worker function, not a stand-alone runner or authorization gate.

The caller must prove preregistration and rights, enforce isolation and budget,
pass a verified local artifact and retain both files even on failure.
"""
import hashlib
import json
import os
import resource
import time
from pathlib import Path


def run(model_path, messages, output_path, metrics_path, *, max_tokens, max_input_tokens, seed=42, receipt_nonce):
    import mlx.core as mx
    from mlx_lm import load, stream_generate
    from mlx_lm.sample_utils import make_sampler
    path=Path(model_path)
    if not path.is_absolute() or not path.is_dir() or not 1 <= max_tokens <= 1024 or not 1 <= max_input_tokens <= 4096:
        raise ValueError('absolute local model and preregistered token limits required')
    def exclusive(path):
        fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
        return os.fdopen(fd,'wb')
    out=exclusive(output_path)
    try:
        meta=exclusive(metrics_path)
    except BaseException:
        out.close(); raise
    start=time.monotonic(); hasher=hashlib.sha256()
    record={'status':'failed','load_seconds':None,'generation_wall_seconds':None,'input_tokens':None,
            'output_tokens':None,'prefill_seconds_estimated':None,'decode_seconds_estimated':None,
            'finish_reason':None,'synchronization_confirmed':False,'mlx_peak_allocator_bytes':None,'process_peak_rss_bytes':None,
            'gpu_kernel_seconds':None,'tree_cpu_seconds':None,'output_sha256':None,
            'worker_pid':os.getpid(),'receipt_nonce':receipt_nonce,
            'method':'MLX-LM response throughput estimates; OS watchdog bounds process lifetime'}
    error=None; output_bytes=0
    try:
        mx.reset_peak_memory(); mx.random.seed(seed)
        model,tokenizer=load(str(path),lazy=False,trust_remote_code=False,
                             tokenizer_config={'trust_remote_code':False,'local_files_only':True})
        mx.eval(model.parameters()); mx.synchronize()
        record['load_seconds']=time.monotonic()-start
        prompt=tokenizer.apply_chat_template(messages,tokenize=True,add_generation_prompt=True,enable_thinking=False)
        record['input_tokens']=len(prompt)
        if len(prompt)>max_input_tokens: raise ValueError('input token limit exceeded')
        generation_start=time.monotonic(); last=None
        for response in stream_generate(model,tokenizer,prompt,max_tokens=max_tokens,sampler=make_sampler(temp=0)):
            data=response.text.encode('utf-8')
            if output_bytes+len(data)>4*1024**2: raise ValueError('model output byte limit exceeded')
            out.write(data); out.flush(); hasher.update(data); output_bytes+=len(data)
            last=response
            record['output_tokens']=response.generation_tokens
            record['finish_reason']=response.finish_reason
        mx.synchronize()
        record['generation_wall_seconds']=time.monotonic()-generation_start
        if last:
            record['prefill_seconds_estimated']=last.prompt_tokens/last.prompt_tps if last.prompt_tps else None
            record['decode_seconds_estimated']=last.generation_tokens/last.generation_tps if last.generation_tps else None
        record['status']='completed'
    except BaseException as exc:
        error=exc; record['error_type']=type(exc).__name__
    finally:
        try:
            mx.synchronize()
            record['mlx_peak_allocator_bytes']=mx.get_peak_memory()
            record['synchronization_confirmed']=True
        except BaseException:
            record['status']='interrupted'; record['error_type']='gpu_synchronize_failed'
            if error is None: error=RuntimeError('GPU synchronization failed')
        record['process_peak_rss_bytes']=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        record['output_sha256']=hasher.hexdigest()
        out.flush(); os.fsync(out.fileno()); out.close()
        meta.write((json.dumps(record,sort_keys=True)+'\n').encode()); meta.flush(); os.fsync(meta.fileno()); meta.close()
    if error is not None: raise error
    return record
