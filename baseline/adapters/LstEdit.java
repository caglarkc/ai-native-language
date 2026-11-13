import org.openrewrite.*;
import org.openrewrite.java.*;
import org.openrewrite.java.tree.J;
import org.openrewrite.java.tree.Statement;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.security.MessageDigest;
import java.util.*;

/** One typed LST edit against a disposable, already validated source file. */
public final class LstEdit {
    static String sha(byte[] data) throws Exception {
        return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(data));
    }
    public static void main(String[] args) throws Exception {
        if (args.length != 8) throw new IllegalArgumentException("path, preimage, kind, class, method, parameter types, node hash, snippet path required");
        Path file = Path.of(args[0]), snippet = Path.of(args[7]);
        if (Files.isSymbolicLink(file) || !Files.isRegularFile(file, LinkOption.NOFOLLOW_LINKS) || ((Number)Files.getAttribute(file,"unix:nlink",LinkOption.NOFOLLOW_LINKS)).longValue() != 1) throw new IllegalArgumentException("unsafe source");
        byte[] source = Files.readAllBytes(file);
        if (!sha(source).equals(args[1])) throw new IllegalArgumentException("preimage mismatch");
        String code = Files.readString(snippet, StandardCharsets.UTF_8);
        if (code.length() > 65536) throw new IllegalArgumentException("snippet too large");
        var errors = new ArrayList<Throwable>();
        var ctx = new InMemoryExecutionContext(errors::add);
        var parser = JavaParser.fromJavaVersion().charset(StandardCharsets.UTF_8).build();
        var parsed = parser.parse(List.of(file), null, ctx).toList();
        if (parsed.size()!=1 || !(parsed.get(0) instanceof J.CompilationUnit unit) || !errors.isEmpty()) throw new IllegalArgumentException("parse failed");
        if (!Arrays.equals(source,unit.printAllAsBytes())) throw new IllegalArgumentException("parse print mismatch");
        int[] matches = {0};
        var visitor = new JavaIsoVisitor<Void>() {
            @Override public J.MethodDeclaration visitMethodDeclaration(J.MethodDeclaration method, Void p) {
                var m = super.visitMethodDeclaration(method,p);
                if (!args[2].equals("replace_body")) return m;
                var type=m.getMethodType();
                if (type==null || type.getDeclaringType()==null || !type.getDeclaringType().getFullyQualifiedName().equals(args[3]) || !m.getSimpleName().equals(args[4])) return m;
                String types=String.join(",",type.getParameterTypes().stream().map(Object::toString).toList());
                if (!types.equals(args[5])) return m;
                try {
                    if (!sha(m.printTrimmed(getCursor()).getBytes(StandardCharsets.UTF_8)).equals(args[6])) throw new IllegalArgumentException("node preimage mismatch");
                } catch (Exception e) { throw new IllegalArgumentException(e); }
                matches[0]++;
                return JavaTemplate.builder(code).contextSensitive().build().apply(getCursor(),m.getCoordinates().replaceBody());
            }
            @Override public J.ClassDeclaration visitClassDeclaration(J.ClassDeclaration classDecl, Void p) {
                var c=super.visitClassDeclaration(classDecl,p);
                if (!args[2].equals("add_method") || c.getType()==null || !c.getType().getFullyQualifiedName().equals(args[3])) return c;
                try {
                    if (!sha(c.printTrimmed(getCursor()).getBytes(StandardCharsets.UTF_8)).equals(args[6])) throw new IllegalArgumentException("node preimage mismatch");
                } catch (Exception e) { throw new IllegalArgumentException(e); }
                matches[0]++;
                var body=c.getBody();
                J.Block newBody=JavaTemplate.builder(code).contextSensitive().build().apply(new Cursor(getCursor(),body),body.getCoordinates().lastStatement());
                var before=body.getStatements(); var after=newBody.getStatements();
                if (after.size()!=before.size()+1) throw new IllegalArgumentException("expected exactly one added method");
                var added=after.stream().filter(x -> before.stream().noneMatch(y -> y.getId().equals(x.getId()))).toList();
                if (added.size()!=1 || !(added.get(0) instanceof J.MethodDeclaration addedMethod) || addedMethod.isConstructor() || !addedMethod.getSimpleName().equals(args[4])) throw new IllegalArgumentException("not the declared method");
                return c.withBody(newBody);
            }
        };
        if (!Set.of("replace_body","add_method").contains(args[2])) throw new IllegalArgumentException("unknown operation");
        var updated=(J.CompilationUnit)visitor.visitNonNull(unit,null);
        if (matches[0]!=1 || !errors.isEmpty()) throw new IllegalArgumentException("ambiguous or missing locator");
        Files.write(file,updated.printAllAsBytes(),StandardOpenOption.TRUNCATE_EXISTING);
    }
}
