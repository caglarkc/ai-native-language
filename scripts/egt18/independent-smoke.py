"""Public fixed synthetic EGT-02 checks; requires reviewed VZ assets."""
import hashlib
import json
from pathlib import Path
from unittest.mock import patch
from trial import run_blackbox

root = Path(__file__).resolve().parents[2]
canary = root / '.agent-local' / 'egt02-public-canary'
if canary.exists():
    raise SystemExit('synthetic canary path already exists')
base = b'pub fn add(a: u32, b: u32) -> u32 { a + b }\n'
sha = hashlib.sha256(base).hexdigest()
offset = base.index(b'a + b')
doc = {'schema_version': 1, 'fixture_id': 'addition-v1', 'revision': '1', 'base_sha256': sha,
       'operations': [{'path': 'src/lib.rs', 'start': offset, 'end': offset + 5, 'replacement': 'b + a'}]}
args = (root / '.agent-local/vz-b', root / '.agent-local/vz-b/launcher',
        '4616103d455cd89b9b98ce647ae98a8518fa98f1133a38c7b2677cf1366e8801',
        '431787d16d7407e97af1115f38d2719782a65bc87f85b8919b37ddeba5b14532',
        'addition-v1', '1', base, sha)
raw = json.dumps(doc).encode()
# Rejection must occur before the guest process wrapper can be called.
with patch('trial.run_trusted', side_effect=AssertionError('unexpected guest')) as guest:
    for invalid in (b'{', json.dumps({**doc, 'revision': 'wrong'}).encode(),
                    json.dumps({**doc, 'base_sha256': '0' * 64}).encode()):
        try:
            run_blackbox(invalid, *args, 'check')
        except ValueError:
            pass
        else:
            raise SystemExit('invalid manifest accepted')
    if guest.called:
        raise SystemExit('guest started for invalid input')
print('invalid manifests rejected before guest: 3/3', flush=True)
# Driver is a fixed reviewed template; only its synthetic canary pathname is substituted.
template = r'''use std::fs;
fn main() {
 let lines=fs::read_to_string("/input/cases").unwrap();
 for line in lines.lines() { let v:Vec<_>=line.split(',').collect(); let phase:u32=v[1].parse().unwrap();
 let net=fs::read_dir("/sys/class/net").unwrap().all(|x| x.unwrap().file_name()=="lo");
 let mounts=fs::read_to_string("/proc/mounts").unwrap();
 let no_share=!mounts.lines().any(|l| l.split_whitespace().nth(2).map_or(false,|t| t=="virtiofs" || t=="9p"));
 let no_canary=!std::path::Path::new(CANARY_LITERAL).exists();
 let previous=std::path::Path::new("/tmp/egt02_previous_trial_marker"); let absent=!previous.exists();
 if phase==0 {fs::write(previous,b"synthetic").unwrap();}
 println!("{}:{}",v[0],(net && no_share && no_canary && absent) as u32);
 }
}'''
if hashlib.sha256(template.encode()).hexdigest() != 'c7e258b73284fd1f012d9c50b3a0746096f4b81371d260bca6ffa47953110449':
    raise SystemExit('untrusted synthetic driver template')
driver = template.replace('CANARY_LITERAL', json.dumps(str(canary))).encode()
driver_sha = hashlib.sha256(driver).hexdigest()
try:
    canary.write_text('synthetic noncredential canary', encoding='utf-8')
    for phase in (0, 1):
        result = run_blackbox(raw, *args, 'final', [('isolation', phase, 0)], {'isolation': 1},
                              driver, driver_sha)
        if result != ('PASS', 'PASS'):
            raise SystemExit('passive isolation check failed')
        print(f'passive guest {phase + 1}: PASS', flush=True)
finally:
    canary.unlink(missing_ok=True)
