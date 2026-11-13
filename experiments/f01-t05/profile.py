"""One fixed synthetic budget profile; see protocol.md. No network or private data."""
import hashlib, json, os, resource, sys, time, traceback
from pathlib import Path

model, result_file, ckpt = map(Path, sys.argv[1:4])
start = time.monotonic()
result = {'steps': [], 'failure': None, 'status': 'started'}
def save():
    result['process_wall_seconds_so_far'] = time.monotonic() - start
    result['process_cpu_seconds_so_far'] = time.process_time()
    result_file.write_text(json.dumps(result, indent=2) + '\n')
save()
try:
    import mlx.core as mx, mlx.nn as nn, mlx.optimizers as optim
    from mlx_lm import load
    from mlx.utils import tree_flatten
    mx.random.seed(42); mx.reset_peak_memory()
    t = time.monotonic()
    base, _ = load(str(model), lazy=False, tokenizer_config={'trust_remote_code': False})
    mx.eval(base.parameters()); mx.synchronize(); base.freeze()
    result['load_sync_wall_seconds'] = time.monotonic() - t
    class Probe(nn.Module):
        def __init__(self, body):
            super().__init__(); self.body = body
            self.embed = nn.Embedding(4, body.args.hidden_size)
            self.head = nn.Linear(body.args.hidden_size, 2)
        def __call__(self, x):
            h = self.body.model(x, input_embeddings=self.embed(x))
            return self.head(h[:, -1, :])
    probe = Probe(base); optimizer = optim.SGD(learning_rate=0.0001)
    t = time.monotonic()
    x = mx.array([[0]*16, [1]*16, [2]*16, [3]*16]); y = mx.array([0, 1, 0, 1]); mx.eval(x, y); mx.synchronize()
    result['synthetic_data_prepare_sync_wall_seconds'] = time.monotonic() - t
    def loss_fn(m): return nn.losses.cross_entropy(m(x), y).mean()
    grad = nn.value_and_grad(probe, loss_fn)
    before = dict(tree_flatten(probe.trainable_parameters())); mx.eval(before)
    for i in range(10):
        t = time.monotonic(); loss, grads = grad(probe); optimizer.update(probe, grads)
        mx.eval(probe.parameters(), optimizer.state, loss); mx.synchronize()
        result['steps'].append({'step': i, 'sync_wall_seconds': time.monotonic()-t, 'loss': float(loss.item())}); save()
    after = dict(tree_flatten(probe.trainable_parameters())); mx.eval(after)
    result['changed'] = {k: bool(mx.any(v != before[k]).item()) for k, v in after.items()}
    result['trainable_keys'] = list(after)
    t = time.monotonic(); mx.save_safetensors(str(ckpt), after); mx.synchronize()
    result['checkpoint_save_sync_wall_seconds'] = time.monotonic()-t
    t = time.monotonic(); loaded = mx.load(str(ckpt)); mx.eval(loaded); mx.synchronize()
    result['checkpoint_load_sync_wall_seconds'] = time.monotonic()-t
    result['checkpoint_equal'] = all(bool(mx.array_equal(after[k], loaded[k]).item()) for k in after)
    result['checkpoint_bytes'] = ckpt.stat().st_size
    result['checkpoint_sha256'] = hashlib.sha256(ckpt.read_bytes()).hexdigest()
    result['allocator_peak_bytes'] = mx.get_peak_memory()
    result['status'] = 'completed'
except BaseException as e:
    result['status'] = 'failed'; result['failure'] = repr(e); result['traceback'] = traceback.format_exc()
finally:
    result['peak_process_rss_bytes'] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    save()
if result['status'] != 'completed': sys.exit(1)
