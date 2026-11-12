import com.sun.source.tree.*;
import com.sun.source.util.*;
import javax.tools.*;
import javax.lang.model.element.*;
import java.nio.file.*;
import java.util.*;

public class JavacProbe {
    public static void main(String[] args) throws Exception {
        var compiler = ToolProvider.getSystemJavaCompiler();
        var diagnostics = new DiagnosticCollector<JavaFileObject>();
        try (var files = compiler.getStandardFileManager(diagnostics, Locale.ROOT, java.nio.charset.StandardCharsets.UTF_8)) {
            var units = files.getJavaFileObjectsFromPaths(List.of(Path.of(args[0]),Path.of(args[1])));
            var task = (JavacTask) compiler.getTask(null,files,diagnostics,List.of("--release","21","-classpath",args[2],"-proc:none"),null,units);
            var parsed = task.parse(); task.analyze();
            var trees = Trees.instance(task);
            for (var unit : parsed) new TreePathScanner<Void,Void>() {
                @Override public Void visitIdentifier(IdentifierTree node, Void ignored) {
                    if (node.getName().contentEquals("shadow")) {
                        var el = trees.getElement(getCurrentPath());
                        System.out.println("SHADOW " + node + " => " + (el == null ? "unresolved" : el.getKind()));
                    }
                    return super.visitIdentifier(node, ignored);
                }
                @Override public Void visitMemberSelect(MemberSelectTree node, Void ignored) {
                    if (node.toString().equals("Main.shadow")) {
                        var el = trees.getElement(getCurrentPath());
                        System.out.println("SHADOW " + node + " => " + (el == null ? "unresolved" : el.getKind()));
                    }
                    return super.visitMemberSelect(node, ignored);
                }
                @Override public Void visitMethodInvocation(MethodInvocationTree node, Void ignored) {
                    var path=getCurrentPath(); var element=trees.getElement(path);
                    if (node.toString().contains("choose(") || node.toString().contains("first("))
                        System.out.println("CALL " + node + " => " + element + " :: " + trees.getTypeMirror(path));
                    return super.visitMethodInvocation(node,ignored);
                }
            }.scan(unit,null);
            for (var d:diagnostics.getDiagnostics()) System.err.println(d.getKind()+" "+d.getCode()+" "+d.getMessage(Locale.ROOT));
            if (diagnostics.getDiagnostics().stream().anyMatch(d -> d.getKind()==Diagnostic.Kind.ERROR)) System.exit(2);
        }
    }
}
