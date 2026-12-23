"""Offline data boundary; no transport, admission, model loader or verifier.

The caller must authenticate each projection and each checker digest out of band.
A production owner must hold the model lease and watchdog for the whole session.
"""
import json
import hashlib
import types
from pathlib import Path
import batch_stage as stage
import file_handoff as fh
import paired


def _copy(value):
    return json.loads(fh.encoded(value), object_pairs_hook=fh._unique)


def _projection(row):
    return {k: row[k] for k in ('schema', 'run', 'task_id', 'arm', 'turn', 'prompt')}


def _manifest_check(manifest, task):
    path = Path(__file__).resolve().parents[3] / 'scripts/egt18/manifest.py'
    source = path.read_bytes()
    if hashlib.sha256(source).hexdigest() != '3e6a511904ad2d737a03410d7201decad636eae25ed377ab4af244bd05aaa2a4': raise ValueError('manifest source pin')
    module = types.ModuleType('egt09_pure_manifest')
    exec(compile(source,str(path),'exec'),module.__dict__)
    module.apply_manifest(fh.encoded(manifest), task['before'].encode(), task['id'], task['revision'])


class LocalEnd:
    """Single owner of the existing private Exchange and 80-record journal."""
    def __init__(self, exchange, shots):
        self.exchange = exchange
        self.batch = stage.plan(exchange, shots)
        self.authorized = {}

    def initial(self, task_id, arm):
        rows = [r for r in self.batch['requests'] if r['task_id'] == task_id and r['arm'] == arm]
        if len(rows) != 1: raise ValueError('task or arm')
        stage._open(self.exchange)
        projection = _copy(_projection(rows[0]))
        fh.create(self.exchange.path(task_id,arm,0,'projection'), {'sha256':fh.digest(projection)})
        return projection

    def repair(self, task_id, arm):
        req = stage._request(self.exchange, task_id, arm, 0)
        if self.authorized.get((task_id, arm, 0)) != {'request_sha256': fh.digest(req), 'status': 'FAIL'}:
            raise ValueError('independent FAIL required')
        projection = _copy(_projection(stage.repair_request(self.exchange, self.batch, task_id, arm)))
        initial = self._initial(task_id, arm)
        permit = {'schema':1,'run':self.exchange.run,'task_id':task_id,'arm':arm,'turn':0,
                  'projection_sha256':fh.digest(initial),'manifest_sha256':req['action_sha256'],'status':'FAIL'}
        fh.create(self.exchange.path(task_id,arm,1,'permit'),permit)
        return projection, permit

    def _initial(self, task_id, arm):
        rows = [r for r in self.batch['requests'] if r['task_id'] == task_id and r['arm'] == arm]
        if len(rows) != 1: raise ValueError('task or arm')
        p = _projection(rows[0])
        if fh.read(self.exchange.path(task_id,arm,0,'projection')) != {'sha256':fh.digest(p)}: raise ValueError('projection not issued')
        return p

    def submit(self, projection, result, *, trusted_result_sha256):
        projection, result = _copy(projection), _copy(result)
        if not isinstance(projection,dict) or not isinstance(result,dict): raise ValueError('schema')
        if not isinstance(trusted_result_sha256,str) or not fh.SHA.fullmatch(trusted_result_sha256) or fh.digest(result) != trusted_result_sha256: raise ValueError('independent result digest')
        if set(projection) != {'schema','run','task_id','arm','turn','prompt'}: raise ValueError('projection')
        task, arm, turn = projection['task_id'], projection['arm'], projection['turn']
        if task not in self.exchange.tasks or arm not in stage.ARMS or type(turn) is not int or turn not in (0,1): raise ValueError('scope')
        stage._open(self.exchange)
        if turn == 0:
            expected = self._initial(task, arm)
        else:
            expected = _projection(fh.read(self.exchange.path(task, arm, 1, 'generation')))
            first = stage._request(self.exchange,task,arm,0)
            decision = {'request_sha256':fh.digest(first),'status':'FAIL'}
            if self.authorized.get((task,arm,0)) != decision or fh.read(self.exchange.path(task,arm,0,'decision')) != decision: raise ValueError('first FAIL authority')
            permit = {'schema':1,'run':self.exchange.run,'task_id':task,'arm':arm,'turn':0,
                      'projection_sha256':fh.digest(self._initial(task,arm)),'manifest_sha256':first['action_sha256'],'status':'FAIL'}
            saved = fh.read(self.exchange.path(task,arm,1,'permit'))
            if not isinstance(saved,dict) or type(saved.get('schema')) is not int or type(saved.get('turn')) is not int or saved != permit: raise ValueError('permit binding')
        if projection != expected or set(result) != {'schema','projection_sha256','manifest'} or type(result['schema']) is not int or result['schema'] != 1 or result['projection_sha256'] != fh.digest(expected):
            raise ValueError('result binding')
        manifest = result['manifest']
        def validate(_response, original):
            action = _copy(manifest)
            if not isinstance(action, dict) or not isinstance(action.get('operations'), list) or len(action['operations']) != 1 or not isinstance(action['operations'][0], dict) or 'kind' in action['operations'][0]:
                raise ValueError('manifest')
            action['operations'][0]['kind'] = original['kind']
            if paired.bridge_manifest(action, original) != manifest: raise ValueError('manifest binding')
            _manifest_check(manifest, original)
            return action
        if turn == 0:
            return stage.submit(self.exchange,self.batch,task,arm,'',validate)
        return stage.submit_repair(self.exchange,task,arm,'',validate)

    def prepare_checked_reply(self, task_id, arm, turn, outcome, *, trusted_outcome_sha256):
        """Prepare fixed local reply from separately authenticated check-only data."""
        stage._open(self.exchange)
        req = stage._request(self.exchange,task_id,arm,turn)
        fh.create(self.exchange.path(task_id,arm,turn,'outcome-consumed'), {'request_sha256':fh.digest(req)})
        data = _copy(outcome)
        expected = {'schema':1,'request_sha256':fh.digest(req),'action_sha256':req['action_sha256'],
                    'check':data.get('check') if isinstance(data,dict) else None,'behavior':'NOT_RUN'}
        if (not isinstance(data,dict) or type(data.get('schema')) is not int or data != expected or
            data['check'] not in ('PASS','FAIL') or not isinstance(trusted_outcome_sha256,str) or
            not fh.SHA.fullmatch(trusted_outcome_sha256) or fh.digest(data) != trusted_outcome_sha256):
            raise ValueError('check outcome authority')
        reply = {'schema':1,'run':self.exchange.run,'release_sha256':self.exchange.trusted_sha,
                 'summary_release_sha256':self.exchange.summary_sha,'task_id':task_id,'arm':arm,'turn':turn,
                 'request_sha256':fh.digest(req),'action_sha256':req['action_sha256'],'status':data['check']}
        fh.create(self.exchange.path(task_id,arm,turn,'reply'),reply)
        digest = hashlib.sha256(fh.encoded(reply)).hexdigest()
        fh.create(self.exchange.path(task_id,arm,turn,'prepared-reply'), {'sha256':digest})
        return digest

    def reply(self, task_id, arm, turn, *, trusted_sha256):
        if not isinstance(trusted_sha256, str) or not fh.SHA.fullmatch(trusted_sha256): raise ValueError('independent digest')
        if task_id not in self.exchange.tasks or arm not in stage.ARMS or type(turn) is not int or turn not in (0,1): raise ValueError('scope')
        path = self.exchange.path(task_id,arm,turn,'reply')
        marker = self.exchange.path(task_id,arm,turn,'outcome-consumed')
        if Path(marker).exists():
            prepared = fh.read(self.exchange.path(task_id,arm,turn,'prepared-reply'))
            if prepared != {'sha256':trusted_sha256}: raise ValueError('prepared reply binding')
        status = stage.accept_reply(self.exchange,task_id,arm,turn,path,trusted_sha256=trusted_sha256)
        if status in ('PASS','FAIL'):
            req = stage._request(self.exchange,task_id,arm,turn)
            self.authorized[(task_id,arm,turn)] = {'request_sha256':fh.digest(req),'status':status}
        return status

    def finish(self):
        return stage.finish(self.exchange,authorized=self.authorized)


