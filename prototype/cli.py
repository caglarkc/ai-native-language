"""Local CLI for reviewing and applying structured program edits."""
import argparse
import difflib
import json
from pathlib import Path
import sys
import uuid
from prototype.core import Invalid,_atomic_write,canonical,encode,read_program,revision,proposed,emit,apply,parse
from prototype import provider


def main(argv=None):
    parser=argparse.ArgumentParser(description='Deneysel ortak program prototipi')
    sub=parser.add_subparsers(dest='command',required=True)
    p=sub.add_parser('init');p.add_argument('program');p.add_argument('--class-name',default='Program');p.add_argument('--format',choices=('pxp1','pxp2'),default='pxp1');p.add_argument('--program-id')
    p=sub.add_parser('propose');p.add_argument('program');p.add_argument('--request',required=True);p.add_argument('--output',required=True);p.add_argument('--max-completion-tokens',type=int,default=512);p.add_argument('--provider',choices=('openai-compatible','nvidia'),default='openai-compatible')
    mode=p.add_mutually_exclusive_group(required=True);mode.add_argument('--api',action='store_true');mode.add_argument('--fixture')
    p=sub.add_parser('apply');p.add_argument('program');p.add_argument('proposal')
    p=sub.add_parser('emit');p.add_argument('program');p.add_argument('--output',required=True)
    args=parser.parse_args(argv)
    try:
        if args.command=='init':
            if args.format=='pxp1' and args.program_id is not None:raise Invalid('program-id yalnız PXP2 içindir')
            p={'version':1,'class':args.class_name,'functions':[]} if args.format=='pxp1' else {'version':2,'program_id':uuid.uuid4().hex if args.program_id is None else args.program_id,'class':args.class_name,'functions':[]}
            _atomic_write(args.program,encode(p),exclusive=True)
            print('Program oluşturuldu:',revision(p));return 0
        if args.command=='emit':
            p=read_program(args.program);dest=Path(args.output)
            if dest.name!=p['class']+'.java':raise Invalid('Java dosya adı sınıf adıyla eşleşmeli')
            _atomic_write(dest,emit(p).encode('utf-8'),exclusive=True);print('Java üretildi:',dest);return 0
        p=read_program(args.program)
        if args.command=='apply':
            new=apply(args.program,parse(Path(args.proposal).read_bytes()));print('Değişiklik uygulandı:',revision(new));return 0
        if len(args.request.encode('utf-8'))>16384:raise Invalid('İstek çok büyük')
        if args.fixture is not None:
            graph=parse(Path(args.fixture).read_bytes());result={'kind':'replaceProgram','base_revision':revision(p),'program':graph}
            print('Deneme verisi kullanılıyor; model çağrısı yapılmadı.')
        elif args.api:result=provider.propose(p,args.request,max_completion_tokens=args.max_completion_tokens,provider=args.provider)
        else:raise Invalid('Bir öneri kaynağı seçilmeli')
        try:new=proposed(p,result)
        except Invalid:
            if args.api:raise provider.ModelFailure('invalid_program','Modelin program önerisi doğrulanamadı') from None
            raise
        print(''.join(difflib.unified_diff(emit(p).splitlines(keepends=True),emit(new).splitlines(keepends=True),fromfile='önce/'+p['class']+'.java',tofile='öneri/'+new['class']+'.java')),end='')
        _atomic_write(args.output,canonical(result)+b'\n',exclusive=True)
        print('Öneri kaydedildi; uygulamak için apply kullanın:',args.output);return 0
    except (Invalid,OSError,ValueError) as e:
        category=getattr(e,'category',None)
        print('Hata'+(' ['+category+']' if category else '')+':',str(e),file=sys.stderr);return 1

if __name__=='__main__':raise SystemExit(main())
