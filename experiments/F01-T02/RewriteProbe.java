import org.openrewrite.*;
import org.openrewrite.java.*;
import org.openrewrite.java.tree.J;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;

public class RewriteProbe {
    public static void main(String[] args) throws Exception {
        var errors = new ArrayList<Throwable>();
        var ctx = new InMemoryExecutionContext(errors::add);
        var parser = JavaParser.fromJavaVersion().charset(StandardCharsets.UTF_8).classpath(List.of(Path.of(args[2]))).build();
        var sources = parser.parse(List.of(Path.of(args[0]), Path.of(args[1])), null, ctx).toList();
        for (var source : sources) {
            if (!(source instanceof J.CompilationUnit)) throw new IllegalStateException("not Java LST: " + source.getClass());
            if (!Arrays.equals(Files.readAllBytes(source.getSourcePath()), source.printAllAsBytes())) throw new IllegalStateException("print mismatch: " + source.getSourcePath());
            System.out.println("PRINT_EQUAL " + source.getSourcePath());
            new JavaIsoVisitor<Void>() {
                @Override public J.MethodInvocation visitMethodInvocation(J.MethodInvocation method, Void v) {
                    var m=super.visitMethodInvocation(method,v);
                    if (m.getSimpleName().equals("choose") || m.getSimpleName().equals("first"))
                        System.out.println("CALL " + m.getSimpleName() + " => " + m.getMethodType());
                    return m;
                }
            }.visit(source,null);
        }
        if (!errors.isEmpty()) throw new IllegalStateException("parser errors: " + errors);
        if (sources.size()!=2) throw new IllegalStateException("missing sources");
    }
}
