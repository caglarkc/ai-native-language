"""Read a manager-attributed PR review record; never authorizes execution.

GitHub attests the account/comment, not agent identity or procedural
independence. The manager must have observed the real collaboration review.
Standalone JSON, this function, or this comment alone cannot open a guard.
"""
import json
from baseline.ci_collector import _api

MARKER='F03-T04-REVIEW-V1\n'
ISSUE='https://api.github.com/repos/caglarkc/ai-native-language/issues/36'
HTML='https://github.com/caglarkc/ai-native-language/pull/36#issuecomment-'
FIELDS={'head','base','manager','agent','scopes','files','sandbox_environment','canary'}


def _unique_object(pairs):
    result={}
    for key,value in pairs:
        if key in result: raise ValueError('duplicate review key')
        result[key]=value
    return result


def fetch(comment_id):
    if type(comment_id) is not int or comment_id<=0: raise ValueError('invalid review comment id')
    c=_api('issues/comments/'+str(comment_id))
    if (not isinstance(c,dict) or c.get('id')!=comment_id or c.get('issue_url')!=ISSUE
        or c.get('html_url')!=HTML+str(comment_id) or c.get('author_association')!='OWNER'
        or not isinstance(c.get('user'),dict) or c['user'].get('login')!='caglarkc'
        or not isinstance(c.get('created_at'),str) or not c['created_at'] or c.get('created_at')!=c.get('updated_at')
        or not isinstance(c.get('body'),str) or not c['body'].startswith(MARKER) or len(c['body'].encode('utf-8'))>131072):
        raise ValueError('untrusted or modified manager review source')
    try: review=json.loads(c['body'][len(MARKER):],object_pairs_hook=_unique_object)
    except (TypeError,ValueError) as e: raise ValueError('invalid review body') from e
    if not isinstance(review,dict) or set(review)!=FIELDS or review.get('manager')!='caglarkc': raise ValueError('invalid review fields')
    return {'comment_id':comment_id,'url':c['html_url'],'created_at':c['created_at'],'review':review}
