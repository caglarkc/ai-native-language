"""Only synthetic in-memory fixtures. No model, panel, GPU or guest execution."""
import builtins
import contextlib
import hashlib
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/"egt08_runtime"))
import trusted_entry as entry
import generator
import worker_envelope
import paired
import fixtures
from test_generator import Tensor, Tok, Model
from test_batch_stage import setup

H=lambda c:c*64

def write(path,value):
    path.write_text(json.dumps(value,sort_keys=True,separators=(",",":")))
    return hashlib.sha256(path.read_bytes()).hexdigest()

class FakePEFT(Model):
    def __init__(self):
        super().__init__();self.peft_config={"default":{}};self.active_adapter="default";self.training=False
    def get_model_status(self): return SimpleNamespace(enabled=not self.disabled)
    def named_parameters(self):
        param=SimpleNamespace(requires_grad=False,device=SimpleNamespace(type="cuda",index=0),dtype="bf16",is_floating_point=lambda:True)
        return [("base.weight",param),("lora_A.default.weight",param)]
    def named_modules(self): return []
class MistralForCausalLM:
    config=SimpleNamespace(model_type="mistral",_attn_implementation="sdpa")

class Tests(unittest.TestCase):
    def fixture(self,root):
        root=Path(root).resolve(); (root/"sft-ledger/r.claim").mkdir(parents=True)
        (root/"checkpoint-32").mkdir()
        cp=root/"checkpoint-32"
        (cp/"adapter_config.json").write_text(json.dumps({"peft_type":"LORA","task_type":"CAUSAL_LM","r":16,
            "lora_alpha":32,"bias":"none","target_modules":["q_proj","k_proj","v_proj","o_proj"]}))
        profile={"determinism":"cuda-deterministic-math-v1","lock_sha256":H("e")}
        model=root/"model";model.mkdir();lease_path=root/"lease";auth_path=root/"auth";sft_auth=root/"sft-auth"
        identity={"code":hashlib.sha256((H("a")+H("b")).encode()).hexdigest(),"dataset":"40f83c2f9dfb647e0cb3da2e2702bd4abfaf52108af18b36e6793e7a69abdc42",
                  "environment":H("e"),"model":entry.MODEL_INDEX,"tokenizer":H("d"),"profile":H("f")}
        gates={k:H("1") for k in ("egt02","egt03","egt04","egt06","egt07","egt17","egt18","f00")}
        files={"production_bundle":{"path":"prod","sha256":H("a")},"shared_bundle":{"path":"shared","sha256":H("b")},
          "capsule":{"path":"capsule","sha256":H("2")},"manifest":{"path":"manifest","sha256":H("3")},
          "authorization":{"path":str(sft_auth),"sha256":H("4")},"lease":{"path":str(lease_path),"sha256":H("5")},"lock":{"path":"lock"}}
        paths={"repo_root":str(entry.ROOT),"runtime_root":str(root),"model_root":str(model),"checkpoint_root":str(root)}
        config={"run_id":"r","identity":identity,"gates":gates,"files":files,"paths":paths}
        sft_path=root/"request";sft={"phase":"start"};sft_sha=H("6")
        item={"run_id":"r","step":32,"manifest_sha256":H("7"),"dataset_sha256":identity["dataset"],
              "sampler_sha256":H("8"),"rng_sha256":H("9"),"kind":"sft"}
        ledger={"schema":1,"run_id":"r","identity":identity,"gates":gates,"status":"complete","retries":0,
                "checkpoint":item,"start_request_sha256":sft_sha}
        receipt={"run_id":"r","status":"complete","checkpoint":str(cp),"profile_sha256":identity["profile"],
                 "fit_gate_sha256":gates["egt17"],"authorization_sha256":files["authorization"]["sha256"]}
        terminal={"schema":1,"request_sha256":sft_sha,"lease_sha256":H("5"),"receipt":receipt}
        status={"schema":1,"run_id":"r","phase":"start","outcome":"complete","reaped":True,"returncode":0,
                "lease_sha256":H("5"),"request_sha256":sft_sha}
        now=time.time_ns();sftauth={"profile":profile,"issued_ns":now-600*10**9,"expires_ns":now-400*10**9}
        capsule={"issued_ns":now-600*10**9,"expires_ns":now-400*10**9}
        manifest={"run_id":"r","inputs":{"dataset":{"sha256":identity["dataset"]},"tokenizer":{"sha256":identity["tokenizer"],"path":str(model/"tokenizer.json")},
            "environment":{"sha256":identity["environment"],"path":"lock"},"code":{"sha256":H("b"),"path":"shared"}},
            "evidence":{k:{"sha256":v} for k,v in gates.items()}}
        lease={"wall_start_ns":1,"boot_start_ns":1,"historic_ns":600*10**9,"boot_id_sha256":H("a"),"roots":{"environment":str(Path(sys.prefix).resolve())}}
        active={"run_id":"r","manifest_sha256":H("3"),"runtime_root":str(root),"model_root":str(model),
            "lease_path":str(lease_path),"lease_sha256":H("5"),"authorization_path":str(auth_path),"authorization_sha256":H("c"),
            "phase_seconds":300,"predicted_bytes":4*1024**3}
        request={"sft_request_path":str(sft_path),"ledger_path":str(root/"sft-ledger/r.claim/state.json"),
            "terminal_path":str(root/"r.start.terminal-receipt.json"),"supervisor_path":str(root/"r.start.supervisor-result.json"),"active":active}
        sources={name:hashlib.sha256((entry.ROOT/name).read_bytes()).hexdigest() for name in entry.SOURCES}
        approval={"schema":1,"decision":"accepted","run_id":"r","request_sha256":sft_sha,"ledger_sha256":H("a"),
            "terminal_sha256":H("b"),"supervisor_sha256":H("c"),"checkpoint_manifest_sha256":H("7"),"profile_sha256":H("f"),
            "model_sha256":entry.MODEL_INDEX,"production_bundle_sha256":H("a"),"shared_bundle_sha256":H("b"),"sources":sources}
        approval_path=root/"approval.json";approval_sha=write(approval_path,approval)
        records={str(sft_path):sft,request["ledger_path"]:ledger,request["terminal_path"]:terminal,
                 request["supervisor_path"]:status,"capsule":capsule,str(sft_auth):sftauth,"manifest":manifest,str(lease_path):lease,str(auth_path):sftauth}
        safety=Mock();safety.DETERMINISTIC_CUDA="cuda-deterministic-math-v1";safety.CUBLAS_WORKSPACE=":4096:8"
        safety._read_json.side_effect=lambda path,sha: records[str(path)]
        safety._sha.side_effect=lambda path: entry.VERIFIER_SHA if str(path).endswith("scripts/egt18/manifest.py") else "x"
        safety.check_authorization.side_effect=lambda *args,**kwargs:sftauth
        safety.profile_digest.return_value=H("f")
        checkpoint_gate=Mock();envelope=SimpleNamespace(validate=Mock(return_value=config),receipt_to_single_run=worker_envelope.receipt_to_single_run)
        modules={"safety":safety,"guard":Mock(),"preflight":Mock(),"checkpoint":Mock(),"model_files":Mock(),"checkpoint_gate":checkpoint_gate,
                 "envelope":envelope,"bundle":Mock(),"fit":Mock(),"child":Mock()}
        modules["preflight"]._deterministic_context.return_value=contextlib.nullcontext()
        modules["child"].observed_profile.return_value={"lock_sha256":H("e")}
        with tempfile.TemporaryDirectory() as sub:
            exchange,_=setup(sub);release={"schema":1,"panel_commitment":entry.PANEL_COMMITMENT,"tasks":list(exchange.tasks.values())}
        summary={"schema":1,"panel_commitment":entry.PANEL_COMMITMENT,"task_ids":[x["id"] for x in release["tasks"]]}
        rows=list(fixtures.records());digest=lambda v:hashlib.sha256(paired.canonical(v).encode()).hexdigest()
        custody={"schema":1,"panel_commitment":entry.PANEL_COMMITMENT,"release_sha256":digest(release),"summary_sha256":digest(summary),
                 "shot_manifest_sha256":digest(rows),"shot_ids":[rows[0]["id"],rows[8]["id"]],"egt02_evidence_sha256":gates["egt02"],
                 "verifier_manifest_sha256":entry.VERIFIER_SHA}
        custody_path=root/"custody.json";custody_sha=write(custody_path,custody)
        return locals()

    def kwargs(self,f):
        return dict(acceptance_path=str(f["approval_path"]),trusted_acceptance_sha=f["approval_sha"],
                    trusted_inference_authorization_sha=H("c"),custody_path=str(f["custody_path"]),
                    trusted_custody_sha=f["custody_sha"],release=f["release"],summary=f["summary"],shot_rows=f["rows"])

    def test_owned_training_fixture_canonical_hash(self):
        rows=list(fixtures.records())
        self.assertEqual(fixtures.validate(rows),"40f83c2f9dfb647e0cb3da2e2702bd4abfaf52108af18b36e6793e7a69abdc42")
        self.assertEqual(hashlib.sha256(paired.canonical(rows).encode()).hexdigest(),fixtures.validate(rows))

    def _exercise_open_pair_real_entry_and_both_arms_with_cpu_fakes(self,adapter_dtype):
        with tempfile.TemporaryDirectory() as d:
            f=self.fixture(d);model=FakePEFT();tok=Tok()
            weight=SimpleNamespace(dtype=adapter_dtype,shape=(1,),detach=lambda:SimpleNamespace(cpu=lambda:weight))
            torch=SimpleNamespace(bfloat16="bf16",float32="fp32",tensor=lambda x,device:Tensor(x),inference_mode=contextlib.nullcontext,
                equal=lambda a,b:True,isfinite=lambda _:SimpleNamespace(all=lambda:SimpleNamespace(item=lambda:True)),cuda=SimpleNamespace(is_available=lambda:True,device_count=lambda:1,is_bf16_supported=lambda **k:True))
            transformer=SimpleNamespace(AutoModelForCausalLM=SimpleNamespace(from_pretrained=Mock(return_value=MistralForCausalLM())))
            peft=SimpleNamespace(PeftModel=SimpleNamespace(from_pretrained=Mock(return_value=model)),get_peft_model_state_dict=lambda *a,**k:{"adapter":weight})
            safetensors=SimpleNamespace(load_file=lambda *a,**k:{"adapter":weight})
            original_import=builtins.__import__
            def fake_import(name,*args,**kwargs):
                if name=="torch": return torch
                if name=="transformers": return transformer
                if name=="peft": return peft
                if name=="safetensors.torch": return safetensors
                return original_import(name,*args,**kwargs)
            original_module=entry._module
            def load(relative,name):
                if relative.endswith("egt04_05/harness.py"): return SimpleNamespace(load_tokenizer=lambda _:tok)
                return original_module(relative,name)
            with patch.object(entry,"_modules",return_value=f["modules"]),patch.object(entry,"_module",side_effect=load), \
                 patch("builtins.__import__",side_effect=fake_import), \
                 patch.dict(os.environ,{"CUBLAS_WORKSPACE_CONFIG":":4096:8","HF_HUB_OFFLINE":"1","TRANSFORMERS_OFFLINE":"1"},clear=True), \
                 patch.dict(sys.modules,{}):
                sys.modules.pop("paired",None);sys.modules.pop("generator",None)
                with entry.open_pair(f["request"],**self.kwargs(f)) as pair:
                    result=pair.generate_initial("0")
                    self.assertEqual(result,{"baseline":{"status":"generated","private_completion":"action"},
                                             "sft":{"status":"generated","private_completion":"action"}})
                    with self.assertRaises(ValueError): pair.generate_initial("0")
                    model.generate=Mock(side_effect=RuntimeError("synthetic generation error"))
                    failures=pair.generate_initial("1")
                    self.assertEqual(failures,{"baseline":{"status":"runtime_failure"},"sft":{"status":"runtime_failure"}})
                    self.assertFalse(model.disabled)
                with self.assertRaises(ValueError): pair.generate_initial("2")
            self.assertEqual([call[0] for call in model.calls],[True,False])
            self.assertEqual(model.calls[0][1]["input_ids"].value,model.calls[1][1]["input_ids"].value)
            self.assertEqual(peft.PeftModel.from_pretrained.call_count,1)
            self.assertEqual(peft.PeftModel.from_pretrained.call_args.kwargs["autocast_adapter_dtype"],adapter_dtype=="fp32")

    def test_open_pair_real_entry_and_both_arms_with_cpu_fakes(self):
        for dtype in ("bf16","fp32"):
            with self.subTest(dtype=dtype): self._exercise_open_pair_real_entry_and_both_arms_with_cpu_fakes(dtype)

    def test_private_projection_admission_cpu_fixture(self):
        from test_batch_stage import action
        import file_handoff as fh
        with tempfile.TemporaryDirectory() as d:
            f=self.fixture(d); task=f['release']['tasks'][0]
            rows=[['a','1','add','2'],['b','2','add','3']]
            prompt=paired.canonical({'schema':'rust-action-v1','task':task,'train_examples':rows})
            source=hashlib.sha256((entry.ROOT/'experiments/egitim/egt09/offline_handoff.py').read_bytes()).hexdigest()
            scope={'schema':1,'run':'r','profile_sha256':H('f'),'lease_sha256':H('5'),'authorization_sha256':H('c'),
                   'acceptance_sha256':f['approval_sha'],'projection_source_sha256':source}
            projection={'schema':1,'run':'r','task_id':task['id'],'arm':'baseline','turn':0,'prompt':prompt}
            class SyntheticGenerator:
                def generate(self,prompt,**kwargs): return paired.canonical(action(task))
            args=dict(acceptance_path=str(f['approval_path']),trusted_acceptance_sha=f['approval_sha'],
                trusted_inference_authorization_sha=H('c'),scope=scope,trusted_scope_sha=fh.digest(scope),
                trusted_projection_source_sha=source)
            with patch.object(entry,'_modules',return_value=f['modules']), patch.object(entry,'_open_admitted_model',return_value=contextlib.nullcontext(SyntheticGenerator())),patch.dict(sys.modules,{}):
                for name in ('paired','file_handoff','batch_stage'):sys.modules.pop(name,None)
                with entry._open_owned_projection_callback(f['request'],**args) as cb:
                    result=cb.generate(projection,trusted_projection_sha256=fh.digest(projection))
                    self.assertEqual(result['projection_sha256'],fh.digest(projection))
                    self.assertEqual(result['manifest']['fixture_id'],task['id'])
                    other={**projection,'arm':'sft'}
                    self.assertEqual(cb.generate(other,trusted_projection_sha256=fh.digest(other))['manifest'],result['manifest'])
                    repair={**projection,'turn':1,'prompt':prompt+'\ncargo check failed'}
                    with self.assertRaises(ValueError):cb.generate(repair,trusted_projection_sha256=fh.digest(repair))
                    permit={'schema':1,'run':'r','task_id':task['id'],'arm':'baseline','turn':0,'projection_sha256':fh.digest(projection),'manifest_sha256':fh.digest(result['manifest']),'status':'FAIL'}
                    self.assertEqual(cb.generate(repair,trusted_projection_sha256=fh.digest(repair),permit=permit,trusted_permit_sha256=fh.digest(permit))['manifest'],result['manifest'])
                    with self.assertRaises(ValueError):cb.generate(projection,trusted_projection_sha256=fh.digest(projection))
                with self.assertRaises(ValueError):cb.generate(projection,trusted_projection_sha256=fh.digest(projection))
                with self.assertRaises(ValueError):
                    with entry._open_owned_projection_callback(f['request'],**{**args,'trusted_scope_sha':'0'*64}): pass
                for field in ('lease_sha256','authorization_sha256','acceptance_sha256','projection_source_sha256'):
                    altered={**scope,field:'0'*64}
                    with self.assertRaises(ValueError):
                        with entry._open_owned_projection_callback(f['request'],**{**args,'scope':altered,'trusted_scope_sha':fh.digest(altered)}): pass
                with self.assertRaises(ValueError):
                    with entry._open_owned_projection_callback(f['request'],**{**args,'trusted_projection_source_sha':'0'*64}): pass

    def test_public_check_batch_full_binding_and_one_repair(self):
        from test_batch_stage import action
        with tempfile.TemporaryDirectory() as d:
            f=self.fixture(d); model=FakePEFT(); tok=Tok()
            tok.decode=lambda *a,**k:json.dumps(action(f['release']['tasks'][0]))
            weight=SimpleNamespace(dtype='bf16',shape=(1,),detach=lambda:SimpleNamespace(cpu=lambda:weight))
            torch=SimpleNamespace(bfloat16='bf16',float32='fp32',tensor=lambda x,device:Tensor(x),inference_mode=contextlib.nullcontext,
                equal=lambda a,b:True,isfinite=lambda _:SimpleNamespace(all=lambda:SimpleNamespace(item=lambda:True)),cuda=SimpleNamespace(is_available=lambda:True,device_count=lambda:1,is_bf16_supported=lambda **k:True))
            transformer=SimpleNamespace(AutoModelForCausalLM=SimpleNamespace(from_pretrained=Mock(return_value=MistralForCausalLM())))
            peft=SimpleNamespace(PeftModel=SimpleNamespace(from_pretrained=Mock(return_value=model)),get_peft_model_state_dict=lambda *a,**k:{'adapter':weight})
            safe=SimpleNamespace(load_file=lambda *a,**k:{'adapter':weight}); original=builtins.__import__
            def fake_import(name,*args,**kwargs):
                return {'torch':torch,'transformers':transformer,'peft':peft,'safetensors.torch':safe}.get(name) or original(name,*args,**kwargs)
            original_module=entry._module
            def load(relative,name):
                if relative.endswith('egt04_05/harness.py'): return SimpleNamespace(load_tokenizer=lambda _:tok)
                return original_module(relative,name)
            with patch.object(entry,'_modules',return_value=f['modules']),patch.object(entry,'_module',side_effect=load), \
                 patch('builtins.__import__',side_effect=fake_import), \
                 patch.dict(os.environ,{'CUBLAS_WORKSPACE_CONFIG':':4096:8','HF_HUB_OFFLINE':'1','TRANSFORMERS_OFFLINE':'1'},clear=True),patch.dict(sys.modules,{}):
                sys.modules.pop('paired',None);sys.modules.pop('generator',None);sys.modules.pop('file_handoff',None)
                with entry._open_check_batch_child(f['request'],**self.kwargs(f)) as batch:
                    batch.initial('0'); ex=batch._exchange; fh=batch._fh
                    for arm,status in (('baseline','FAIL'),('sft','PASS')):
                        req=batch._stage._request(ex,'0',arm,0)
                        reply={'schema':1,'run':ex.run,'release_sha256':ex.trusted_sha,'summary_release_sha256':ex.summary_sha,
                               'task_id':'0','arm':arm,'turn':0,'request_sha256':fh.digest(req),'action_sha256':req['action_sha256'],'status':status}
                        path=ex.path('0',arm,0,'reply');fh.create(path,reply);sha=hashlib.sha256(Path(path).read_bytes()).hexdigest()
                        self.assertEqual(batch.reply('0',arm,0,trusted_reply_sha256=sha),status)
                    with self.assertRaises(ValueError): batch.repair('0','sft')
                    batch.repair('0','baseline')
                    req=batch._stage._request(ex,'0','baseline',1)
                    reply={'schema':1,'run':ex.run,'release_sha256':ex.trusted_sha,'summary_release_sha256':ex.summary_sha,
                           'task_id':'0','arm':'baseline','turn':1,'request_sha256':fh.digest(req),'action_sha256':req['action_sha256'],'status':'FAIL'}
                    path=ex.path('0','baseline',1,'reply');fh.create(path,reply)
                    self.assertEqual(batch.reply('0','baseline',1,trusted_reply_sha256=hashlib.sha256(Path(path).read_bytes()).hexdigest()),'FAIL')
                    with self.assertRaises(FileExistsError): batch.reply('0','baseline',1,trusted_reply_sha256=hashlib.sha256(Path(path).read_bytes()).hexdigest())
                    with self.assertRaises(FileExistsError): batch.repair('0','baseline')
                    tok.decode=lambda *a,**k:json.dumps(action(f['release']['tasks'][1]))
                    batch.initial('1')
                    for arm,status in (('baseline','FAIL'),('sft','PASS')):
                        forged=batch._stage._request(ex,'1',arm,0)
                        fh.create(ex.path('1',arm,0,'decision'),{'request_sha256':fh.digest(forged),'status':status})
                    with self.assertRaisesRegex(ValueError,'authenticated FAIL'): batch.repair('1','baseline')
                    tok.decode=lambda *a,**k:json.dumps(action(f['release']['tasks'][2]))
                    batch.initial('2')
                    req=batch._stage._request(ex,'2','baseline',0)
                    reply={'schema':1,'run':ex.run,'release_sha256':ex.trusted_sha,'summary_release_sha256':ex.summary_sha,
                           'task_id':'2','arm':'baseline','turn':0,'request_sha256':fh.digest(req),'action_sha256':req['action_sha256'],'status':'FAIL'}
                    path=ex.path('2','baseline',0,'reply');fh.create(path,reply)
                    self.assertEqual(batch.reply('2','baseline',0,trusted_reply_sha256=hashlib.sha256(Path(path).read_bytes()).hexdigest()),'FAIL')
                    count=len(model.calls)
                    with patch.object(batch._handle._pair.guard,'verify_readiness',side_effect=ValueError('expired')):
                        batch.repair('2','baseline')
                    self.assertEqual(len(model.calls),count)
                    with self.assertRaises(FileExistsError): batch.repair('2','baseline')
                    batch.finish()
                    records=fh.read(Path(ex.directory)/(ex.run+'.custodian.json'))['results']
                    self.assertEqual(len(records),80)
                    self.assertEqual(records[1]['status'],'checked')
                    self.assertEqual(records[0]['status'],'missing_or_failed')
                    self.assertEqual(records[3]['status'],'missing_or_failed')
                with self.assertRaises(ValueError): batch.initial('1')

    def test_ongoing_phase_uses_pinned_historical_auth_and_active_lease(self):
        sys.path.insert(0,str(Path(__file__).resolve().parent.parent/"egt05_runtime"))
        import runtime_safety as real
        from test_diagnostic_operator_next import deterministic_profile
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();profile=deterministic_profile();now=time.time_ns()
            auth=root/"auth.json";sha=write(auth,{"schema":1,"run_id":"r","phase":"egt09_inference",
                "issued_ns":now-600*10**9,"expires_ns":now-400*10**9,"profile":profile})
            active={"authorization_path":str(auth),"authorization_sha256":sha,"run_id":"r","lease_path":"lease",
                    "lease_sha256":H("a"),"manifest_sha256":H("b"),"runtime_root":str(root),"model_root":str(root),"predicted_bytes":4*1024**3}
            safety=Mock(wraps=real);safety.check_lease.return_value={}
            data={"profile":profile,"request":{"active":active},"modules":{"safety":safety,"preflight":Mock()},
                  "deadline_ns":time.monotonic_ns()+10**9}
            guard=entry._Guard(data,SimpleNamespace(bfloat16="bf16",float32="fp32"));model=FakePEFT();tokenizer=Tok()
            with self.assertRaises(ValueError): real.check_authorization(auth,sha,"r","egt09_inference")
            guard.verify_readiness(data,model,tokenizer)
            self.assertIn("now_ns",safety.check_authorization.call_args.kwargs)
            safety.check_lease.side_effect=ValueError("lease expired")
            with self.assertRaises(ValueError): guard.verify_readiness(data,model,tokenizer)

    def test_candidate_readiness_rejects_cross_profile(self):
        sys.path.insert(0,str(Path(__file__).resolve().parent.parent/"egt05_runtime"))
        import runtime_safety as real
        from test_diagnostic_operator_next import deterministic_profile
        candidate={"selection":"a100-sxm4-80","gpu_name":"NVIDIA A100-SXM4-80GB","gpu_total_bytes":79*2**30,
                   "smi_total_mib":81920,"compute_capability":[8,0],"driver_version":"580.82.07",
                   "torch_version":"2.8.0+cu128","cuda_version":"12.8","python_version":"3.12.16",
                   "runtime_label":"2026.07","native_bf16":True,"torch_arch_list":["sm_80"]}
        profile={**deterministic_profile(),**{k:candidate[k] for k in ("gpu_name","gpu_total_bytes","compute_capability","driver_version","torch_version","cuda_version","python_version","runtime_label")},"candidate":candidate}
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();now=time.time_ns(); auth=root/"auth.json"
            sha=write(auth,{"schema":1,"run_id":"r","phase":"egt09_inference","issued_ns":now-1,"expires_ns":now+10**9,"profile":profile})
            active={"authorization_path":str(auth),"authorization_sha256":sha,"run_id":"r","lease_path":"lease",
                    "lease_sha256":H("a"),"manifest_sha256":H("b"),"runtime_root":str(root),"model_root":str(root),"predicted_bytes":4*1024**3}
            safety=Mock(wraps=real);safety.check_lease.return_value={}
            data={"profile":profile,"request":{"active":active},"modules":{"safety":safety,"preflight":Mock()},"deadline_ns":time.monotonic_ns()+10**9}
            guard=entry._Guard(data,SimpleNamespace(bfloat16="bf16",float32="fp32"));model=FakePEFT();tokenizer=Tok()
            guard.verify_readiness(data,model,tokenizer)
            data["profile"]={**profile,"gpu_total_bytes":78*2**30}
            with self.assertRaisesRegex(ValueError,"profile drift"): guard.verify_readiness(data,model,tokenizer)

    def test_individual_failures_do_not_skip_other_arm_or_leak_errors(self):
        rows=[{"task_id":str(i),"arm":arm,"status":"ready","prompt":"same"} for i in range(40) for arm in ("baseline","sft")]
        for failing in ("baseline","sft"):
            with self.subTest(failing=failing):
                model=Mock();tokenizer=Mock();guard=Mock();calls=[]
                def generate(prompt,*,arm,**kw):
                    calls.append((arm,prompt))
                    if arm==failing: raise RuntimeError("private sentinel")
                    return "ok"
                pair=SimpleNamespace(guard=guard,readiness={},model=model,tokenizer=tokenizer,generate=generate)
                result=entry._PairHandle(pair,rows).generate_initial("0")
                self.assertEqual([c[0] for c in calls],["baseline","sft"])
                self.assertEqual(result[failing],{"status":"runtime_failure"})
                self.assertEqual(result["sft" if failing=="baseline" else "baseline"],{"status":"generated","private_completion":"ok"})
                self.assertNotIn("sentinel",repr(result))
        guard=Mock();guard.verify_readiness.side_effect=ValueError("expired")
        model=Mock();pair=SimpleNamespace(guard=guard,readiness={},model=model,tokenizer=Mock(),generate=Mock())
        result=entry._PairHandle(pair,rows).generate_initial("0")
        self.assertEqual(result,{"baseline":{"status":"runtime_failure"},"sft":{"status":"runtime_failure"}})
        pair.generate.assert_not_called()
        guard=Mock();guard.verify_readiness.side_effect=[None,ValueError("expired")]
        pair=SimpleNamespace(guard=guard,readiness={},model=Mock(),tokenizer=Mock(),generate=Mock(return_value="ok"))
        result=entry._PairHandle(pair,rows).generate_initial("0")
        self.assertEqual(result,{"baseline":{"status":"runtime_failure"},"sft":{"status":"runtime_failure"}})
        pair.generate.assert_called_once()
        overflow=[dict(x,status="context_overflow") for x in rows]
        pair.generate.reset_mock()
        self.assertEqual(entry._PairHandle(pair,overflow).generate_initial("0"),
            {"baseline":{"status":"context_overflow"},"sft":{"status":"context_overflow"}})
        pair.generate.assert_not_called()

    def test_no_unbound_model_constructor_and_mutated_checkpoint_stops(self):
        self.assertFalse(hasattr(entry,"_prepare_pair"))
        import importlib.util
        spec=importlib.util.spec_from_file_location("egt09_test_real_checkpoint",entry.ROOT/"experiments/egitim/egt03/checkpoint.py")
        checkpoint=importlib.util.module_from_spec(spec);spec.loader.exec_module(checkpoint)
        import checkpoint_gate
        with tempfile.TemporaryDirectory() as d:
            f=self.fixture(d);root=f["root"];cp=f["cp"]
            config=(cp/"adapter_config.json").read_text();(cp/"adapter_config.json").unlink();cp.rmdir()
            source=root/"source";source.mkdir()
            for name in checkpoint.REQUIRED:(source/name).write_text(name)
            (source/"adapter_config.json").write_text(config)
            (source/"trainer_state.json").write_text(json.dumps({"global_step":32}))
            (source/"sampler.json").write_text(json.dumps({"dataset_sha256":f["identity"]["dataset"],
                "order":[str(i) for i in range(128)],"next_index":128}))
            checkpoint.publish(source,cp,{"run":"r",**f["identity"]})
            f["item"].update(manifest_sha256=checkpoint_gate.digest_file(cp/"manifest.json"),
                rng_sha256=checkpoint_gate.digest_file(cp/"rng_state.pth"),sampler_sha256=checkpoint_gate.digest_file(cp/"sampler.json"))
            f["approval"]["checkpoint_manifest_sha256"]=f["item"]["manifest_sha256"]
            f["approval_sha"]=write(f["approval_path"],f["approval"]);kw=self.kwargs(f)
            f["modules"]["checkpoint"]=checkpoint
            f["checkpoint_gate"].verify_full_checkpoint.side_effect=checkpoint_gate.verify_full_checkpoint
            def corrupt(*_): (cp/"adapter_model.safetensors").write_text("changed after admission")
            f["modules"]["guard"].verify_profile_and_model.side_effect=corrupt
            with patch.object(entry,"_modules",return_value=f["modules"]), \
                 patch.object(entry,"_check_adapter_config") as config_read, \
                 patch.dict(os.environ,{"CUBLAS_WORKSPACE_CONFIG":":4096:8","HF_HUB_OFFLINE":"1","TRANSFORMERS_OFFLINE":"1"},clear=True), \
                 patch.dict(sys.modules,{}):
                sys.modules.pop("paired",None);sys.modules.pop("generator",None)
                with self.assertRaisesRegex(ValueError,"file hash mismatch"):
                    with entry.open_pair(f["request"],**kw): pass
                config_read.assert_not_called()
                f["modules"]["preflight"]._deterministic_context.assert_not_called()

    def test_mismatches_stop_before_model(self):
        for failure in ("acceptance","auth","lease","ledger","terminal","supervisor","checkpoint","capsule_window","custody","release","summary","shots"):
            with self.subTest(failure=failure),tempfile.TemporaryDirectory() as d:
                f=self.fixture(d);kw=self.kwargs(f)
                if failure=="acceptance":kw["trusted_acceptance_sha"]=H("0")
                if failure=="auth":kw["trusted_inference_authorization_sha"]=H("0")
                if failure=="lease":f["safety"].check_lease.side_effect=ValueError("expired lease")
                if failure=="ledger":f["ledger"]["status"]="running"
                if failure=="terminal":f["receipt"]["profile_sha256"]=H("0")
                if failure=="supervisor":f["status"]["reaped"]=False
                if failure=="checkpoint":f["item"]["step"]=16
                if failure=="capsule_window":
                    f["capsule"]["issued_ns"]=f["sftauth"]["expires_ns"]+1
                    f["capsule"]["expires_ns"]=f["capsule"]["issued_ns"]+10
                if failure=="custody":kw["trusted_custody_sha"]=H("0")
                if failure=="release":kw["release"]={**f["release"],"panel_commitment":H("0")}
                if failure=="summary":kw["summary"]={**f["summary"],"task_ids":[]}
                if failure=="shots":kw["shot_rows"]=f["rows"][:-1]
                with patch.object(entry,"_modules",return_value=f["modules"]),patch.object(entry,"_check_adapter_config") as loader,patch.dict(sys.modules,{}):
                    sys.modules.pop("paired",None);sys.modules.pop("generator",None)
                    with self.assertRaises((ValueError,KeyError)):
                        with entry.open_pair(f["request"],**kw): pass
                    loader.assert_not_called()

if __name__=="__main__": unittest.main()
