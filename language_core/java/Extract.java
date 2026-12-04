// Read-only javac-backed extraction of a conservative static-method subset.
import com.sun.source.tree.*;
import com.sun.source.util.*;
import javax.lang.model.element.*;
import javax.lang.model.util.Types;
import javax.tools.*;
import java.net.URI;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.*;

class Extract {
  static Trees trees;
  static Types javaTypes;
  static boolean extended;
  static boolean multi;
  static boolean sharedFields;
  static Map<Element,String> staticFields=new HashMap<>();
  static Map<Element,Object> initializerValues=new HashMap<>();
  static Set<Element> owners=new HashSet<>();
  static Set<String> externalMethods=new HashSet<>();
  static Map<String,Set<String>> dependencies=new TreeMap<>();
  static TypeElement owner;
  static TypeElement instanceOwner;
  static Set<Element> visibleVariables;
  static Map<String,ClassTree> nestedClasses=new LinkedHashMap<>();
  static Map<ClassTree,TreePath> nestedPaths=new IdentityHashMap<>();
  static Set<ClassTree> objectTopClasses=Collections.newSetFromMap(new IdentityHashMap<>());
  static Map<ClassTree,MethodTree> constructors=new IdentityHashMap<>();
  static Map<ClassTree,List<StatementTree>> constructorStatements=new IdentityHashMap<>();
  static String q(String value) {
    StringBuilder b=new StringBuilder("\"");
    for (int i=0;i<value.length();i++) {
      char c=value.charAt(i);
      if(c=='"'||c=='\\') b.append('\\').append(c);
      else if(c<32 || Character.isSurrogate(c)) b.append(String.format("\\u%04x",(int)c));
      else b.append(c);
    }
    return b.append('"').toString();
  }
  // Only pure same-class expressions whose referenced fields were initialized
  // earlier are folded. Cross-class access and failing initialization stay out.
  static Object initializer(TreePath path, Element currentClass, int depth) {
    if(depth>64) throw new IllegalArgumentException("initializer depth");
    Tree t=path.getLeaf(); String resultType=trees.getTypeMirror(path).toString();
    if(t instanceof LiteralTree literal && (literal.getValue() instanceof Number || literal.getValue() instanceof Boolean)) return literal.getValue();
    if(t instanceof IdentifierTree) {
      Element target=trees.getElement(path);
      if(target==null || !target.getEnclosingElement().equals(currentClass) || !initializerValues.containsKey(target)) throw new IllegalArgumentException("initializer binding");
      return initializerValues.get(target);
    }
    if(t instanceof ParenthesizedTree paren) return initializer(new TreePath(path,paren.getExpression()),currentClass,depth+1);
    if(t instanceof UnaryTree unary) {
      Object operand=initializer(new TreePath(path,unary.getExpression()),currentClass,depth+1);
      if(unary.getKind()==Tree.Kind.LOGICAL_COMPLEMENT && operand instanceof Boolean b) return !b;
      if(!(operand instanceof Number)) throw new IllegalArgumentException("initializer unary");
      if(resultType.equals("double")) { double v=((Number)operand).doubleValue(); return switch(unary.getKind()) { case UNARY_PLUS -> v; case UNARY_MINUS -> -v; default -> throw new IllegalArgumentException("initializer floating unary"); }; }
      if(resultType.equals("float")) { float v=((Number)operand).floatValue(); return switch(unary.getKind()) { case UNARY_PLUS -> v; case UNARY_MINUS -> -v; default -> throw new IllegalArgumentException("initializer float unary"); }; }
      long v=((Number)operand).longValue(); long result=switch(unary.getKind()) { case UNARY_PLUS -> v; case UNARY_MINUS -> -v; case BITWISE_COMPLEMENT -> ~v; default -> throw new IllegalArgumentException("initializer unary"); };
      return resultType.equals("int") ? Integer.valueOf((int)result) : Long.valueOf(result);
    }
    if(t instanceof BinaryTree binary) {
      Object left=initializer(new TreePath(path,binary.getLeftOperand()),currentClass,depth+1);
      if(binary.getKind()==Tree.Kind.CONDITIONAL_AND && Boolean.FALSE.equals(left)) return false;
      if(binary.getKind()==Tree.Kind.CONDITIONAL_OR && Boolean.TRUE.equals(left)) return true;
      Object right=initializer(new TreePath(path,binary.getRightOperand()),currentClass,depth+1);
      if(left instanceof Boolean a && right instanceof Boolean b) return switch(binary.getKind()) {
        case CONDITIONAL_AND, AND -> a && b; case CONDITIONAL_OR, OR -> a || b; case XOR -> a ^ b; case EQUAL_TO -> a == b; case NOT_EQUAL_TO -> a != b; default -> throw new IllegalArgumentException("initializer boolean"); };
      if(!(left instanceof Number) || !(right instanceof Number)) throw new IllegalArgumentException("initializer operands");
      if(!(left instanceof Double) && !(right instanceof Double) && (left instanceof Float || right instanceof Float)) { float a=((Number)left).floatValue(), b=((Number)right).floatValue(); if(resultType.equals("boolean")) return switch(binary.getKind()) { case EQUAL_TO -> a==b; case NOT_EQUAL_TO -> a!=b; case LESS_THAN -> a<b; case LESS_THAN_EQUAL -> a<=b; case GREATER_THAN -> a>b; case GREATER_THAN_EQUAL -> a>=b; default -> throw new IllegalArgumentException("initializer float comparison"); }; if(!resultType.equals("float")) throw new IllegalArgumentException("initializer float result"); return switch(binary.getKind()) { case PLUS -> a+b; case MINUS -> a-b; case MULTIPLY -> a*b; case DIVIDE -> a/b; case REMAINDER -> a%b; default -> throw new IllegalArgumentException("initializer float arithmetic"); }; }
      if(left instanceof Double || right instanceof Double) { double a=((Number)left).doubleValue(), b=((Number)right).doubleValue(); if(resultType.equals("boolean")) return switch(binary.getKind()) { case EQUAL_TO -> a==b; case NOT_EQUAL_TO -> a!=b; case LESS_THAN -> a<b; case LESS_THAN_EQUAL -> a<=b; case GREATER_THAN -> a>b; case GREATER_THAN_EQUAL -> a>=b; default -> throw new IllegalArgumentException("initializer floating comparison"); }; if(!resultType.equals("double")) throw new IllegalArgumentException("initializer floating result"); return switch(binary.getKind()) { case PLUS -> a+b; case MINUS -> a-b; case MULTIPLY -> a*b; case DIVIDE -> a/b; case REMAINDER -> a%b; default -> throw new IllegalArgumentException("initializer floating arithmetic"); }; }
      long a=((Number)left).longValue(), b=((Number)right).longValue();
      if(resultType.equals("boolean")) return switch(binary.getKind()) {
        case EQUAL_TO -> a==b; case NOT_EQUAL_TO -> a!=b; case LESS_THAN -> a<b; case LESS_THAN_EQUAL -> a<=b; case GREATER_THAN -> a>b; case GREATER_THAN_EQUAL -> a>=b; default -> throw new IllegalArgumentException("initializer comparison"); };
      boolean ints=resultType.equals("int");
      if((binary.getKind()==Tree.Kind.DIVIDE || binary.getKind()==Tree.Kind.REMAINDER) && b==0) throw new IllegalArgumentException("initializer division");
      long result=switch(binary.getKind()) {
        case PLUS -> a+b; case MINUS -> a-b; case MULTIPLY -> a*b;
        case DIVIDE -> ints ? (int)a/(int)b : a/b; case REMAINDER -> ints ? (int)a%(int)b : a%b;
        case AND -> a&b; case OR -> a|b; case XOR -> a^b;
        case LEFT_SHIFT -> ints ? (int)a << (int)b : a << (int)b;
        case RIGHT_SHIFT -> ints ? (int)a >> (int)b : a >> (int)b;
        case UNSIGNED_RIGHT_SHIFT -> ints ? (int)a >>> (int)b : a >>> (int)b;
        default -> throw new IllegalArgumentException("initializer arithmetic"); };
      return ints ? Integer.valueOf((int)result) : Long.valueOf(result);
    }
    throw new IllegalArgumentException("static field initializer");
  }
  static void nestedDependency(Element nested) {
    Element enclosing=owners.contains(nested) ? nested : nested.getEnclosingElement();
    if(owner!=null && enclosing instanceof TypeElement top && owners.contains(top) && !owner.equals(top)) dependencies.computeIfAbsent(owner.toString(),k->new TreeSet<>()).add(top.toString());
  }
  static boolean possibleOverrideAnnotations(ModifiersTree modifiers) {
    for(AnnotationTree annotation:modifiers.getAnnotations()) if(!Set.of("Override","java.lang.Override").contains(annotation.getAnnotationType().toString()) || !annotation.getArguments().isEmpty()) return false;
    return true;
  }
  static void validateOverrideAnnotations(TreePath method,ModifiersTree modifiers) {
    for(AnnotationTree annotation:modifiers.getAnnotations()) {
      TreePath path=TreePath.getPath(method.getCompilationUnit(),annotation.getAnnotationType());Element element=path==null?null:trees.getElement(path);
      if(!(element instanceof TypeElement type) || !type.getQualifiedName().contentEquals("java.lang.Override")) throw new IllegalArgumentException("instance method annotation binding");
    }
  }
  static boolean supportedImports(CompilationUnitTree unit) {
    for(ImportTree imp:unit.getImports()) if(imp.isStatic()) {
      String name=imp.getQualifiedIdentifier().toString();
      if(Set.of("java.lang.Math.*","java.lang.Integer.*","java.lang.Long.*","java.lang.Math.abs","java.lang.Math.min","java.lang.Math.max","java.lang.Integer.compare","java.lang.Long.compare","java.lang.Integer.signum","java.lang.Long.signum","java.lang.Integer.sum","java.lang.Long.sum","java.lang.Integer.min","java.lang.Long.min","java.lang.Integer.max","java.lang.Long.max").contains(name)) continue;
      boolean allowed=externalMethods.stream().anyMatch(method -> name.endsWith(".*") ? method.startsWith(name.substring(0,name.length()-1)) : method.startsWith(name+"("));if(!allowed) return false;
    }
    return true;
  }
  static boolean staticReceiverBound(TreePath path,MethodInvocationTree call,ExecutableElement method) {
    Tree target=call.getMethodSelect();
    if(target instanceof IdentifierTree) return true;
    if(target instanceof MemberSelectTree select) { TreePath selection=new TreePath(path,select);Element receiver=trees.getElement(new TreePath(selection,select.getExpression()));return receiver instanceof TypeElement && receiver.equals(method.getEnclosingElement()); }
    return false;
  }
  static boolean supportedType(String t) {
    int dimensions=0;
    while(t.endsWith("[]")) {
      if(!extended || ++dimensions>4) return false;
      t=t.substring(0,t.length()-2);
    }
    if(Set.of("int","long","boolean").contains(t) || extended && (t.equals("void") || t.equals("double") || t.equals("float"))) return true;
    return extended && (t.equals("java.lang.String") || nestedClasses.containsKey(t));
  }
  static String type(TreePath path) {
    String t=trees.getTypeMirror(path).toString();
    if(!supportedType(t) && !(extended && t.equals("char") && path.getLeaf() instanceof MethodInvocationTree)) throw new IllegalArgumentException("unsupported type");
    return t;
  }
  static boolean exactOrWiden(TreePath value,String target) { String actual=type(value); return actual.equals(target) || actual.equals("int") && target.equals("long") || extended && (target.equals("double") && Set.of("int","long","float").contains(actual) || target.equals("float") && Set.of("int","long").contains(actual)); }
  static boolean sameOrSubclass(TreePath value,String target) {
    String actual=type(value);if(actual.equals(target) || actual.equals("int") && target.equals("long") || extended && (target.equals("double") && Set.of("int","long","float").contains(actual) || target.equals("float") && Set.of("int","long").contains(actual))) return true;
    ClassTree targetClass=nestedClasses.get(target);
    return targetClass!=null && nestedClasses.containsKey(actual) && javaTypes.isSubtype(trees.getTypeMirror(value),trees.getTypeMirror(nestedPaths.get(targetClass)));
  }
  static String signature(ExecutableElement e) {
    StringJoiner s=new StringJoiner(",", ((multi || nestedClasses.containsKey(e.getEnclosingElement().toString())) ? e.getEnclosingElement().toString()+"." : "")+e.getSimpleName()+"(", ")");
    for (VariableElement p:e.getParameters()) s.add(p.asType().toString());
    return s.toString();
  }
  // Constructor expressions may read parameters, but never instance state or effects.
  static boolean constructorExpression(TreePath path, int depth) {
    if(depth>64) return false;
    Tree t=path.getLeaf();
    if(t instanceof LiteralTree) return true;
    if(t instanceof IdentifierTree) {
      Element element=trees.getElement(path);
      return visibleVariables.contains(element) || instanceOwner!=null && element instanceof VariableElement field && field.getKind()==ElementKind.FIELD && !field.getModifiers().contains(Modifier.STATIC) && javaTypes.isSubtype(instanceOwner.asType(),field.getEnclosingElement().asType());
    }
    if(t instanceof MemberSelectTree select && select.getExpression() instanceof IdentifierTree receiver && receiver.getName().contentEquals("this")) {
      Element element=trees.getElement(path);
      return instanceOwner!=null && element instanceof VariableElement field && field.getKind()==ElementKind.FIELD && !field.getModifiers().contains(Modifier.STATIC) && javaTypes.isSubtype(instanceOwner.asType(),field.getEnclosingElement().asType());
    }
    if(t instanceof ParenthesizedTree p) return constructorExpression(new TreePath(path,p.getExpression()),depth+1);
    if(t instanceof UnaryTree u && (u.getKind()==Tree.Kind.LOGICAL_COMPLEMENT || u.getKind()==Tree.Kind.UNARY_MINUS)) return constructorExpression(new TreePath(path,u.getExpression()),depth+1);
    if(t instanceof BinaryTree b && Set.of(Tree.Kind.PLUS,Tree.Kind.MINUS,Tree.Kind.MULTIPLY,Tree.Kind.DIVIDE,Tree.Kind.EQUAL_TO,Tree.Kind.LESS_THAN,Tree.Kind.CONDITIONAL_AND,Tree.Kind.CONDITIONAL_OR).contains(t.getKind())) return constructorExpression(new TreePath(path,b.getLeftOperand()),depth+1) && constructorExpression(new TreePath(path,b.getRightOperand()),depth+1);
    return false;
  }
  static boolean superArgument(TreePath path,int depth) {
    if(depth>64) return false;Tree t=path.getLeaf();
    if(t instanceof LiteralTree) return true;
    if(t instanceof IdentifierTree) return visibleVariables.contains(trees.getElement(path));
    if(t instanceof ParenthesizedTree p) return superArgument(new TreePath(path,p.getExpression()),depth+1);
    if(t instanceof UnaryTree u && (u.getKind()==Tree.Kind.LOGICAL_COMPLEMENT || u.getKind()==Tree.Kind.UNARY_MINUS)) return superArgument(new TreePath(path,u.getExpression()),depth+1);
    if(t instanceof BinaryTree b && Set.of(Tree.Kind.PLUS,Tree.Kind.MINUS,Tree.Kind.MULTIPLY,Tree.Kind.DIVIDE,Tree.Kind.EQUAL_TO,Tree.Kind.LESS_THAN,Tree.Kind.CONDITIONAL_AND,Tree.Kind.CONDITIONAL_OR).contains(t.getKind())) return superArgument(new TreePath(path,b.getLeftOperand()),depth+1) && superArgument(new TreePath(path,b.getRightOperand()),depth+1);
    return false;
  }
  static String expression(TreePath path, int depth) {
    if(depth>64) throw new IllegalArgumentException("expression depth");
    Tree t=path.getLeaf(); String ty=type(path);
    if(t instanceof ParenthesizedTree p) return expression(new TreePath(path,p.getExpression()),depth+1);
    if(extended && t instanceof TypeCastTree cast && ty.equals("float")) { TreePath operand=new TreePath(path,cast.getExpression());if(Set.of("double","float","int","long").contains(type(operand))) return "{\"kind\":\"floatConvert\",\"type\":\"float\",\"value\":"+expression(operand,depth+1)+"}"; }
    if(extended && t instanceof TypeCastTree cast && ty.equals("double")) { TreePath operand=new TreePath(path,cast.getExpression());if(type(operand).equals("float")) return "{\"kind\":\"floatConvert\",\"type\":\"double\",\"value\":"+expression(operand,depth+1)+"}"; }
    if(extended && t instanceof TypeCastTree cast && Set.of("int","long").contains(ty)) { TreePath operand=new TreePath(path,cast.getExpression());if(Set.of("double","float").contains(type(operand))) return "{\"kind\":\"floatToInteger\",\"type\":"+q(ty)+",\"value\":"+expression(operand,depth+1)+"}"; }
    if(extended && t instanceof TypeCastTree cast && ty.equals("int")) { TreePath operand=new TreePath(path,cast.getExpression()); if(type(operand).equals("int")) return expression(operand,depth+1); if(type(operand).equals("long")) return "{\"kind\":\"narrow\",\"type\":\"int\",\"value\":"+expression(operand,depth+1)+"}"; throw new IllegalArgumentException("numeric cast"); }
    if(t instanceof LiteralTree l) {
      Object v=l.getValue(); if(!(v instanceof Integer || v instanceof Long || v instanceof Boolean || (extended && (v instanceof String || v instanceof Double || v instanceof Float)))) throw new IllegalArgumentException("literal");
      String literal=v instanceof Float ? String.format("%016x",Double.doubleToRawLongBits(((Float)v).doubleValue())) : v.toString();
      return "{\"kind\":\"literal\",\"type\":"+q(ty)+",\"value\":"+q(literal)+"}";
    }
    if(extended && t instanceof UnaryTree u && u.getKind()==Tree.Kind.BITWISE_COMPLEMENT && Set.of("int","long").contains(ty)) {
      return "{\"kind\":\"bitNot\",\"type\":"+q(ty)+",\"value\":"+expression(new TreePath(path,u.getExpression()),depth+1)+"}";
    }
    if(extended && t instanceof UnaryTree u && u.getKind()==Tree.Kind.LOGICAL_COMPLEMENT) {
      return "{\"kind\":\"not\",\"type\":\"boolean\",\"value\":"+expression(new TreePath(path,u.getExpression()),depth+1)+"}";
    }
    if(extended && t instanceof BinaryTree b && (t.getKind()==Tree.Kind.CONDITIONAL_AND || t.getKind()==Tree.Kind.CONDITIONAL_OR)) {
      return "{\"kind\":\"logical\",\"type\":\"boolean\",\"operator\":"+q(t.getKind()==Tree.Kind.CONDITIONAL_AND ? "and" : "or")+",\"left\":"+expression(new TreePath(path,b.getLeftOperand()),depth+1)+",\"right\":"+expression(new TreePath(path,b.getRightOperand()),depth+1)+"}";
    }
    if(extended && t instanceof UnaryTree u && Set.of("double","float").contains(ty) && (u.getKind()==Tree.Kind.UNARY_MINUS || u.getKind()==Tree.Kind.UNARY_PLUS)) { return "{\"kind\":\"floatUnary\",\"type\":"+q(ty)+",\"negative\":"+(u.getKind()==Tree.Kind.UNARY_MINUS)+",\"value\":"+expression(new TreePath(path,u.getExpression()),depth+1)+"}"; }
    if(t instanceof UnaryTree u && u.getKind()==Tree.Kind.UNARY_MINUS && u.getExpression() instanceof LiteralTree l && l.getValue() instanceof Number n) {
      long v=-n.longValue(); return "{\"kind\":\"literal\",\"type\":"+q(ty)+",\"value\":"+q(Long.toString(v))+"}";
    }
    if(extended && t instanceof NewArrayTree array && array.getInitializers()==null && array.getDimensions().size()==1) {
      TreePath length=new TreePath(path,array.getDimensions().get(0));
      if(!type(length).equals("int")) throw new IllegalArgumentException("array length type");
      return "{\"kind\":\"arrayNew\",\"type\":"+q(ty)+",\"length\":"+expression(length,depth+1)+"}";
    }
    if(extended && t instanceof ArrayAccessTree access) {
      TreePath array=new TreePath(path,access.getExpression());TreePath index=new TreePath(path,access.getIndex());
      if(!type(index).equals("int")) throw new IllegalArgumentException("array index type");
      return "{\"kind\":\"arrayLoad\",\"type\":"+q(ty)+",\"array\":"+expression(array,depth+1)+",\"index\":"+expression(index,depth+1)+"}";
    }
    if(extended && t instanceof MemberSelectTree select && select.getIdentifier().contentEquals("length")) {
      TreePath receiver=new TreePath(path,select.getExpression());
      if(type(receiver).endsWith("[]")) return "{\"kind\":\"arrayLength\",\"type\":\"int\",\"array\":"+expression(receiver,depth+1)+"}";
    }
    if(extended && t instanceof NewClassTree creation && creation.getEnclosingExpression()==null && creation.getClassBody()==null && nestedClasses.containsKey(ty)) {
      Element selected=trees.getElement(path);
      if(!(selected instanceof ExecutableElement constructor) || !constructor.getEnclosingElement().toString().equals(ty) || creation.getArguments().size()!=constructor.getParameters().size()) throw new IllegalArgumentException("constructor binding");
      nestedDependency(constructor.getEnclosingElement());
      StringJoiner args=new StringJoiner(",","[","]");
      for(int i=0;i<creation.getArguments().size();i++) {
        TreePath argument=new TreePath(path,creation.getArguments().get(i));
        if(!exactOrWiden(argument,constructor.getParameters().get(i).asType().toString())) throw new IllegalArgumentException("constructor argument conversion");
        args.add(expression(argument,depth+1));
      }
      return "{\"kind\":\"alloc\",\"type\":"+q(ty)+",\"args\":"+args+"}";
    }
    if(extended && t instanceof SwitchExpressionTree sw) {
      TreePath selector=new TreePath(path,sw.getExpression());String selectorType=type(selector);
      if(!selectorType.equals("int") && !selectorType.equals("java.lang.String")) throw new IllegalArgumentException("switch expression selector");
      StringJoiner cases=new StringJoiner(",","[","]");
      for(CaseTree branch:sw.getCases()) {
        if(branch.getCaseKind()!=CaseTree.CaseKind.RULE || !(branch.getBody() instanceof ExpressionTree result)) throw new IllegalArgumentException("switch expression rule");
        TreePath bp=new TreePath(path,branch),rp=new TreePath(bp,result);StringJoiner labels=new StringJoiner(",","[","]");
        for(ExpressionTree label:branch.getExpressions()) {
          TreePath lp=new TreePath(bp,label);boolean literal=label instanceof LiteralTree || selectorType.equals("int") && label instanceof UnaryTree unary && unary.getKind()==Tree.Kind.UNARY_MINUS && unary.getExpression() instanceof LiteralTree;
          if(!literal || !type(lp).equals(selectorType)) throw new IllegalArgumentException("switch expression label");
          labels.add(expression(lp,depth+1));
        }
        cases.add("{\"tests\":"+labels+",\"value\":"+expression(rp,depth+1)+"}");
      }
      return "{\"kind\":\"switchExpr\",\"type\":"+q(ty)+",\"selector\":"+expression(selector,depth+1)+",\"cases\":"+cases+"}";
    }
    if(sharedFields && (t instanceof IdentifierTree || t instanceof MemberSelectTree)) {
      Element element=trees.getElement(path);
      if(staticFields.containsKey(element)) {
        if(t instanceof MemberSelectTree select) { TreePath receiver=new TreePath(path,select.getExpression()); if(!trees.getElement(receiver).equals(element.getEnclosingElement())) throw new IllegalArgumentException("static field receiver"); }
        return "{\"kind\":\"global\",\"type\":"+q(ty)+",\"name\":"+q(staticFields.get(element))+"}";
      }
    }
    if(extended && t instanceof MemberSelectTree field) {
      Element element=trees.getElement(path);
      if(!(element instanceof VariableElement variable) || variable.getKind()!=ElementKind.FIELD || !nestedClasses.containsKey(variable.getEnclosingElement().toString()) || variable.getModifiers().contains(Modifier.STATIC)) throw new IllegalArgumentException("field binding");
      nestedDependency(variable.getEnclosingElement());
      TreePath receiver=new TreePath(path,field.getExpression());
      return "{\"kind\":\"load\",\"type\":"+q(ty)+",\"field\":"+q(variable.getSimpleName().toString())+",\"object\":"+expression(receiver,depth+1)+"}";
    }
    if(t instanceof IdentifierTree identifier && identifier.getName().contentEquals("this") && instanceOwner!=null && ty.equals(instanceOwner.toString())) {
      return "{\"kind\":\"parameter\",\"type\":"+q(ty)+",\"name\":\"@this\"}";
    }
    if(t instanceof IdentifierTree) {
      Element e=trees.getElement(path);
      if(extended && instanceOwner!=null && e instanceof VariableElement field && field.getKind()==ElementKind.FIELD && !field.getModifiers().contains(Modifier.STATIC) && javaTypes.isSubtype(instanceOwner.asType(),field.getEnclosingElement().asType()))
        return "{\"kind\":\"load\",\"type\":"+q(ty)+",\"field\":"+q(field.getSimpleName().toString())+",\"object\":{\"kind\":\"parameter\",\"type\":"+q(instanceOwner.toString())+",\"name\":\"@this\"}}";
      if(e==null || !visibleVariables.contains(e)) throw new IllegalArgumentException("identifier binding");
      return "{\"kind\":\"parameter\",\"type\":"+q(ty)+",\"name\":"+q(e.getSimpleName().toString())+"}";
    }
    if(t instanceof BinaryTree b) {
      String op=switch(t.getKind()) {case PLUS -> "add"; case MINUS -> "sub"; case MULTIPLY -> "mul"; case DIVIDE -> "div"; case REMAINDER -> "rem"; case EQUAL_TO -> "eq"; case NOT_EQUAL_TO -> "ne"; case LESS_THAN -> "lt"; case LESS_THAN_EQUAL -> "le"; case GREATER_THAN -> "gt"; case GREATER_THAN_EQUAL -> "ge"; case AND -> "bitAnd"; case OR -> "bitOr"; case XOR -> "bitXor"; case LEFT_SHIFT -> "shiftLeft"; case RIGHT_SHIFT -> "shiftRight"; case UNSIGNED_RIGHT_SHIFT -> "shiftUnsignedRight"; default -> throw new IllegalArgumentException("binary operator");};
      TreePath lp=new TreePath(path,b.getLeftOperand()), rp=new TreePath(path,b.getRightOperand());
      if((op.startsWith("bit") || op.startsWith("shift")) && (!extended || !Set.of("int","long").contains(ty))) throw new IllegalArgumentException("bitwise operand type");
      if(!type(lp).equals(type(rp)) && !(Set.of("int","long","float","double").contains(type(lp)) && Set.of("int","long","float","double").contains(type(rp))) && !(ty.equals("java.lang.String") && op.equals("add") && Set.of("java.lang.String","int","long","boolean").contains(type(lp)) && Set.of("java.lang.String","int","long","boolean").contains(type(rp)))) throw new IllegalArgumentException("implicit numeric promotion");
      if(type(lp).equals("java.lang.String") && !op.equals("add")) throw new IllegalArgumentException("string identity operator");
      return "{\"kind\":\"binary\",\"type\":"+q(ty)+",\"op\":"+q(op)+",\"left\":"+expression(lp,depth+1)+",\"right\":"+expression(rp,depth+1)+"}";
    }
    if(extended && instanceOwner!=null && t instanceof MethodInvocationTree call && call.getMethodSelect() instanceof IdentifierTree && call.getTypeArguments().isEmpty()) {
      Element selected=trees.getElement(path);
      if(selected instanceof ExecutableElement method && method.getEnclosingElement().equals(instanceOwner) && !method.getModifiers().contains(Modifier.STATIC)) {
        if(call.getArguments().size()!=method.getParameters().size()) throw new IllegalArgumentException("instance method arity");
        StringJoiner args=new StringJoiner(",","[","]");args.add("{\"kind\":\"parameter\",\"type\":"+q(instanceOwner.toString())+",\"name\":\"@this\"}");
        for(int i=0;i<call.getArguments().size();i++) { TreePath argument=new TreePath(path,call.getArguments().get(i)); if(!sameOrSubclass(argument,method.getParameters().get(i).asType().toString())) throw new IllegalArgumentException("instance argument conversion"); args.add(expression(argument,depth+1)); }
        return "{\"kind\":\"call\",\"instance\":true,\"type\":"+q(ty)+",\"callee\":"+q(signature(method))+",\"args\":"+args+"}";
      }
    }
    if(extended && instanceOwner!=null && t instanceof MethodInvocationTree call && call.getMethodSelect() instanceof MemberSelectTree select && select.getExpression() instanceof IdentifierTree receiver && receiver.getName().contentEquals("super") && call.getTypeArguments().isEmpty()) {
      Element selected=trees.getElement(path);
      if(!(selected instanceof ExecutableElement method) || method.getModifiers().contains(Modifier.STATIC) || !nestedClasses.containsKey(method.getEnclosingElement().toString()) || !javaTypes.isSubtype(instanceOwner.asType(),method.getEnclosingElement().asType()) || call.getArguments().size()!=method.getParameters().size()) throw new IllegalArgumentException("super method binding");
      StringJoiner args=new StringJoiner(",","[","]");args.add("{\"kind\":\"parameter\",\"type\":"+q(instanceOwner.toString())+",\"name\":\"@this\"}");
      for(int i=0;i<call.getArguments().size();i++) { TreePath argument=new TreePath(path,call.getArguments().get(i)); if(!sameOrSubclass(argument,method.getParameters().get(i).asType().toString())) throw new IllegalArgumentException("super argument conversion"); args.add(expression(argument,depth+1)); }
      return "{\"kind\":\"call\",\"type\":"+q(ty)+",\"callee\":"+q(signature(method))+",\"args\":"+args+"}";
    }
    if(extended && t instanceof MethodInvocationTree call && call.getMethodSelect() instanceof MemberSelectTree select && call.getTypeArguments().isEmpty()) {
      Element selected=trees.getElement(path);
      if(selected instanceof ExecutableElement method && nestedClasses.containsKey(method.getEnclosingElement().toString()) && !method.getModifiers().contains(Modifier.STATIC)) {
        TreePath selection=new TreePath(path,select);TreePath receiver=new TreePath(selection,select.getExpression());
        if(!type(receiver).equals(method.getEnclosingElement().toString()) || call.getArguments().size()!=method.getParameters().size()) throw new IllegalArgumentException("instance method receiver");
        nestedDependency(method.getEnclosingElement());StringJoiner args=new StringJoiner(",","[","]");args.add(expression(receiver,depth+1));
        for(int i=0;i<call.getArguments().size();i++) { TreePath argument=new TreePath(path,call.getArguments().get(i)); if(!sameOrSubclass(argument,method.getParameters().get(i).asType().toString())) throw new IllegalArgumentException("instance argument conversion"); args.add(expression(argument,depth+1)); }
        return "{\"kind\":\"call\",\"instance\":true,\"type\":"+q(ty)+",\"callee\":"+q(signature(method))+",\"args\":"+args+"}";
      }
    }
    if(extended && t instanceof MethodInvocationTree call && call.getTypeArguments().isEmpty()) {
      Element selected=trees.getElement(path);
      if(selected instanceof ExecutableElement method && !owners.contains(method.getEnclosingElement()) && externalMethods.contains(signature(method))) {
        if(!method.getModifiers().contains(Modifier.STATIC) || !staticReceiverBound(path,call,method) || !method.getTypeParameters().isEmpty() || !method.getThrownTypes().isEmpty() || method.isVarArgs() || !Set.of("int","long","boolean","void").contains(ty) || !method.getReturnType().toString().equals(ty) || call.getArguments().size()!=method.getParameters().size()) throw new IllegalArgumentException("external effect binding");
        StringJoiner args=new StringJoiner(",","[","]");for(int i=0;i<call.getArguments().size();i++) { TreePath argument=new TreePath(path,call.getArguments().get(i));String parameter=method.getParameters().get(i).asType().toString();if(!Set.of("int","long","boolean").contains(parameter) || !exactOrWiden(argument,parameter)) throw new IllegalArgumentException("external effect conversion");args.add(expression(argument,depth+1)); }
        return "{\"kind\":\"externalCall\",\"type\":"+q(ty)+",\"signature\":"+q(signature(method))+",\"args\":"+args+"}";
      }
    }
    if(extended && t instanceof MethodInvocationTree call && call.getMethodSelect() instanceof MemberSelectTree select && call.getArguments().size()==1 && select.getIdentifier().contentEquals("charAt")) {
      Element e=trees.getElement(path);
      if(!(e instanceof ExecutableElement m) || !m.getEnclosingElement().toString().equals("java.lang.String") || !m.getSimpleName().contentEquals("charAt")) throw new IllegalArgumentException("string method binding");
      TreePath selectPath=new TreePath(path,select);TreePath receiver=new TreePath(selectPath,select.getExpression());TreePath index=new TreePath(path,call.getArguments().get(0));
      if(!type(receiver).equals("java.lang.String") || !type(index).equals("int")) throw new IllegalArgumentException("charAt argument");
      return "{\"kind\":\"charAt\",\"type\":\"int\",\"text\":"+expression(receiver,depth+1)+",\"index\":"+expression(index,depth+1)+"}";
    }
    if(extended && t instanceof MethodInvocationTree call && call.getMethodSelect() instanceof MemberSelectTree select && call.getArguments().size()==1 && select.getIdentifier().contentEquals("equals")) {
      Element e=trees.getElement(path);
      if(!(e instanceof ExecutableElement m) || !m.getEnclosingElement().toString().equals("java.lang.String") || !m.getSimpleName().contentEquals("equals")) throw new IllegalArgumentException("string method binding");
      TreePath selectPath=new TreePath(path,select);TreePath receiver=new TreePath(selectPath,select.getExpression());TreePath argument=new TreePath(path,call.getArguments().get(0));
      if(!type(receiver).equals("java.lang.String") || !type(argument).equals("java.lang.String")) throw new IllegalArgumentException("string equals argument");
      return "{\"kind\":\"textEquals\",\"type\":\"boolean\",\"left\":"+expression(receiver,depth+1)+",\"right\":"+expression(argument,depth+1)+"}";
    }
    if(extended && t instanceof MethodInvocationTree call && call.getMethodSelect() instanceof MemberSelectTree select && call.getArguments().isEmpty() && select.getIdentifier().contentEquals("isEmpty")) {
      Element e=trees.getElement(path);
      if(!(e instanceof ExecutableElement m) || !m.getEnclosingElement().toString().equals("java.lang.String") || !m.getSimpleName().contentEquals("isEmpty")) throw new IllegalArgumentException("string method binding");
      TreePath selectPath=new TreePath(path,select); TreePath receiver=new TreePath(selectPath,select.getExpression());
      return "{\"kind\":\"textIsEmpty\",\"type\":\"boolean\",\"text\":"+expression(receiver,depth+1)+"}";
    }
    if(extended && t instanceof MethodInvocationTree call && call.getTypeArguments().isEmpty() && call.getArguments().size()==2) {
      Element selected=trees.getElement(path);
      if(selected instanceof ExecutableElement method && method.getSimpleName().contentEquals("compare") && Set.of("java.lang.Integer","java.lang.Long").contains(method.getEnclosingElement().toString()) && method.getModifiers().contains(Modifier.STATIC)) {
        String argType=method.getEnclosingElement().toString().equals("java.lang.Integer")?"int":"long";
        if(!staticReceiverBound(path,call,method) || !ty.equals("int") || method.getParameters().size()!=2) throw new IllegalArgumentException("compare binding");
        StringJoiner args=new StringJoiner(",","[","]");for(int i=0;i<2;i++) { TreePath arg=new TreePath(path,call.getArguments().get(i));if(!type(arg).equals(argType) || !method.getParameters().get(i).asType().toString().equals(argType)) throw new IllegalArgumentException("compare conversion");args.add(expression(arg,depth+1)); }
        return "{\"kind\":\"integerCompare\",\"type\":\"int\",\"args\":"+args+"}";
      }
    }
    if(extended && t instanceof MethodInvocationTree call && call.getTypeArguments().isEmpty() && call.getArguments().size()==2) {
      Element selected=trees.getElement(path);
      if(selected instanceof ExecutableElement method && Set.of("sum","min","max").contains(method.getSimpleName().toString()) && Set.of("java.lang.Integer","java.lang.Long").contains(method.getEnclosingElement().toString()) && method.getModifiers().contains(Modifier.STATIC)) {
        String argType=method.getEnclosingElement().toString().equals("java.lang.Integer")?"int":"long";String name=method.getSimpleName().toString();
        if(!staticReceiverBound(path,call,method) || !ty.equals(argType) || method.getParameters().size()!=2) throw new IllegalArgumentException("integer function binding");
        List<String> args=new ArrayList<>();for(int i=0;i<2;i++) { TreePath arg=new TreePath(path,call.getArguments().get(i));if(!type(arg).equals(argType) || !method.getParameters().get(i).asType().toString().equals(argType)) throw new IllegalArgumentException("integer function conversion");args.add(expression(arg,depth+1)); }
        if(name.equals("sum")) return "{\"kind\":\"binary\",\"type\":"+q(ty)+",\"op\":\"add\",\"left\":"+args.get(0)+",\"right\":"+args.get(1)+"}";
        return "{\"kind\":\"math\",\"type\":"+q(ty)+",\"name\":"+q(name)+",\"args\":["+String.join(",",args)+"]}";
      }
    }
    if(extended && t instanceof MethodInvocationTree call && call.getTypeArguments().isEmpty() && call.getArguments().size()==1) {
      Element selected=trees.getElement(path);
      if(selected instanceof ExecutableElement method && method.getSimpleName().contentEquals("signum") && Set.of("java.lang.Integer","java.lang.Long").contains(method.getEnclosingElement().toString()) && method.getModifiers().contains(Modifier.STATIC)) {
        String argType=method.getEnclosingElement().toString().equals("java.lang.Integer")?"int":"long";
        TreePath arg=new TreePath(path,call.getArguments().get(0));
        if(!staticReceiverBound(path,call,method) || !ty.equals("int") || method.getParameters().size()!=1 || !type(arg).equals(argType) || !method.getParameters().get(0).asType().toString().equals(argType)) throw new IllegalArgumentException("signum binding");
        return "{\"kind\":\"integerCompare\",\"type\":\"int\",\"args\":["+expression(arg,depth+1)+",{\"kind\":\"literal\",\"type\":"+q(argType)+",\"value\":\"0\"}]}";
      }
    }
    if(extended && t instanceof MethodInvocationTree call && call.getMethodSelect() instanceof MemberSelectTree select && call.getArguments().isEmpty() && select.getIdentifier().contentEquals("length")) {
      Element e=trees.getElement(path);
      if(!(e instanceof ExecutableElement m) || !m.getEnclosingElement().toString().equals("java.lang.String") || !m.getSimpleName().contentEquals("length")) throw new IllegalArgumentException("string method binding");
      TreePath selectPath=new TreePath(path,select); TreePath receiver=new TreePath(selectPath,select.getExpression());
      return "{\"kind\":\"length\",\"type\":\"int\",\"text\":"+expression(receiver,depth+1)+"}";
    }
    if(extended && t instanceof MethodInvocationTree call && call.getTypeArguments().isEmpty()) {
      Element selected=trees.getElement(path);
      if(selected instanceof ExecutableElement method && method.getEnclosingElement().toString().equals("java.lang.Math") && Set.of("abs","min","max").contains(method.getSimpleName().toString()) && method.getModifiers().contains(Modifier.STATIC)) {
        String name=method.getSimpleName().toString();int arity=name.equals("abs")?1:2;
        if(!staticReceiverBound(path,call,method) || call.getArguments().size()!=arity || method.getParameters().size()!=arity || !(ty.equals("int") || ty.equals("long"))) throw new IllegalArgumentException("Math binding");
        StringJoiner args=new StringJoiner(",","[","]");
        for(int i=0;i<arity;i++) { TreePath argument=new TreePath(path,call.getArguments().get(i));if(!type(argument).equals(ty) || !method.getParameters().get(i).asType().toString().equals(ty)) throw new IllegalArgumentException("Math conversion");args.add(expression(argument,depth+1)); }
        return "{\"kind\":\"math\",\"type\":"+q(ty)+",\"name\":"+q(name)+",\"args\":"+args+"}";
      }
    }
    if(t instanceof MethodInvocationTree call && call.getTypeArguments().isEmpty() && (call.getMethodSelect() instanceof IdentifierTree || multi && call.getMethodSelect() instanceof MemberSelectTree)) {
      Element e=trees.getElement(path);
      if(!(e instanceof ExecutableElement m) || !owners.contains(m.getEnclosingElement()) || !m.getModifiers().contains(Modifier.STATIC)) throw new IllegalArgumentException("call binding");
      if(call.getMethodSelect() instanceof MemberSelectTree select) {
        TreePath selectPath=new TreePath(path,select); Element receiver=trees.getElement(new TreePath(selectPath,select.getExpression()));
        if(!(receiver instanceof TypeElement) || !receiver.equals(m.getEnclosingElement())) throw new IllegalArgumentException("call receiver");
      }
      if(owner!=null && !owner.equals(m.getEnclosingElement())) dependencies.computeIfAbsent(owner.toString(), k->new TreeSet<>()).add(m.getEnclosingElement().toString());
      if(call.getArguments().size()!=m.getParameters().size()) throw new IllegalArgumentException("call arity");
      StringJoiner args=new StringJoiner(",","[","]");
      for(int i=0;i<call.getArguments().size();i++) {
        TreePath ap=new TreePath(path,call.getArguments().get(i));
        if(!sameOrSubclass(ap,m.getParameters().get(i).asType().toString())) throw new IllegalArgumentException("call conversion");
        args.add(expression(ap,depth+1));
      }
      return "{\"kind\":\"call\",\"type\":"+q(ty)+",\"callee\":"+q(signature(m))+",\"args\":"+args+"}";
    }
    throw new IllegalArgumentException("unsupported expression");
  }

