import java.util.*; public class VisibleTest { public static void main(String[] a) { if(!DependencyPlanner.plan(Map.of(),"a").equals(List.of("a")))throw new AssertionError(); } }
