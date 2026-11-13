import java.util.List;

public final class Smoke {
    static String choose(String value) { return "text:" + value; }
    static String choose(int value) { return "number:" + value; }
    static <T> T first(List<T> values) { return values.get(0); }
    static String shadow(String value) {
        String result = "outer:" + value;
        { String inner = "inner:" + value; if (!inner.equals("inner:x")) throw new AssertionError(inner); }
        return result;
    }
    public static void main(String[] args) {
        if (!choose("x").equals("text:x") || !choose(7).equals("number:7")) throw new AssertionError("overload");
        if (!first(List.of("generic")).equals("generic")) throw new AssertionError("generic");
        if (!shadow("x").equals("outer:x")) throw new AssertionError("scope");
        System.out.println("PASS: overload, generic binding, scope and runtime");
    }
}
