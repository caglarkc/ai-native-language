import 'dart:convert';
import 'dart:io';
import 'package:analyzer/dart/analysis/utilities.dart';
import 'package:analyzer/dart/analysis/results.dart';
import 'package:analyzer/dart/ast/ast.dart';
import 'package:analyzer/diagnostic/diagnostic.dart';
import 'package:analyzer/file_system/overlay_file_system.dart';
import 'package:analyzer/file_system/physical_file_system.dart';

Never reject() => throw StateError('unsupported Dart source');
String kind(Object? t) {
  final name=t.toString();
  if(name=='int') return 'i64';
  if(name=='bool') return 'bool';
  reject();
}
Map<String,Object?> expression(Expression expr,Map<Object,String> vars,Map<Object,String> functions,[int depth=0]) {
  if(depth>64) reject();
  if(expr is ParenthesizedExpression) return expression(expr.expression,vars,functions,depth+1);
  final type=kind(expr.staticType);
  if(expr is SimpleIdentifier) {
    final name=vars[expr.element]; if(name==null) reject();
    return {'kind':'variable','type':type,'name':name};
  }
  if(expr is IntegerLiteral) {
    final value=expr.value; if(value==null || value<0) reject();
    return {'kind':'literal','type':type,'value':value.toString()};
  }
  if(expr is BooleanLiteral) return {'kind':'literal','type':type,'value':expr.value};
  if(expr is PrefixExpression) {
    final op=expr.operator.lexeme;
    if(op=='!' && type=='bool') return {'kind':'not','type':type,'value':expression(expr.operand,vars,functions,depth+1)};
    if(op=='-' && expr.operand is IntegerLiteral) {
      final n=(expr.operand as IntegerLiteral).value; if(n==null || n<=0) reject();
      return {'kind':'literal','type':type,'value':(-n).toString()};
    }
    reject();
  }
  if(expr is ConditionalExpression) {
    final condition=expression(expr.condition,vars,functions,depth+1), yes=expression(expr.thenExpression,vars,functions,depth+1), no=expression(expr.elseExpression,vars,functions,depth+1);
    if(condition['type']!='bool' || yes['type']!=type || no['type']!=type) reject();
    return {'kind':'conditional','type':type,'condition':condition,'then':yes,'else':no};
  }
  if(expr is BinaryExpression) {
    final operator=expr.operator.lexeme;
    const ops={'+':'add','-':'sub','*':'mul','==':'eq','!=':'ne','<':'lt','>':'gt','<=':'le','>=':'ge','&&':'and','||':'or'};
    final op=ops[operator]; if(op==null || (expr.element==null && operator!='&&' && operator!='||')) reject();
    final left=expression(expr.leftOperand,vars,functions,depth+1), right=expression(expr.rightOperand,vars,functions,depth+1);
    if(left['type']!=right['type']) reject();
    return {'kind':'binary','type':type,'op':op,'left':left,'right':right};
  }
  if(expr is MethodInvocation && expr.target==null && expr.typeArguments==null) {
    final name=functions[expr.methodName.element]; if(name==null) reject();
    if(expr.argumentList.arguments.any((x)=>x is NamedArgument)) reject();
    final args=expr.argumentList.arguments.map((x)=>expression(x.argumentExpression2,vars,functions,depth+1)).toList();
    return {'kind':'call','type':type,'callee':name,'args':args};
  }
  reject();
}
Map<String,Object?> statement(Statement stmt,Map<Object,String> vars,Map<Object,String> functions,[int depth=0]) {
  if(depth>64) reject();
  if(stmt is Block) return {'kind':'sequence','items':stmt.statements.map((s)=>statement(s,vars,functions,depth+1)).toList()};
  if(stmt is ReturnStatement && stmt.expression!=null) return {'kind':'return','value':expression(stmt.expression!,vars,functions)};
  if(stmt is IfStatement && stmt.elseStatement!=null) return {'kind':'if','condition':expression(stmt.expression,vars,functions),'then':statement(stmt.thenStatement,vars,functions,depth+1),'else':statement(stmt.elseStatement!,vars,functions,depth+1)};
  reject();
}
Future<void> main() async {
  try {
    final bytes=await stdin.fold<List<int>>([], (a,b) { if(a.length+b.length>1048576) reject(); return a..addAll(b); });
    final source=utf8.decode(bytes,allowMalformed:false); final path='${Directory.current.path}/input.dart';
    final overlay=OverlayResourceProvider(PhysicalResourceProvider.INSTANCE); overlay.setOverlay(path,content:source,modificationStamp:0);
    final r=await resolveFile(path:path,resourceProvider:overlay);
    if(r is! ResolvedUnitResult || r.diagnostics.any((d)=>d.severity==Severity.error) || r.unit.directives.isNotEmpty || r.unit.declarations.isEmpty || r.unit.declarations.length>1000) reject();
    final functions=<Object,String>{};
    for(final d in r.unit.declarations) {
      if(d is! FunctionDeclaration || d.isGetter || d.isSetter || d.externalKeyword!=null || d.augmentKeyword!=null || d.functionExpression.typeParameters!=null || d.declaredFragment==null || d.metadata.isNotEmpty) reject();
      functions[d.declaredFragment!.element]=d.name.lexeme;
    }
    final out=<Object>[];
    for(final d in r.unit.declarations) {
      final fn=d as FunctionDeclaration; final ps=fn.functionExpression.parameters;
      if(ps==null || ps.parameters.length>64 || fn.functionExpression.body.isAsynchronous || fn.functionExpression.body.isGenerator) reject();
      final params=<Map<String,Object?>>[]; final vars=<Object,String>{};
      for(final p in ps.parameters) {
        if(!p.isRequiredPositional || !p.isExplicitlyTyped || p.name==null || p.declaredFragment==null || p.defaultClause!=null || p.functionTypedSuffix!=null) reject();
        final name=p.name!.lexeme, type=kind(p.type?.type);vars[p.declaredFragment!.element]=name;params.add({'name':name,'type':type});
      }
      final body=fn.functionExpression.body; Map<String,Object?> bodyNode;
      if(body is BlockFunctionBody) { bodyNode=statement(body.block,vars,functions); }
      else if(body is ExpressionFunctionBody) { bodyNode={'kind':'return','value':expression(body.expression,vars,functions)}; }
      else { reject(); }
      out.add({'name':fn.name.lexeme,'public':!fn.name.lexeme.startsWith('_'),'params':params,'returns':kind(fn.returnType?.type),'body':bodyNode});
    }
    final result=jsonEncode({'functions':out}); if(utf8.encode(result).length>8388608) reject();stdout.write(result);
  } catch (_) { stderr.writeln('unsupported Dart source'); exitCode=2; }
}
