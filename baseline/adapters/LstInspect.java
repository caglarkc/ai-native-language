import org.openrewrite.*;
import org.openrewrite.java.*;
import org.openrewrite.java.tree.J;
import org.openrewrite.java.tree.Statement;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;

/** Reports typed locators and node hashes from an explicitly selected source file. */
public class LstInspect {
    public static void main(String[] args) throws Exception {
        var errors=new ArrayList<Throwable>(); var ctx=new InMemoryExecutionContext(errors::add);
        var parser=JavaParser.fromJavaVersion().charset(StandardCharsets.UTF_8).build();
        var parsed=parser.parse(List.of(Path.of(args[0])),null,ctx).toList();
        if(parsed.size()!=1 || !(parsed.get(0) instanceof J.CompilationUnit) || !errors.isEmpty()) throw new IllegalStateException("parse failure");
        new JavaIsoVisitor<Void>() {
            @Override public J.ClassDeclaration visitClassDeclaration(J.ClassDeclaration c, Void p) {
                if(c.getType()!=null) try { System.out.println("C\t"+c.getType().getFullyQualifiedName()+"\t"+LstEdit.sha(c.printTrimmed(getCursor()).getBytes(StandardCharsets.UTF_8))); } catch(Exception e) { throw new RuntimeException(e); }
                return super.visitClassDeclaration(c,p);
            }
            @Override public J.Block visitBlock(J.Block block, Void p) {
                var method=getCursor().firstEnclosing(J.MethodDeclaration.class);
                if (method!=null && method.getBody()!=null && method.getBody().getId().equals(block.getId()) && method.getMethodType()!=null) {
                    var t=method.getMethodType();
                    for(int i=0;i<block.getStatements().size();i++) {
                        Statement st=block.getStatements().get(i);
                        if(st instanceof J n) try { System.out.println("S\t"+t.getDeclaringType().getFullyQualifiedName()+"\t"+method.getSimpleName()+"\t"+String.join(",",t.getParameterTypes().stream().map(Object::toString).toList())+"\t"+i+"\t"+LstEdit.sha(n.printTrimmed(new Cursor(getCursor(),n)).getBytes(StandardCharsets.UTF_8))); } catch(Exception e) {throw new RuntimeException(e);}
                    }
                }
                return super.visitBlock(block,p);
            }
            @Override public J.MethodDeclaration visitMethodDeclaration(J.MethodDeclaration m, Void p) {
                var t=m.getMethodType();
                if(t!=null && t.getDeclaringType()!=null) try { System.out.println("M\t"+t.getDeclaringType().getFullyQualifiedName()+"\t"+m.getSimpleName()+"\t"+String.join(",",t.getParameterTypes().stream().map(Object::toString).toList())+"\t"+LstEdit.sha(m.printTrimmed(getCursor()).getBytes(StandardCharsets.UTF_8))); } catch(Exception e) { throw new RuntimeException(e); }
                return super.visitMethodDeclaration(m,p);
            }
        }.visit(parsed.get(0),null);
    }
}
