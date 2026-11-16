import 'dart:convert';
import 'dart:io';
import 'package:analyzer/dart/analysis/utilities.dart';
import 'package:analyzer/dart/analysis/results.dart';
import 'package:analyzer/dart/ast/ast.dart';
import 'package:analyzer/diagnostic/diagnostic.dart';
import 'package:analyzer/file_system/overlay_file_system.dart';
import 'package:analyzer/file_system/physical_file_system.dart';

Never reject() => throw StateError('unsupported Dart source');
int localSequence=0;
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
  if(expr is SwitchExpression) {
    final selector=expression(expr.expression,vars,functions,depth+1),selectorType=selector['type'];
    if(selectorType!='bool' && selectorType!='i64') reject();
    final cases=<Map<String,Object?>>[];var hasDefault=false;final boolPatterns=<bool>{};
    List<Expression> literals(DartPattern pattern) {
      if(pattern is LogicalOrPattern) return [...literals(pattern.leftOperand),...literals(pattern.rightOperand)];
      if(pattern is! ConstantPattern) reject();
      final value=(pattern as ConstantPattern).expression;
      if(value is! BooleanLiteral && value is! IntegerLiteral && !(value is PrefixExpression && value.operator.lexeme=='-' && value.operand is IntegerLiteral)) reject();
      return [value];
    }
    for(var index=0;index<expr.cases.length;index++) {
      final arm=expr.cases[index],guarded=arm.guardedPattern;
      final value=expression(arm.expression,vars,functions,depth+1);if(value['type']!=type) reject();
      final pattern=guarded.pattern,tests=<Map<String,Object?>>[];Map<String,Object?>? guard;
      if(guarded.whenClause!=null) { guard=expression(guarded.whenClause!.expression,vars,functions,depth+1);if(guard['type']!='bool') reject(); }
      if(pattern is WildcardPattern) {
        if(pattern.type!=null || pattern.keyword!=null || hasDefault) reject();
        if(guard==null) { if(index+1!=expr.cases.length) reject();hasDefault=true; }
      } else {
        final values=literals(pattern);
        for(final literal in values) {
          if(guard==null && literal is BooleanLiteral) boolPatterns.add(literal.value);
          final test=expression(literal,vars,functions,depth+1);if(test['type']!=selectorType) reject();tests.add(test);
        }
      }
      cases.add({'tests':tests,'value':value,if(guard!=null) 'guard':guard});
    }
    if(!hasDefault && !(selectorType=='bool' && boolPatterns.length==2)) reject();
    return {'kind':'matchExpr','type':type,'selector':selector,'cases':cases,'exhaustiveBool':!hasDefault};
  }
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
    if(op=='~' && type=='i64') return {'kind':'bitNot','type':type,'value':expression(expr.operand,vars,functions,depth+1)};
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
    if(operator=='<<' || operator=='>>') {
      final right=expr.rightOperand;if(type!='i64' || right is! IntegerLiteral || right.value==null || right.value!<0) reject();
      final left=expression(expr.leftOperand,vars,functions,depth+1);if(left['type']!='i64') reject();
      final n=right.value!;return {'kind':'shiftConst','type':'i64','value':left,'count':n>64?64:n,'mode':operator=='<<'?'left':'right'};
    }
    const ops={'+':'add','-':'sub','*':'mul','==':'eq','!=':'ne','<':'lt','>':'gt','<=':'le','>=':'ge','&&':'and','||':'or','&':'bitAnd','|':'bitOr','^':'bitXor'};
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
List<Map<String,Object?>> declarations(VariableDeclarationList list,Map<Object,String> vars,Map<Object,String> functions,int depth) {
  final out=<Map<String,Object?>>[];
  for(final variable in list.variables) {
    if(variable.initializer==null || variable.declaredFragment==null || variable.isLate) reject();
    final element=variable.declaredFragment!.element,name='@${++localSequence}',type=kind(element.type);
    final value=expression(variable.initializer!,vars,functions,depth+1);if(value['type']!=type) reject();
    vars[element]=name;out.add({'kind':'local','name':name,'type':type,'new':true,'value':value});
  }
  return out;
}
Map<String,Object?> assignment(Expression action,Map<Object,String> vars,Map<Object,String> functions,int depth) {
  if(action is AssignmentExpression) {
    if(action.operator.lexeme!='=' || action.leftHandSide is! SimpleIdentifier) reject();
    final target=action.leftHandSide as SimpleIdentifier, name=vars[target.element];if(name==null) reject();
    final value=expression(action.rightHandSide,vars,functions,depth+1);
    return {'kind':'local','name':name,'type':value['type'],'new':false,'value':value};
  }
  Expression? operand;String? operator;
  if(action is PostfixExpression) { operand=action.operand;operator=action.operator.lexeme; }
  else if(action is PrefixExpression) { operand=action.operand;operator=action.operator.lexeme; }
  if(operand is! SimpleIdentifier || (operator!='++' && operator!='--')) reject();
  final name=vars[operand.element];if(name==null) reject();
  final left=<String,Object?>{'kind':'variable','type':'i64','name':name};
  return {'kind':'local','name':name,'type':'i64','new':false,'value':{'kind':'binary','type':'i64','op':operator=='++'?'add':'sub','left':left,'right':{'kind':'literal','type':'i64','value':'1'}}};
}
Map<String,Object?> statement(Statement stmt,Map<Object,String> vars,Map<Object,String> functions,[int depth=0]) {
  if(depth>64) reject();
  if(stmt is BreakStatement) { if(stmt.label!=null) reject(); return {'kind':'break'}; }
  if(stmt is ContinueStatement) { if(stmt.label!=null) reject(); return {'kind':'continue'}; }
  if(stmt is Block) return {'kind':'sequence','items':stmt.statements.map((s)=>statement(s,vars,functions,depth+1)).toList()};
  if(stmt is VariableDeclarationStatement) return {'kind':'sequence','items':declarations(stmt.variables,vars,functions,depth+1)};
  if(stmt is TryStatement) {
    if(stmt.catchClauses.isNotEmpty || stmt.finallyBlock==null) reject();
    final body=statement(stmt.body,vars,functions,depth+1),cleanup=statement(stmt.finallyBlock!,vars,functions,depth+1);
    final pending=<Object?>[body,cleanup]; var stateful=false;
    while(pending.isNotEmpty) {
      final item=pending.removeLast();
      if(item is Map) { if(item['kind']=='local') { if(item['new']==true) reject(); stateful=true; } pending.addAll(item.values); }
      else if(item is List) pending.addAll(item);
    }
    return {'kind':'try','stateful':stateful,'body':body,'finally':cleanup};
  }
  if(stmt is ExpressionStatement) return assignment(stmt.expression,vars,functions,depth+1);
  if(stmt is SwitchStatement) {
    final tag=expression(stmt.expression,vars,functions,depth+1), tagType=tag['type'];
    if(tagType!='bool' && tagType!='i64') reject();
    final name='@switch_${++localSequence}',cases=<Map<String,Object?>>[];final boolPatterns=<bool>{};var hasDefault=false;
    List<Expression> literals(DartPattern pattern) {
      if(pattern is LogicalOrPattern) return [...literals(pattern.leftOperand),...literals(pattern.rightOperand)];
      if(pattern is! ConstantPattern) reject();
      return [(pattern as ConstantPattern).expression];
    }
    for(final member in stmt.members) {
      if(member.labels.isNotEmpty) reject();
      final tests=<Expression>[];Map<String,Object?>? guard;var wildcard=false;
      if(member is SwitchCase) { tests.add(member.expression); }
      else if(member is SwitchPatternCase) {
        final guarded=member.guardedPattern;
        if(guarded.pattern is WildcardPattern) {
          final pattern=guarded.pattern as WildcardPattern;
          if(pattern.type!=null || pattern.keyword!=null) reject();wildcard=true;
        } else { tests.addAll(literals(guarded.pattern)); }
        if(guarded.whenClause!=null) {
          guard=expression(guarded.whenClause!.expression,vars,functions,depth+1);
          if(guard['type']!='bool') reject();
        }
      } else if(member is SwitchDefault) { hasDefault=true; } else { reject(); }
      final body=<Map<String,Object?>>[];for(final part in member.statements) { body.add(statement(part,vars,functions,depth+1)); }
      if(body.isNotEmpty) body.add({'kind':'break'});
      if(wildcard) {
        if(guard==null) { hasDefault=true;cases.add({'condition':null,'body':{'kind':'sequence','items':body}}); }
        else { cases.add({'condition':{'kind':'literal','type':'bool','value':true},'guard':guard,'body':{'kind':'sequence','items':body}}); }
        continue;
      }
      if(tests.isEmpty) { cases.add({'condition':null,'body':{'kind':'sequence','items':body}});continue; }
      final groupEnd=cases.length+tests.length-1;
      for(var i=0;i<tests.length;i++) {
        final test=tests[i];
        if(test is! IntegerLiteral && test is! BooleanLiteral && !(test is PrefixExpression && test.operator.lexeme=='-' && test.operand is IntegerLiteral)) reject();
        if(guard==null && test is BooleanLiteral) boolPatterns.add(test.value);
        final value=expression(test,vars,functions,depth+1);if(value['type']!=tagType) reject();
        final condition={'kind':'binary','type':'bool','op':'eq','left':{'kind':'variable','type':tagType,'name':name},'right':value};
        cases.add({'condition':condition,'body':{'kind':'sequence','items':i+1==tests.length ? body : <Object>[]},if(guard!=null) 'guard':guard,if(guard!=null) 'guardGroupEnd':groupEnd});
      }
    }
    final operation=<String,Object?>{'kind':'switch','cases':cases,'dropNames':[name]};
    if(tagType=='bool' && !hasDefault && boolPatterns.length==2 && cases.last['guard']==null) operation['exhaustiveLast']=cases.length-1;
    return {'kind':'sequence','items':[{'kind':'local','name':name,'type':tagType,'new':true,'value':tag},operation]};
  }
  if(stmt is WhileStatement) return {'kind':'loop','condition':expression(stmt.condition,vars,functions,depth+1),'body':statement(stmt.body,vars,functions,depth+1)};
  if(stmt is DoStatement) return {'kind':'loop','condition':expression(stmt.condition,vars,functions,depth+1),'body':statement(stmt.body,vars,functions,depth+1),'postTest':true};
  if(stmt is ForStatement) {
    if(stmt.awaitKeyword!=null || stmt.forLoopParts is! ForParts) reject();
    final parts=stmt.forLoopParts as ForParts, items=<Map<String,Object?>>[];
    if(parts is ForPartsWithDeclarations) { items.addAll(declarations(parts.variables,vars,functions,depth+1)); }
    else if(parts is ForPartsWithExpression && parts.initialization!=null) { items.add(assignment(parts.initialization!,vars,functions,depth+1)); }
    else if(parts is! ForPartsWithExpression) { reject(); }
    if(parts.condition==null) reject();
    final condition=expression(parts.condition!,vars,functions,depth+1), body=statement(stmt.body,vars,functions,depth+1), post=<Map<String,Object?>>[];
    for(final update in parts.updaters) { post.add(assignment(update,vars,functions,depth+1)); }
    items.add({'kind':'loop','condition':condition,'body':body,'post':{'kind':'sequence','items':post}});
    return {'kind':'sequence','items':items};
  }
  if(stmt is ReturnStatement && stmt.expression!=null) return {'kind':'return','value':expression(stmt.expression!,vars,functions)};
  if(stmt is IfStatement) return {'kind':'if','condition':expression(stmt.expression,vars,functions),'then':statement(stmt.thenStatement,vars,functions,depth+1),'else':stmt.elseStatement==null ? {'kind':'sequence','items':<Object>[]} : statement(stmt.elseStatement!,vars,functions,depth+1)};
  reject();
}
Future<void> main(List<String> args) async {
  try {
    final multi=args.length==1 && args[0]=='multi'; if(args.isNotEmpty && !multi) reject();
    final limit=multi?33554432:1048576;
    final bytes=await stdin.fold<List<int>>([], (a,b) { if(a.length+b.length>limit) reject(); return a..addAll(b); });
    final raw=utf8.decode(bytes,allowMalformed:false); final overlay=OverlayResourceProvider(PhysicalResourceProvider.INSTANCE);
    final paths=<String,String>{}; String root;
    if(multi) {
      final data=jsonDecode(raw); if(data is! Map || data['root'] is! String || data['files'] is! List || (data['files'] as List).isEmpty || (data['files'] as List).length>100) reject();
      root=data['root'] as String;
      for(final item in data['files'] as List) {
        if(item is! Map || item['path'] is! String || item['source'] is! String) reject();
        final name=item['path'] as String, source=item['source'] as String;
        if(!RegExp(r'^[A-Za-z_][A-Za-z0-9_]*\.dart$').hasMatch(name) || paths.containsKey(name) || utf8.encode(source).length>1048576) reject();
        final path='${Directory.current.path}/$name';paths[name]=path;overlay.setOverlay(path,content:source,modificationStamp:0);
      }
      if(!paths.containsKey(root)) reject();
    } else {
      root='input.dart';final path='${Directory.current.path}/$root';paths[root]=path;overlay.setOverlay(path,content:raw,modificationStamp:0);
    }
    final r=await resolveFile(path:paths[root]!,resourceProvider:overlay);
    if(r is! ResolvedUnitResult || r.diagnostics.any((d)=>d.severity==Severity.error)) reject();
    List<ResolvedUnitResult> units;
    if(multi) {
      final library=await r.session.getResolvedLibrary(paths[root]!);
      if(library is! ResolvedLibraryResult || library.units.length!=paths.length) reject();
      units=library.units;
      if(units.any((u)=>!paths.values.contains(u.path) || u.diagnostics.any((d)=>d.severity==Severity.error))) reject();
      for(final u in units) {
        if(u.path==paths[root]) { if(u.unit.directives.any((d)=>d is! PartDirective)) reject(); }
        else { if(u.unit.directives.length!=1 || u.unit.directives.first is! PartOfDirective) reject(); }
      }
    } else { if(r.unit.directives.isNotEmpty) reject(); units=[r]; }
    final functions=<Object,String>{}, declarations=<FunctionDeclaration>[]; final sourceOf=<Object,String>{};
    for(final u in units) for(final d in u.unit.declarations) {
      if(d is! FunctionDeclaration || d.isGetter || d.isSetter || d.externalKeyword!=null || d.augmentKeyword!=null || d.functionExpression.typeParameters!=null || d.declaredFragment==null || d.metadata.isNotEmpty) reject();
      functions[d.declaredFragment!.element]=d.name.lexeme;declarations.add(d);sourceOf[d.declaredFragment!.element]=paths.entries.firstWhere((e)=>e.value==u.path).key;
    }
    if(declarations.isEmpty || declarations.length>1000) reject();
    final out=<Object>[];
    for(final fn in declarations) {
      final ps=fn.functionExpression.parameters;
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
      out.add({'name':fn.name.lexeme,'public':!fn.name.lexeme.startsWith('_'),'params':params,'returns':kind(fn.returnType?.type),'body':bodyNode,'source':sourceOf[fn.declaredFragment!.element]});
    }
    final result=jsonEncode({'functions':out}); if(utf8.encode(result).length>8388608) reject();stdout.write(result);
  } catch (_) { stderr.writeln('unsupported Dart source'); exitCode=2; }
}
