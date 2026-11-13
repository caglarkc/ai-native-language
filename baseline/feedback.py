"""Visible-test feedback only; independent oracle output has no conversion here."""
from dataclasses import dataclass
import json
import re

@dataclass(frozen=True)
class VisibleFeedback:
    task: str
    arm: str
    candidate_sha256: str
    status: str
    detail: str

    def render(self,task,arm):
        if self.task!=task or self.arm!=arm or self.status not in ('compile_failure','test_failure','timeout'):
            raise ValueError('not matching failed visible feedback')
        if not isinstance(self.candidate_sha256,str) or not re.fullmatch(r'[0-9a-f]{64}',self.candidate_sha256): raise ValueError('invalid candidate identity')
        if not isinstance(self.detail,str) or len(self.detail.encode('utf-8'))>4096: raise ValueError('invalid visible feedback')
        return json.dumps({'source':'visible_test','status':self.status,'detail':self.detail},ensure_ascii=False,sort_keys=True)


def candidate_digest(task,source):
    """Identity of all model-visible candidate files, not a semantic oracle."""
    import hashlib
    from pathlib import Path
    from baseline.inputs import FILES,model_input
    if task not in FILES: raise ValueError('invalid task')
    root=Path(source)
    if root.is_symlink() or not root.is_dir() or {x.name for x in root.iterdir()}!=set(FILES[task])|{'VisibleTest.java','PROMPT.md'}:
        raise ValueError('candidate inventory changed')
    files=model_input(task,root)
    canonical=json.dumps({'task':task,'sha256':{k:v['sha256'] for k,v in files.items()}},sort_keys=True,separators=(',',':')).encode()
    return hashlib.sha256(canonical).hexdigest()
