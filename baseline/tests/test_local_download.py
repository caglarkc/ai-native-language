"""No network: synthetic streams exercise download and fail-closed checks."""
import hashlib,io,tempfile,time,unittest,urllib.request
from pathlib import Path
from unittest.mock import patch
from baseline import local_download as d

class Reply:
    def __init__(self,data,status=200,length=None):
        self.stream=io.BytesIO(data);self.status=status;self.headers={'Content-Length':str(len(data) if length is None else length)}
    def __enter__(self):return self
    def __exit__(self,*args):pass
    def read(self,n):return self.stream.read(n)
class Opener:
    def __init__(self,data,status=200,length=None):self.data=data;self.status=status;self.length=length;self.calls=0
    def open(self,request,timeout):self.calls+=1;return Reply(self.data,self.status,self.length)

class DownloadTests(unittest.TestCase):
    def test_stream_checks_git_and_sha_without_cache(self):
        data=b'public fixture';sha=hashlib.sha256(data).hexdigest();git=hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest();meta={'size':len(data),'kind':'git_blob','git_blob_sha1':git,'sha256':sha}
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'one.partial';calls=[];opener=Opener(data)
            result=d._download_file(opener,'https://huggingface.co/test',path,meta,time.monotonic()+10,calls.append)
            self.assertEqual(result,{'size':len(data),'sha256':sha});self.assertEqual(path.read_bytes(),data);self.assertEqual(calls,[0]);self.assertEqual(opener.calls,1)
            with self.assertRaises(FileExistsError):d._download_file(opener,'https://huggingface.co/test',path,meta,time.monotonic()+10,calls.append)
    def test_wrong_status_length_checksum_or_timeout_fails(self):
        data=b'fixture';meta={'size':len(data),'kind':'lfs','sha256':hashlib.sha256(data).hexdigest()}
        with tempfile.TemporaryDirectory() as directory:
            for idx,(opener,metadata,deadline) in enumerate(((Opener(data,202),meta,time.monotonic()+10),(Opener(data,length=99),meta,time.monotonic()+10),
                 (Opener(b'bad-byt'),meta,time.monotonic()+10),(Opener(data),meta,time.monotonic()-1),
                 (Opener(b'short',length=len(data)),meta,time.monotonic()+10))):
                with self.subTest(case=idx),self.assertRaises((ValueError,TimeoutError)):
                    d._download_file(opener,'https://huggingface.co/test',Path(directory)/str(idx),metadata,deadline,lambda _:None)
    def test_rejects_unapproved_redirects(self):
        req=urllib.request.Request('https://huggingface.co/start')
        for target in ('http://huggingface.co/x','https://evil.example/x','https://name:secret@huggingface.co/x'):
            with self.subTest(target=target),self.assertRaises(ValueError):d.ScopedRedirect().redirect_request(req,None,302,'',{},target)
    def test_no_user_choice_never_opens_network(self):
        with tempfile.TemporaryDirectory() as directory,patch.object(d.integrity,'REPO_ROOT',Path(directory)),patch('urllib.request.build_opener') as opener:
            with self.assertRaises((OSError,RuntimeError)):d.download_selected()
            opener.assert_not_called()

if __name__=='__main__':unittest.main()

class DownloadWholeFixtureTest(unittest.TestCase):
    def test_all_files_manifest_and_no_overwrite(self):
        import json
        from unittest.mock import patch
        payload=b'synthetic';digest=hashlib.sha256(payload).hexdigest()
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory).resolve();task=root/'task';task.mkdir();model=task/'model-9b';decision=root/'docs/decisions/F03-T04-local-model-v1.md';decision.parent.mkdir(parents=True);decision.write_bytes(b'user choice')
            identity_file=root/'identity.json';identity={'model':'example/model','revision':'abc','files':{'weights.safetensors':{'size':len(payload),'kind':'lfs','sha256':digest}}};identity_file.write_text(json.dumps(identity))
            opener=Opener(payload)
            with patch.object(d.integrity,'REPO_ROOT',root),patch.object(d,'TASK_ROOT',task),patch.object(d,'MODEL_ROOT',model),patch.object(d,'IDENTITY',identity_file), \
                 patch.object(d,'LOCAL_CHOICE_SHA256',hashlib.sha256(b'user choice').hexdigest()), \
                 patch.object(d.integrity,'local_download_preflight',return_value={'model_artifact_bytes':len(payload)}), \
                 patch.object(d.integrity,'require_local_headroom'),patch.object(d.integrity,'verify_9b') as verify, \
                 patch('urllib.request.build_opener',return_value=opener):
                result=d.download_selected()
            self.assertEqual(result['status'],'verified_artifacts');self.assertFalse(result['inference_authorized'])
            self.assertEqual((model/'weights.safetensors').read_bytes(),payload);self.assertEqual(len(list(model.iterdir())),1)
            self.assertEqual(Path(result['manifest_path']).parent,task);verify.assert_called_once()
            self.assertEqual(len(list(task.glob('download-*.json'))),1)
