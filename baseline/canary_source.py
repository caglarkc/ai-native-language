"""Fetch an immutable owner-attributed scoped canary observation.

The owner is responsible for observing the run; GitHub does not prove that an
agent or canary actually ran. No arbitrary caller-provided JSON is authority.
"""
import hashlib
import json
from baseline.ci_collector import _api
from baseline.manager_review import ISSUE,HTML,_unique_object

MARKER='F03-T04-CANARY-V1\n'


def fetch(comment_id):
    if type(comment_id) is not int or comment_id<=0:raise ValueError('invalid canary comment id')
    c=_api('issues/comments/'+str(comment_id))
    if (not isinstance(c,dict) or c.get('id')!=comment_id or c.get('issue_url')!=ISSUE
        or c.get('html_url')!=HTML+str(comment_id) or c.get('author_association')!='OWNER'
        or not isinstance(c.get('user'),dict) or c['user'].get('login')!='caglarkc'
        or not isinstance(c.get('created_at'),str) or not c['created_at'] or c.get('created_at')!=c.get('updated_at')
        or not isinstance(c.get('body'),str) or not c['body'].startswith(MARKER) or len(c['body'].encode('utf-8'))>131072):
        raise ValueError('untrusted or modified canary source')
    body=c['body'];raw=body.encode('utf-8')
    try:record=json.loads(body[len(MARKER):],object_pairs_hook=_unique_object)
    except (TypeError,ValueError) as exc:raise ValueError('invalid canary body') from exc
    return {'comment_id':comment_id,'url':c['html_url'],'created_at':c['created_at'],
            'sha256':hashlib.sha256(raw).hexdigest(),'record':record}
