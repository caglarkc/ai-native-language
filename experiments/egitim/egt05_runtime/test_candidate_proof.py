"""CPU wiring for candidate proof identity; not CUDA evidence."""
import unittest
from unittest.mock import patch
import runtime_safety as s
from test_diagnostic_operator_next import deterministic_profile, plan
import diagnostic_operator as op
import tempfile
from pathlib import Path
from unittest.mock import Mock
from test_preweight_probe import Tests as ProbeTests

class BindingTests(unittest.TestCase):
    def test_operator_rejects_bad_proof_before_backend(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=plan(Path(tmp)); candidate={'selection':'a100-sxm4-80','gpu_name':'NVIDIA A100-SXM4-80GB','gpu_total_bytes':79*2**30,'smi_total_mib':81920,'compute_capability':[8,0],'driver_version':'580.82.07','torch_version':'2.8.0+cu128','cuda_version':'12.8','python_version':'3.12.16','runtime_label':'2026.07','native_bf16':True,'torch_arch_list':['sm_80']}
            p['profile']={**deterministic_profile(),**{k:candidate[k] for k in ('gpu_name','gpu_total_bytes','compute_capability','driver_version','torch_version','cuda_version','python_version','runtime_label')},'candidate':candidate}
            digest=s.profile_digest(p['profile'])
            for slot in ('primary','secondary'): p[slot]['identity']={'profile':digest,'run':slot}
            p['preweight']={'path':'unused','sha256':'a'*64,'authorization_path':'unused','authorization_sha256':'a'*64}
            backend=Mock()
            with patch.object(s,'_read_json',return_value=p), patch.object(s,'verify_preweight_plan',side_effect=ValueError('bad proof')), patch.object(op,'_LiveBackend',backend):
                with self.assertRaises(ValueError): op.run_plan('plan','a'*64)
                backend.assert_not_called()

    def test_plan_proof_and_cross_binding(self):
        h='a'*64
        candidate={'selection':'a100-sxm4-80','gpu_name':'NVIDIA A100-SXM4-80GB','gpu_total_bytes':79*2**30,'smi_total_mib':81920,'compute_capability':[8,0],'driver_version':'580.82.07','torch_version':'2.8.0+cu128','cuda_version':'12.8','python_version':'3.12.16','runtime_label':'2026.07','native_bf16':True,'torch_arch_list':['sm_80']}
        profile={**deterministic_profile(),**{k:candidate[k] for k in ('gpu_name','gpu_total_bytes','compute_capability','driver_version','torch_version','cuda_version','python_version','runtime_label')},'candidate':candidate}
        s.validate_profile(profile)
        alloc={'wall_start_ns':100,'boot_start_ns':100,'deadline_wall_ns':1000*10**9,'close_reserve_ns':90*10**9,'historic_ns':6457*10**9,'boot_id_sha256':h}
        primary={'lease_sha256':h,'lease_path':'lease-a','root':'/runtime','manifest_sha256':h,'identity':{'run':'one'}}
        secondary={'lease_sha256':h,'lease_path':'lease-b','root':'/runtime/sub','manifest_sha256':h,'identity':{'run':'two'}}
        pw={'path':'proof','sha256':h,'authorization_path':'auth','authorization_sha256':h}
        plan={'profile':profile,'preweight':pw,'allocation':alloc,'bundle_sha256':h,'bundle_path':'/bundle','model_dir':'/model','primary':primary,'secondary':secondary,'lock_path':'/lock','operator_sha256':h,'predicted_bytes':s.MIN_RESERVE}
        auth={'schema':1,'snapshot':candidate,'bundle_path':'/bundle','runtime_root':'/runtime','repo_root':'/runtime/sub/repo','lease_path':'lease-a','allocation':alloc,'bundle_sha256':h,'model_root':'/model','lease_sha256':h,'run_id':'one','manifest_sha256':h,'lock_sha256':h,'lock_path':'/lock','operator_sha256':h,'new_spend':False,'predicted_bytes':s.MIN_RESERVE}
        proof={'schema':1,'authorization_sha256':h,'bundle_sha256':h,'model_root':'/model','snapshot':candidate,'allocation':alloc,'wall_ns':101,'boot_ns':101,'os_release_sha256':h,'lock_sha256':h}
        leases={slot['lease_path']:{**{k:alloc[k] for k in ('wall_start_ns','boot_start_ns','historic_ns','deadline_wall_ns','boot_id_sha256')},'roots':{'model':'/model','runtime':slot['root']},'run_id':slot['identity']['run'],'manifest_sha256':h} for slot in (primary,secondary)}
        objects={'plan':plan,'proof':proof,'auth':auth,**leases}
        with patch.object(s,'__file__','/runtime/sub/repo/experiments/egitim/egt05_runtime/runtime_safety.py'), patch.object(s,'_read_json',side_effect=lambda path,digest:objects[path]), patch.object(s,'current_boot_digest',return_value=h), patch.object(s.time,'time_ns',return_value=102), patch.object(s.time,'clock_gettime_ns',return_value=102,create=True), patch.object(s.time,'CLOCK_BOOTTIME',1,create=True):
            ref={'path':'plan','sha256':h}
            self.assertTrue(s.verify_preweight_plan(ref,profile,h,'/model',h,'one',h))
            with self.assertRaises(ValueError): s.verify_preweight_plan(ref,profile,h,'/model',h,'other',h)
            with self.assertRaises(ValueError): s.verify_preweight_plan(ref,profile,h,'/wrong',h,'one',h)
            proof['snapshot']={**candidate,'gpu_name':'other'}
            with self.assertRaises(ValueError): s.verify_preweight_plan(ref,profile,h,'/model',h,'one',h)
