"""Strictly scoped public Edge.compareTo bridge and unified-diff adapter."""
import hashlib
import re
from prototype import core

SOURCE_SHA='b103279658e09d10ad9ee591c75056d7dd7735855583b3144e83fbf091b6acc0'
PATTERN=re.compile(rb'public int compareTo\(Edge compareEdge\)\s*\{\s*return this\.weight - compareEdge\.weight;\s*\}')
PROGRAM_ID='00000000000000000000000000000001'
I=lambda n:format(n,'032x')


def parts(source):
    if not isinstance(source,bytes) or hashlib.sha256(source).hexdigest()!=SOURCE_SHA:raise core.Invalid('upstream source mismatch')
    matches=list(PATTERN.finditer(source))
    if len(matches)!=1:raise core.Invalid('compareTo binding is not unique')
    m=matches[0];start=source.index(b'{',m.start(),m.end())+1;end=m.end()-1
    return source[:start],source[end:]


def original_graph(source):
    parts(source)
    p={'version':2,'program_id':PROGRAM_ID,'class':'Program','functions':[{'id':I(2),'name':'compare','params':[{'name':'left','type':'i32'},{'name':'right','type':'i32'}],'returns':'i32','entry':I(3),'blocks':[{'id':I(3),'params':[{'id':I(4),'type':'i32'},{'id':I(5),'type':'i32'}],'ops':[{'id':I(6),'opcode':'sub','type':'i32','inputs':[I(4),I(5)]}],'term':{'id':I(7),'kind':'return','value':I(6)}}]}]}
    core.validate(p);return p


def integrate(source,proposal):
    before,after=parts(source);original=original_graph(source);p=core.proposed(original,proposal)
    if p['class']!='Program' or len(p['functions'])!=1:raise core.Invalid('graph scope mismatch')
    f=p['functions'][0]
    if (f['name'],f['params'],f['returns'])!=('compare',[{'name':'left','type':'i32'},{'name':'right','type':'i32'}],'i32'):raise core.Invalid('graph signature mismatch')
    generated=core.emit(p).splitlines(keepends=True)
    if generated[:2]!=['public final class Program {\n','    public static int compare(int _arg0, int _arg1) {\n'] or generated[-2:]!=['    }\n','}\n']:
        raise core.Invalid('unexpected emitter output')
    body='\n        int _arg0 = this.weight;\n        int _arg1 = compareEdge.weight;\n'+''.join(generated[2:-2])+'    '
    return before+body.encode('utf-8')+after


def diff_apply(source,text):
    before,after=parts(source)
    if not isinstance(text,str) or len(text.encode('utf-8'))>100000:raise core.Invalid('invalid patch size')
    lines=text.splitlines(keepends=True)
    if len(lines)<3 or lines[0]!='--- a/kruskal.java\n' or lines[1]!='+++ b/kruskal.java\n':raise core.Invalid('invalid patch headers')
    original=source.decode('utf-8').splitlines(keepends=True);result=[];pos=0;i=2;previous_new=0;hunks=0
    while i<len(lines):
        match=re.fullmatch(r'@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(?: [^\n]*)?\n',lines[i])
        if not match:raise core.Invalid('invalid hunk header')
        oldstart=int(match.group(1));oldcount=int(match.group(2) or '1');newstart=int(match.group(3));newcount=int(match.group(4) or '1')
        start=oldstart-1 if oldcount else oldstart
        if start<pos or start>len(original):raise core.Invalid('invalid hunk location')
        result.extend(original[pos:start]);pos=start
        expected_new=len(result)+1 if newcount else len(result)
        if newstart!=expected_new or newstart<previous_new:raise core.Invalid('invalid new hunk location')
        i+=1;used_old=used_new=0
        while i<len(lines) and lines[i][:1] in (' ','+','-'):
            marker=lines[i][0];data=lines[i][1:]
            if not data.endswith('\n'):raise core.Invalid('missing line ending')
            if marker in (' ','-'):
                if pos>=len(original) or original[pos]!=data:raise core.Invalid('patch preimage mismatch')
                pos+=1;used_old+=1
            if marker in (' ','+'):
                result.append(data);used_new+=1
            i+=1
        if (used_old,used_new)!=(oldcount,newcount):raise core.Invalid('hunk count mismatch')
        previous_new=newstart;hunks+=1
    if not hunks:raise core.Invalid('empty patch')
    result.extend(original[pos:]);candidate=''.join(result).encode('utf-8')
    if not candidate.startswith(before) or not candidate.endswith(after) or len(candidate)<len(before)+len(after):raise core.Invalid('patch escaped compareTo body')
    return candidate
