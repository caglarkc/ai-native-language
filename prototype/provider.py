"""Opt-in OpenAI-compatible chat API; no call is made by default."""
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from prototype.core import Invalid,MAX_BYTES,parse,revision

MAX_REQUEST_BYTES=6000
MAX_COMPLETION_TOKENS=512
NVIDIA_MAX_COMPLETION_TOKENS=2048
NVIDIA_URL='https://integrate.api.nvidia.com/v1/chat/completions'
NVIDIA_MODEL='nvidia/nemotron-3.5-super-vl-120b-a12b'

SYSTEM='''You edit a small typed program graph. Return exactly one JSON object with keys base_revision, kind and program. kind must be replaceProgram and base_revision must equal the supplied revision. Program has exactly version=1, class (identifier), functions array. Names use ASCII letters, underscore, or Turkish çğıöşüÇĞİÖŞÜ, followed by those characters or ASCII digits; Java keywords are disallowed. Each function has name, params array of {name,type:"i32"}, body array. A body has zero or more {kind:"let",name,value} and ends with {kind:"return",value}. Expressions are {kind:"int",value:32-bit integer}, {kind:"var",name}, or {kind:"binary",op,left,right}; op is one of + - * / %. Refer only to declared parameters or earlier let names. Do not return Java source, markdown, or extra fields. Complete the Turkish request while preserving unrelated functions.'''
SYSTEM_V2='''Return only JSON {"base_revision":revision,"kind":"replaceProgram","program":graph}. Keep version=2 and program_id. Program fields: version,program_id,class,functions. IDs: unique nonzero lowercase 32-digit hex for program,function,block,block parameter,operation,terminator. Function: {id,name,params:[{name,type}],returns,entry,blocks}. Types: i32,bool. Block: {id,params:[{id,type}],ops,term}. Entry parameters match function signature. Each block may use only its own params and earlier operations; pass values on edges. Operations: const {id,opcode:"const",type,value}; binary {id,opcode,type,inputs:[left,right]}: add/sub/mul/div/rem i32->i32, eq same types->bool, lt i32->bool; call {id,opcode:"call",type,callee:function_id,inputs:[ids]}. Terminators: {id,kind:"return",value:id}; {id,kind:"branch",target:block_id,args:[ids]}; {id,kind:"cond_branch",condition:bool_id,if_true:{target,args},if_false:{target,args}}. Edge arguments match target parameter types. All blocks reachable; at least one return. Java i32 overflow/division applies. Names: ASCII, underscore, Turkish letters, noninitial digits; no Java keywords. Preserve unrelated functions. No Java source or markdown.'''

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None

class ModelFailure(Invalid):
    """A fixed, non-content diagnostic; never stores a provider response."""
    def __init__(self,category,message):
        super().__init__(message);self.category=category

def propose(program,request,*,max_completion_tokens=MAX_COMPLETION_TOKENS,provider='openai-compatible'):
    if provider not in ('openai-compatible','nvidia'):raise Invalid('Bilinmeyen sağlayıcı')
    limit=NVIDIA_MAX_COMPLETION_TOKENS if provider=='nvidia' else MAX_COMPLETION_TOKENS
    if type(max_completion_tokens) is not int or not 1<=max_completion_tokens<=limit:
        raise Invalid('Çıktı token sınırı 1–'+str(limit)+' aralığında olmalı')
    key=os.environ.get('PROTOTYPE_API_KEY')
    url=NVIDIA_URL if provider=='nvidia' else os.environ.get('PROTOTYPE_API_URL')
    model=NVIDIA_MODEL if provider=='nvidia' else os.environ.get('PROTOTYPE_MODEL')
    if not key or not url or not model:raise Invalid('API anahtarı ve seçilen sağlayıcı yapılandırması gerekli')
    try:u=urllib.parse.urlsplit(url)
    except ValueError:raise Invalid('Geçersiz API adresi') from None
    if u.scheme!='https' or not u.hostname or u.username or u.password or u.fragment:raise Invalid('API adresi HTTPS olmalı')
    payload={'model':model,'messages':[{'role':'system','content':SYSTEM_V2 if program.get('version')==2 else SYSTEM},{'role':'user','content':json.dumps({'request':request,'revision':revision(program),'program':program},ensure_ascii=False,separators=(',',':'))}], 'stream':False}
    if provider=='nvidia':payload.update(max_tokens=max_completion_tokens,reasoning_effort='none')
    else:payload.update(max_completion_tokens=max_completion_tokens,n=1)
    data=json.dumps(payload,ensure_ascii=False,separators=(',',':')).encode('utf-8')
    if len(data)>MAX_REQUEST_BYTES:raise Invalid('API isteği 6000 UTF-8 bayt sınırını aşıyor')
    req=urllib.request.Request(url,data=data,headers={'Authorization':'Bearer '+key,'Content-Type':'application/json','Accept':'application/json'},method='POST')
    try:
        with urllib.request.build_opener(NoRedirect).open(req,timeout=180 if provider=='nvidia' else 30) as response:raw=response.read(MAX_BYTES+1)
    except urllib.error.HTTPError as exc:
        code=exc.code;exc.close()
        suffix=' '+str(code) if type(code) is int and 100<=code<=599 else ''
        raise ModelFailure('provider_http','Model API HTTP'+suffix+'; istek durduruldu') from None
    except (urllib.error.URLError,TimeoutError,OSError,TypeError,ValueError):
        raise ModelFailure('provider_transport','Model API bağlantısı başarısız') from None
    try:
        envelope=parse(raw);choices=envelope['choices']
        if not isinstance(choices,list) or len(choices)!=1:raise ValueError('choice count')
        reason=choices[0]['finish_reason'];content=choices[0]['message']['content']
        if reason=='length':raise ModelFailure('model_truncated','Model yanıtı çıktı sınırında kesildi')
        if reason!='stop' or not isinstance(content,str):raise ValueError('invalid response')
    except ModelFailure:raise
    except (KeyError,IndexError,TypeError,ValueError):
        raise ModelFailure('provider_envelope','Model API yanıt zarfı geçersiz') from None
    try:return parse(content)
    except Invalid:raise ModelFailure('model_json','Model geçerli JSON üretmedi') from None
