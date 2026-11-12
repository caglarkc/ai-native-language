"""Fetch a pinned public model directly, verify provider LFS hashes before use."""
import hashlib,json,sys,urllib.request,pathlib,time
repo,revision,dest=sys.argv[1:]
p=pathlib.Path(dest); p.mkdir(parents=True,exist_ok=True)
info=json.load(urllib.request.urlopen(f'https://huggingface.co/api/models/{repo}/revision/{revision}?blobs=true',timeout=30))
records=[]
for f in info['siblings']:
 name=f['rfilename']
 if name=='.gitattributes': continue
 start=time.monotonic(); path=p/name
 with urllib.request.urlopen(f'https://huggingface.co/{repo}/resolve/{revision}/{name}',timeout=120) as src, path.open('wb') as out:
  while b:=src.read(1024*1024): out.write(b)
 h=hashlib.file_digest(path.open('rb'),'sha256').hexdigest(); expected=f.get('lfs',{}).get('sha256'); ok=expected is None or h==expected
 records.append({'file':name,'size':path.stat().st_size,'sha256':h,'provider_sha256':expected,'verified':ok,'wall_s':round(time.monotonic()-start,3)})
 pathlib.Path(str(p)+'-manifest.json').write_text(json.dumps({'repo':repo,'revision':revision,'files':records},indent=2)+'\n')
 if not ok: raise RuntimeError('hash mismatch: '+name)
