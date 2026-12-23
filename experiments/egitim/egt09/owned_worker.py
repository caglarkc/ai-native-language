"""Fixed private EGT-09 child, launched only by its owned supervisor."""
import importlib.util
import json
import signal
import sys
import time
from pathlib import Path

LIMIT=4*1024*1024

def receive():
    line=sys.stdin.buffer.readline(LIMIT+1)
    if not line or len(line)>LIMIT or not line.endswith(b'\n'): raise ValueError('input')
    def unique(pairs):
        d={}
        for k,v in pairs:
            if k in d: raise ValueError('duplicate')
            d[k]=v
        return d
    return json.loads(line,object_pairs_hook=unique,parse_constant=lambda _: (_ for _ in ()).throw(ValueError('constant')))

def send(seq,op,value):
    data=json.dumps({'ok':True,'seq':seq,'op':op,'value':value},separators=(',',':'),allow_nan=False).encode()+b'\n'
    if len(data)>LIMIT: raise ValueError('output')
    sys.stdout.buffer.write(data); sys.stdout.buffer.flush()

def main():
    start=receive()
    if not isinstance(start,dict) or set(start)!={'op','seq','request','args','deadline_ns'} or start['op'] not in ('start','start_projection') or type(start['seq']) is not int or start['seq']!=0 or type(start['deadline_ns']) is not int:
        raise ValueError('start')
    remaining=(start['deadline_ns']-time.monotonic_ns())/1e9
    if remaining<=0: raise ValueError('deadline')
    signal.signal(signal.SIGALRM,signal.SIG_DFL)
    signal.setitimer(signal.ITIMER_REAL,remaining)
    path=Path(__file__).resolve().parent/'trusted_entry.py'
    spec=importlib.util.spec_from_file_location('egt09_worker_entry',path); entry=importlib.util.module_from_spec(spec);spec.loader.exec_module(entry)
    if start['op']=='start_projection':
        if not isinstance(start['args'],dict) or set(start['args'])!={'acceptance_path','trusted_acceptance_sha','trusted_inference_authorization_sha','scope','trusted_scope_sha','trusted_projection_source_sha'}: raise ValueError('projection args')
        with entry._open_owned_projection_callback(start['request'],**start['args']) as callback:
            send(0,'start_projection',None)
            sequence=0
            while True:
                message=receive()
                if not isinstance(message,dict) or type(message.get('seq')) is not int or message['seq']!=sequence+1: raise ValueError('sequence')
                sequence=message['seq'];op=message.get('op')
                if op=='project' and set(message)=={'op','seq','projection','projection_sha256','permit','permit_sha256'}:
                    value=callback.generate(message['projection'],trusted_projection_sha256=message['projection_sha256'],
                                            permit=message['permit'],trusted_permit_sha256=message['permit_sha256'])
                    send(sequence,op,value)
                elif op=='finish_projection' and set(message)=={'op','seq'}:
                    send(sequence,op,None);return
                else: raise ValueError('operation')
        return
    with entry._open_check_batch_child(start['request'],**start['args']) as batch:
        send(0,'start',None)
        sequence=0
        while True:
            message=receive()
            if not isinstance(message,dict): raise ValueError('operation')
            op=message.get('op')
            if type(message.get('seq')) is not int or message['seq']!=sequence+1: raise ValueError('sequence')
            sequence=message['seq']
            if op=='initial' and set(message)=={'op','seq','task_id'}:
                value=batch.initial(message['task_id'])
            elif op=='reply' and set(message)=={'op','seq','task_id','arm','turn','sha256'}:
                value=batch.reply(message['task_id'],message['arm'],message['turn'],trusted_reply_sha256=message['sha256'])
            elif op=='repair' and set(message)=={'op','seq','task_id','arm'}:
                value=batch.repair(message['task_id'],message['arm'])
            elif op=='finish' and set(message)=={'op','seq'}:
                batch.finish();send(sequence,op,None);return
            else: raise ValueError('operation')
            send(sequence,op,value)

if __name__=='__main__':
    try: main()
    except BaseException: sys.exit(1)
