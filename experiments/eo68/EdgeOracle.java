import java.io.ByteArrayOutputStream;
import java.io.PrintStream;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;

/** Independent synthetic oracle over the original public Edge and Kruskal classes. */
public final class EdgeOracle {
    static Edge edge(int weight) { Edge e = new Edge(); e.weight = weight; return e; }
    static Edge edge(int a, int b, int weight) { Edge e = edge(weight); e.src = a; e.dest = b; return e; }
    public static void main(String[] args) {
        if (args.length != 1 || !args[0].matches("[0-9a-f]{48}")) throw new AssertionError();
        int failures = 0;
        int[][] pairs = {{Integer.MIN_VALUE,Integer.MAX_VALUE},{Integer.MAX_VALUE,Integer.MIN_VALUE},
                         {-2,3},{3,-2},{0,0},{Integer.MIN_VALUE,Integer.MIN_VALUE},{Integer.MAX_VALUE,Integer.MAX_VALUE}};
        for (int[] pair : pairs) {
            int actual = Integer.signum(edge(pair[0]).compareTo(edge(pair[1])));
            int expected = Integer.signum(Integer.compare(pair[0],pair[1]));
            if (actual != expected) failures++;
        }
        try { edge(1).compareTo(null); failures++; } catch (NullPointerException expected) { }
        Edge[] sorted = {edge(Integer.MAX_VALUE),edge(0),edge(Integer.MIN_VALUE),edge(-1)};
        Arrays.sort(sorted);
        int[] expected = {Integer.MIN_VALUE,-1,0,Integer.MAX_VALUE};
        for (int i=0;i<expected.length;i++) if (sorted[i].weight != expected[i]) failures++;
        Kruskal graph = new Kruskal(3,3);
        graph.edge[0]=edge(0,1,Integer.MIN_VALUE);graph.edge[1]=edge(1,2,Integer.MAX_VALUE);graph.edge[2]=edge(0,2,1);
        PrintStream original = System.out;ByteArrayOutputStream captured = new ByteArrayOutputStream();
        try { System.setOut(new PrintStream(captured,true,StandardCharsets.UTF_8));graph.KruskalMST(); }
        catch (RuntimeException ex) { failures++; }
        finally { System.setOut(original); }
        String mst=captured.toString(StandardCharsets.UTF_8);
        if (!mst.contains("(0 1 - -2147483648)") || !mst.contains("(0 2 - 1)") || mst.contains("2147483647")) failures++;
        original.println(args[0]+":"+failures);
    }
}
