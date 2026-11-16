'use strict';
const ts = require('typescript');
let chunks = [], size = 0;
process.stdin.on('data', chunk => { size += chunk.length; if (size > 1048576) process.exit(2); chunks.push(chunk); });
process.stdin.on('end', () => {
  try {
    const source = Buffer.concat(chunks).toString('utf8');
    const parsed = ts.createSourceFile('input.ts', source, ts.ScriptTarget.ES2022, true, ts.ScriptKind.TS);
    if (parsed.parseDiagnostics.length || parsed.referencedFiles.length || parsed.typeReferenceDirectives.length || parsed.libReferenceDirectives.length || !parsed.statements.length) process.exit(2);
    const signatures = {};
    const aliases = new Map(parsed.statements.filter(n => ts.isTypeAliasDeclaration(n) && !n.modifiers?.length && !n.typeParameters?.length).map(n => [n.name.text, n.type]));
    function type(node, seen = new Set()) {
      if (!node) throw Error('annotation');
      if (ts.isTypeReferenceNode(node) && ts.isIdentifier(node.typeName) && !node.typeArguments?.length) {
        const name = node.typeName.text;
        if (seen.has(name) || !aliases.has(name)) throw Error('annotation alias');
        seen.add(name);
        return type(aliases.get(name), seen);
      }
      if (node.kind === ts.SyntaxKind.NumberKeyword) return 'i32';
      if (node.kind === ts.SyntaxKind.BooleanKeyword) return 'bool';
      if (node.kind === ts.SyntaxKind.StringKeyword) return 'text';
      if (node.kind === ts.SyntaxKind.AnyKeyword) return 'dynamic';
      throw Error('annotation');
    }
    const script = process.argv.slice(2).includes('--script');
    for (const fn of parsed.statements) {
      // Pure type declarations erase without runtime effects. Module and ambient
      // declarations remain excluded: they imply a separate binding model.
      if (script && (ts.isInterfaceDeclaration(fn) || ts.isTypeAliasDeclaration(fn)) && !fn.modifiers?.length) continue;
      // The JS script importer validates supported statement forms after erasure.
      if (script && (ts.isVariableStatement(fn) || ts.isExpressionStatement(fn) ||
          ts.isIfStatement(fn) || ts.isWhileStatement(fn) || ts.isForStatement(fn) ||
          ts.isTryStatement(fn) || ts.isBlock(fn) || ts.isEmptyStatement(fn))) continue;
      if (!ts.isFunctionDeclaration(fn) || !fn.name || !fn.body || fn.asteriskToken || fn.modifiers?.length || fn.typeParameters?.length) throw Error('function');
      const name = fn.name.text;
      if (Object.hasOwn(signatures,name) || fn.parameters.length > 64) throw Error('signature');
      const params = fn.parameters.map(p => {
        if (!ts.isIdentifier(p.name) || p.questionToken || p.dotDotDotToken || p.initializer || p.modifiers?.length) throw Error('parameter');
        return type(p.type);
      });
      signatures[name] = {params,returns:type(fn.type)};
    }
    const options={target:ts.ScriptTarget.ES2022,strict:true,noEmit:true,noImplicitReturns:true,skipLibCheck:true};
    const host=ts.createCompilerHost(options);
    const originalGet=host.getSourceFile.bind(host);
    host.getSourceFile=(file,version,...rest) => file==='input.ts' ? parsed : originalGet(file,version,...rest);
    const program=ts.createProgram(['input.ts'],options,host);
    if (ts.getPreEmitDiagnostics(program).some(d => d.category===ts.DiagnosticCategory.Error)) process.exit(2);
    const output=ts.transpileModule(source,{compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.None,removeComments:true},reportDiagnostics:true});
    if (output.diagnostics?.some(d => d.category===ts.DiagnosticCategory.Error)) process.exit(2);
    const result=JSON.stringify({source:output.outputText,signatures});
    if (Buffer.byteLength(result)>8388608) process.exit(2);
    process.stdout.write(result);
  } catch (_) { process.exit(2); }
});
