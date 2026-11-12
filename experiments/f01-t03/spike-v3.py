"""Synthetic trainability probe: external embedding/head, frozen Qwen body."""
import json,sys,time,traceback
from pathlib import Path
out=Path(sys.argv[2]); start=time.monotonic(); result={'steps':[],'failure':None}; out.write_text(json.dumps(result))
try:
 import mlx.core as mx, mlx.nn as nn, mlx.optimizers as optim
 from mlx_lm import load
 from mlx.utils import tree_flatten
 mx.random.seed(42); mx.reset_peak_memory(); base,_=load(sys.argv[1],lazy=False,tokenizer_config={'trust_remote_code':False}); mx.eval(base.parameters()); base.freeze()
 class Probe(nn.Module):
  def __init__(self,body):
   super().__init__(); self.body=body; self.embed=nn.Embedding(4,body.args.hidden_size); self.head=nn.Linear(body.args.hidden_size,2)
  def __call__(self,x):
   h=self.body.model(x,input_embeddings=self.embed(x)); return self.head(h[:,-1,:])
 probe=Probe(base); optimizer=optim.SGD(learning_rate=0.0001); x=mx.array([[0]*16,[1]*16,[2]*16,[3]*16]); y=mx.array([0,1,0,1])
 def loss_fn(m): return nn.losses.cross_entropy(m(x),y).mean()
 grad=nn.value_and_grad(probe,loss_fn)
 before={k: v for k,v in tree_flatten(probe.trainable_parameters())}; mx.eval(before)
 for i in range(10):
  loss,grads=grad(probe); optimizer.update(probe,grads); mx.eval(probe.parameters(),optimizer.state,loss); mx.synchronize(); result['steps'].append({'step':i,'loss':float(loss.item())}); out.write_text(json.dumps(result,indent=2))
 after=dict(tree_flatten(probe.trainable_parameters())); mx.eval(after); result['changed']={k:bool(mx.any(v != before[k]).item()) for k,v in after.items()}; result['final_loss']=float(loss_fn(probe).item());
 ckpt=Path(sys.argv[3]); mx.save_safetensors(str(ckpt),after); loaded=mx.load(str(ckpt)); result['checkpoint_equal']=all(bool(mx.array_equal(after[k],loaded[k]).item()) for k in after); result['trainable_keys']=list(after); result['allocator_peak_bytes']=mx.get_peak_memory()
except BaseException as e: result['failure']=repr(e); result['traceback']=traceback.format_exc()
finally: result['active_run_wall_seconds_upper_bound']=time.monotonic()-start; out.write_text(json.dumps(result,indent=2)+'\n')