  static boolean containsLoop(Tree tree) {
    Boolean found=new TreeScanner<Boolean,Void>() {
      @Override public Boolean reduce(Boolean a,Boolean b) { return Boolean.TRUE.equals(a)||Boolean.TRUE.equals(b); }
      @Override public Boolean visitWhileLoop(WhileLoopTree n,Void p) { return true; }
      @Override public Boolean visitDoWhileLoop(DoWhileLoopTree n,Void p) { return true; }
      @Override public Boolean visitForLoop(ForLoopTree n,Void p) { return true; }
      @Override public Boolean visitLabeledStatement(LabeledStatementTree n,Void p) { return true; }
      @Override public Boolean visitSwitch(SwitchTree n,Void p) { return true; }
    }.scan(tree,null);
    return Boolean.TRUE.equals(found);
  }
  static boolean tryWritesLocal(TreePath path) {
    boolean[] found={false};
    new TreePathScanner<Void,Boolean>() {
      void note(Tree target,Boolean inside) {
        if(!Boolean.TRUE.equals(inside)) return;
        Element e=trees.getElement(new TreePath(getCurrentPath(),target));
        if(e!=null && (e.getKind()==ElementKind.LOCAL_VARIABLE || e.getKind()==ElementKind.PARAMETER)) found[0]=true;
      }
      @Override public Void visitTry(TryTree n,Boolean inside) { return super.visitTry(n,true); }
      @Override public Void visitAssignment(AssignmentTree n,Boolean inside) { note(n.getVariable(),inside);return super.visitAssignment(n,inside); }
      @Override public Void visitCompoundAssignment(CompoundAssignmentTree n,Boolean inside) { note(n.getVariable(),inside);return super.visitCompoundAssignment(n,inside); }
      @Override public Void visitUnary(UnaryTree n,Boolean inside) { if(Set.of(Tree.Kind.PREFIX_INCREMENT,Tree.Kind.POSTFIX_INCREMENT,Tree.Kind.PREFIX_DECREMENT,Tree.Kind.POSTFIX_DECREMENT).contains(n.getKind())) note(n.getExpression(),inside);return super.visitUnary(n,inside); }
    }.scan(path,false);return found[0];
  }
  static String methodBody(TreePath path,String returns) {
    if(!extended || (!containsLoop(path.getLeaf()) && !tryWritesLocal(path))) return statement(path,returns,0);
    return "{\"kind\":\"cfg\",\"body\":"+cfgStatement(path,returns,0)+"}";
  }
  static Set<Element> localWrites(TreePath path) {
    Set<Element> result=new HashSet<>();
    new TreePathScanner<Void,Void>() {
      void note(Tree target) { Element e=trees.getElement(new TreePath(getCurrentPath(),target));if(e!=null && (e.getKind()==ElementKind.LOCAL_VARIABLE || e.getKind()==ElementKind.PARAMETER)) result.add(e); }
      @Override public Void visitVariable(VariableTree n,Void p) { Element e=trees.getElement(getCurrentPath());if(e!=null && e.getKind()==ElementKind.LOCAL_VARIABLE) throw new IllegalArgumentException("CFG try local declaration");return super.visitVariable(n,p); }
      @Override public Void visitAssignment(AssignmentTree n,Void p) { note(n.getVariable());return super.visitAssignment(n,p); }
      @Override public Void visitCompoundAssignment(CompoundAssignmentTree n,Void p) { note(n.getVariable());return super.visitCompoundAssignment(n,p); }
      @Override public Void visitUnary(UnaryTree n,Void p) { if(Set.of(Tree.Kind.PREFIX_INCREMENT,Tree.Kind.POSTFIX_INCREMENT,Tree.Kind.PREFIX_DECREMENT,Tree.Kind.POSTFIX_DECREMENT).contains(n.getKind())) note(n.getExpression());return super.visitUnary(n,p); }
    }.scan(path,null);return result;
  }
  static void noLocalReferences(TreePath path,Set<Element> forbidden) {
    new TreePathScanner<Void,Void>() {
      @Override public Void visitIdentifier(IdentifierTree n,Void p) { if(forbidden.contains(trees.getElement(getCurrentPath()))) throw new IllegalArgumentException("CFG finally local dependency");return super.visitIdentifier(n,p); }
    }.scan(path,null);
  }
  static String cfgStatement(TreePath path,String returns,int depth) {
    if(depth>64) throw new IllegalArgumentException("CFG control depth");Tree t=path.getLeaf();
    if(t instanceof BlockTree block) {
      StringJoiner items=new StringJoiner(",","[","]");
      for(StatementTree child:block.getStatements()) items.add(cfgStatement(new TreePath(path,child),returns,depth+1));
      return "{\"kind\":\"sequence\",\"items\":"+items+"}";
    }
    if(t instanceof BreakTree b) return "{\"kind\":\"break\""+(b.getLabel()==null?"":",\"label\":"+q(b.getLabel().toString()))+"}";
    if(t instanceof ContinueTree c) return "{\"kind\":\"continue\""+(c.getLabel()==null?"":",\"label\":"+q(c.getLabel().toString()))+"}";
    if(t instanceof LabeledStatementTree labeled) {
      StatementTree body=labeled.getStatement();
      return "{\"kind\":\"label\",\"label\":"+q(labeled.getLabel().toString())+",\"loop\":"+(body instanceof WhileLoopTree || body instanceof DoWhileLoopTree || body instanceof ForLoopTree)+",\"body\":"+cfgStatement(new TreePath(path,body),returns,depth+1)+"}";
    }
    if(t instanceof SwitchTree sw) {
      TreePath selector=new TreePath(path,sw.getExpression());String selectorType=type(selector);if(!selectorType.equals("int") && !selectorType.equals("java.lang.String")) throw new IllegalArgumentException("CFG switch selector type");
      StringJoiner cases=new StringJoiner(",","[","]");
      for(CaseTree branch:sw.getCases()) {
        if(branch.getCaseKind()!=CaseTree.CaseKind.STATEMENT || branch.getStatements()==null) throw new IllegalArgumentException("CFG switch rule");
        TreePath bp=new TreePath(path,branch);StringJoiner statements=new StringJoiner(",","[","]");
        for(StatementTree part:branch.getStatements()) {
          statements.add(cfgStatement(new TreePath(bp,part),returns,depth+1));
        }
        String body="{\"kind\":\"sequence\",\"items\":"+statements+"}";List<? extends ExpressionTree> labels=branch.getExpressions();
        if(labels.isEmpty()) cases.add("{\"test\":null,\"body\":"+body+"}");
        else for(int i=0;i<labels.size();i++) {
          ExpressionTree caseValue=labels.get(i);TreePath lp=new TreePath(bp,caseValue);
          boolean literal=caseValue instanceof LiteralTree || selectorType.equals("int") && caseValue instanceof UnaryTree unary && unary.getKind()==Tree.Kind.UNARY_MINUS && unary.getExpression() instanceof LiteralTree;
          if(!type(lp).equals(selectorType) || !literal) throw new IllegalArgumentException("CFG switch case type");
          cases.add("{\"test\":"+expression(lp,0)+",\"body\":"+(i+1==labels.size()?body:"{\"kind\":\"sequence\",\"items\":[]}")+"}");
        }
      }
      return "{\"kind\":\"switch\",\"selector\":"+expression(selector,0)+",\"cases\":"+cases+"}";
    }
    if(t instanceof IfTree branch) {
      TreePath test=new TreePath(path,branch.getCondition());if(!type(test).equals("boolean")) throw new IllegalArgumentException("CFG condition");
      String other=branch.getElseStatement()==null ? "{\"kind\":\"sequence\",\"items\":[]}" : cfgStatement(new TreePath(path,branch.getElseStatement()),returns,depth+1);
      return "{\"kind\":\"if\",\"condition\":"+expression(test,0)+",\"then\":"+cfgStatement(new TreePath(path,branch.getThenStatement()),returns,depth+1)+",\"else\":"+other+"}";
    }
    if(t instanceof TryTree attempt && attempt.getResources().isEmpty()) {
      Set<Element> changed=localWrites(new TreePath(path,attempt.getBlock()));
      for(CatchTree clause:attempt.getCatches()) { TreePath cp=new TreePath(path,clause);changed.addAll(localWrites(new TreePath(cp,clause.getBlock()))); }
      if(attempt.getFinallyBlock()!=null) {
        TreePath cleanup=new TreePath(path,attempt.getFinallyBlock());
        changed.addAll(localWrites(cleanup));
      }
      StringJoiner handlers=new StringJoiner(",","[","]");
      for(CatchTree clause:attempt.getCatches()) {
        TreePath cp=new TreePath(path,clause);Element variable=trees.getElement(new TreePath(cp,clause.getParameter()));String ty=variable.asType().toString();
        if(!Set.of("java.lang.ArithmeticException","java.lang.NullPointerException","java.lang.StringIndexOutOfBoundsException","java.lang.ArrayIndexOutOfBoundsException","java.lang.NegativeArraySizeException","java.lang.IndexOutOfBoundsException","java.lang.RuntimeException","java.lang.Exception","java.lang.Throwable").contains(ty)) throw new IllegalArgumentException("CFG exception type");
        handlers.add("{\"type\":"+q(ty)+",\"body\":"+cfgStatement(new TreePath(cp,clause.getBlock()),returns,depth+1)+"}");
      }
      String cleanup=attempt.getFinallyBlock()==null ? "{\"kind\":\"sequence\",\"items\":[]}" : cfgStatement(new TreePath(path,attempt.getFinallyBlock()),returns,depth+1);
      return "{\"kind\":\"try\",\"stateful\":"+(!changed.isEmpty())+",\"body\":"+cfgStatement(new TreePath(path,attempt.getBlock()),returns,depth+1)+",\"handlers\":"+handlers+",\"finally\":"+cleanup+"}";
    }
    if(t instanceof WhileLoopTree loop) {
      TreePath test=new TreePath(path,loop.getCondition());if(!type(test).equals("boolean")) throw new IllegalArgumentException("CFG condition");
      return "{\"kind\":\"loop\",\"condition\":"+expression(test,0)+",\"body\":"+cfgStatement(new TreePath(path,loop.getStatement()),returns,depth+1)+"}";
    }
    if(t instanceof DoWhileLoopTree loop) {
      TreePath test=new TreePath(path,loop.getCondition());if(!type(test).equals("boolean")) throw new IllegalArgumentException("CFG condition");
      return "{\"kind\":\"loop\",\"postTest\":true,\"condition\":"+expression(test,0)+",\"body\":"+cfgStatement(new TreePath(path,loop.getStatement()),returns,depth+1)+"}";
    }
    if(t instanceof ForLoopTree loop) {
      StringJoiner init=new StringJoiner(",","[","]"),post=new StringJoiner(",","[","]");
      for(StatementTree item:loop.getInitializer()) init.add(cfgStatement(new TreePath(path,item),returns,depth+1));
      String condition="{\"kind\":\"literal\",\"type\":\"boolean\",\"value\":\"true\"}";
      if(loop.getCondition()!=null) { TreePath test=new TreePath(path,loop.getCondition());if(!type(test).equals("boolean")) throw new IllegalArgumentException("CFG condition");condition=expression(test,0); }
      String body=cfgStatement(new TreePath(path,loop.getStatement()),returns,depth+1);
      for(ExpressionStatementTree item:loop.getUpdate()) post.add(cfgStatement(new TreePath(path,item),returns,depth+1));
      return "{\"kind\":\"sequence\",\"items\":"+init.toString().substring(0,init.length()-1)+(init.length()>2?",":"")+"{\"kind\":\"loop\",\"condition\":"+condition+",\"body\":"+body+",\"post\":{\"kind\":\"sequence\",\"items\":"+post+"}}]}";
    }
    if(t instanceof VariableTree variable) {
      Element e=trees.getElement(path);
      if(e==null) throw new IllegalArgumentException("CFG local");
      for(Element existing:visibleVariables) if(existing.getSimpleName().contentEquals(e.getSimpleName())) throw new IllegalArgumentException("CFG local shadowing");
      return "{\"kind\":\"leaf\",\"value\":"+statement(path,returns,depth+1)+"}";
    }
    if(t instanceof ExpressionStatementTree es) {
      Tree expr=es.getExpression();TreePath ep=new TreePath(path,expr);Tree target=null;Tree rhs=null;String operator=null;
      if(expr instanceof AssignmentTree a) { target=a.getVariable();rhs=a.getExpression(); }
      else if(expr instanceof CompoundAssignmentTree a && Set.of(Tree.Kind.PLUS_ASSIGNMENT,Tree.Kind.MINUS_ASSIGNMENT,Tree.Kind.MULTIPLY_ASSIGNMENT,Tree.Kind.DIVIDE_ASSIGNMENT,Tree.Kind.REMAINDER_ASSIGNMENT).contains(expr.getKind())) { target=a.getVariable();rhs=a.getExpression();operator=switch(expr.getKind()) { case PLUS_ASSIGNMENT -> "add"; case MINUS_ASSIGNMENT -> "sub"; case MULTIPLY_ASSIGNMENT -> "mul"; case DIVIDE_ASSIGNMENT -> "div"; case REMAINDER_ASSIGNMENT -> "rem"; default -> throw new IllegalArgumentException("CFG compound operator"); }; }
      else if(expr instanceof UnaryTree u && Set.of(Tree.Kind.PREFIX_INCREMENT,Tree.Kind.POSTFIX_INCREMENT,Tree.Kind.PREFIX_DECREMENT,Tree.Kind.POSTFIX_DECREMENT).contains(expr.getKind())) { target=u.getExpression();operator=expr.getKind()==Tree.Kind.PREFIX_INCREMENT || expr.getKind()==Tree.Kind.POSTFIX_INCREMENT?"add":"sub"; }
      if(target instanceof IdentifierTree) {
        TreePath tp=new TreePath(ep,target);Element e=trees.getElement(tp);
        if(visibleVariables.contains(e)) {
          String typ=type(tp),value;
          if(operator==null) { TreePath rp=new TreePath(ep,rhs);if(!exactOrWiden(rp,typ)) throw new IllegalArgumentException("CFG assignment conversion");value=expression(rp,0); }
          else {
            if(!Set.of("int","long","float","double").contains(typ)) throw new IllegalArgumentException("CFG arithmetic type");
            String right;if(rhs==null) right="{\"kind\":\"literal\",\"type\":"+q(Set.of("float","double").contains(typ)?"int":typ)+",\"value\":\"1\"}";
            else { TreePath rp=new TreePath(ep,rhs);if(!exactOrWiden(rp,typ)) throw new IllegalArgumentException("CFG arithmetic conversion");right=expression(rp,0); }
            value="{\"kind\":\"binary\",\"type\":"+q(typ)+",\"op\":"+q(operator)+",\"left\":"+expression(tp,0)+",\"right\":"+right+"}";
          }
          return "{\"kind\":\"assign\",\"name\":"+q(e.getSimpleName().toString())+",\"expression\":"+value+"}";
        }
      }
    }
    return "{\"kind\":\"leaf\",\"value\":"+statement(path,returns,depth+1)+"}";
  }
  static String statement(TreePath path, String returnType, int depth) {
    if(depth>64) throw new IllegalArgumentException("control-flow depth");
    Tree t=path.getLeaf();
    if(t instanceof BlockTree block) {
      if(block.getStatements().size()==1) return statement(new TreePath(path,block.getStatements().get(0)),returnType,depth+1);
      int count=block.getStatements().size();
      int loopIndex=-1;
      for(int i=0;i<count;i++) if(block.getStatements().get(i) instanceof WhileLoopTree) { loopIndex=i; break; }
      if(loopIndex>=0 && loopIndex<count-1 && (extended || loopIndex==count-2)) {
        WhileLoopTree loop=(WhileLoopTree)block.getStatements().get(loopIndex);
        StringJoiner initializers=new StringJoiner(",","[","]");
        for(int i=0;i<loopIndex;i++) {
          if(!(block.getStatements().get(i) instanceof VariableTree variable) || variable.getInitializer()==null || !variable.getModifiers().getAnnotations().isEmpty()) throw new IllegalArgumentException("local initializer");
          TreePath vp=new TreePath(path,variable); Element element=trees.getElement(vp); TreePath value=new TreePath(vp,variable.getInitializer());
          if(element==null || element.getKind()!=ElementKind.LOCAL_VARIABLE || !type(value).equals(element.asType().toString())) throw new IllegalArgumentException("local binding");
          initializers.add("{\"name\":"+q(element.getSimpleName().toString())+",\"type\":"+q(element.asType().toString())+",\"expression\":"+expression(value,0)+"}");
          visibleVariables.add(element);
        }
        TreePath lp=new TreePath(path,loop); TreePath condition=new TreePath(lp,loop.getCondition());
        if(!type(condition).equals("boolean")) throw new IllegalArgumentException("loop condition");
        if(!(loop.getStatement() instanceof BlockTree body) || body.getStatements().isEmpty()) throw new IllegalArgumentException("loop body");
        TreePath bp=new TreePath(lp,body); StringJoiner assignments=new StringJoiner(",","[","]");
        String loopCondition=expression(condition,0);int firstBody=0;
        if(extended && body.getStatements().get(0) instanceof IfTree guard && guard.getElseStatement()==null && guard.getThenStatement() instanceof BlockTree guarded && guarded.getStatements().size()==1 && guarded.getStatements().get(0) instanceof BreakTree stop && stop.getLabel()==null) {
          TreePath gp=new TreePath(bp,guard);TreePath guardCondition=new TreePath(gp,guard.getCondition());
          if(!type(guardCondition).equals("boolean")) throw new IllegalArgumentException("loop break condition");
          loopCondition="{\"kind\":\"logical\",\"type\":\"boolean\",\"operator\":\"and\",\"left\":"+loopCondition+",\"right\":{\"kind\":\"not\",\"type\":\"boolean\",\"value\":"+expression(guardCondition,0)+"}}";
          firstBody=1;
        }
        for(int bodyIndex=firstBody;bodyIndex<body.getStatements().size();bodyIndex++) {
          StatementTree line=body.getStatements().get(bodyIndex);
          if(!(line instanceof ExpressionStatementTree es)) throw new IllegalArgumentException("loop assignment");
          TreePath esp=new TreePath(bp,es); Tree expr=es.getExpression(); TreePath ep=new TreePath(esp,expr);
          // Heap/global writes and void calls remain in source order with local updates.
          if(extended && (expr instanceof MethodInvocationTree || expr instanceof AssignmentTree a && (!(a.getVariable() instanceof IdentifierTree) || !visibleVariables.contains(trees.getElement(new TreePath(ep,a.getVariable())))))) {
            String action=statement(esp,returnType,depth+1);
            if(!(action.startsWith("{\"kind\":\"globalStore\"") || action.startsWith("{\"kind\":\"store\"") || action.startsWith("{\"kind\":\"arrayStore\"") || action.startsWith("{\"kind\":\"callUnit\""))) throw new IllegalArgumentException("loop effect");
            assignments.add("{\"kind\":\"action\",\"statement\":"+action+"}"); continue;
          }
          Tree targetTree; Tree valueTree=null; String operator=null;
          if(expr instanceof AssignmentTree a) { targetTree=a.getVariable(); valueTree=a.getExpression(); }
          else if(expr instanceof CompoundAssignmentTree a && Set.of(Tree.Kind.PLUS_ASSIGNMENT,Tree.Kind.MINUS_ASSIGNMENT,Tree.Kind.MULTIPLY_ASSIGNMENT).contains(expr.getKind())) {
            targetTree=a.getVariable(); valueTree=a.getExpression(); operator=expr.getKind()==Tree.Kind.PLUS_ASSIGNMENT ? "add" : expr.getKind()==Tree.Kind.MINUS_ASSIGNMENT ? "sub" : "mul";
          } else if(expr instanceof UnaryTree u && Set.of(Tree.Kind.PREFIX_INCREMENT,Tree.Kind.POSTFIX_INCREMENT,Tree.Kind.PREFIX_DECREMENT,Tree.Kind.POSTFIX_DECREMENT).contains(expr.getKind())) {
            targetTree=u.getExpression(); operator=expr.getKind()==Tree.Kind.PREFIX_INCREMENT || expr.getKind()==Tree.Kind.POSTFIX_INCREMENT ? "add" : "sub";
          } else throw new IllegalArgumentException("loop assignment");
          if(!(targetTree instanceof IdentifierTree)) throw new IllegalArgumentException("loop assignment target");
          TreePath target=new TreePath(ep,targetTree); Element element=trees.getElement(target); String targetType=type(target);
          if(element==null || !visibleVariables.contains(element)) throw new IllegalArgumentException("loop binding");
          String value;
          if(operator==null) {
            TreePath vp=new TreePath(ep,valueTree); if(!targetType.equals(type(vp))) throw new IllegalArgumentException("loop assignment conversion"); value=expression(vp,0);
          } else {
            if(!Set.of("int","long").contains(targetType)) throw new IllegalArgumentException("loop arithmetic type");
            String right;
            if(valueTree==null) right="{\"kind\":\"literal\",\"type\":"+q(targetType)+",\"value\":\"1\"}";
            else { TreePath vp=new TreePath(ep,valueTree); if(!targetType.equals(type(vp))) throw new IllegalArgumentException("loop arithmetic conversion"); right=expression(vp,0); }
            value="{\"kind\":\"binary\",\"type\":"+q(targetType)+",\"op\":"+q(operator)+",\"left\":"+expression(target,0)+",\"right\":"+right+"}";
          }
          assignments.add("{\"name\":"+q(element.getSimpleName().toString())+",\"expression\":"+value+"}");
        }
        String after;
        if(extended) {
          StringJoiner tail=new StringJoiner(",","[","]");
          for(int i=loopIndex+1;i<count;i++) tail.add(statement(new TreePath(path,block.getStatements().get(i)),returnType,depth+1));
          after="{\"kind\":\"sequence\",\"items\":"+tail+"}";
        } else after=statement(new TreePath(path,block.getStatements().get(count-1)),returnType,depth+1);
        return "{\"kind\":\"loop\",\"initializers\":"+initializers+",\"condition\":"+loopCondition+",\"assignments\":"+assignments+",\"after\":"+after+"}";
      }
      if(extended && count==0) return "{\"kind\":\"sequence\",\"items\":[]}";
      if(extended && count>0) {
        StringJoiner statements=new StringJoiner(",","[","]");
        for(StatementTree item:block.getStatements()) statements.add(statement(new TreePath(path,item),returnType,depth+1));
        return "{\"kind\":\"sequence\",\"items\":"+statements+"}";
      }
      throw new IllegalArgumentException("block form");
    }
    if(extended && t instanceof ReturnTree emptyReturn && emptyReturn.getExpression()==null && returnType.equals("void")) return "{\"kind\":\"returnUnit\"}";
    if(extended && t instanceof ExpressionStatementTree callStatement && callStatement.getExpression() instanceof MethodInvocationTree) {
      TreePath callPath=new TreePath(path,callStatement.getExpression());
      if(!type(callPath).equals("void")) throw new IllegalArgumentException("discarded call result");
      return "{\"kind\":\"callUnit\",\"expression\":"+expression(callPath,0)+"}";
    }
    if(extended && t instanceof VariableTree variable && variable.getInitializer()!=null && variable.getModifiers().getAnnotations().isEmpty()) {
      Element element=trees.getElement(path);TreePath value=new TreePath(path,variable.getInitializer());
      if(element==null || element.getKind()!=ElementKind.LOCAL_VARIABLE || !sameOrSubclass(value,element.asType().toString())) throw new IllegalArgumentException("local binding");
      String result="{\"kind\":\"local\",\"name\":"+q(element.getSimpleName().toString())+",\"type\":"+q(element.asType().toString())+",\"expression\":"+expression(value,0)+"}";
      visibleVariables.add(element);return result;
    }
    if(sharedFields && t instanceof ExpressionStatementTree es && es.getExpression() instanceof AssignmentTree assignment) {
      TreePath ap=new TreePath(path,assignment);TreePath target=new TreePath(ap,assignment.getVariable());Element element=trees.getElement(target);
      if(staticFields.containsKey(element)) {
        if(assignment.getVariable() instanceof MemberSelectTree select) { TreePath receiver=new TreePath(target,select.getExpression()); if(!trees.getElement(receiver).equals(element.getEnclosingElement())) throw new IllegalArgumentException("static field receiver"); }
        TreePath value=new TreePath(ap,assignment.getExpression());if(!exactOrWiden(value,type(target))) throw new IllegalArgumentException("static field conversion");
        return "{\"kind\":\"globalStore\",\"type\":"+q(type(target))+",\"name\":"+q(staticFields.get(element))+",\"value\":"+expression(value,0)+"}";
      }
    }
    if(extended && t instanceof ExpressionStatementTree es && es.getExpression() instanceof AssignmentTree assignment && assignment.getVariable() instanceof ArrayAccessTree access) {
      TreePath ap=new TreePath(path,assignment);TreePath xp=new TreePath(ap,access);TreePath value=new TreePath(ap,assignment.getExpression());TreePath array=new TreePath(xp,access.getExpression());TreePath index=new TreePath(xp,access.getIndex());
      if(!exactOrWiden(value,type(xp)) || !type(index).equals("int") || !(assignment.getExpression() instanceof LiteralTree || assignment.getExpression() instanceof IdentifierTree)) throw new IllegalArgumentException("array assignment");
      return "{\"kind\":\"arrayStore\",\"array\":"+expression(array,0)+",\"index\":"+expression(index,0)+",\"value\":"+expression(value,0)+"}";
    }
    if(extended && instanceOwner!=null && t instanceof ExpressionStatementTree es && es.getExpression() instanceof AssignmentTree assignment && assignment.getVariable() instanceof IdentifierTree) {
      TreePath ap=new TreePath(path,assignment);TreePath fp=new TreePath(ap,assignment.getVariable());TreePath value=new TreePath(ap,assignment.getExpression());Element element=trees.getElement(fp);
      if(element instanceof VariableElement field && field.getKind()==ElementKind.FIELD && !field.getModifiers().contains(Modifier.STATIC) && javaTypes.isSubtype(instanceOwner.asType(),field.getEnclosingElement().asType())) {
        if(!exactOrWiden(value,type(fp))) throw new IllegalArgumentException("field assignment conversion");
        return "{\"kind\":\"store\",\"field\":"+q(field.getSimpleName().toString())+",\"object\":{\"kind\":\"parameter\",\"type\":"+q(instanceOwner.toString())+",\"name\":\"@this\"},\"value\":"+expression(value,0)+"}";
      }
    }
    if(extended && t instanceof ExpressionStatementTree es && es.getExpression() instanceof AssignmentTree assignment && assignment.getVariable() instanceof MemberSelectTree field) {
      TreePath ap=new TreePath(path,assignment);TreePath fp=new TreePath(ap,field);TreePath value=new TreePath(ap,assignment.getExpression());Element element=trees.getElement(fp);
      if(!(element instanceof VariableElement variable) || variable.getKind()!=ElementKind.FIELD || !nestedClasses.containsKey(variable.getEnclosingElement().toString()) || variable.getModifiers().contains(Modifier.STATIC) || !exactOrWiden(value,type(fp))) throw new IllegalArgumentException("field assignment");
      nestedDependency(variable.getEnclosingElement());
      return "{\"kind\":\"store\",\"field\":"+q(variable.getSimpleName().toString())+",\"object\":"+expression(new TreePath(fp,field.getExpression()),0)+",\"value\":"+expression(value,0)+"}";
    }
    if(t instanceof ReturnTree r && r.getExpression()!=null) {
      TreePath ep=new TreePath(path,r.getExpression());
      if(!sameOrSubclass(ep,returnType) && !(extended && type(ep).equals("char") && returnType.equals("int"))) throw new IllegalArgumentException("return conversion");
      return "{\"kind\":\"return\",\"expression\":"+expression(ep,0)+"}";
    }
    if(extended && t instanceof TryTree attempt && attempt.getResources().isEmpty()) {
      TreePath bodyPath=new TreePath(path,attempt.getBlock()); StringJoiner handlers=new StringJoiner(",","[","]");
      for(CatchTree clause:attempt.getCatches()) {
        TreePath catchPath=new TreePath(path,clause); TreePath parameterPath=new TreePath(catchPath,clause.getParameter()); Element variable=trees.getElement(parameterPath);
        String exceptionType=variable.asType().toString();
        if(!Set.of("java.lang.ArithmeticException","java.lang.NullPointerException","java.lang.StringIndexOutOfBoundsException","java.lang.ArrayIndexOutOfBoundsException","java.lang.NegativeArraySizeException","java.lang.IndexOutOfBoundsException","java.lang.RuntimeException","java.lang.Exception","java.lang.Throwable").contains(exceptionType)) throw new IllegalArgumentException("exception type");
        handlers.add("{\"type\":"+q(exceptionType)+",\"body\":"+statement(new TreePath(catchPath,clause.getBlock()),returnType,depth+1)+"}");
      }
      String cleanup="null";
      if(attempt.getFinallyBlock()!=null && !attempt.getFinallyBlock().getStatements().isEmpty()) cleanup=statement(new TreePath(path,attempt.getFinallyBlock()),returnType,depth+1);
      if(attempt.getCatches().isEmpty() && attempt.getFinallyBlock()==null) throw new IllegalArgumentException("try form");
      return "{\"kind\":\"try\",\"body\":"+statement(bodyPath,returnType,depth+1)+",\"handlers\":"+handlers+",\"finally\":"+cleanup+"}";
    }
    if(t instanceof IfTree branch && (branch.getElseStatement()!=null || extended)) {
      TreePath condition=new TreePath(path,branch.getCondition());
      if(!type(condition).equals("boolean")) throw new IllegalArgumentException("condition type");
      String other=branch.getElseStatement()==null ? "null" : statement(new TreePath(path,branch.getElseStatement()),returnType,depth+1);
      return "{\"kind\":\"if\",\"condition\":"+expression(condition,0)+",\"then\":"+statement(new TreePath(path,branch.getThenStatement()),returnType,depth+1)+",\"else\":"+other+"}";
    }
    throw new IllegalArgumentException("unsupported statement");
  }
  static boolean sourcePath(String name) {
    if(!name.matches("(?:[A-Za-z0-9_$.-]+/)*[A-Za-z_$][A-Za-z0-9_$]*\\.java")) return false;
    for(String part:name.split("/")) if(part.equals(".") || part.equals("..")) return false;
    return true;
  }
  public static void main(String[] args) throws Exception {
    try {
      if((args.length<1) || (args.length>=2 && !Set.of("v02","v02-multi","v02-17","v02-multi-17","v02-graph","v02-graph-17").contains(args[1])) || !sourcePath(args[0])) throw new IllegalArgumentException("file name");
      extended=args.length>=2; multi=args.length>=2 && (args[1].startsWith("v02-multi") || args[1].startsWith("v02-graph")); sharedFields=args.length>=2 && args[1].startsWith("v02-graph"); boolean java17=args.length>=2 && args[1].endsWith("-17");
      String classpath=args.length>=3?args[2]:"";if(args.length>103 || (args.length>=3 && !multi)) throw new IllegalArgumentException("classpath context");for(int i=3;i<args.length;i++) if(!externalMethods.add(args[i])) throw new IllegalArgumentException("duplicate external method");
      Map<String,String> sources=new LinkedHashMap<>();
      if(multi) {
        DataInputStream in=new DataInputStream(System.in); int count=in.readInt();
        if(count<1 || count>100) throw new IllegalArgumentException("source count");
        for(int i=0;i<count;i++) {
          int nameLength=in.readInt(); if(nameLength<1 || nameLength>256) throw new IllegalArgumentException("file name length");
          byte[] nameBytes=in.readNBytes(nameLength); if(nameBytes.length!=nameLength) throw new IllegalArgumentException("truncated filename");
          String name=new String(nameBytes,StandardCharsets.UTF_8);
          int length=in.readInt(); if(length<0 || length>1048576) throw new IllegalArgumentException("source length");
          byte[] bytes=in.readNBytes(length); if(bytes.length!=length) throw new IllegalArgumentException("truncated source");
          if(!sourcePath(name) || sources.putIfAbsent(name,new String(bytes,StandardCharsets.UTF_8))!=null) throw new IllegalArgumentException("source names");
        }
        if(in.read()!=-1 || !sources.containsKey(args[0])) throw new IllegalArgumentException("source set");
      } else sources.put(args[0],new String(System.in.readAllBytes(),StandardCharsets.UTF_8));
      JavaCompiler compiler=ToolProvider.getSystemJavaCompiler();
      if(compiler==null) throw new IllegalStateException("JDK required");
      DiagnosticCollector<JavaFileObject> diagnostics=new DiagnosticCollector<>();
      List<JavaFileObject> inputs=new ArrayList<>();
      for(var item:sources.entrySet()) {
        String name=item.getKey(),source=item.getValue();
        inputs.add(new SimpleJavaFileObject(URI.create("string:///"+name),JavaFileObject.Kind.SOURCE) {public CharSequence getCharContent(boolean x){return source;}});
      }
      JavacTask task=(JavacTask)compiler.getTask(null,null,diagnostics,List.of("-proc:none","--release",java17?"17":"21","-classpath",classpath),null,inputs);
      CompilationUnitTree unit=null; List<CompilationUnitTree> units=new ArrayList<>();
      for(CompilationUnitTree parsed:task.parse()) { units.add(parsed); if(parsed.getSourceFile().toUri().getPath().equals("/"+args[0])) unit=parsed; }
      if(unit==null) throw new IllegalArgumentException("entry source missing");
      if((!multi && unit.getPackageName()!=null) || !supportedImports(unit) || unit.getTypeDecls().size()!=1 || !(unit.getTypeDecls().get(0) instanceof ClassTree cls) || cls.getKind()!=Tree.Kind.CLASS || !cls.getModifiers().getFlags().contains(Modifier.PUBLIC) || !cls.getImplementsClause().isEmpty() || !cls.getModifiers().getAnnotations().isEmpty()) throw new IllegalArgumentException("class form");
      if(extended) for(CompilationUnitTree scanUnit:units) {
        if(!multi && scanUnit!=unit) continue;
        if(scanUnit.getTypeDecls().size()!=1 || !(scanUnit.getTypeDecls().get(0) instanceof ClassTree scanClass)) throw new IllegalArgumentException("class form");
        for(Tree member:scanClass.getMembers()) if(member instanceof ClassTree nested) {
        if(nested.getKind()!=Tree.Kind.CLASS || !nested.getModifiers().getFlags().contains(Modifier.STATIC) || nested.getModifiers().getFlags().contains(Modifier.ABSTRACT) || !nested.getImplementsClause().isEmpty() || !nested.getModifiers().getAnnotations().isEmpty()) throw new IllegalArgumentException("nested class form");
        for(Tree innerMember:nested.getMembers()) {
          if(innerMember instanceof VariableTree variable) {
            if(variable.getModifiers().getFlags().contains(Modifier.STATIC) || variable.getModifiers().getFlags().contains(Modifier.FINAL) || variable.getModifiers().getFlags().contains(Modifier.VOLATILE) || !variable.getModifiers().getAnnotations().isEmpty()) throw new IllegalArgumentException("nested class field");
          } else if(innerMember instanceof BlockTree block && !block.isStatic()) {
            // Instance initializer statements are lowered with field initializers.
          } else if(innerMember instanceof MethodTree constructor && constructor.getName().contentEquals("<init>") && constructor.getParameters().size()<=64 && constructor.getThrows().isEmpty() && constructor.getModifiers().getAnnotations().isEmpty() && constructor.getBody()!=null && !constructors.containsKey(nested)) {
            constructors.put(nested,constructor);constructorStatements.put(nested,new ArrayList<>(constructor.getBody().getStatements()));
          } else if(innerMember instanceof MethodTree method && !method.getName().contentEquals("<init>") && !method.getModifiers().getFlags().contains(Modifier.STATIC) && !method.getModifiers().getFlags().contains(Modifier.SYNCHRONIZED) && !method.getModifiers().getFlags().contains(Modifier.ABSTRACT) && method.getThrows().isEmpty() && possibleOverrideAnnotations(method.getModifiers()) && method.getTypeParameters().isEmpty() && method.getBody()!=null) {
            // The attributed method is lowered after the class layout is known.
          } else throw new IllegalArgumentException("nested class member");
        }
        }
      }
      if(extended && multi) for(CompilationUnitTree scanUnit:units) {
        ClassTree top=(ClassTree)scanUnit.getTypeDecls().get(0);boolean objectForm=false;
        for(Tree member:top.getMembers()) {
          if(member instanceof VariableTree field && !field.getModifiers().getFlags().contains(Modifier.STATIC)) objectForm=true;
          if(member instanceof MethodTree method && !method.getModifiers().getFlags().contains(Modifier.STATIC)) objectForm=true;
        }
        if(!objectForm) continue;
        objectTopClasses.add(top);
        for(Tree member:top.getMembers()) {
          if(member instanceof ClassTree) continue;
          if(member instanceof VariableTree field) {
            if(field.getModifiers().getFlags().contains(Modifier.STATIC)) continue;
            if(field.getModifiers().getFlags().contains(Modifier.FINAL) || field.getModifiers().getFlags().contains(Modifier.VOLATILE) || !field.getModifiers().getAnnotations().isEmpty()) throw new IllegalArgumentException("instance class field");
          } else if(member instanceof MethodTree method) {
            if(method.getName().contentEquals("<init>")) {
              if(method.getParameters().size()>64 || !method.getThrows().isEmpty() || !method.getModifiers().getAnnotations().isEmpty() || method.getBody()==null || constructors.containsKey(top)) throw new IllegalArgumentException("instance constructor");
              constructors.put(top,method);constructorStatements.put(top,new ArrayList<>(method.getBody().getStatements()));
            } else if(!method.getModifiers().getFlags().contains(Modifier.STATIC) && (method.getModifiers().getFlags().contains(Modifier.SYNCHRONIZED) || method.getModifiers().getFlags().contains(Modifier.ABSTRACT) || !method.getThrows().isEmpty() || !possibleOverrideAnnotations(method.getModifiers()) || !method.getTypeParameters().isEmpty() || method.getBody()==null)) throw new IllegalArgumentException("instance method form");
          } else if(!(member instanceof BlockTree block && (!block.isStatic() || sharedFields))) throw new IllegalArgumentException("instance class member");
        }
      }
      task.analyze();
      if(diagnostics.getDiagnostics().stream().anyMatch(d->d.getKind()==Diagnostic.Kind.ERROR)) throw new IllegalArgumentException("javac errors");
      trees=Trees.instance(task); javaTypes=task.getTypes(); TreePath cp=TreePath.getPath(unit,cls); owner=(TypeElement)trees.getElement(cp); owners.add(owner);
      List<CompilationUnitTree> helperUnits=new ArrayList<>();
      if(multi) for(CompilationUnitTree other:units) if(other!=unit) {
        if(!supportedImports(other) || other.getTypeDecls().size()!=1 || !(other.getTypeDecls().get(0) instanceof ClassTree helper) || helper.getKind()!=Tree.Kind.CLASS || !helper.getModifiers().getFlags().contains(Modifier.PUBLIC) || !helper.getImplementsClause().isEmpty() || !helper.getModifiers().getAnnotations().isEmpty()) throw new IllegalArgumentException("helper class form");
        TypeElement element=(TypeElement)trees.getElement(TreePath.getPath(other,helper)); owners.add(element); helperUnits.add(other);
      }
      StringJoiner globals=new StringJoiner(",","[","]");
      List<Element> orderedGlobals=new ArrayList<>();
      if(sharedFields) for(CompilationUnitTree sourceUnit:units) {
        ClassTree sourceClass=(ClassTree)sourceUnit.getTypeDecls().get(0); TreePath classPath=TreePath.getPath(sourceUnit,sourceClass);Element current=trees.getElement(classPath);
        for(Tree member:sourceClass.getMembers()) {
          if(member instanceof VariableTree field) {
            Set<Modifier> mods=field.getModifiers().getFlags(); if(!mods.contains(Modifier.STATIC) && objectTopClasses.contains(sourceClass)) continue; if(!mods.contains(Modifier.STATIC) || mods.contains(Modifier.FINAL) || mods.contains(Modifier.VOLATILE) || !field.getModifiers().getAnnotations().isEmpty()) throw new IllegalArgumentException("static field form");
            TreePath fp=new TreePath(classPath,field);Element element=trees.getElement(fp);String ft=element.asType().toString();if(!Set.of("int","long","boolean","double","float").contains(ft)) throw new IllegalArgumentException("static field type");
            Object value; if(ft.equals("boolean")) value=Boolean.FALSE; else if(ft.equals("double")) value=Double.valueOf(0.0); else if(ft.equals("float")) value=Float.valueOf(0.0f); else value=Long.valueOf(0);
            if(field.getInitializer()!=null) value=initializer(new TreePath(fp,field.getInitializer()),element.getEnclosingElement(),0);
            if(ft.equals("boolean") && !(value instanceof Boolean) || !ft.equals("boolean") && !(value instanceof Number)) throw new IllegalArgumentException("static field initializer type");
            if(ft.equals("double")) value=Double.valueOf(((Number)value).doubleValue());
            if(ft.equals("float")) value=Float.valueOf(((Number)value).floatValue());
            String name=element.getEnclosingElement().toString()+"::"+element.getSimpleName();staticFields.put(element,name);initializerValues.put(element,value);orderedGlobals.add(element);
          } else if(member instanceof BlockTree block && block.isStatic()) {
            TreePath bp=new TreePath(classPath,block);
            for(StatementTree statement:block.getStatements()) {
              if(!(statement instanceof ExpressionStatementTree es) || !(es.getExpression() instanceof AssignmentTree assignment) || !(assignment.getVariable() instanceof IdentifierTree)) throw new IllegalArgumentException("static initializer statement");
              TreePath ep=new TreePath(bp,es);TreePath ap=new TreePath(ep,assignment);TreePath target=new TreePath(ap,assignment.getVariable());TreePath value=new TreePath(ap,assignment.getExpression());Element element=trees.getElement(target);
              if(element==null || !element.getEnclosingElement().equals(current) || !initializerValues.containsKey(element) || !exactOrWiden(value,type(target))) throw new IllegalArgumentException("static initializer binding");
              Object updated=initializer(value,current,0);if(type(target).equals("double")) updated=Double.valueOf(((Number)updated).doubleValue());if(type(target).equals("float")) updated=Float.valueOf(((Number)updated).floatValue());initializerValues.put(element,updated);
            }
          }
        }
      }
      for(Element element:orderedGlobals) { Object value=initializerValues.get(element);String initial=Set.of("double","float").contains(element.asType().toString()) ? String.format("%016x",Double.doubleToRawLongBits(((Number)value).doubleValue())) : value.toString();globals.add("{\"name\":"+q(staticFields.get(element))+",\"type\":"+q(element.asType().toString())+",\"initial\":"+q(initial)+"}"); }
      StringJoiner classes=new StringJoiner(",","[","]");
      if(extended) for(CompilationUnitTree sourceUnit:units) {
        ClassTree sourceClass=(ClassTree)sourceUnit.getTypeDecls().get(0);TreePath sourcePath=TreePath.getPath(sourceUnit,sourceClass);
        if(objectTopClasses.contains(sourceClass)) { Element ne=trees.getElement(sourcePath); nestedClasses.put(ne.toString(),sourceClass); nestedPaths.put(sourceClass,sourcePath); }
        for(Tree member:sourceClass.getMembers()) if(member instanceof ClassTree nested) {
          TreePath np=new TreePath(sourcePath,nested);Element ne=trees.getElement(np);nestedClasses.put(ne.toString(),nested);nestedPaths.put(nested,np);
        }
      }
      if(extended) for(CompilationUnitTree sourceUnit:units) {
        ClassTree top=(ClassTree)sourceUnit.getTypeDecls().get(0);
        if(top.getExtendsClause()!=null && !objectTopClasses.contains(top)) throw new IllegalArgumentException("Java superclass without instance profile");
      }
      Map<String,String> inheritance=new HashMap<>();
      if(extended) for(var entry:nestedClasses.entrySet()) {
        TypeElement element=(TypeElement)trees.getElement(nestedPaths.get(entry.getValue()));String parent=element.getSuperclass().toString();
        if(!parent.equals("java.lang.Object")) {
          if(!nestedClasses.containsKey(parent)) throw new IllegalArgumentException("external Java superclass");
          inheritance.put(entry.getKey(),parent);
          Element childTop=owners.contains(element)?element:element.getEnclosingElement();
          Element parentElement=trees.getElement(nestedPaths.get(nestedClasses.get(parent)));
          Element parentTop=owners.contains(parentElement)?parentElement:parentElement.getEnclosingElement();
          if(owners.contains(childTop) && owners.contains(parentTop) && !childTop.equals(parentTop)) dependencies.computeIfAbsent(childTop.toString(),k->new TreeSet<>()).add(parentTop.toString());
        }
      }
      Set<String> hierarchy=new HashSet<>(inheritance.keySet());hierarchy.addAll(inheritance.values());
      for(String name:hierarchy) {
        ClassTree clsNode=nestedClasses.get(name);
        for(Tree member:clsNode.getMembers()) {
          if(member instanceof MethodTree method && !method.getName().contentEquals("<init>") && !method.getModifiers().getFlags().contains(Modifier.STATIC) && !method.getModifiers().getFlags().contains(Modifier.PUBLIC)) throw new IllegalArgumentException("Java inheritance method visibility");
        }
      }
      TypeElement entryOwner=owner;
      if(extended) for(var entry:nestedClasses.entrySet()) {
        ClassTree nested=entry.getValue();TreePath np=nestedPaths.get(nested);instanceOwner=(TypeElement)trees.getElement(np);owner=owners.contains(instanceOwner) ? instanceOwner : (TypeElement)instanceOwner.getEnclosingElement();StringJoiner fields=new StringJoiner(",","[","]");
        for(Tree field:nested.getMembers()) {
          if(field instanceof MethodTree || field instanceof BlockTree || objectTopClasses.contains(nested) && field instanceof ClassTree) continue;
          if(field instanceof VariableTree v && objectTopClasses.contains(nested) && v.getModifiers().getFlags().contains(Modifier.STATIC)) continue;
          if(!(field instanceof VariableTree variable)) throw new IllegalArgumentException("nested class member");
          Element element=trees.getElement(new TreePath(np,variable));String ft=element.asType().toString();
          if(!supportedType(ft)) throw new IllegalArgumentException("field type");
          fields.add("{\"name\":"+q(element.getSimpleName().toString())+",\"type\":"+q(ft)+"}");
        }
        StringJoiner initializers=new StringJoiner(",","[","]");
        StringJoiner constructorParams=new StringJoiner(",","[","]");StringJoiner superArgs=new StringJoiner(",","[","]");
        visibleVariables=new HashSet<>();
        for(Tree member:nested.getMembers()) {
          if(member instanceof VariableTree field && !field.getModifiers().getFlags().contains(Modifier.STATIC) && field.getInitializer()!=null) {
            TreePath fp=new TreePath(np,field);TreePath value=new TreePath(fp,field.getInitializer());Element element=trees.getElement(fp);
            if(!constructorExpression(value,0) || !exactOrWiden(value,type(fp))) throw new IllegalArgumentException("instance field initializer");
            initializers.add("{\"field\":"+q(element.getSimpleName().toString())+",\"expression\":"+expression(value,0)+"}");
          } else if(member instanceof BlockTree block && !block.isStatic()) {
            TreePath bp=new TreePath(np,block);
            for(StatementTree line:block.getStatements()) {
              if(!(line instanceof ExpressionStatementTree es) || !(es.getExpression() instanceof AssignmentTree assignment)) throw new IllegalArgumentException("instance initializer statement");
              ExpressionTree field=assignment.getVariable();
              if(!(field instanceof IdentifierTree) && !(field instanceof MemberSelectTree select && select.getExpression() instanceof IdentifierTree receiver && receiver.getName().contentEquals("this"))) throw new IllegalArgumentException("instance initializer receiver");
              TreePath ep=new TreePath(bp,es);TreePath ap=new TreePath(ep,assignment);TreePath fp=new TreePath(ap,field);TreePath value=new TreePath(ap,assignment.getExpression());Element element=trees.getElement(fp);
              if(!(element instanceof VariableElement variable) || variable.getKind()!=ElementKind.FIELD || variable.getModifiers().contains(Modifier.STATIC) || !javaTypes.isSubtype(instanceOwner.asType(),variable.getEnclosingElement().asType()) || !exactOrWiden(value,type(fp)) || !constructorExpression(value,0)) throw new IllegalArgumentException("instance initializer binding");
              initializers.add("{\"field\":"+q(variable.getSimpleName().toString())+",\"expression\":"+expression(value,0)+"}");
            }
          }
        }
        if(constructors.containsKey(nested)) {
          MethodTree constructor=constructors.get(nested);TreePath mp=new TreePath(np,constructor);TreePath bp=new TreePath(mp,constructor.getBody());
          visibleVariables=new HashSet<>();
          for(VariableTree param:constructor.getParameters()) {
            Element binding=trees.getElement(new TreePath(mp,param));
            if(binding==null || binding.getKind()!=ElementKind.PARAMETER || !supportedType(binding.asType().toString()) || !param.getModifiers().getAnnotations().isEmpty()) throw new IllegalArgumentException("constructor parameter");
            visibleVariables.add(binding); constructorParams.add("{\"name\":"+q(param.getName().toString())+",\"type\":"+q(binding.asType().toString())+"}");
          }
          int constructorIndex=0;
          for(StatementTree line:constructorStatements.get(nested)) {
            if(constructorIndex++==0 && line instanceof ExpressionStatementTree superLine && superLine.getExpression() instanceof MethodInvocationTree call && call.getMethodSelect() instanceof IdentifierTree name && name.getName().contentEquals("super") && call.getTypeArguments().isEmpty()) {
              TreePath ep=new TreePath(bp,superLine);TreePath cp2=new TreePath(ep,call);Element target=trees.getElement(cp2);
              if(!(target instanceof ExecutableElement method) || !method.getEnclosingElement().toString().equals(instanceOwner.getSuperclass().toString()) || call.getArguments().size()!=method.getParameters().size()) throw new IllegalArgumentException("super constructor binding");
              for(int i=0;i<call.getArguments().size();i++) {
                TreePath arg=new TreePath(cp2,call.getArguments().get(i));
                if(!superArgument(arg,0) || !exactOrWiden(arg,method.getParameters().get(i).asType().toString())) throw new IllegalArgumentException("super constructor argument");
                superArgs.add(expression(arg,0));
              }
              continue;
            }
            if(!(line instanceof ExpressionStatementTree es) || !(es.getExpression() instanceof AssignmentTree assignment)) throw new IllegalArgumentException("constructor statement");
            ExpressionTree field=assignment.getVariable();
            if(!(field instanceof IdentifierTree) && !(field instanceof MemberSelectTree select && select.getExpression() instanceof IdentifierTree receiver && receiver.getName().contentEquals("this"))) throw new IllegalArgumentException("constructor field receiver");
            TreePath ep=new TreePath(bp,es);TreePath ap=new TreePath(ep,assignment);TreePath fp=new TreePath(ap,field);TreePath value=new TreePath(ap,assignment.getExpression());Element element=trees.getElement(fp);
            if(!(element instanceof VariableElement variable) || variable.getKind()!=ElementKind.FIELD || variable.getModifiers().contains(Modifier.STATIC) || !javaTypes.isSubtype(instanceOwner.asType(),variable.getEnclosingElement().asType()) || !exactOrWiden(value,type(fp)) || !constructorExpression(value,0)) throw new IllegalArgumentException("constructor field initializer");
            initializers.add("{\"field\":"+q(variable.getSimpleName().toString())+",\"expression\":"+expression(value,0)+"}");
          }
        }
        classes.add("{\"name\":"+q(entry.getKey())+",\"parent\":"+(inheritance.containsKey(entry.getKey())?q(inheritance.get(entry.getKey())):"null")+",\"fields\":"+fields+",\"constructorParams\":"+constructorParams+",\"superArgs\":"+superArgs+",\"initializers\":"+initializers+"}");
      }
      instanceOwner=null; owner=entryOwner;
      StringJoiner methods=new StringJoiner(",","[","]");
      for(Tree member:cls.getMembers()) {
        if(extended && member instanceof ClassTree || sharedFields && (member instanceof VariableTree || member instanceof BlockTree block && block.isStatic()) || objectTopClasses.contains(cls) && member instanceof BlockTree block && !block.isStatic() || objectTopClasses.contains(cls) && member instanceof MethodTree method && !method.getModifiers().getFlags().contains(Modifier.STATIC)) continue;
        if(!(member instanceof MethodTree m)) throw new IllegalArgumentException("class member");
        if(m.getName().contentEquals("<init>")) continue;
        TreePath mp=new TreePath(cp,m); ExecutableElement e=(ExecutableElement)trees.getElement(mp);
        if(!m.getModifiers().getFlags().contains(Modifier.STATIC) || m.getModifiers().getFlags().contains(Modifier.SYNCHRONIZED) || !m.getModifiers().getAnnotations().isEmpty() || !m.getTypeParameters().isEmpty() || !m.getThrows().isEmpty() || m.getBody()==null) throw new IllegalArgumentException("method form");
        String ret=e.getReturnType().toString(); if(!supportedType(ret)) throw new IllegalArgumentException("return type");
        StringJoiner params=new StringJoiner(",","[","]");
        for(VariableElement p:e.getParameters()) {String pt=p.asType().toString(); if(!supportedType(pt)) throw new IllegalArgumentException("parameter type"); params.add("{\"name\":"+q(p.getSimpleName().toString())+",\"type\":"+q(pt)+"}");}
        visibleVariables=new HashSet<>(e.getParameters());
        TreePath body=new TreePath(mp,m.getBody());
        methods.add("{\"public\":"+m.getModifiers().getFlags().contains(Modifier.PUBLIC)+",\"name\":"+q(m.getName().toString())+",\"signature\":"+q(signature(e))+",\"type\":"+q(ret)+",\"params\":"+params+",\"body\":"+methodBody(body,ret)+"}");
      }
      for(CompilationUnitTree other:helperUnits) {
        ClassTree helper=(ClassTree)other.getTypeDecls().get(0); TreePath hp=TreePath.getPath(other,helper); owner=(TypeElement)trees.getElement(hp);
        for(Tree member:helper.getMembers()) {
          if(sharedFields && (member instanceof VariableTree || member instanceof BlockTree block && block.isStatic()) || extended && member instanceof ClassTree || objectTopClasses.contains(helper) && member instanceof BlockTree block && !block.isStatic() || objectTopClasses.contains(helper) && member instanceof MethodTree method && !method.getModifiers().getFlags().contains(Modifier.STATIC)) continue;
          if(!(member instanceof MethodTree m)) throw new IllegalArgumentException("helper class member");
          if(m.getName().contentEquals("<init>")) continue;
          TreePath mp=new TreePath(hp,m); ExecutableElement e=(ExecutableElement)trees.getElement(mp);
          if(!m.getModifiers().getFlags().contains(Modifier.STATIC) || m.getModifiers().getFlags().contains(Modifier.SYNCHRONIZED) || !m.getModifiers().getAnnotations().isEmpty() || !m.getTypeParameters().isEmpty() || !m.getThrows().isEmpty() || m.getBody()==null) throw new IllegalArgumentException("helper method form");
          String ret=e.getReturnType().toString(); if(!supportedType(ret)) throw new IllegalArgumentException("helper return type");
          StringJoiner params=new StringJoiner(",","[","]");
          for(VariableElement p:e.getParameters()) {String pt=p.asType().toString(); if(!supportedType(pt)) throw new IllegalArgumentException("helper parameter type"); params.add("{\"name\":"+q(p.getSimpleName().toString())+",\"type\":"+q(pt)+"}");}
          visibleVariables=new HashSet<>(e.getParameters()); TreePath body=new TreePath(mp,m.getBody());
          methods.add("{\"public\":false,\"name\":"+q(e.getSimpleName().toString())+",\"signature\":"+q(signature(e))+",\"type\":"+q(ret)+",\"params\":"+params+",\"body\":"+methodBody(body,ret)+"}");
        }
      }
      if(extended) for(var entry:nestedClasses.entrySet()) {
        ClassTree nested=entry.getValue();TreePath np=nestedPaths.get(nested);instanceOwner=(TypeElement)trees.getElement(np);owner=owners.contains(instanceOwner) ? instanceOwner : (TypeElement)instanceOwner.getEnclosingElement();
        for(Tree member:nested.getMembers()) if(member instanceof MethodTree m && !m.getName().contentEquals("<init>") && !m.getModifiers().getFlags().contains(Modifier.STATIC)) {
          TreePath mp=new TreePath(np,m);ExecutableElement e=(ExecutableElement)trees.getElement(mp);validateOverrideAnnotations(mp,m.getModifiers());
          if(e==null || e.getModifiers().contains(Modifier.STATIC) || !supportedType(e.getReturnType().toString())) throw new IllegalArgumentException("instance method form");
          StringJoiner params=new StringJoiner(",","[","]");params.add("{\"name\":\"@this\",\"type\":"+q(entry.getKey())+"}");
          for(VariableElement p:e.getParameters()) { if(!supportedType(p.asType().toString())) throw new IllegalArgumentException("instance parameter type"); params.add("{\"name\":"+q(p.getSimpleName().toString())+",\"type\":"+q(p.asType().toString())+"}"); }
          visibleVariables=new HashSet<>(e.getParameters());TreePath body=new TreePath(mp,m.getBody());
          methods.add("{\"public\":false,\"name\":"+q(m.getName().toString())+",\"signature\":"+q(signature(e))+",\"type\":"+q(e.getReturnType().toString())+",\"params\":"+params+",\"body\":"+methodBody(body,e.getReturnType().toString())+"}");
        }
      }
      instanceOwner=null;
      StringJoiner classSources=new StringJoiner(",","[","]");
      for(CompilationUnitTree sourceUnit:units) { ClassTree sourceClass=(ClassTree)sourceUnit.getTypeDecls().get(0); Element element=trees.getElement(TreePath.getPath(sourceUnit,sourceClass)); classSources.add("{\"class\":"+q(element.toString())+",\"file\":"+q(sourceUnit.getSourceFile().toUri().getPath().replaceFirst("^/",""))+"}"); }
      StringJoiner edges=new StringJoiner(",","[","]");
      for(var entry:dependencies.entrySet()) for(String target:entry.getValue()) edges.add("{\"from\":"+q(entry.getKey())+",\"to\":"+q(target)+"}");
      System.out.println("{\"class\":"+q(cls.getSimpleName().toString())+",\"classes\":"+classes+",\"methods\":"+methods+",\"dependencies\":"+edges+",\"classSources\":"+classSources+",\"globals\":"+globals+"}");
    } catch (IllegalArgumentException ex) {System.err.println("UNSUPPORTED_FEATURE: "+ex.getMessage()); System.exit(2);}
  }
}
