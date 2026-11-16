'use strict';
const ts=require('typescript'), path=require('path').posix;
let chunks=[], size=0;
process.stdin.on('data', chunk=>{ size+=chunk.length; if(size>33554432) process.exit(2); chunks.push(chunk); });
process.stdin.on('end',()=>{
  try {
    const input=JSON.parse(Buffer.concat(chunks).toString('utf8'));
    if(!Array.isArray(input)||!input.length||input.length>100) throw Error('files');
    const files=new Map();
    for(const item of input) { if(!item || typeof item.path!=='string'||typeof item.source!=='string'||files.has('/virtual/'+item.path)) throw Error('file'); files.set('/virtual/'+item.path,item.source); }
    function resolve(name,from) {
      if(!name.startsWith('./')&&!name.startsWith('../')) throw Error('external');
      const base=path.normalize(path.join(path.dirname(from),name));
      const candidates=base.endsWith('.ts')?[base]:[base+'.ts'];
      const found=candidates.filter(p=>files.has(p)); if(found.length!==1) throw Error('unresolved'); return found[0];
    }
    function typ(node) { if(!node) throw Error('annotation'); if(node.kind===ts.SyntaxKind.NumberKeyword) return 'i32'; if(node.kind===ts.SyntaxKind.BooleanKeyword) return 'bool'; if(node.kind===ts.SyntaxKind.StringKeyword) return 'text'; if(node.kind===ts.SyntaxKind.AnyKeyword) return 'dynamic'; throw Error('annotation'); }
    const opts={target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ESNext,moduleResolution:ts.ModuleResolutionKind.Node10,strict:true,noEmit:true,noImplicitReturns:true,skipLibCheck:true,allowImportingTsExtensions:true};
    const host=ts.createCompilerHost(opts),get=host.getSourceFile.bind(host),exists=host.fileExists.bind(host),read=host.readFile.bind(host);
    host.fileExists=f=>files.has(f)||exists(f); host.readFile=f=>files.has(f)?files.get(f):read(f);
    host.getSourceFile=(f,version,...rest)=>files.has(f)?ts.createSourceFile(f,files.get(f),version,true,ts.ScriptKind.TS):get(f,version,...rest);
    host.resolveModuleNames=(names,from)=>names.map(n=>{try{return {resolvedFileName:resolve(n,from),extension:ts.Extension.Ts,isExternalLibraryImport:false}}catch(_){return undefined}});
    const program=ts.createProgram([...files.keys()],opts,host);
    if(ts.getPreEmitDiagnostics(program).some(d=>d.category===ts.DiagnosticCategory.Error)) throw Error('types');
    const output=[];
    for(const [filename,source] of files) {
      const sf=program.getSourceFile(filename), signatures={}; if(!sf || sf.parseDiagnostics.length || sf.referencedFiles.length || sf.typeReferenceDirectives.length || sf.libReferenceDirectives.length) throw Error('parse');
      for(const item of sf.statements) {
        if(ts.isImportDeclaration(item)) { if(item.importClause?.isTypeOnly) throw Error('type import'); resolve(item.moduleSpecifier.text,filename); continue; }
        if(ts.isExportDeclaration(item)) { if(item.isTypeOnly || item.moduleSpecifier) throw Error('reexport'); continue; }
        if(ts.isVariableStatement(item)) { for(const d of item.declarationList.declarations) { if(!ts.isIdentifier(d.name) || !d.type || !d.initializer) throw Error('global'); typ(d.type); } continue; }
        // The downstream ES-module importer checks the narrower runtime statement profile.
        if(ts.isExpressionStatement(item) || ts.isIfStatement(item) || ts.isWhileStatement(item) || ts.isForStatement(item)) continue;
        if(!ts.isFunctionDeclaration(item)||!item.name||!item.body||item.asteriskToken||item.typeParameters?.length||item.modifiers?.some(m=>m.kind!==ts.SyntaxKind.ExportKeyword)) throw Error('function');
        const name=item.name.text;if(Object.hasOwn(signatures,name)||item.parameters.length>64) throw Error('signature');
        const params=item.parameters.map(p=>{ if(!ts.isIdentifier(p.name)||p.questionToken||p.dotDotDotToken||p.initializer||p.modifiers?.length) throw Error('parameter'); return typ(p.type); });
        signatures[name]={params,returns:typ(item.type)};
      }
      const transformer=context=>root=>ts.visitNode(root,function visit(n){
        if(ts.isImportDeclaration(n)) {
          const target=resolve(n.moduleSpecifier.text,filename), rel=path.relative(path.dirname(filename),target), spec=rel.startsWith('.')?rel:'./'+rel;
          return ts.factory.updateImportDeclaration(n,n.modifiers,n.importClause,ts.factory.createStringLiteral(spec),n.attributes);
        }
        return ts.visitEachChild(n,visit,context);
      });
      const out=ts.transpileModule(source,{fileName:filename,compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ESNext,removeComments:true},transformers:{before:[transformer]},reportDiagnostics:true});
      if(out.diagnostics?.some(d=>d.category===ts.DiagnosticCategory.Error)) throw Error('transpile');
      output.push({path:filename.slice('/virtual/'.length),source:out.outputText,signatures});
    }
    const result=JSON.stringify(output); if(Buffer.byteLength(result)>8388608) throw Error('size');process.stdout.write(result);
  } catch (_) { process.exit(2); }
});
