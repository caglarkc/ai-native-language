"""Private subprocess entry point for an explicitly selected local MLX model."""
import contextlib
import json
import sys


def main():
    model_path=sys.argv[1]
    max_tokens=int(sys.argv[2])
    packet=json.load(sys.stdin)
    # Redirect library progress to stderr; stdout is only the model response.
    with contextlib.redirect_stdout(sys.stderr):
        import mlx.core as mx
        from mlx_lm import load, generate
        from mlx_lm.sample_utils import make_sampler
        mx.random.seed(42)
        model,tokenizer=load(model_path,lazy=False,tokenizer_config={'trust_remote_code':False})
        messages=[{'role':'system','content':'You propose edits to a P/0.2 program. Follow the JSON contract in the user message exactly. Return JSON only.'},
                  {'role':'user','content':json.dumps(packet,ensure_ascii=False,separators=(',',':'))}]
        prompt=tokenizer.apply_chat_template(messages,tokenize=False,add_generation_prompt=True,enable_thinking=False)
        if len(tokenizer.encode(prompt))>8192: raise ValueError('prompt token limit')
        answer=generate(model,tokenizer,prompt=prompt,max_tokens=max_tokens,sampler=make_sampler(temp=0),verbose=False)
        mx.synchronize()
    sys.stdout.write(answer)

if __name__=='__main__': main()
