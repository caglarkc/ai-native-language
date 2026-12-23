import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
import child
import worker_envelope
from test_supervisor import create_request

DATA="40f83c2f9dfb647e0cb3da2e2702bd4abfaf52108af18b36e6793e7a69abdc42"
MODEL="f14ac27ce39aa8652e83b8e3a9c59babba2831711e5b31512c1f96bfeeee09cf"

class Tests(unittest.TestCase):
    def test_prepare_checks_every_guard_before_return(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve()
            request=create_request(root)
            config=worker_envelope.validate(json.loads(request.read_text()),root)
            config["paths"]["repo_root"]=str(root)
            safety=Mock(); gate=Mock(); shared=Mock(); bundle=Mock()
            shared.inspect.return_value={"run_id":"r","inputs":{
                "code":config["files"]["shared_bundle"],
                "dataset":{"sha256":config["identity"]["dataset"]},
                "tokenizer":{"sha256":config["identity"]["tokenizer"],"path":str(root/"tokenizer.json")},
                "environment":{"sha256":config["identity"]["environment"],"path":config["files"]["lock"]["path"]}}}
            safety.check_authorization.return_value={"profile":{}}
            safety.profile_digest.return_value=config["identity"]["profile"]
            with patch.object(worker_envelope,"validate",return_value=config):
                child.prepare(request,hashlib.sha256(request.read_bytes()).hexdigest(),
                              worker_envelope,safety,gate,shared,bundle)
            bundle.verify.assert_called_once()
            gate.approved_capsule.assert_called_once()
            safety.check_lease.assert_called_once()
            shared.existing_module.return_value.installed.assert_called_once()
            # An alternate cannot advance when its authenticated fit is missing.
            safety.check_authorization.return_value={"profile":{"determinism":"cuda-deterministic-math-v1"}}
            safety._read_json.return_value={}
            safety.check_lease.reset_mock()
            with patch.object(worker_envelope,"validate",return_value=config):
                with self.assertRaises((ValueError,KeyError)):
                    child.prepare(request,hashlib.sha256(request.read_bytes()).hexdigest(),
                                  worker_envelope,safety,gate,shared,bundle)
            safety.check_lease.assert_not_called()
            safety.check_authorization.return_value={"profile":{}}
            safety.check_lease.side_effect=ValueError("expired")
            with patch.object(worker_envelope,"validate",return_value=config):
                with self.assertRaises(ValueError):
                    child.prepare(request,hashlib.sha256(request.read_bytes()).hexdigest(),
                                  worker_envelope,safety,gate,shared,bundle)

    def test_alternate_prepare_rechecks_real_fit_link(self):
        from test_fit_gate import Tests as FitFixture,write
        import sys
        sys.path.insert(0,str(Path(__file__).resolve().parent.parent/"egt05_runtime"))
        import runtime_safety as real
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();f=FitFixture().fixture(root);request=create_request(root)
            for name in worker_envelope.GATES:
                if name not in f["gates"]:
                    f["gates"][name]="a"*64;f["manifest"]["evidence"][name]={"path":"fixture","sha256":"a"*64}
            f["manifest"].update(run_id="r")
            f["manifest"]["inputs"].update(dataset={"sha256":"a"*64},tokenizer={"sha256":"a"*64,"path":str(f["model"]/"tokenizer.json")},
                environment={"sha256":f["profile"]["lock_sha256"],"path":"lock"})
            f["manifest"]["inputs"]["code"]["path"]="shared"
            live=root/"lease.json";lease_sha=write(live,f["live"])
            files={"production_bundle":{"path":"production","sha256":"d"*64},"shared_bundle":{"path":"shared","sha256":"c"*64},
                "capsule":{"path":"capsule","sha256":"d"*64},"manifest":{"path":"manifest","sha256":"d"*64},
                "lease":{"path":str(live),"sha256":lease_sha},"authorization":{"path":"auth","sha256":"d"*64},"lock":{"path":"lock"}}
            identity={**f["identity"],"dataset":"a"*64,"tokenizer":"a"*64}
            config={"files":files,"paths":{"repo_root":str(f["repo"]),"runtime_root":str(root),"output_root":str(root),
                "checkpoint_root":str(root),"model_root":str(f["model"])},"identity":identity,"run_id":"r","gates":f["gates"],
                "phase_seconds":10,"predicted_bytes":4*1024**3}
            safety=Mock(wraps=real);safety.check_authorization.return_value={"profile":f["profile"]};safety.check_lease.return_value={}
            guard=Mock();guard.inspect.return_value=f["manifest"]
            with patch.object(worker_envelope,"validate",return_value=config):
                child.prepare(request,hashlib.sha256(request.read_bytes()).hexdigest(),worker_envelope,safety,Mock(),guard,Mock())
                f["live"]["boot_id_sha256"]="f"*64;files["lease"]["sha256"]=write(live,f["live"])
                with self.assertRaises(ValueError):
                    child.prepare(request,hashlib.sha256(request.read_bytes()).hexdigest(),worker_envelope,safety,Mock(),guard,Mock())

    def test_existing_output_root_uses_separate_resume_scratch(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve(); output=root/"output"; output.mkdir()
            checkpoint_root=root/"checkpoints"; checkpoint_root.mkdir()
            cp=checkpoint_root/"checkpoint-16"; cp.mkdir()
            order=["train-"+str(i) for i in range(128)]
            (cp/"manifest.json").write_text("{}"); (cp/"rng_state.pth").write_text("fake")
            (cp/"sampler.json").write_text(json.dumps({"order":order}))
            bundle_sha="a"*64; shared_sha="b"*64
            identity={"dataset":DATA,"model":MODEL,
                      "code":hashlib.sha256((bundle_sha+shared_sha).encode()).hexdigest(),
                      "profile":"c"*64,"tokenizer":"d"*64,"environment":"e"*64}
            files={"production_bundle":{"sha256":bundle_sha},"shared_bundle":{"sha256":shared_sha},
                   "lock":{"path":str(root/"lock")},"lease":{"path":"lease","sha256":"f"*64},
                   "manifest":{"sha256":"9"*64}}
            paths={"runtime_root":str(root),"model_root":str(root/"model"),"output_root":str(output),
                   "checkpoint_root":str(checkpoint_root)}
            config={"paths":paths,"files":files,"identity":identity,"run_id":"r","gates":{},
                    "predicted_bytes":4*1024**3}
            request={"phase":"resume","resume":str(cp)}; profile={"sample":"value"}
            safety=Mock(); safety.profile_digest.return_value=identity["profile"]
            safety._read_json.return_value={"roots":{"environment":str(Path(sys.prefix).resolve())}}
            shared=Mock(); gate=Mock(); bridge=Mock(); harness=Mock(); builder=Mock()
            fixtures=Mock(); fixtures.records.return_value=[]; fixtures.validate.return_value=DATA
            fake_torch=SimpleNamespace(utils=SimpleNamespace(data=SimpleNamespace(SequentialSampler=object)))
            train=[{"metadata":{"fixture_id":value}} for value in order]
            integration=SimpleNamespace(prepare_data=lambda *args:(train,[{"metadata":{"fixture_id":"dev"}}]))
            worker=Mock()
            def run(**kwargs):
                self.assertEqual(kwargs["output_dir"],output/"resume")
                kwargs["guard"].verify_before_worker("r",identity,{},paths["model_root"],output/"resume")
                info=kwargs["guard"].verify_resume_checkpoint(kwargs["resume"],"r",identity,order)
                self.assertEqual(info["order_prefix"],order[:64])
                return {"status":"complete","final_checkpoint":str(checkpoint_root/"checkpoint-32")}
            worker.run.side_effect=run
            with patch.object(child,"observed_profile",return_value=profile), patch.object(child,"_load",return_value=integration):
                self.assertEqual(child.execute(request,config,{"profile":profile},safety,shared,gate,worker,bridge,harness,builder,fixtures,fake_torch,object)["status"],"complete")
                request["resume"]=str(root/"wrong")
                with self.assertRaises(ValueError):
                    child.execute(request,config,{"profile":profile},safety,shared,gate,worker,bridge,harness,builder,fixtures,fake_torch,object)

    def test_alternate_child_receipt_binds_profile_fit_and_auth(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();(root/"output").mkdir()
            bundle_sha="a"*64; shared_sha="b"*64
            identity={"dataset":DATA,"model":MODEL,"code":hashlib.sha256((bundle_sha+shared_sha).encode()).hexdigest(),
                      "profile":"c"*64,"tokenizer":"d"*64,"environment":"e"*64}
            files={"production_bundle":{"sha256":bundle_sha},"shared_bundle":{"sha256":shared_sha},
                   "authorization":{"sha256":"a"*64},"lock":{"path":str(root/"lock")},
                   "lease":{"path":"lease","sha256":"f"*64},"manifest":{"sha256":"9"*64}}
            paths={"runtime_root":str(root),"model_root":str(root/"model"),"output_root":str(root/"output"),"checkpoint_root":str(root/"checkpoints")}
            config={"paths":paths,"files":files,"identity":identity,"run_id":"r","gates":{"egt17":"b"*64},"predicted_bytes":4*1024**3}
            observed={"sample":"value"};profile={**observed,"determinism":"cuda-deterministic-math-v1"}
            safety=Mock();safety.profile_digest.return_value=identity["profile"]
            safety._read_json.return_value={"roots":{"environment":str(Path(sys.prefix).resolve())}}
            fixtures=Mock();fixtures.records.return_value=[];fixtures.validate.return_value=DATA
            training=Mock();training.run.return_value={"status":"complete","final_checkpoint":str(root/"cp")}
            fake_torch=SimpleNamespace(utils=SimpleNamespace(data=SimpleNamespace(SequentialSampler=object)))
            integration=SimpleNamespace(prepare_data=lambda *args:([{"metadata":{"fixture_id":"sample"}}],[{"metadata":{"fixture_id":"dev"}}]))
            observer=Mock()
            with patch.object(child,"observed_profile",return_value=observed),patch.object(child,"_load",return_value=integration):
                result=child.execute({"phase":"start","resume":None},config,{"profile":profile},safety,Mock(),Mock(),
                    training,Mock(),Mock(),Mock(),fixtures,fake_torch,object,observer)
            self.assertEqual(result["profile_sha256"],identity["profile"])
            self.assertEqual(result["fit_gate_sha256"],config["gates"]["egt17"])
            self.assertEqual(result["authorization_sha256"],files["authorization"]["sha256"])
            self.assertTrue(training.run.call_args.kwargs["deterministic"])
            self.assertGreaterEqual(observer._verify_deterministic_context.call_count,2)

    def test_composed_worker_and_profile_rejection(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve()
            bundle_sha="a"*64; shared_sha="b"*64
            code=hashlib.sha256((bundle_sha+shared_sha).encode()).hexdigest()
            identity={"dataset":DATA,"model":MODEL,"code":code,"profile":"c"*64,
                      "tokenizer":"d"*64,"environment":"e"*64}
            files={"production_bundle":{"sha256":bundle_sha},"shared_bundle":{"sha256":shared_sha},
                   "lock":{"path":str(root/"lock")},"lease":{"path":"lease","sha256":"f"*64},
                   "manifest":{"sha256":"9"*64}}
            paths={"runtime_root":str(root),"model_root":str(root/"model"),"output_root":str(root/"output"),
                   "checkpoint_root":str(root/"checkpoints")}
            config={"paths":paths,"files":files,"identity":identity,"run_id":"r","gates":{},
                    "predicted_bytes":4*1024**3}
            (root/"output").mkdir()
            request={"phase":"start","resume":None}; profile={"sample":"value"}; auth={"profile":profile}
            safety=Mock(); safety.profile_digest.return_value=identity["profile"]
            safety._read_json.return_value={"roots":{"environment":str(Path(sys.prefix).resolve())}}
            shared=Mock(); gate=Mock(); bridge=Mock(); harness=Mock(); builder=Mock()
            fixtures=Mock(); fixtures.records.return_value=[]; fixtures.validate.return_value=DATA
            trainer_worker=Mock(); trainer_worker.run.return_value={"status":"complete","final_checkpoint":str(root/"cp")}
            fake_torch=SimpleNamespace(utils=SimpleNamespace(data=SimpleNamespace(SequentialSampler=object)))
            integration=SimpleNamespace(prepare_data=lambda *args: ([{"metadata":{"fixture_id":"sample"}}],[{"metadata":{"fixture_id":"dev"}}]))
            with patch.object(child,"observed_profile",return_value=profile), patch.object(child,"_load",return_value=integration):
                result=child.execute(request,config,auth,safety,shared,gate,trainer_worker,bridge,harness,builder,fixtures,fake_torch,object)
            self.assertEqual(result["status"],"complete")
            trainer_worker.run.assert_called_once()
            trainer_worker.reset_mock()
            with patch.object(child,"observed_profile",return_value={"wrong":1}):
                with self.assertRaises(ValueError):
                    child.execute(request,config,auth,safety,shared,gate,trainer_worker,bridge,harness,builder,fixtures,fake_torch,object)
            trainer_worker.run.assert_not_called()

if __name__=="__main__": unittest.main()
