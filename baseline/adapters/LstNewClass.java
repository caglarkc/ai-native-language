import org.openrewrite.*;
import org.openrewrite.java.*;
import org.openrewrite.java.tree.J;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;

/** Create one new, parsed top-level class. No existing compilation unit may be replaced. */
public final class LstNewClass {
    public static void main(String[] args) throws Exception {
        if(args.length!=3) throw new IllegalArgumentException("new output path, expected class FQN, snippet path required");
        Path output=Path.of(args[0]);
        if(Files.exists(output,LinkOption.NOFOLLOW_LINKS) || Files.isSymbolicLink(output)) throw new IllegalArgumentException("destination exists");
        String code=Files.readString(Path.of(args[2]),StandardCharsets.UTF_8);
        if(code.length()>65536) throw new IllegalArgumentException("class snippet too large");
        var errors=new ArrayList<Throwable>(); var ctx=new InMemoryExecutionContext(errors::add);
        var parser=JavaParser.fromJavaVersion().charset(StandardCharsets.UTF_8).build();
        var parsed=parser.parse(ctx,code).toList();
        if(parsed.size()!=1 || !(parsed.get(0) instanceof J.CompilationUnit unit) || !errors.isEmpty() || unit.getClasses().size()!=1) throw new IllegalArgumentException("one parsed class required");
        var cls=unit.getClasses().get(0);
        if(cls.getType()==null || !cls.getType().getFullyQualifiedName().equals(args[1])) throw new IllegalArgumentException("class FQN mismatch");
        Files.write(output,unit.printAllAsBytes(),StandardOpenOption.CREATE_NEW,StandardOpenOption.WRITE,LinkOption.NOFOLLOW_LINKS);
    }
}
