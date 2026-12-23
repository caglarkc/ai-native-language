"""Offline data boundary; no transport, admission, model loader or verifier.

The caller must authenticate each projection and each checker digest out of band.
A production owner must hold the model lease and watchdog for the whole session.
"""
import json
import batch_stage as stage
import file_handoff as fh
import paired


def _copy(value):
    return json.loads(fh.encoded(value), object_pairs_hook=fh._unique)


def _projection(row):
    return {k: row[k] for k in ('schema', 'task_id', 'arm', 'turn', 'prompt')}


class LocalEnd:
    """Single owner of the existing private Exchange and 80-record journal."""
    def __init__(self, exchange, shots):
        self.exchange = exchange
        self.batch = stage.plan(exchange, shots)
        self.authorized = {}

    def initial(self, task_id, arm):
        rows = [r for r in self.batch['requests'] if r['task_id'] == task_id and r['arm'] == arm]
        if len(rows) != 1: raise ValueError('task or arm')
        return _copy(_projection(rows[0]))

    def repair(self, task_id, arm):
        req = stage._request(self.exchange, task_id, arm, 0)
        if self.authorized.get((task_id, arm, 0)) != {'request_sha256': fh.digest(req), 'status': 'FAIL'}:
            raise ValueError('independent FAIL required')
        return _copy(_projection(stage.repair_request(self.exchange, self.batch, task_id, arm)))

    def submit(self, projection, result):
        projection, result = _copy(projection), _copy(result)
        if set(projection) != {'schema','task_id','arm','turn','prompt'}: raise ValueError('projection')
        task, arm, turn = projection['task_id'], projection['arm'], projection['turn']
        if task not in self.exchange.tasks or arm not in stage.ARMS or type(turn) is not int or turn not in (0,1): raise ValueError('scope')
        if turn == 0:
            expected = self.initial(task, arm)
        else:
            expected = _projection(fh.read(self.exchange.path(task, arm, 1, 'generation')))
        if projection != expected or set(result) != {'schema','projection_sha256','manifest'} or type(result['schema']) is not int or result['schema'] != 1 or result['projection_sha256'] != fh.digest(expected):
            raise ValueError('result binding')
        manifest = result['manifest']
        def validate(_response, original):
            action = _copy(manifest)
            if not isinstance(action, dict) or not isinstance(action.get('operations'), list) or len(action['operations']) != 1 or not isinstance(action['operations'][0], dict) or 'kind' in action['operations'][0]:
                raise ValueError('manifest')
            action['operations'][0]['kind'] = original['kind']
            if paired.bridge_manifest(action, original) != manifest: raise ValueError('manifest binding')
            return action
        if turn == 0:
            return stage.submit(self.exchange,self.batch,task,arm,'',validate)
        return stage.submit_repair(self.exchange,task,arm,'',validate)

    def reply(self, task_id, arm, turn, reply_path, *, trusted_sha256):
        if not isinstance(trusted_sha256, str) or not fh.SHA.fullmatch(trusted_sha256): raise ValueError('independent digest')
        status = stage.accept_reply(self.exchange,task_id,arm,turn,reply_path,trusted_sha256=trusted_sha256)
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
    def __init__(self, generator):
        self.generator = generator
        self.used = set()
        self.initial_prompts = {}
        self.task_prompts = {}

    def generate(self, projection, *, trusted_projection_sha256):
        p = _copy(projection)
        if not isinstance(p,dict) or set(p) != {'schema','task_id','arm','turn','prompt'} or type(p['schema']) is not int or p['schema'] != 1 or p['arm'] not in stage.ARMS or type(p['turn']) is not int or p['turn'] not in (0,1) or not isinstance(p['task_id'],str) or not fh.NAME.fullmatch(p['task_id']) or not isinstance(p['prompt'],str):
            raise ValueError('projection schema')
        if not isinstance(trusted_projection_sha256,str) or not fh.SHA.fullmatch(trusted_projection_sha256) or fh.digest(p) != trusted_projection_sha256:
            raise ValueError('projection digest')
        key=(p['task_id'],p['arm']); use=(*key,p['turn'])
        if use in self.used: raise ValueError('duplicate turn')
        if p['turn'] == 1:
            if key not in self.initial_prompts or p['prompt'] != self.initial_prompts[key] + '\ncargo check failed': raise ValueError('repair binding')
            raw_prompt = self.initial_prompts[key]
        else:
            raw_prompt = p['prompt']
            if key in self.initial_prompts: raise ValueError('duplicate initial')
            if p['task_id'] in self.task_prompts and self.task_prompts[p['task_id']] != raw_prompt: raise ValueError('paired prompt drift')
        doc = json.loads(raw_prompt,object_pairs_hook=fh._unique,parse_constant=lambda _: (_ for _ in ()).throw(ValueError('constant')))
        if not isinstance(doc,dict) or set(doc) != {'schema','task','train_examples'} or doc['schema'] != 'rust-action-v1' or not isinstance(doc['train_examples'],list) or len(doc['train_examples']) != 2 or paired.canonical(doc) != raw_prompt:
            raise ValueError('prompt schema')
        paired.validate_task(doc['task'])
        if doc['task']['id'] != p['task_id']: raise ValueError('task binding')
        self.used.add(use)
        if p['turn'] == 0:
            self.initial_prompts[key] = raw_prompt
            self.task_prompts[p['task_id']] = raw_prompt
        raw=self.generator.generate(p['prompt'],arm=p['arm'],do_sample=False,max_new_tokens=384)
        if not isinstance(raw,str) or len(raw.encode()) > fh.LIMIT: raise ValueError('completion bound')
        action=json.loads(raw,object_pairs_hook=fh._unique,parse_constant=lambda _: (_ for _ in ()).throw(ValueError('constant')))
        manifest=paired.bridge_manifest(action,doc['task'])
        return _copy({'schema':1,'projection_sha256':fh.digest(p),'manifest':manifest})
