"""F01-T03 synthetic smoke, not product benchmark; called under external watchdog."""
import hashlib,json,os,resource,sys,time,traceback
from pathlib import Path
out=Path(sys.argv[2]); ledger={'model_path':sys.argv[1], 'attempts':[], 'seed':42,'max_tokens':32,'sampling':'greedy temperature=0','failure':None}
def save(): out.write_text(json.dumps(ledger,ensure_ascii=False,indent=2)+'\n')
start=time.monotonic(); save()
try:
 import mlx.core as mx
 from mlx_lm import load,generate
 from mlx_lm.sample_utils import make_sampler
 mx.random.seed(42); ledger['device']=str(mx.default_device()); mx.reset_peak_memory()
 t=time.monotonic(); model,tok=load(sys.argv[1],lazy=False,tokenizer_config={'trust_remote_code':False}); mx.eval(model.parameters()); mx.synchronize(); ledger['load_seconds']=time.monotonic()-t; save()
 prompts=[('tr_negation','Yalnızca EVET veya HAYIR yaz. 7 çift değildir: bu ifade doğru mu?','EVET'),('tr_negation2','Yalnızca EVET veya HAYIR yaz. 8 tek değildir: bu ifade yanlış mı?','HAYIR'),('java','Sadece sayıyı yaz. Java: int x=3; x += 4; System.out.print(x*2); çıktısı nedir?','14'),('composition','Sadece sonucu yaz. Önce 5 sayısına 2 ekle, sonra sonucu 3 ile çarp, sonra 1 çıkar.','20')]
 for ident,prompt,expected in prompts:
  t=time.monotonic(); record={'id':ident,'prompt':prompt,'expected':expected}; ledger['attempts'].append(record); save()
  try:
   formatted=tok.apply_chat_template([{'role':'user','content':prompt}],tokenize=False,add_generation_prompt=True,enable_thinking=False)
   text=generate(model,tok,prompt=formatted,max_tokens=32,sampler=make_sampler(temp=0),verbose=False)
   mx.synchronize(); record.update(response=text,passed=text.strip()==expected,status='completed')
  except Exception as e: record.update(status='error',error=repr(e))
  record['wall_seconds']=time.monotonic()-t; record['allocator_peak_bytes']=mx.get_peak_memory(); save()
 ledger['peak_allocator_bytes']=mx.get_peak_memory(); ledger['process_peak_rss_bytes']=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
except BaseException as e:
 ledger['failure']=repr(e); ledger['traceback']=traceback.format_exc()
finally:
 ledger['active_run_wall_seconds_upper_bound']=time.monotonic()-start; save()