class ModelEnd:
    """Data projection endpoint, inert without an independently guarded generator.

    This does not constitute model admission or an authenticated channel.  The
    externally authenticated expected digest must be delivered separately.
    """
    def __init__(self, generator, *, expected_run):
        if not isinstance(expected_run,str) or not fh.NAME.fullmatch(expected_run): raise ValueError('run')
        self.expected_run = expected_run
        self.generator = generator
        self.used = set()
        self.initial_prompts = {}
        self.task_prompts = {}
        self.initial_results = {}

    def generate(self, projection, *, trusted_projection_sha256, permit=None, trusted_permit_sha256=None):
        p = _copy(projection)
        if not isinstance(p,dict) or set(p) != {'schema','run','task_id','arm','turn','prompt'} or type(p['schema']) is not int or p['schema'] != 1 or p['arm'] not in stage.ARMS or type(p['turn']) is not int or p['turn'] not in (0,1) or not isinstance(p['task_id'],str) or not fh.NAME.fullmatch(p['task_id']) or not isinstance(p['prompt'],str):
            raise ValueError('projection schema')
        if p['run'] != self.expected_run: raise ValueError('run binding')
        if not isinstance(trusted_projection_sha256,str) or not fh.SHA.fullmatch(trusted_projection_sha256) or fh.digest(p) != trusted_projection_sha256:
            raise ValueError('projection digest')
        key=(p['task_id'],p['arm']); use=(*key,p['turn'])
        if use in self.used: raise ValueError('duplicate turn')
        if p['turn'] == 1:
            if key not in self.initial_results or p['prompt'] != self.initial_prompts[key] + '\ncargo check failed': raise ValueError('repair binding')
            expected_permit = {'schema':1,'run':self.expected_run,'task_id':p['task_id'],'arm':p['arm'],'turn':0,
                               'projection_sha256':self.initial_results[key][0],'manifest_sha256':self.initial_results[key][1],'status':'FAIL'}
            if not isinstance(permit,dict) or type(permit.get('schema')) is not int or type(permit.get('turn')) is not int or permit != expected_permit or not isinstance(trusted_permit_sha256,str) or not fh.SHA.fullmatch(trusted_permit_sha256) or fh.digest(permit) != trusted_permit_sha256: raise ValueError('repair permit')
            raw_prompt = self.initial_prompts[key]
        else:
            raw_prompt = p['prompt']
            if key in self.initial_prompts: raise ValueError('duplicate initial')
            if p['task_id'] not in self.task_prompts and len(self.task_prompts) >= paired.N: raise ValueError('task limit')
            if p['task_id'] in self.task_prompts and self.task_prompts[p['task_id']] != raw_prompt: raise ValueError('paired prompt drift')
        doc = json.loads(raw_prompt,object_pairs_hook=fh._unique,parse_constant=lambda _: (_ for _ in ()).throw(ValueError('constant')))
        if not isinstance(doc,dict) or set(doc) != {'schema','task','train_examples'} or doc['schema'] != 'rust-action-v1' or not isinstance(doc['train_examples'],list) or len(doc['train_examples']) != 2 or paired.canonical(doc) != raw_prompt:
            raise ValueError('prompt schema')
        shots=doc['train_examples']
        if any(not isinstance(row,list) or len(row)!=4 or any(not isinstance(v,str) or not v for v in row) for row in shots) or shots[0][0]==shots[1][0]: raise ValueError('shot schema')
        paired.validate_task(doc['task'])
        if doc['task']['id'] != p['task_id']: raise ValueError('task binding')
        self.used.add(use)
        if p['turn'] == 0:
            self.initial_prompts[key] = raw_prompt
            self.task_prompts[p['task_id']] = raw_prompt
        try:
            raw=self.generator.generate(p['prompt'],arm=p['arm'],do_sample=False,max_new_tokens=384)
        except Exception:
            raise ValueError('generation failed') from None
        if not isinstance(raw,str) or len(raw.encode()) > fh.LIMIT: raise ValueError('completion bound')
        try:
            action=json.loads(raw,object_pairs_hook=fh._unique,parse_constant=lambda _: (_ for _ in ()).throw(ValueError('constant')))
            manifest=paired.bridge_manifest(action,doc['task'])
            _manifest_check(manifest,doc['task'])
        except Exception:
            raise ValueError('invalid generated action') from None
        if p['turn'] == 0: self.initial_results[key]=(fh.digest(p),fh.digest(manifest))
        return _copy({'schema':1,'projection_sha256':fh.digest(p),'manifest':manifest})
